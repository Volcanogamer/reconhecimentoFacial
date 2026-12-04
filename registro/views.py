import cv2
import os
from registro.camera import VideoCamera
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Max
from django.db import transaction
from django.db.models import Avg
from django.shortcuts import render, redirect, get_object_or_404
from .forms import (
    UsuarioForm,
    ColetaFacesForm,
    ExperimentoFacialForm,
    TentativaExperimentoForm,
)
from .models import (
    Usuario,
    ColetaFaces,
    Treinamento,
    RegistroPonto,
    ExperimentoFacial,
    TentativaExperimento,
)
from django.http import StreamingHttpResponse
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from django.utils import timezone
from registro.utils.reconhecimento_webcam import ReconhecimentoCamera
from django.views.decorators.csrf import csrf_exempt
from django.template.loader import render_to_string
from django.http import JsonResponse
from django.utils.timezone import localtime
from django.conf import settings
import json
import base64
from decimal import Decimal
import numpy as np
from PIL import Image
from io import BytesIO
from django.core.management import call_command

from registro.utils.reconhecimento_webcam import ReconhecimentoCamera
from registro.utils.experimento_facial import (
    classificar_tentativa,
    reconhecer_imagem_experimental,
)

# ===================== API REST =====================
from registro.api.serializers import (
    UsuarioSerializer,
    ColetaFacesSerializer,
    TreinamentoSerializer,
    RegistroPontoSerializer,
)


class UsuarioViewSet(viewsets.ModelViewSet):
    queryset = Usuario.objects.all()
    serializer_class = UsuarioSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


class ColetaFacesViewSet(viewsets.ModelViewSet):
    queryset = ColetaFaces.objects.all()
    serializer_class = ColetaFacesSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


class TreinamentoViewSet(viewsets.ModelViewSet):
    queryset = Treinamento.objects.all()
    serializer_class = TreinamentoSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


class RegistroPontoViewSet(viewsets.ModelViewSet):
    queryset = RegistroPonto.objects.all()
    serializer_class = RegistroPontoSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


