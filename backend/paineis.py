"""Painéis: criar um painel novo (banco próprio já com cargos e colunas),
excluir um e listar os que existem. As rotas ficam em routers/paineis.py."""
import logging
import os
import shutil
import uuid
from datetime import datetime

from attachment_storage import UPLOAD_DIR, pasta_de_anexos
from codigos import sugerir_prefixo
from database import (DADOS_DIR, Base, SessionCentral, caminho_do_painel, engine_do_painel, esquecer_engine,
                      sessao_painel)
from membros import entrar
from models import ColumnDB, ConfigDB, MembroPainelDB, NotificacaoDB, PainelDB, RoleDB
from rbac import PERMISSIONS

logger = logging.getLogger(__name__)

# Painel excluído não some do disco: o banco e os anexos vão pra cá, com a
# data no nome, e dá pra recuperar à mão se alguém se arrepender.
EXCLUIDOS_DIR = os.path.join(DADOS_DIR, "paineis_excluidos")
ANEXOS_EXCLUIDOS_DIR = os.path.join(UPLOAD_DIR, "paineis_excluidos")

# Permissões que o cargo "Admin" ganha ao ser semeado (o resto fica False).
ADMIN_ROLE_PERMS = {
    "gerenciar_usuarios", "gerenciar_colunas", "reordenar_cards", "criar_card_coluna_privada",
    "editar_card", "excluir_card", "editar_prioridade", "editar_prazo",
    "gerenciar_etapas", "concluir_etapas", "ver_etapas", "decidir_sugestoes", "trocar_senha_outros",
}
CARGO_SUPERADMIN = "role-superadmin"  # id do cargo protegido em todo painel
NOME_MAXIMO = 40


def semear_cargos(db):
    """Superadmin (protegido, tudo), Admin (ADMIN_ROLE_PERMS) e Usuário (nada). Idempotente."""
    if not db.query(RoleDB).filter(RoleDB.nome == "Superadmin").first():
        db.add(RoleDB(id=CARGO_SUPERADMIN, nome="Superadmin", cor="#f97316", protegido=True,
                      permissoes={k: True for k in PERMISSIONS}, ordem=0))
    if not db.query(RoleDB).filter(RoleDB.nome == "Admin").first():
        db.add(RoleDB(id="role-admin", nome="Admin", cor="#ea580c", protegido=False,
                      permissoes={k: (k in ADMIN_ROLE_PERMS) for k in PERMISSIONS}, ordem=1))
    if not db.query(RoleDB).filter(RoleDB.nome == "Usuário").first():
        db.add(RoleDB(id="role-usuario", nome="Usuário", cor="#94a3b8", protegido=False,
                      permissoes={k: False for k in PERMISSIONS}, ordem=2))


def semear_colunas(db):
    """Quadro novo: ideias (pública), a iniciar, andamento e concluído (as automáticas)."""
    if db.query(ColumnDB).count():
        return
    db.add_all([
        ColumnDB(id="col-1", titulo="IDEIAS DE PROJETOS", cor="#fef08a", ordem=0, publica=True),
        ColumnDB(id="col-2", titulo="PROJETOS A SEREM INICIADOS", cor="#bfdbfe", ordem=1),
        ColumnDB(id="col-3", titulo="EM ANDAMENTO", cor="#fecaca", ordem=2, auto_andamento=True),
        ColumnDB(id="col-4", titulo="CONCLUÍDO", cor="#bbf7d0", ordem=3, auto_concluido=True),
    ])


def criar_painel(nome, dono_id, cor="#10b981", painel_id=None) -> str:
    """Cria o painel: linha no central, banco próprio com cargos e colunas
    padrão, e o dono já dentro como Superadmin. Devolve o id."""
    painel_id = painel_id or uuid.uuid4().hex[:12]
    central = SessionCentral()
    try:
        usados = [p for (p,) in central.query(PainelDB.prefixo).all()]
        central.add(PainelDB(id=painel_id, nome=nome, cor=cor, dono_id=dono_id, criado_em=datetime.now().isoformat(),
                             prefixo=sugerir_prefixo(nome, usados)))
        central.commit()
    finally:
        central.close()
    Base.metadata.create_all(bind=engine_do_painel(painel_id))
    db = sessao_painel(painel_id)
    try:
        semear_cargos(db)
        semear_colunas(db)
        # painel novo não tem usuário "antigo" pra receber cargo padrão (ver migrations.py)
        db.add(ConfigDB(chave="cargos_padrao_atribuidos", valor=True))
        db.flush()
        entrar(db, dono_id, cargos=[CARGO_SUPERADMIN])
        db.commit()
    finally:
        db.close()
    return painel_id


def excluir_painel(painel_id) -> None:
    """Tira o painel do sistema: some da lista de todo mundo (participações),
    os avisos dele saem do sininho, e o banco e os anexos vão para as pastas
    de excluídos. Quem chama já conferiu dono e confirmação, e fechou a
    própria sessão deste painel."""
    central = SessionCentral()
    try:
        central.query(MembroPainelDB).filter(MembroPainelDB.painel_id == painel_id).delete()
        central.query(NotificacaoDB).filter(NotificacaoDB.painel_id == painel_id).delete()
        central.query(PainelDB).filter(PainelDB.id == painel_id).delete()
        central.commit()
    finally:
        central.close()
    # Daqui pra frente nenhuma rota abre o painel (get_db procura a linha que
    # acabou de sair). Fecha as conexões pra o Windows soltar o arquivo.
    esquecer_engine(painel_id)
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    banco = caminho_do_painel(painel_id)
    os.makedirs(EXCLUIDOS_DIR, exist_ok=True)
    for sufixo in ("", "-journal", "-wal", "-shm"):
        if os.path.exists(banco + sufixo):
            try:
                shutil.move(banco + sufixo, os.path.join(EXCLUIDOS_DIR, f"{painel_id}-{carimbo}.db{sufixo}"))
            except OSError:
                # Arquivo preso (alguma conexão aberta): o painel já não existe
                # pra ninguém, o arquivo só fica parado na pasta de painéis.
                logger.exception("Não deu pra mover o banco do painel excluído %s", painel_id)
    anexos = pasta_de_anexos(painel_id)
    if anexos != UPLOAD_DIR and os.path.isdir(anexos):  # o principal usa a pasta raiz (e não é excluído)
        os.makedirs(ANEXOS_EXCLUIDOS_DIR, exist_ok=True)
        try:
            shutil.move(anexos, os.path.join(ANEXOS_EXCLUIDOS_DIR, f"{painel_id}-{carimbo}"))
        except OSError:
            logger.exception("Não deu pra mover os anexos do painel excluído %s", painel_id)


def ids_dos_paineis():
    """Todos os painéis que existem (agendador e migrações passam por cada um)."""
    central = SessionCentral()
    try:
        return [p for (p,) in central.query(PainelDB.id).order_by(PainelDB.criado_em).all()]
    finally:
        central.close()
