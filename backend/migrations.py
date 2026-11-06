"""Migrações do banco, rodadas toda vez que o servidor sobe (main.py).

Sem Alembic: cada passo é idempotente (confere antes de mexer), então rodar
de novo num banco já atualizado não faz nada. SQL escrito pra SQLite."""
import uuid
from datetime import datetime

from sqlalchemy import text

from database import Base, engine, SessionLocal
from models import CardDB, ConfigDB, ItemSeenDB, RoleDB, UserDB, UserRoleDB
from rbac import PERMISSIONS


def _migrate_drawings_table():
    """A tabela 'drawings' antiga era um desenho só por pessoa (user_id como PK,
    sem id/titulo). O create_all() nunca mexe numa tabela que já existe, então
    primeiro ela é renomeada pra sair do caminho; o esquema novo é criado do
    zero depois e as linhas antigas são copiadas por _copy_legacy_drawings().
    Idempotente: não faz nada se já migrou."""
    with engine.connect() as conn:
        exists = conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='drawings'"
        )).fetchone()
        if not exists:
            return
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(drawings)"))]
        if 'id' in cols:
            return
        conn.execute(text("ALTER TABLE drawings RENAME TO drawings_old_singleton"))
        # O SQLite mantém o nome do índice ao renomear a tabela; apaga ele pro
        # create_all() conseguir criar um índice de mesmo nome na tabela nova.
        conn.execute(text("DROP INDEX IF EXISTS ix_drawings_user_id"))
        conn.commit()


def _copy_legacy_drawings():
    """Copia cada desenho da tabela antiga pra nova como "Meu Desenho" (pula
    vazio e quem já tem desenho na nova, pra não duplicar)."""
    with engine.connect() as conn:
        old = conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='drawings_old_singleton'"
        )).fetchone()
        if not old:
            return
        rows = conn.execute(text("SELECT user_id, data FROM drawings_old_singleton")).fetchall()
        for user_id, data in rows:
            if not data:
                continue
            dup = conn.execute(
                text("SELECT 1 FROM drawings WHERE user_id=:uid LIMIT 1"), {"uid": user_id}
            ).fetchone()
            if dup:
                continue
            conn.execute(text(
                "INSERT INTO drawings (id, user_id, titulo, data, criado_em, card_id, publico, compartilhado_com) "
                "VALUES (:id, :uid, :titulo, :data, :criado_em, NULL, 0, '[]')"
            ), {
                "id": f"drawing-{uuid.uuid4().hex[:8]}",
                "uid": user_id,
                "titulo": "Meu Desenho",
                "data": data,
                "criado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
            })
        conn.commit()


