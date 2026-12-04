import base64
import json
from unittest.mock import patch

import numpy as np
import torch
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from registro.models import ExperimentoFacial, RegistroPonto, TentativaExperimento, Usuario
from registro.utils.experimento_facial import classificar_tentativa
from registro.utils.reconhecimento_webcam import ReconhecimentoCamera


class ClassificacaoExperimentoTests(TestCase):
    def test_classifica_os_seis_resultados(self):
        classificar = classificar_tentativa
        choices = TentativaExperimento.Classificacao

        self.assertEqual(classificar(1, False, 1, True), choices.RECONHECIMENTO_CORRETO)
        self.assertEqual(classificar(1, False, None, True), choices.FALSA_REJEICAO)
        self.assertEqual(classificar(None, True, 2, True), choices.FALSA_ACEITACAO)
        self.assertEqual(classificar(1, False, 2, True), choices.IDENTIFICACAO_INCORRETA)
        self.assertEqual(classificar(None, True, None, True), choices.REJEICAO_CORRETA)
        self.assertEqual(classificar(1, False, None, False), choices.FALHA_DE_DETECCAO)


class ExperimentoFacialViewTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(
            username='pesquisador', password='test-password', is_staff=True
        )
        self.participante = Usuario.objects.create(
            id_usuario='participante-01',
            foto_facial='foto/teste.jpg',
            nome='Participante Um',
            cpf='00000000000',
            situacao=True,
        )
        self.experimento = ExperimentoFacial.objects.create(
            nome='Sessão de teste', criado_por=self.staff
        )

    def test_painel_exige_usuario_staff(self):
        resposta = self.client.get(reverse('dashboard_experimentos'))
        self.assertEqual(resposta.status_code, 302)

        self.client.force_login(self.staff)
        resposta = self.client.get(reverse('dashboard_experimentos'))
        self.assertEqual(resposta.status_code, 200)

    def test_tentativa_grava_identidade_antes_de_processar(self):
        self.client.force_login(self.staff)
        resposta = self.client.post(
            reverse('dashboard_experimento_detalhes', args=[self.experimento.pk]),
            {
                'participante_esperado': self.participante.pk,
                'participante_desconhecido': '',
                'condicao': TentativaExperimento.Condicao.T3,
                'repeticao': 2,
            },
        )
        self.assertEqual(resposta.status_code, 302)
        tentativa = TentativaExperimento.objects.get(experimento=self.experimento)
        self.assertEqual(tentativa.participante_esperado, self.participante)
        self.assertFalse(tentativa.participante_desconhecido)
        self.assertIsNone(tentativa.classificacao)

    def test_pessoa_desconhecida_e_registrada_com_identidade_esperada(self):
        self.client.force_login(self.staff)
        resposta = self.client.post(
            reverse('dashboard_experimento_detalhes', args=[self.experimento.pk]),
            {
                'participante_esperado': '',
                'participante_desconhecido': 'on',
                'condicao': TentativaExperimento.Condicao.T1,
                'repeticao': 1,
            },
        )
        self.assertEqual(resposta.status_code, 302)
        tentativa = TentativaExperimento.objects.get(experimento=self.experimento)
        self.assertIsNone(tentativa.participante_esperado)
        self.assertTrue(tentativa.participante_desconhecido)

    @patch('registro.views.reconhecer_imagem_experimental')
    def test_resultado_experimental_nao_cria_registro_de_ponto(self, reconhecer):
        reconhecer.return_value = {
            'rosto_detectado': True,
            'usuario': self.participante,
            'distancia': 0.123,
            'threshold': 0.9,
            'tempo_ms': 12.345,
        }
        tentativa = TentativaExperimento.objects.create(
            experimento=self.experimento,
            participante_esperado=self.participante,
            participante_desconhecido=False,
            condicao=TentativaExperimento.Condicao.T1,
            repeticao=1,
        )
        self.client.force_login(self.staff)
        payload = json.dumps({'imagem': 'data:image/jpeg;base64,' + base64.b64encode(b'image').decode()})

        resposta = self.client.post(
            reverse('api_processar_tentativa_experimental', args=[tentativa.pk]),
            data=payload,
            content_type='application/json',
        )

        self.assertEqual(resposta.status_code, 200)
        tentativa.refresh_from_db()
        self.assertEqual(tentativa.classificacao, TentativaExperimento.Classificacao.RECONHECIMENTO_CORRETO)
        self.assertAlmostEqual(tentativa.distancia_euclidiana, 0.123)
        self.assertEqual(float(tentativa.tempo_processamento_ms), 12.345)
        self.assertEqual(RegistroPonto.objects.count(), 0)

    def test_painel_calcula_taxas_com_denominadores_e_filtra_resultados(self):
        classificacoes = [
            (False, self.participante, self.participante, TentativaExperimento.Classificacao.RECONHECIMENTO_CORRETO),
            (False, self.participante, None, TentativaExperimento.Classificacao.FALSA_REJEICAO),
            (False, self.participante, None, TentativaExperimento.Classificacao.IDENTIFICACAO_INCORRETA),
            (True, None, self.participante, TentativaExperimento.Classificacao.FALSA_ACEITACAO),
            (True, None, None, TentativaExperimento.Classificacao.REJEICAO_CORRETA),
            (False, self.participante, None, TentativaExperimento.Classificacao.FALHA_DE_DETECCAO),
        ]
        for desconhecido, esperado, reconhecido, classificacao in classificacoes:
            TentativaExperimento.objects.create(
                experimento=self.experimento,
                participante_esperado=esperado,
                participante_desconhecido=desconhecido,
                condicao=TentativaExperimento.Condicao.T2,
                repeticao=1,
                usuario_reconhecido=reconhecido,
                classificacao=classificacao,
                tempo_processamento_ms=10,
            )

        self.client.force_login(self.staff)
        resposta = self.client.get(reverse('dashboard_desempenho_experimentos'))

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.context['total_realizadas'], 6)
        self.assertEqual(resposta.context['denominador_far'], 2)
        self.assertEqual(resposta.context['taxa_far'], 50.0)
        self.assertEqual(resposta.context['denominador_frr'], 2)
        self.assertEqual(resposta.context['taxa_frr'], 50.0)
        self.assertEqual(resposta.context['denominador_corretos'], 3)
        self.assertEqual(resposta.context['falhas_deteccao'], 1)

        resposta_filtrada = self.client.get(
            reverse('dashboard_desempenho_experimentos'),
            {'condicao': TentativaExperimento.Condicao.T2, 'participante': str(self.participante.pk)},
        )
        self.assertEqual(resposta_filtrada.context['total_realizadas'], 4)


class ReconhecimentoOriginalTests(TestCase):
    def test_reconhecedor_original_continua_identificando_embedding_cadastrado(self):
        participante = Usuario(
            id=7,
            id_usuario='original-01',
            foto_facial='foto/original.jpg',
            nome='Usuário Original',
            cpf='11111111111',
        )
        reconhecedor = ReconhecimentoCamera.__new__(ReconhecimentoCamera)
        reconhecedor.mtcnn = lambda imagem: torch.zeros((3, 160, 160))
        reconhecedor.resnet = lambda batch: torch.ones((1, 512))
        reconhecedor.embeddings = [torch.ones(512)]
        reconhecedor.usuarios = [participante]
        reconhecedor.threshold = 0.8

        usuario_id, nome = reconhecedor.reconhecer_numpy(np.zeros((32, 32, 3), dtype=np.uint8))

        self.assertEqual(usuario_id, 7)
        self.assertEqual(nome, 'Usuário Original')
