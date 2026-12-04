from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError
from django.utils.text import slugify
from random import randint
import re
import os

def validar_cpf(cpf):
    cpf = re.sub(r'[^0-9]', '', cpf)
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        raise ValidationError("CPF inválido.")
    for i in range(9, 11):
        soma = sum(int(cpf[num]) * ((i+1) - num) for num in range(i))
        digito = ((soma * 10) % 11) % 10
        if digito != int(cpf[i]):
            raise ValidationError("CPF inválido.")

class Usuario(models.Model):
    id_usuario = models.SlugField(max_length=200, unique=True)
    foto_facial = models.ImageField(upload_to='foto/')
    nome = models.CharField(max_length=100)
    cpf = models.CharField(max_length=18, unique=True)  # validators=[validar_cpf]
    data_cadastro = models.DateField(auto_now_add=True)
    situacao = models.BooleanField(default=False)

    def __str__(self):
        return self.nome

    def save(self, *args, **kwargs):
        if not self.id_usuario:
            while True:
                seq = str(randint(1000000, 9999999))
                slug = slugify(seq)
                if not Usuario.objects.filter(id_usuario=slug).exists():
                    self.id_usuario = slug
                    break
        super().save(*args, **kwargs)

def caminho_imagem_usuario(instance, filename):
    return f'roi/{instance.usuario.id_usuario}/{filename}'

class ColetaFaces(models.Model):
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='usuario_coletas')
    image = models.ImageField(upload_to=caminho_imagem_usuario)

    def delete(self, *args, **kwargs):
        if self.image and os.path.isfile(self.image.path):
            os.remove(self.image.path)
        super().delete(*args, **kwargs)

class Treinamento(models.Model):
    usuario = models.OneToOneField(Usuario, on_delete=models.CASCADE)
    embedding = models.BinaryField(null=True, blank=True)
    data_treinamento = models.DateTimeField(auto_now=True)
    modelo = models.FileField(upload_to='treinamento/', null=True, blank=True)

    class Meta:
        verbose_name = 'Treinamento'
        verbose_name_plural = 'Treinamentos'

    def __str__(self):
        return f'Classificador (frontalface) - {self.usuario}'

    def clean(self):
        model = self.__class__
        if model.objects.exclude(id=self.id).exists():
            raise ValidationError('Só pode existir um único arquivo salvo.')

class RegistroPonto(models.Model):
    TIPO_CHOICES = [
        ('entrada', 'Entrada'),
        ('saida', 'Saída'),
    ]

    id_registro = models.AutoField(primary_key=True)
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='registros_ponto')
    data = models.DateField(auto_now_add=True)
    hora = models.TimeField(auto_now_add=True)
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES)

    def __str__(self):
        return f"{self.usuario.nome} - {self.tipo} em {self.data} {self.hora}"


class ExperimentoFacial(models.Model):
    """Agrupa uma sessão de coleta experimental, sem relação com o ponto real."""

    nome = models.CharField(max_length=150)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='experimentos_faciais_criados',
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-criado_em', '-id']
        verbose_name = 'Experimento facial'
        verbose_name_plural = 'Experimentos faciais'

    def __str__(self):
        return self.nome


class TentativaExperimento(models.Model):
    """Metadados e resultado de uma captura experimental individual."""

    class Condicao(models.TextChoices):
        T1 = 'T1', 'T1 – Frente e boa iluminação'
        T2 = 'T2', 'T2 – Frente e pouca iluminação'
        T3 = 'T3', 'T3 – Variação de posicionamento facial'
        T4 = 'T4', 'T4 – Diferentes distâncias da webcam'
        T5 = 'T5', 'T5 – Utilização de óculos'

    class Classificacao(models.TextChoices):
        RECONHECIMENTO_CORRETO = 'RECONHECIMENTO_CORRETO', 'Reconhecimento correto'
        FALSA_REJEICAO = 'FALSA_REJEICAO', 'Falsa rejeição'
        FALSA_ACEITACAO = 'FALSA_ACEITACAO', 'Falsa aceitação'
        IDENTIFICACAO_INCORRETA = 'IDENTIFICACAO_INCORRETA', 'Identificação incorreta'
        REJEICAO_CORRETA = 'REJEICAO_CORRETA', 'Rejeição correta'
        FALHA_DE_DETECCAO = 'FALHA_DE_DETECCAO', 'Falha de detecção'

    experimento = models.ForeignKey(
        ExperimentoFacial,
        on_delete=models.CASCADE,
        related_name='tentativas',
    )
    participante_esperado = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='tentativas_experimentais_esperadas',
        help_text='Deixe vazio quando a pessoa testada não estiver cadastrada.',
    )
    participante_desconhecido = models.BooleanField(default=False)
    condicao = models.CharField(max_length=2, choices=Condicao.choices)
    repeticao = models.PositiveSmallIntegerField()

    usuario_reconhecido = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='tentativas_experimentais_reconhecidas',
    )
    distancia_euclidiana = models.FloatField(
        null=True,
        blank=True,
        help_text='Menor distância original calculada nesta tentativa.',
    )
    threshold = models.FloatField(default=0.9)
    tempo_processamento_ms = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        null=True,
        blank=True,
        help_text='Tempo de processamento do reconhecimento, em milissegundos.',
    )
    classificacao = models.CharField(
        max_length=32,
        choices=Classificacao.choices,
        null=True,
        blank=True,
        help_text='Fica vazio enquanto a tentativa ainda não foi processada.',
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    processado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-criado_em', '-id']
        verbose_name = 'Tentativa experimental'
        verbose_name_plural = 'Tentativas experimentais'
        indexes = [
            models.Index(fields=['condicao', 'repeticao']),
            models.Index(fields=['participante_esperado', 'condicao']),
            models.Index(fields=['classificacao']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(participante_desconhecido=True, participante_esperado__isnull=True)
                    | models.Q(participante_desconhecido=False, participante_esperado__isnull=False)
                ),
                name='tentativa_identidade_esperada_consistente',
            ),
            models.CheckConstraint(
                condition=models.Q(repeticao__gte=1),
                name='tentativa_repeticao_positiva',
            ),
            models.CheckConstraint(
                condition=models.Q(threshold__gt=0),
                name='tentativa_threshold_positivo',
            ),
            models.CheckConstraint(
                condition=models.Q(distancia_euclidiana__isnull=True) | models.Q(distancia_euclidiana__gte=0),
                name='tentativa_distancia_nao_negativa',
            ),
            models.CheckConstraint(
                condition=models.Q(tempo_processamento_ms__isnull=True) | models.Q(tempo_processamento_ms__gte=0),
                name='tentativa_tempo_nao_negativo',
            ),
        ]

    def __str__(self):
        return f'{self.experimento} – {self.condicao}, repetição {self.repeticao}'