def _run_schema_migrations():
    """Colunas que chegaram depois que a tabela já existia (o create_all não
    adiciona coluna em tabela existente). Coluna nova de model = linha nova aqui."""
    for stmt in [
        "ALTER TABLE cards ADD COLUMN responsaveis TEXT",
        "ALTER TABLE cards ADD COLUMN github_url VARCHAR",
        "ALTER TABLE cards ADD COLUMN ordem INTEGER DEFAULT 0",
        "ALTER TABLE cards ADD COLUMN updated_em VARCHAR",
        "ALTER TABLE cards ADD COLUMN alteracoes INTEGER DEFAULT 0",
        "ALTER TABLE card_seen ADD COLUMN visto_versao INTEGER DEFAULT 0",
        "ALTER TABLE user_notes ADD COLUMN card_id VARCHAR",
        "ALTER TABLE user_notes ADD COLUMN publico BOOLEAN DEFAULT 0",
        "ALTER TABLE user_notes ADD COLUMN compartilhado_com TEXT DEFAULT '[]'",
        "ALTER TABLE roles ADD COLUMN colunas_visiveis TEXT",
        "ALTER TABLE suggestions ADD COLUMN prazo_entrega VARCHAR",
        "ALTER TABLE suggestions ADD COLUMN motivo_recusa VARCHAR",
        "ALTER TABLE suggestions ADD COLUMN valor_anterior VARCHAR",
        "ALTER TABLE suggestions ADD COLUMN identificacao VARCHAR",
        "ALTER TABLE cards ADD COLUMN recorrente BOOLEAN DEFAULT 0",
        "ALTER TABLE cards ADD COLUMN recorrencia_dias INTEGER",
        "ALTER TABLE cards ADD COLUMN recorrencia_coluna_reset VARCHAR",
        "ALTER TABLE cards ADD COLUMN recorrencia_proximo_reset VARCHAR",
        "ALTER TABLE users ADD COLUMN senha_versao INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN sessao_versao INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN chefe_id VARCHAR",
        "ALTER TABLE users ADD COLUMN ve_so_subordinados BOOLEAN DEFAULT 0",
        "ALTER TABLE users ADD COLUMN permissoes_pessoais TEXT",
        "ALTER TABLE notificacoes ADD COLUMN vista BOOLEAN DEFAULT 0",
        "ALTER TABLE audit_log ADD COLUMN alvo_tipo VARCHAR",
        "ALTER TABLE audit_log ADD COLUMN alvo_id VARCHAR",
        "ALTER TABLE audit_log ADD COLUMN reversao TEXT",
        "ALTER TABLE audit_log ADD COLUMN lixeira_id VARCHAR",
        "ALTER TABLE audit_log ADD COLUMN revertido_em VARCHAR",
        "ALTER TABLE audit_log ADD COLUMN revertido_por VARCHAR",
        "ALTER TABLE users ADD COLUMN email VARCHAR",
        "ALTER TABLE users ADD COLUMN email_prefs TEXT",
        "ALTER TABLE time_entries ADD COLUMN atividade_id VARCHAR",
        "ALTER TABLE relatorio_envios ADD COLUMN origem VARCHAR DEFAULT 'manual'",
        "ALTER TABLE relatorio_envios ADD COLUMN lido_em VARCHAR",
    ]:
        with engine.connect() as conn:
            try:
                conn.execute(text(stmt))
                conn.commit()
            except Exception:
                pass  # coluna já existe — é o caso normal depois da primeira vez


def _backfill_card_notifications():
    """Cards criados antes de existir o aviso de alteração não têm updated_em
    nem linhas em card_seen. Preenche os dois com o MESMO horário pra ninguém
    receber uma enxurrada de badges falsas de "alterado" em cards antigos —
    só edições feitas daqui pra frente devem acender a badge."""
    now_iso = datetime.now().isoformat()
    with engine.connect() as conn:
        conn.execute(text("UPDATE cards SET updated_em = :now WHERE updated_em IS NULL OR updated_em = ''"), {"now": now_iso})
        card_ids = [r[0] for r in conn.execute(text("SELECT id FROM cards"))]
        user_ids = [r[0] for r in conn.execute(text("SELECT id FROM users"))]
        for cid in card_ids:
            for uid in user_ids:
                exists = conn.execute(
                    text("SELECT 1 FROM card_seen WHERE card_id=:cid AND user_id=:uid"), {"cid": cid, "uid": uid}
                ).fetchone()
                if exists:
                    continue
                conn.execute(text(
                    "INSERT INTO card_seen (card_id, user_id, visto_em) VALUES (:cid, :uid, :now)"
                ), {"cid": cid, "uid": uid, "now": now_iso})
        conn.commit()


