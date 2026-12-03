# FacePonto

Aplicação web para cadastro de usuários e registro de ponto por reconhecimento facial. O sistema captura amostras pela webcam, gera representações faciais (embeddings) com FaceNet e permite consultar os registros de entrada e saída.

> Projeto acadêmico/experimental. O reconhecimento facial pode falhar em condições diferentes de iluminação, posição ou qualidade da câmera. Avalie cuidadosamente privacidade, segurança e requisitos legais antes de usar com dados reais.

## Funcionalidades

- Cadastro de usuários com nome, CPF e foto de perfil.
- Captura de até seis amostras faciais por usuário usando a webcam.
- Geração e armazenamento de embeddings faciais por usuário.
- Reconhecimento facial para identificar usuários ativos.
- Confirmação do usuário antes de registrar o ponto.
- Alternância automática entre entrada e saída a cada novo registro diário.
- Consulta do histórico de ponto após reconhecimento facial.
- Painel administrativo para consultar usuários, treinamentos e registros, além de filtrar registros.
- API REST para usuários, coletas faciais, treinamentos e registros de ponto.

## Tecnologias

- Python
- Django 5.2
- Django REST Framework
- OpenCV
- PyTorch e Facenet-PyTorch (MTCNN e InceptionResnetV1)
- SQLite (configuração padrão)
- HTML, CSS, JavaScript e Bootstrap

## Requisitos

- Python compatível com as versões das dependências listadas em `requirements.txt`.
- Webcam disponível para captura e reconhecimento facial.
- No Windows, a instalação do PyTorch, OpenCV e CMake pode depender da versão do Python e do ambiente. Consulte as instruções oficiais dos respectivos pacotes se a instalação falhar.

## Instalação

Clone o repositório e entre na pasta do projeto:

```bash
git clone https://github.com/Volcanogamer/reconhecimentoFacial.git
cd reconhecimentoFacial
```

Crie e ative um ambiente virtual:

```bash
python -m venv .venv
```

No Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

No Linux ou macOS:

```bash
source .venv/bin/activate
```

Instale as dependências e prepare o banco de dados:

```bash
pip install -r requirements.txt
python manage.py migrate
```

Crie um usuário administrativo para acessar o Django Admin:

```bash
python manage.py createsuperuser
```

## Executar localmente

Inicie o servidor de desenvolvimento:

```bash
python manage.py runserver
```

A aplicação ficará disponível em `http://127.0.0.1:8000/`. O painel administrativo do Django fica em `http://127.0.0.1:8000/admin/`.

Para acessar a área de dashboard do projeto, entre com uma conta que tenha permissão de equipe (staff) em `http://127.0.0.1:8000/dashboard/`.

## Fluxo de uso

1. Acesse a página inicial e cadastre o usuário.
2. Permita o acesso à webcam e capture as amostras faciais solicitadas.
3. Treine os embeddings dos usuários cadastrados.
4. Na tela **Registrar Ponto**, permita o acesso à câmera e confirme o registro após o reconhecimento.
5. Use **Ver Resumo** para consultar o histórico associado ao rosto reconhecido.

Para treinar todos os usuários cadastrados:

```bash
python manage.py treinamento
```

Para treinar somente usuários marcados como ativos (`situacao=True`):

```bash
python manage.py treinamento --ativos
```

O modelo de treinamento processa as imagens de coleta e salva um embedding médio por usuário. O comando pode baixar os pesos pré-treinados do FaceNet na primeira execução, dependendo do ambiente.

## Rotas principais

| Rota | Descrição |
| --- | --- |
| `/` | Página inicial |
| `/criar_usuario/` | Cadastro de usuário |
| `/reconhecimento/` | Reconhecimento e registro de ponto |
| `/resumo/` | Consulta do resumo de ponto por reconhecimento facial |
| `/dashboard/` | Painel administrativo do projeto |
| `/admin/` | Administração padrão do Django |
| `/api/` | Endpoints REST |

Os endpoints REST incluem `usuarios/`, `coletas/`, `treinamento/` e `registros/`, sob o prefixo `/api/`. Existem também endpoints específicos de reconhecimento e registro de ponto definidos em `registro/urls.py`.

## Estrutura do projeto

```text
ReconhecimentoFacial/       Configuração e URLs principais do Django
registro/                   Aplicação principal
  api/                      Serializers e views da API REST
  management/commands/      Comandos de treinamento e reconhecimento
  migrations/               Migrações do banco de dados
  utils/                    Lógica de reconhecimento pela webcam
  models.py                 Modelos de usuário, coleta, treinamento e ponto
  views.py                  Páginas e endpoints web
templates/                  Templates HTML da aplicação
manage.py                   Utilitário de administração do Django
requirements.txt            Dependências Python
```

## Dados e arquivos gerados

O projeto usa SQLite por padrão. O Django salva imagens de perfil, coletas faciais e arquivos de treinamento sob `media/`, conforme os caminhos configurados em `ReconhecimentoFacial/settings.py`. A pasta e o banco de dados podem conter dados pessoais e biométricos; não os publique no Git nem os compartilhe sem autorização adequada.

## Desenvolvimento

O arquivo `registro/tests.py` ainda não contém testes automatizados. O `README.md` descreve o comportamento implementado no código atual; revise as configurações de segurança antes de disponibilizar o sistema fora de um ambiente local.

## Licença

Nenhuma licença foi definida neste repositório. Adicione uma licença antes de permitir reutilização ou distribuição do projeto.