# ===================== INTERFACE WEB =====================
def gen_detect_face():
    camera = VideoCamera()
    while True:
        frame, usuario_id = camera.detect_face()
        if frame is None:
            continue

        if usuario_id is not None:
            usuario = Usuario.objects.filter(id_usuario=usuario_id).first()
            if usuario:
                RegistroPonto.objects.create(usuario=usuario, horario=timezone.now())

        yield (b"--frame\r\n" b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n\r\n")


def face_detection(request):
    return StreamingHttpResponse(
        gen_detect_face(), content_type="multipart/x-mixed-replace;boundary=frame"
    )


def criar_usuario(request):
    if request.method == "POST":
        form = UsuarioForm(request.POST, request.FILES)
        if form.is_valid():
            usuario = form.save()
            return redirect("criar_coleta_faces", usuario_id=usuario.id)
    else:
        form = UsuarioForm()

    return render(request, "criar_usuario.html", {"form": form})


def criar_coleta_faces(request, usuario_id):
    usuario = get_object_or_404(Usuario, id=usuario_id)
    botao_clicado = request.GET.get("clicked", "False") == "True"

    # Instancia a câmera correta (com get_camera e sample_faces)
    camera_detection = VideoCamera()

    legendas = [
        "Olhe diretamente para a camera (frente)",
        "Incline levemente a cabeca para a esquerda",
        "Incline levemente a cabeca para a direita",
        "Levante um pouco o queixo (cabeca para cima)",
        "Abaixe um pouco o queixo (cabeca para baixo)",
        "Mantenha uma expressao neutra e relaxada",
    ]

    total_coletas = ColetaFaces.objects.filter(
        usuario__id_usuario=usuario.id_usuario
    ).count()
    legenda = (
        legendas[total_coletas]
        if total_coletas < len(legendas)
        else "Todas as fotos foram coletadas."
    )

    context = {
        "usuario": usuario,
        "face_detection": face_detection,
        "valor_botao": botao_clicado,
        "extracao_ok": False,
        "file_paths": ColetaFaces.objects.filter(
            usuario__id_usuario=usuario.id_usuario
        ),
        "erro": None,
        "legenda_orientacao": legenda,
    }

    if botao_clicado:
        try:
            sucesso = face_extract(context, usuario, camera_detection)
        except Exception as e:
            context["erro"] = f"Erro ao extrair imagem: {str(e)}"
            sucesso = False

        if sucesso:
            total_coletas += 1
            if total_coletas >= len(legendas):
                context["extracao_ok"] = True
                camera_detection.__del__()
            else:
                context["legenda_orientacao"] = legendas[total_coletas]

        context["file_paths"] = ColetaFaces.objects.filter(
            usuario__id_usuario=usuario.id_usuario
        )

    return render(request, "criar_coleta_faces.html", context)


def extract(camera_detection, usuario):
    largura, altura = 200, 200
    file_paths = []

    _, frame = camera_detection.get_camera()
    crop = camera_detection.sample_faces(frame)

    if crop is not None:
        face = cv2.resize(crop, (largura, altura))
        imagemCinza = cv2.cvtColor(face, cv2.COLOR_BGR2GRAY)

        qtd_atual = ColetaFaces.objects.filter(
            usuario__id_usuario=usuario.id_usuario
        ).count()
        file_name_path = f"./temp/{usuario.id_usuario}_{qtd_atual + 1}.jpg"

        cv2.imwrite(file_name_path, imagemCinza)
        file_paths.append(file_name_path)
        return file_paths
    else:
        print("Face nao encontrada.")
        return None


def face_extract(context, usuario, camera_detection):
    coletas = ColetaFaces.objects.filter(usuario__id_usuario=usuario.id_usuario)
    for coleta in coletas:
        if coleta.image and not os.path.isfile(coleta.image.path):
            print(f"Removendo coleta invalida: {coleta.image.path}")
            coleta.delete()

    qtd_atual = ColetaFaces.objects.filter(
        usuario__id_usuario=usuario.id_usuario
    ).count()
    if qtd_atual >= 6:
        context["erro"] = "Limite maximo de coletas atingido."
        return False

    files_paths = extract(camera_detection, usuario)
    if not files_paths:
        context["erro"] = "Nao foi possivel detectar o rosto. Tente novamente."
        return False

    for path in files_paths:
        coleta_faces = ColetaFaces.objects.create(usuario=usuario)
        with open(path, "rb") as f:
            coleta_faces.image.save(os.path.basename(path), f)
        os.remove(path)

    context["file_paths"] = ColetaFaces.objects.filter(
        usuario__id_usuario=usuario.id_usuario
    )
    return True


def reconhecimento_view(request):
    return render(request, "reconhecimento.html")


# Reconhecimento com registro automático
reconhecimento_camera = ReconhecimentoCamera()


def gen_reconhecimento(camera):
    for frame in camera.gerar_frames():
        yield (b"--frame\r\n" b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n\r\n")


def video_reconhecimento(request):
    return StreamingHttpResponse(
        gen_reconhecimento(reconhecimento_camera),
        content_type="multipart/x-mixed-replace; boundary=frame",
    )


def index(request):
    return render(request, "index.html")


def login(request):
    return render(request, "admin/login.html")


# Dashboard -> carrega todas as informações vinculadas ao usuário
@staff_member_required
def dashboard(request):
    return render(request, "admin/dashboard.html")


@staff_member_required
def dashboard_experimentos(request):
    if request.method == "POST":
        form = ExperimentoFacialForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                experimento = form.save(commit=False)
                experimento.criado_por = request.user
                experimento.save()
            messages.success(
                request,
                "Experimento criado. Registre uma tentativa antes de iniciar a captura.",
            )
            return redirect(
                "dashboard_experimento_detalhes", experimento_id=experimento.pk
            )
    else:
        form = ExperimentoFacialForm()

    experimentos = ExperimentoFacial.objects.prefetch_related("tentativas").all()
    return render(
        request,
        "admin/experimentos.html",
        {
            "form": form,
            "experimentos": experimentos,
        },
    )


@staff_member_required
def dashboard_experimento_detalhes(request, experimento_id):
    experimento = get_object_or_404(ExperimentoFacial, pk=experimento_id)

    if request.method == "POST":
        form = TentativaExperimentoForm(request.POST)

        if form.is_valid():
            with transaction.atomic():

                # Bloqueia a sessão durante o cálculo e o cadastro
                experimento = ExperimentoFacial.objects.select_for_update().get(
                    pk=experimento_id
                )

                tentativa = form.save(commit=False)
                tentativa.experimento = experimento

                # Identifica a sequência correspondente
                filtros = {
                    "experimento": experimento,
                    "condicao": tentativa.condicao,
                }

                if tentativa.participante_desconhecido:
                    # Sequência única para todas as pessoas desconhecidas
                    filtros["participante_desconhecido"] = True
                else:
                    # Sequência individual para cada participante cadastrado
                    filtros["participante_desconhecido"] = False
                    filtros["participante_esperado"] = tentativa.participante_esperado

                # Busca a última repetição registrada
                ultima_repeticao = TentativaExperimento.objects.filter(
                    **filtros
                ).aggregate(maior=Max("repeticao"))["maior"]

                # Calcula automaticamente a próxima repetição
                tentativa.repeticao = (ultima_repeticao or 0) + 1

                tentativa.save()

            messages.success(
                request,
                f"Tentativa registrada com sucesso! Repetição automática: "
                f"{tentativa.repeticao}.",
            )

            return redirect(
                "dashboard_experimento_detalhes", experimento_id=experimento.pk
            )

    else:
        form = TentativaExperimentoForm()

    tentativas = experimento.tentativas.select_related(
        "participante_esperado", "usuario_reconhecido"
    ).all()

    return render(
        request,
        "admin/experimento_detalhes.html",
        {
            "experimento": experimento,
            "form": form,
            "tentativas": tentativas,
        },
    )


@staff_member_required
def dashboard_experimento_capturar(request, tentativa_id):
    tentativa = get_object_or_404(
        TentativaExperimento.objects.select_related(
            "experimento", "participante_esperado"
        ),
        pk=tentativa_id,
    )
    return render(request, "admin/experimento_capturar.html", {"tentativa": tentativa})


@staff_member_required
def api_processar_tentativa_experimental(request, tentativa_id):
    if request.method != "POST":
        return JsonResponse({"erro": "Método não permitido."}, status=405)

    try:
        payload = json.loads(request.body)
        imagem_data_url = payload.get("imagem", "")
        if not isinstance(imagem_data_url, str) or not imagem_data_url:
            return JsonResponse(
                {"erro": "Envie uma imagem para processar."}, status=400
            )
        _, separador, imagem_base64 = imagem_data_url.partition(",")
        if not separador:
            imagem_base64 = imagem_data_url
        imagem_bytes = base64.b64decode(imagem_base64, validate=True)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return JsonResponse(
            {"erro": "O corpo deve conter uma imagem Base64 válida."}, status=400
        )

    tentativa = get_object_or_404(
        TentativaExperimento.objects.select_related("participante_esperado"),
        pk=tentativa_id,
    )
    if tentativa.classificacao:
        return JsonResponse({"erro": "Esta tentativa já foi processada."}, status=409)

    try:
        resultado = reconhecer_imagem_experimental(imagem_bytes)
    except ValueError as erro:
        return JsonResponse({"erro": str(erro)}, status=400)

    usuario = resultado["usuario"]
    classificacao = classificar_tentativa(
        participante_esperado_id=tentativa.participante_esperado_id,
        participante_desconhecido=tentativa.participante_desconhecido,
        usuario_reconhecido_id=usuario.pk if usuario else None,
        rosto_detectado=resultado["rosto_detectado"],
    )

    with transaction.atomic():
        tentativa = TentativaExperimento.objects.select_for_update().get(
            pk=tentativa.pk
        )
        if tentativa.classificacao:
            return JsonResponse(
                {"erro": "Esta tentativa já foi processada."}, status=409
            )
        tentativa.usuario_reconhecido = usuario
        tentativa.distancia_euclidiana = resultado["distancia"]
        tentativa.threshold = resultado["threshold"]
        tentativa.tempo_processamento_ms = Decimal(str(resultado["tempo_ms"]))
        tentativa.classificacao = classificacao
        tentativa.processado_em = timezone.now()
        tentativa.save(
            update_fields=[
                "usuario_reconhecido",
                "distancia_euclidiana",
                "threshold",
                "tempo_processamento_ms",
                "classificacao",
                "processado_em",
            ]
        )

    return JsonResponse(
        {
            "classificacao": tentativa.get_classificacao_display(),
            "codigo_classificacao": tentativa.classificacao,
            "usuario_reconhecido": usuario.nome if usuario else None,
            "distancia_euclidiana": tentativa.distancia_euclidiana,
            "threshold": tentativa.threshold,
            "tempo_processamento_ms": str(tentativa.tempo_processamento_ms),
            "rosto_detectado": resultado["rosto_detectado"],
        }
    )


@staff_member_required
def dashboard_desempenho_experimentos(request):
    condicao = request.GET.get("condicao", "")
    participante = request.GET.get("participante", "")

    tentativas_base = TentativaExperimento.objects.all()
    if condicao in TentativaExperimento.Condicao.values:
        tentativas_base = tentativas_base.filter(condicao=condicao)
    else:
        condicao = ""

    if participante == "desconhecido":
        tentativas_base = tentativas_base.filter(participante_desconhecido=True)
    elif participante.isdigit():
        tentativas_base = tentativas_base.filter(
            participante_esperado_id=int(participante)
        )
    else:
        participante = ""

    realizadas = tentativas_base.exclude(classificacao__isnull=True)
    pendentes = tentativas_base.filter(classificacao__isnull=True).count()
    contagens = {
        codigo: realizadas.filter(classificacao=codigo).count()
        for codigo, _ in TentativaExperimento.Classificacao.choices
    }

    corretos = contagens[TentativaExperimento.Classificacao.RECONHECIMENTO_CORRETO]
    falsas_rejeicoes = contagens[TentativaExperimento.Classificacao.FALSA_REJEICAO]
    falsas_aceitacoes = contagens[TentativaExperimento.Classificacao.FALSA_ACEITACAO]
    rejeicoes_corretas = contagens[TentativaExperimento.Classificacao.REJEICAO_CORRETA]
    identificacoes_incorretas = contagens[
        TentativaExperimento.Classificacao.IDENTIFICACAO_INCORRETA
    ]
    falhas_deteccao = contagens[TentativaExperimento.Classificacao.FALHA_DE_DETECCAO]

    def percentual(numerador, denominador):
        return round(numerador * 100 / denominador, 2) if denominador else None

    denominador_corretos = corretos + falsas_rejeicoes + identificacoes_incorretas
    denominador_far = falsas_aceitacoes + rejeicoes_corretas
    denominador_frr = falsas_rejeicoes + corretos
    tempo_medio = realizadas.aggregate(media=Avg("tempo_processamento_ms"))["media"]

    chart = {"labels": [], "reconhecimento_correto": [], "far": [], "frr": []}
    for codigo, rotulo in TentativaExperimento.Condicao.choices:
        por_condicao = realizadas.filter(condicao=codigo)
        por_contagem = {
            resultado: por_condicao.filter(classificacao=resultado).count()
            for resultado, _ in TentativaExperimento.Classificacao.choices
        }
        chart["labels"].append(rotulo)
        chart["reconhecimento_correto"].append(
            percentual(
                por_contagem[TentativaExperimento.Classificacao.RECONHECIMENTO_CORRETO],
                por_contagem[TentativaExperimento.Classificacao.RECONHECIMENTO_CORRETO]
                + por_contagem[TentativaExperimento.Classificacao.FALSA_REJEICAO]
                + por_contagem[
                    TentativaExperimento.Classificacao.IDENTIFICACAO_INCORRETA
                ],
            )
        )
        chart["far"].append(
            percentual(
                por_contagem[TentativaExperimento.Classificacao.FALSA_ACEITACAO],
                por_contagem[TentativaExperimento.Classificacao.FALSA_ACEITACAO]
                + por_contagem[TentativaExperimento.Classificacao.REJEICAO_CORRETA],
            )
        )
        chart["frr"].append(
            percentual(
                por_contagem[TentativaExperimento.Classificacao.FALSA_REJEICAO],
                por_contagem[TentativaExperimento.Classificacao.FALSA_REJEICAO]
                + por_contagem[
                    TentativaExperimento.Classificacao.RECONHECIMENTO_CORRETO
                ],
            )
        )

    return render(
        request,
        "admin/desempenho_experimentos.html",
        {
            "condicao_selecionada": condicao,
            "participante_selecionado": participante,
            "condicoes": TentativaExperimento.Condicao.choices,
            "participantes": Usuario.objects.order_by("nome"),
            "total_realizadas": realizadas.count(),
            "pendentes": pendentes,
            "corretos": corretos,
            "taxa_corretos": percentual(corretos, denominador_corretos),
            "denominador_corretos": denominador_corretos,
            "falsas_aceitacoes": falsas_aceitacoes,
            "taxa_far": percentual(falsas_aceitacoes, denominador_far),
            "denominador_far": denominador_far,
            "falsas_rejeicoes": falsas_rejeicoes,
            "taxa_frr": percentual(falsas_rejeicoes, denominador_frr),
            "denominador_frr": denominador_frr,
            "rejeicoes_corretas": rejeicoes_corretas,
            "taxa_rejeicoes_corretas": percentual(rejeicoes_corretas, denominador_far),
            "denominador_rejeicoes_corretas": denominador_far,
            "identificacoes_incorretas": identificacoes_incorretas,
            "falhas_deteccao": falhas_deteccao,
            "tempo_medio": tempo_medio,
            "tentativas_com_tempo": realizadas.filter(
                tempo_processamento_ms__isnull=False
            ).count(),
            "chart_data": chart,
        },
    )


@staff_member_required
def dashboard_usuarios(request):
    usuarios = Usuario.objects.all()
    return render(request, "admin/conteudo/usuarios.html", {"usuarios": usuarios})


@staff_member_required
def dashboard_treinamentos(request):
    treinamentos = Treinamento.objects.select_related("usuario").all()
    return render(
        request, "admin/conteudo/treinamentos.html", {"treinamentos": treinamentos}
    )


@staff_member_required
def dashboard_registros(request):
    nome = request.GET.get("nome", "")
    data = request.GET.get("data", "")
    tipo = request.GET.get("tipo", "")

    registros = RegistroPonto.objects.select_related("usuario").order_by(
        "-data", "-hora"
    )

    if nome:
        registros = registros.filter(usuario__nome__icontains=nome)
    if data:
        registros = registros.filter(data=data)
    if tipo:
        registros = registros.filter(tipo=tipo)

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        # Retorna só o fragmento da tabela
        html = render_to_string(
            "admin/conteudo/_registros_tabela.html", {"registros": registros}
        )
        return JsonResponse({"html": html})

    # Página completa
    return render(request, "admin/conteudo/registros.html", {"registros": registros})


# Carrega todas as infs dos usuarios no dashboard
@staff_member_required
def dashboard_usuario_detalhes(request, id_usuario):
    usuario = get_object_or_404(Usuario, id=id_usuario)
    coletas = ColetaFaces.objects.filter(usuario=usuario)

    if request.method == "POST":
        form = UsuarioForm(request.POST, request.FILES, instance=usuario)

        # Converte a string do dropdown para booleano
        situacao_valor = request.POST.get("situacao")
        if situacao_valor in ["True", "False"]:
            usuario.situacao = True if situacao_valor == "True" else False

        if form.is_valid():
            form.save()
            usuario.save()  # salva o campo situacao
    else:
        form = UsuarioForm(instance=usuario)

    return render(
        request,
        "admin/conteudo/usuario_detalhes.html",
        {
            "form": form,
            "usuario": usuario,
            "coletas": coletas,
        },
    )


# Salvar/Atualizar infs do usuário no dashboard admin
def salvar_usuario(request, id):
    usuario = get_object_or_404(Usuario, id=id)

    if request.method == "POST":
        form = UsuarioForm(request.POST, request.FILES, instance=usuario)

        # Situação vem de um campo manual
        situacao = request.POST.get("situacao") == "True"

        if form.is_valid():
            usuario = form.save(commit=False)
            usuario.situacao = situacao
            usuario.save()
            messages.success(request, "Usuário atualizado com sucesso!")
        else:
            messages.error(request, "Erro ao salvar os dados.")
            print(form.errors)  # Para debug se necessário

    return redirect("/dashboard/")


# Remover fotos de coleta selecionadas no dashboard admin
@staff_member_required
def remover_fotos_coleta_selecionadas(request, id_usuario):
    if request.method == "POST":
        fotos_ids = request.POST.getlist("fotos_remover")

        # Remove do banco
        ColetaFaces.objects.filter(id__in=fotos_ids).delete()

        # Caminho para a pasta roi do usuário
        pasta_roi = os.path.join(settings.MEDIA_ROOT, "roi", str(id_usuario))

        # Remove todos os arquivos da pasta, se existir
        if os.path.exists(pasta_roi):
            try:
                for arquivo in os.listdir(pasta_roi):
                    caminho_arquivo = os.path.join(pasta_roi, arquivo)
                    if os.path.isfile(caminho_arquivo):
                        os.remove(caminho_arquivo)
                messages.success(request, "Fotos removidas com sucesso!")
            except Exception as e:
                messages.error(request, f"Erro ao remover arquivos: {e}")
        else:
            messages.info(request, "Pasta de imagens não encontrada.")

    return redirect("/dashboard/")


# Treinamento dos Usuários admin
def treinar_usuarios_ativos(request):
    if request.method == "POST":
        try:
            call_command("treinamento", ativos=True)
            return JsonResponse({"mensagem": "Treinamento concluído com sucesso."})
        except Exception as e:
            return JsonResponse({"erro": str(e)}, status=500)
    return JsonResponse({"erro": "Método não permitido"}, status=405)


@csrf_exempt
def api_reconhecimento_rosto(request):
    if request.method == "POST":
        data = json.loads(request.body)
        imagem_base64 = data.get("imagem")

        if not imagem_base64:
            return JsonResponse(
                {"status": "erro", "mensagem": "Imagem não enviada"}, status=400
            )

        imagem_base64 = imagem_base64.split(",")[1]
        imagem_bytes = base64.b64decode(imagem_base64)

        img = Image.open(BytesIO(imagem_bytes)).convert("RGB")
        frame = np.array(img)

        reconhecedor = ReconhecimentoCamera()
        usuario_id, nome = reconhecedor.reconhecer_numpy(frame)

        if usuario_id:
            try:
                usuario = Usuario.objects.get(id=usuario_id)

                if not usuario.situacao:  # se situacao for 0 (invalido)
                    return JsonResponse(
                        {
                            "status": "invalido",
                            "mensagem": "Situação inválida. Procure o administrador.",
                        }
                    )

                return JsonResponse(
                    {"status": "ok", "id_usuario": usuario_id, "nome": nome}
                )

            except Usuario.DoesNotExist:
                return JsonResponse(
                    {"status": "erro", "mensagem": "Usuário não encontrado"}, status=404
                )
        else:
            return JsonResponse(
                {"status": "falha", "mensagem": "Usuário não reconhecido"}
            )

    return JsonResponse({"status": "erro", "mensagem": "Método inválido"}, status=405)


@csrf_exempt
def api_registrar_ponto(request):
    print("Chamando a view registrar_ponto")
    if request.method != "POST":
        return JsonResponse(
            {"status": "erro", "mensagem": "Método inválido"}, status=405
        )

    try:
        data = json.loads(request.body)
        id_usuario = data.get("id_usuario")
        if not id_usuario:
            return JsonResponse(
                {"status": "erro", "mensagem": "ID do usuário não informado"},
                status=400,
            )

        usuario = Usuario.objects.get(id=id_usuario)
        agora = localtime()

        # Verifica o último registro do dia
        ultimo_registro = (
            RegistroPonto.objects.filter(usuario=usuario, data=agora.date())
            .order_by("-hora")
            .first()
        )

        # Alterna entre entrada e saída
        if ultimo_registro and ultimo_registro.tipo == "entrada":
            tipo = "saida"
        else:
            tipo = "entrada"

        RegistroPonto.objects.create(
            usuario=usuario, data=agora.date(), hora=agora.time(), tipo=tipo
        )

        return JsonResponse(
            {
                "status": "registrado",
                "nome": usuario.nome,
                "tipo": tipo,
                "hora": agora.strftime("%H:%M"),
            }
        )

    except Usuario.DoesNotExist:
        return JsonResponse(
            {"status": "erro", "mensagem": "Usuário não encontrado"}, status=404
        )

    except json.JSONDecodeError:
        return JsonResponse({"status": "erro", "mensagem": "JSON inválido"}, status=400)

    except Exception as e:
        return JsonResponse(
            {"status": "erro", "mensagem": f"Erro interno: {str(e)}"}, status=500
        )


@csrf_exempt
def ver_resumo_reconhecimento(request):
    if request.method == "POST":
        dados = json.loads(request.body)
        imagem_base64 = dados["imagem"].split(",")[1]
        img_bytes = base64.b64decode(imagem_base64)
        nparr = np.frombuffer(img_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        reconhecedor = ReconhecimentoCamera()
        usuario_id, nome = reconhecedor.reconhecer_numpy(frame)

        if usuario_id:
            registros = RegistroPonto.objects.filter(usuario_id=usuario_id).order_by(
                "-data", "-hora"
            )
            lista = [
                {
                    "data": r.data.strftime("%d/%m/%Y"),
                    "hora": r.hora.strftime("%H:%M:%S"),
                    "tipo": r.tipo,
                }
                for r in registros
            ]

            return JsonResponse({"sucesso": True, "nome": nome, "registros": lista})
        else:
            return JsonResponse({"sucesso": False})


def ver_resumo(request):
    return render(request, "ver_resumo.html")