def _backfill_item_notifications():
    """Etapas (checklist items) criadas antes da badge por etapa não têm
    notas_versao. Para qualquer etapa que já tinha uma observação, ancora
    notas_versao=1 e marca como "vista" por todos os usuários já existentes —
    senão todo mundo veria uma badge falsa de observação nova em notas antigas."""
    db = SessionLocal()
    try:
        user_ids = [u.id for u in db.query(UserDB).all()]
        for card in db.query(CardDB).all():
            checklist = card.checklist or []
            changed = False
            new_checklist = []
            for item in checklist:
                item = dict(item)
                if "notas_versao" not in item:
                    item["notas_versao"] = 1 if (item.get("notas") or "").strip() else 0
                    changed = True
                new_checklist.append(item)
            if not changed:
                continue
            card.checklist = new_checklist
            for item in new_checklist:
                if not item.get("notas_versao"):
                    continue
                for uid in user_ids:
                    exists = db.query(ItemSeenDB).filter(
                        ItemSeenDB.card_id == card.id, ItemSeenDB.item_id == item["id"], ItemSeenDB.user_id == uid
                    ).first()
                    if not exists:
                        db.add(ItemSeenDB(card_id=card.id, item_id=item["id"], user_id=uid, visto_versao=item["notas_versao"]))
        db.commit()
    finally:
        db.close()


# Permissões que o cargo "Admin" ganha ao ser semeado (o resto fica False).
ADMIN_ROLE_PERMS = {
    "gerenciar_usuarios", "gerenciar_colunas", "reordenar_cards", "criar_card_coluna_privada",
    "editar_card", "excluir_card", "editar_prioridade", "editar_prazo",
    "gerenciar_etapas", "concluir_etapas", "ver_etapas", "decidir_sugestoes", "trocar_senha_outros",
}


# Superadmin (protegido, tudo), Admin (ADMIN_ROLE_PERMS) e Usuário (nada).
def _seed_default_roles():
    """Cria os 3 cargos básicos (idempotente). Não mexe em usuários — o admin
    do seed ainda não existe aqui (init_data.py roda depois de
    run_migrations() no main.py), então dar cargo aos usuários existentes
    fica separado, em assign_default_user_roles() abaixo."""
    db = SessionLocal()
    try:
        if not db.query(RoleDB).filter(RoleDB.nome == "Superadmin").first():
            db.add(RoleDB(
                id="role-superadmin", nome="Superadmin", cor="#f97316", protegido=True,
                permissoes={k: True for k in PERMISSIONS}, ordem=0,
            ))
        if not db.query(RoleDB).filter(RoleDB.nome == "Admin").first():
            db.add(RoleDB(
                id="role-admin", nome="Admin", cor="#ea580c", protegido=False,
                permissoes={k: (k in ADMIN_ROLE_PERMS) for k in PERMISSIONS}, ordem=1,
            ))
        if not db.query(RoleDB).filter(RoleDB.nome == "Usuário").first():
            db.add(RoleDB(
                id="role-usuario", nome="Usuário", cor="#94a3b8", protegido=False,
                permissoes={k: False for k in PERMISSIONS}, ordem=2,
            ))
        db.commit()
    finally:
        db.close()


def assign_default_user_roles():
    """Dá a cada usuário sem cargo o cargo que corresponde ao `role` legado,
    uma vez só (idempotente) — precisa rodar DEPOIS do init_db() do
    init_data.py ter criado o admin, por isso o main.py chama à parte, não
    dentro de run_migrations()."""
    db = SessionLocal()
    try:
        # Roda uma vez por banco. Antes rodava a cada subida e devolvia o cargo
        # base a quem o admin tinha deixado sem cargo de propósito — e sem cargo
        # agora quer dizer "não vê nada" (rbac.get_visible_column_ids).
        if db.query(ConfigDB).filter(ConfigDB.chave == "cargos_padrao_atribuidos").first():
            return
        role_by_legacy = {
            "superadmin": db.query(RoleDB).filter(RoleDB.nome == "Superadmin").first(),
            "admin": db.query(RoleDB).filter(RoleDB.nome == "Admin").first(),
            "user": db.query(RoleDB).filter(RoleDB.nome == "Usuário").first(),
        }
        usuario = role_by_legacy["user"]
        for user in db.query(UserDB).all():
            if db.query(UserRoleDB).filter(UserRoleDB.user_id == user.id).first():
                continue
            target = role_by_legacy.get(user.role) or usuario
            if target:
                db.add(UserRoleDB(user_id=user.id, role_id=target.id))
        db.add(ConfigDB(chave="cargos_padrao_atribuidos", valor=True))
        db.commit()
    finally:
        db.close()


