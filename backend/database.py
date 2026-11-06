"""Conexão com os bancos (SQLite). Desde a 3.0 são vários arquivos:

- dados/kyndo.db (central): contas, painéis e quem participa de cada um,
  notas, desenhos e o sininho. Vale para o sistema inteiro.
- dados/paineis/<id>.db: um por painel, com tudo que é do painel (cards,
  colunas, cargos, log, lixeira, relatórios...).

Toda conexão de painel "anexa" o banco central com o nome `central` (ATTACH
do SQLite). Por isso uma sessão de painel enxerga as duas coisas juntas: as
tabelas centrais têm schema "central" nos models e funcionam até em join com
as do painel. O engine central sozinho usa o mesmo model com o schema
traduzido para o banco principal da conexão.

KYNDO_DADOS no ambiente troca a pasta (testes, demonstração)."""
import os
import re
import threading

from fastapi import HTTPException, Request
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, declarative_base, sessionmaker

_AQUI = os.path.dirname(os.path.abspath(__file__))
DADOS_DIR = os.getenv("KYNDO_DADOS") or os.path.join(_AQUI, "dados")
CENTRAL_PATH = os.path.join(DADOS_DIR, "kyndo.db")
PAINEIS_DIR = os.path.join(DADOS_DIR, "paineis")
# Banco de antes da 3.0 (um só): é convertido no painel "principal" na primeira subida.
LEGADO_URL = os.getenv("DATABASE_URL", f"sqlite:///{os.path.join(_AQUI, 'demandas.db')}")
PAINEL_PRINCIPAL = "principal"  # id do painel que nasce do banco antigo (ou do primeiro, em instalação nova)
CABECALHO_PAINEL = "X-Painel"  # o front manda em toda chamada qual painel está aberto

os.makedirs(PAINEIS_DIR, exist_ok=True)

BaseConta = declarative_base()  # tabelas do banco central (schema "central")
Base = declarative_base()  # tabelas de cada painel
SCHEMA_CENTRAL = {"schema": "central"}

# check_same_thread=False: o FastAPI e o agendador usam a conexão em threads diferentes.
_ARGS = {"check_same_thread": False}

engine_central = create_engine(f"sqlite:///{CENTRAL_PATH}", connect_args=_ARGS).execution_options(
    schema_translate_map={"central": None})
SessionCentral = sessionmaker(autocommit=False, autoflush=False, bind=engine_central)

_ID_VALIDO = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")  # vira nome de arquivo: nada de / nem ..
_engines = {}
_trava = threading.Lock()


def id_de_painel_valido(painel_id) -> bool:
    return isinstance(painel_id, str) and bool(_ID_VALIDO.match(painel_id))


def caminho_do_painel(painel_id: str) -> str:
    if not id_de_painel_valido(painel_id):
        raise ValueError(f"id de painel inválido: {painel_id!r}")
    return os.path.join(PAINEIS_DIR, f"{painel_id}.db")


def engine_do_painel(painel_id: str):
    """Engine (um por painel, guardado) com o banco central anexado."""
    with _trava:
        eng = _engines.get(painel_id)
        if eng is None:
            eng = create_engine(f"sqlite:///{caminho_do_painel(painel_id)}", connect_args=_ARGS)

            @event.listens_for(eng, "connect")
            def _anexar_central(conn, _registro):
                conn.execute("ATTACH DATABASE ? AS central", (CENTRAL_PATH,))

            _engines[painel_id] = eng
        return eng


def esquecer_engine(painel_id: str):
    """Fecha as conexões de um painel (antes de apagar o arquivo dele)."""
    with _trava:
        eng = _engines.pop(painel_id, None)
    if eng is not None:
        eng.dispose()


def sessao_painel(painel_id: str) -> Session:
    """Sessão de um painel. session.info["painel_id"] diz de qual é (avisos usam)."""
    s = Session(bind=engine_do_painel(painel_id), autoflush=False)
    s.info["painel_id"] = painel_id
    return s


def sessao_principal() -> Session:
    """Atalho pra scripts e testes: sessão do painel principal."""
    return sessao_painel(PAINEL_PRINCIPAL)


def fabrica_do_painel(painel_id: str):
    """Função que abre sessão deste painel (pro agendador, que pede uma fábrica)."""
    return lambda: sessao_painel(painel_id)


def get_db(request: Request):
    """Dependência do FastAPI: sessão do painel aberto na tela (cabeçalho
    X-Painel). Sem cabeçalho = 400; painel que não existe = 404. Quem confere
    se a pessoa participa do painel é o get_current_user (security.py)."""
    from models import PainelDB  # import tardio: models importa este módulo
    painel_id = request.headers.get(CABECALHO_PAINEL) or ""
    if not id_de_painel_valido(painel_id):
        raise HTTPException(status_code=400, detail="Escolha um painel.")
    central = SessionCentral()
    try:
        existe = central.query(PainelDB.id).filter(PainelDB.id == painel_id).first()
    finally:
        central.close()
    if not existe or not os.path.exists(caminho_do_painel(painel_id)):
        raise HTTPException(status_code=404, detail="Painel não encontrado.")
    db = sessao_painel(painel_id)
    try:
        yield db
    finally:
        db.close()


def get_db_central():
    """Dependência do FastAPI pro que não é de painel nenhum (login, lista de painéis...)."""
    db = SessionCentral()
    try:
        yield db
    finally:
        db.close()
