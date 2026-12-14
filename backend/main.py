"""Ponto de entrada da API do Kyndo (uvicorn main:app).

Carrega o .env, roda as migrações e o seed, limpa a lixeira vencida de cada
painel, liga o agendador de e-mails/relatórios e o backup diário e registra
todos os routers."""
import os

from dotenv import load_dotenv

# Ancorado no diretório deste arquivo, nunca relativo ao cwd — mesmo motivo do
# path do banco em database.py. load_dotenv() sem argumento procura o .env a
# partir do diretório de trabalho do processo, então subir o uvicorn de
# qualquer lugar que não seja backend/ fazia o SECRET_KEY cair no fallback e o
# GITHUB_TOKEN ficar vazio, o que a tela reporta como "integração não
# configurada no servidor".
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from init_data import init_db
from migrations import run_migrations
from routers import atividades, attachments, audit, auth, avisos, backups, cards, columns, drawings, emails, gestao, github, metrics, notes, paineis, relatorios, roles, site, suggestions, tempo, users

# Ordem importa: bancos/migrações → conta admin e primeiro painel.
run_migrations()
init_db()


def _purgar_lixeira_na_subida():
    """Apaga de vez o que passou do prazo na lixeira de cada painel, toda vez que o servidor sobe."""
    from database import sessao_painel
    from lixeira import purgar_lixeira
    from paineis import ids_dos_paineis
    for painel_id in ids_dos_paineis():
        db = sessao_painel(painel_id)
        try:
            purgar_lixeira(db)
        finally:
            db.close()


_purgar_lixeira_na_subida()

# KYNDO_AGENDADOR=0 desliga a thread (testes e banco de demonstração).
if os.getenv("KYNDO_AGENDADOR", "1") != "0":
    # Resumos/avisos por e-mail (não faz nada sem SMTP configurado) e envios
    # agendados de relatório (esses rodam mesmo sem SMTP).
    from notificacoes import iniciar_agendador
    iniciar_agendador()
    # Backup diário dos bancos (backups/kyndo-AAAA-MM-DD.zip). KYNDO_BACKUP_DIARIO=0 desliga.
    if os.getenv("KYNDO_BACKUP_DIARIO", "1") != "0":
        from backup import iniciar_backup_diario
        iniciar_backup_diario()
    # Situação das PRs ligadas aos cards (revisão, CI), guardada pro quadro.
    # Sem GitHub App nem GITHUB_TOKEN no .env cada rodada não faz nada.
    from github_atualizacao import iniciar_atualizacao_github
    iniciar_atualizacao_github()

# /docs, /redoc e /openapi.json entregam o mapa da API inteira: só ligam com
# KYNDO_DOCS=1 no .env (pra desenvolver), nunca no servidor público.
_docs = os.getenv("KYNDO_DOCS") == "1"
app = FastAPI(title="Kyndo API", docs_url="/docs" if _docs else None, redoc_url="/redoc" if _docs else None,
              openapi_url="/openapi.json" if _docs else None)

# CORS liberado pra qualquer origem: o front roda em outra porta da rede local.
# A autenticação é por token Bearer no header, não por cookie — por isso sem
# credenciais (com allow_credentials o Starlette ecoava qualquer Origin).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

LIMITE_ANEXO = 25 * 1024 * 1024  # upload de anexo (o limite do arquivo em si é 20MB, em attachments.py)
LIMITE_PADRAO = 20 * 1024 * 1024  # qualquer outro corpo (desenho em base64 é o maior)


@app.middleware("http")
async def protecoes_basicas(request, call_next):
    """Recusa corpo grande demais antes de ler (413) e põe cabeçalhos de
    segurança em toda resposta."""
    tamanho = request.headers.get("content-length")
    limite = LIMITE_ANEXO if request.url.path.endswith("/attachments") else LIMITE_PADRAO
    if tamanho and tamanho.isdigit() and int(tamanho) > limite:
        return JSONResponse(status_code=413, content={"detail": "Requisição grande demais."})
    resposta = await call_next(request)
    resposta.headers.setdefault("X-Content-Type-Options", "nosniff")  # navegador não "adivinha" tipo de arquivo
    resposta.headers.setdefault("X-Frame-Options", "DENY")  # ninguém põe o Kyndo dentro de um iframe
    resposta.headers.setdefault("Referrer-Policy", "no-referrer")
    return resposta

# Cada router fica em routers/<nome>.py, com seus próprios endpoints.
app.include_router(auth.router)
app.include_router(paineis.router)
app.include_router(users.router)
app.include_router(columns.router)
app.include_router(cards.router)
app.include_router(notes.router)
app.include_router(drawings.router)
app.include_router(audit.router)
app.include_router(suggestions.router)
app.include_router(roles.router)
app.include_router(attachments.router)
app.include_router(metrics.router)
app.include_router(github.router)
app.include_router(tempo.router)
app.include_router(gestao.router)
app.include_router(emails.router)
app.include_router(relatorios.router)
app.include_router(atividades.router)
app.include_router(avisos.router)
app.include_router(backups.router)
app.include_router(site.router)