def _backfill_ver_etapas_permission():
    """'ver_etapas' chegou quando os cargos já existiam nos bancos de produção/
    dev — sem isso, todo cargo antigo perderia sem aviso a aba Etapas (chave
    ausente == False), mesmo que antes da permissão existir todo mundo visse.
    Só mexe em cargo que nunca teve essa chave; quando um admin salva o cargo
    com ela desmarcada, a chave passa a existir (False) e isto não mexe mais."""
    db = SessionLocal()
    try:
        changed = False
        for role in db.query(RoleDB).all():
            perms = role.permissoes or {}
            if "ver_etapas" not in perms:
                role.permissoes = {**perms, "ver_etapas": True}
                changed = True
        if changed:
            db.commit()
    finally:
        db.close()


def _sync_superadmin_permissions():
    """O Superadmin é semeado com todas as permissões que existiam naquele
    momento, e o cargo é protegido (não dá pra editar pela tela). Sem isso,
    toda permissão criada depois — como ver_tempo_equipe — ficaria fora do
    alcance dele para sempre."""
    db = SessionLocal()
    try:
        for role in db.query(RoleDB).filter(RoleDB.protegido == True).all():  # noqa: E712
            perms = role.permissoes or {}
            if not all(perms.get(k) for k in PERMISSIONS):
                role.permissoes = {**perms, **{k: True for k in PERMISSIONS}}
        db.commit()
    finally:
        db.close()


def _tirar_espacos_dos_nomes():
    """Usuário criado antes do cadastro limpar o nome ("lucas ", com espaço)
    virava duas pessoas nos filtros, porque o card às vezes guardava "lucas".
    Renomeia sem o espaço, em todo lugar (renomear.py), se não bater com outro
    usuário — e acerta nos cards os nomes que só diferem por espaço."""
    from audit import _mk_log
    from renomear import renomear_usuario
    db = SessionLocal()
    try:
        for user in db.query(UserDB).all():
            limpo = (user.nome or "").strip()
            if limpo and limpo != user.nome and not db.query(UserDB).filter(UserDB.nome == limpo).first():
                antigo = renomear_usuario(db, user, limpo)
                _mk_log(db, None, limpo, "sistema", "usuario_renomeado", alvo_tipo="usuario", alvo_id=user.id,
                        valor_antigo=antigo, valor_novo=limpo, detalhe="espaço sobrando no nome removido")
        nomes = {n for (n,) in db.query(UserDB.nome).all()}
        acerta = lambda n: n.strip() if isinstance(n, str) and n not in nomes and n.strip() in nomes else n  # noqa: E731
        for card in db.query(CardDB).all():
            # sem repetir: as duas grafias da mesma pessoa viram uma só
            responsaveis = list(dict.fromkeys(acerta(n) for n in (card.responsaveis or [])))
            if responsaveis != (card.responsaveis or []):
                card.responsaveis = responsaveis
            if acerta(card.autor) != card.autor:
                card.autor = acerta(card.autor)
        db.commit()
    finally:
        db.close()


def run_migrations():
    """Roda tudo na ordem certa (renomear antes do create_all, copiar depois)."""
    _migrate_drawings_table()
    Base.metadata.create_all(bind=engine)
    _copy_legacy_drawings()
    _run_schema_migrations()
    _backfill_card_notifications()
    _backfill_item_notifications()
    _seed_default_roles()
    _backfill_ver_etapas_permission()
    _sync_superadmin_permissions()
    _tirar_espacos_dos_nomes()
