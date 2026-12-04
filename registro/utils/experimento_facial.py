"""Reconhecimento isolado para as tentativas científicas do FacePonto."""

from functools import lru_cache
from time import perf_counter

import cv2
import numpy as np
import torch
from facenet_pytorch import InceptionResnetV1, MTCNN
from PIL import Image

from registro.models import TentativaExperimento, Treinamento


THRESHOLD_EXPERIMENTAL = 0.9


@lru_cache(maxsize=1)
def _carregar_modelos():
    """Carrega os mesmos modelos usados pelo reconhecimento existente uma vez por processo."""
    mtcnn = MTCNN(image_size=160, margin=20)
    resnet = InceptionResnetV1(pretrained='vggface2').eval()
    return mtcnn, resnet


def classificar_tentativa(participante_esperado_id, participante_desconhecido,
                          usuario_reconhecido_id, rosto_detectado):
    """Classifica a tentativa sem misturá-la aos registros reais de ponto."""
    if not rosto_detectado:
        return TentativaExperimento.Classificacao.FALHA_DE_DETECCAO

    if participante_desconhecido:
        if usuario_reconhecido_id is None:
            return TentativaExperimento.Classificacao.REJEICAO_CORRETA
        return TentativaExperimento.Classificacao.FALSA_ACEITACAO

    if usuario_reconhecido_id is None:
        return TentativaExperimento.Classificacao.FALSA_REJEICAO
    if usuario_reconhecido_id == participante_esperado_id:
        return TentativaExperimento.Classificacao.RECONHECIMENTO_CORRETO
    return TentativaExperimento.Classificacao.IDENTIFICACAO_INCORRETA


def reconhecer_imagem_experimental(imagem_bytes):
    """Retorna a identificação e a distância original para uma captura.

    O tempo medido começa após o carregamento dos modelos e a consulta dos
    embeddings. Inclui decodificação da imagem, conversão de cor, MTCNN,
    extração do embedding FaceNet e busca pela menor distância euclidiana.
    Não inclui captura no navegador, rede, carregamento dos modelos, consulta
    ao banco nem gravação do resultado.
    """
    mtcnn, resnet = _carregar_modelos()
    treinamentos = list(
        Treinamento.objects.select_related('usuario').filter(embedding__isnull=False)
    )
    galeria = []
    for treinamento in treinamentos:
        vetor = np.frombuffer(treinamento.embedding, dtype=np.float32)
        if vetor.shape == (512,):
            galeria.append((treinamento.usuario, torch.from_numpy(vetor.copy())))
    if not galeria:
        raise ValueError('Não há embeddings Facenet válidos para realizar o experimento. Treine os usuários cadastrados primeiro.')

    inicio = perf_counter()
    buffer = np.frombuffer(imagem_bytes, dtype=np.uint8)
    frame = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError('A imagem enviada não pôde ser decodificada.')

    imagem_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    tensor_face = mtcnn(Image.fromarray(imagem_rgb))
    if tensor_face is None:
        duracao_ms = (perf_counter() - inicio) * 1000
        return {
            'rosto_detectado': False,
            'usuario': None,
            'distancia': None,
            'threshold': THRESHOLD_EXPERIMENTAL,
            'tempo_ms': duracao_ms,
        }

    with torch.no_grad():
        embedding_novo = resnet(tensor_face.unsqueeze(0)).squeeze(0)

    usuario_reconhecido = None
    menor_distancia = None
    if galeria:
        distancias = [torch.norm(embedding_novo - embedding_salvo) for _, embedding_salvo in galeria]
        indice_menor = min(range(len(distancias)), key=lambda indice: distancias[indice].item())
        menor_distancia = float(distancias[indice_menor].item())
        if menor_distancia < THRESHOLD_EXPERIMENTAL:
            usuario_reconhecido = galeria[indice_menor][0]

    duracao_ms = (perf_counter() - inicio) * 1000
    return {
        'rosto_detectado': True,
        'usuario': usuario_reconhecido,
        'distancia': menor_distancia,
        'threshold': THRESHOLD_EXPERIMENTAL,
        'tempo_ms': duracao_ms,
    }
