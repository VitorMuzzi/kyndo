"""Painéis: criar um painel novo (banco próprio já com cargos e colunas) e
listar os que existem. As rotas ficam em routers/paineis.py."""
import uuid
from datetime import datetime

from database import Base, SessionCentral, engine_do_painel, sessao_painel
from membros import entrar
from models import ColumnDB, ConfigDB, PainelDB, RoleDB
from rbac import PERMISSIONS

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
        central.add(PainelDB(id=painel_id, nome=nome, cor=cor, dono_id=dono_id, criado_em=datetime.now().isoformat()))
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


def ids_dos_paineis():
    """Todos os painéis que existem (agendador e migrações passam por cada um)."""
    central = SessionCentral()
    try:
        return [p for (p,) in central.query(PainelDB.id).order_by(PainelDB.criado_em).all()]
    finally:
        central.close()
