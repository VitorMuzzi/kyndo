"""Migrações dos bancos, rodadas toda vez que o servidor sobe (main.py).

Sem Alembic: cada passo é idempotente (confere antes de mexer), então rodar
de novo num banco já atualizado não faz nada. SQL escrito pra SQLite.

Ordem (run_migrations):
1. Primeira subida da 3.0 com um banco antigo (demandas.db): ele vira o painel
   "principal" — ver _converter_banco_antigo. O arquivo antigo fica intacto,
   como cópia de segurança.
2. Banco central: tabelas e colunas novas.
3. Cada painel: tabelas, colunas novas, acertos de cargo e número dos cards."""
import logging
import os
import shutil
import uuid
from datetime import datetime

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from codigos import dar_prefixos, numerar_cards
from database import (CENTRAL_PATH, LEGADO_URL, PAINEL_PRINCIPAL, Base, BaseConta, SessionCentral, caminho_do_painel,
                      engine_central, engine_do_painel, sessao_painel)
from models import CardDB, ConfigDB, ItemSeenDB, RoleDB, UserDB, UserRoleDB
from rbac import PERMISSIONS

logger = logging.getLogger("kyndo.migracoes")

# Colunas que chegaram depois que a tabela já existia (o create_all não
# adiciona coluna em tabela existente). Coluna nova de model = linha nova aqui.
ALTER_PAINEL = [
    "ALTER TABLE cards ADD COLUMN responsaveis TEXT",
    "ALTER TABLE cards ADD COLUMN github_url VARCHAR",
    "ALTER TABLE cards ADD COLUMN ordem INTEGER DEFAULT 0",
    "ALTER TABLE cards ADD COLUMN updated_em VARCHAR",
    "ALTER TABLE cards ADD COLUMN alteracoes INTEGER DEFAULT 0",
    "ALTER TABLE card_seen ADD COLUMN visto_versao INTEGER DEFAULT 0",
    "ALTER TABLE roles ADD COLUMN colunas_visiveis TEXT",
    "ALTER TABLE suggestions ADD COLUMN prazo_entrega VARCHAR",
    "ALTER TABLE suggestions ADD COLUMN motivo_recusa VARCHAR",
    "ALTER TABLE suggestions ADD COLUMN valor_anterior VARCHAR",
    "ALTER TABLE suggestions ADD COLUMN identificacao VARCHAR",
    "ALTER TABLE cards ADD COLUMN recorrente BOOLEAN DEFAULT 0",
    "ALTER TABLE cards ADD COLUMN recorrencia_dias INTEGER",
    "ALTER TABLE cards ADD COLUMN recorrencia_coluna_reset VARCHAR",
    "ALTER TABLE cards ADD COLUMN recorrencia_proximo_reset VARCHAR",
    "ALTER TABLE audit_log ADD COLUMN alvo_tipo VARCHAR",
    "ALTER TABLE audit_log ADD COLUMN alvo_id VARCHAR",
    "ALTER TABLE audit_log ADD COLUMN reversao TEXT",
    "ALTER TABLE audit_log ADD COLUMN lixeira_id VARCHAR",
    "ALTER TABLE audit_log ADD COLUMN revertido_em VARCHAR",
    "ALTER TABLE audit_log ADD COLUMN revertido_por VARCHAR",
    "ALTER TABLE time_entries ADD COLUMN atividade_id VARCHAR",
    "ALTER TABLE time_entries ADD COLUMN confirmado_em VARCHAR",
    "ALTER TABLE time_entries ADD COLUMN observacao VARCHAR",
    "ALTER TABLE relatorio_envios ADD COLUMN origem VARCHAR DEFAULT 'manual'",
    "ALTER TABLE relatorio_envios ADD COLUMN lido_em VARCHAR",
    "ALTER TABLE cards ADD COLUMN secoes TEXT",
    "ALTER TABLE cards ADD COLUMN numero INTEGER",
    "CREATE INDEX IF NOT EXISTS ix_cards_numero ON cards (numero)",
]
ALTER_CENTRAL = [
    "ALTER TABLE user_notes ADD COLUMN card_id VARCHAR",
    "ALTER TABLE user_notes ADD COLUMN publico BOOLEAN DEFAULT 0",
    "ALTER TABLE user_notes ADD COLUMN compartilhado_com TEXT DEFAULT '[]'",
    "ALTER TABLE users ADD COLUMN senha_versao INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN sessao_versao INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN email VARCHAR",
    "ALTER TABLE users ADD COLUMN email_prefs TEXT",
    "ALTER TABLE notificacoes ADD COLUMN vista BOOLEAN DEFAULT 0",
    "ALTER TABLE paineis ADD COLUMN prefixo VARCHAR",
    "ALTER TABLE users ADD COLUMN github_login VARCHAR",
]
# Só no banco antigo, antes de converter: o que a 2.0 guardava na conta e
# agora é do membro do painel.
ALTER_SO_LEGADO = [
    "ALTER TABLE users ADD COLUMN chefe_id VARCHAR",
    "ALTER TABLE users ADD COLUMN ve_so_subordinados BOOLEAN DEFAULT 0",
    "ALTER TABLE users ADD COLUMN permissoes_pessoais TEXT",
]
# Tabelas que saem do banco do painel e passam a morar no central.
TABELAS_CENTRAIS = ["users", "notes", "user_notes", "drawings", "pedidos_senha", "tokens_senha", "notificacoes"]


def _alterar(engine, comandos):
    for stmt in comandos:
        with engine.connect() as conn:
            try:
                conn.execute(text(stmt))
                conn.commit()
            except Exception:
                pass  # coluna já existe — é o caso normal depois da primeira vez


# ------------------------------------------------------------ banco antigo (2.x)

def _migrate_drawings_table(engine):
    """A tabela 'drawings' antiga era um desenho só por pessoa (user_id como PK,
    sem id/titulo). Renomeia pra sair do caminho; _copy_legacy_drawings copia
    depois pro esquema novo. Idempotente."""
    with engine.connect() as conn:
        if not conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='drawings'")).fetchone():
            return
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(drawings)"))]
        if 'id' in cols:
            return
        conn.execute(text("ALTER TABLE drawings RENAME TO drawings_old_singleton"))
        # O SQLite mantém o nome do índice ao renomear; apaga pro create_all criar de novo.
        conn.execute(text("DROP INDEX IF EXISTS ix_drawings_user_id"))
        conn.commit()


def _copy_legacy_drawings(engine):
    """Copia cada desenho da tabela antiga pra nova como "Meu Desenho"."""
    with engine.connect() as conn:
        if not conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='drawings_old_singleton'")).fetchone():
            return
        for user_id, data in conn.execute(text("SELECT user_id, data FROM drawings_old_singleton")).fetchall():
            if not data or conn.execute(text("SELECT 1 FROM drawings WHERE user_id=:uid LIMIT 1"), {"uid": user_id}).fetchone():
                continue
            conn.execute(text(
                "INSERT INTO drawings (id, user_id, titulo, data, criado_em, card_id, publico, compartilhado_com) "
                "VALUES (:id, :uid, 'Meu Desenho', :data, :criado_em, NULL, 0, '[]')"
            ), {"id": f"drawing-{uuid.uuid4().hex[:8]}", "uid": user_id, "data": data,
                "criado_em": datetime.now().strftime("%d/%m/%Y %H:%M")})
        conn.commit()


def _backfill_card_notifications(engine):
    """Cards de antes do aviso de alteração: preenche updated_em e card_seen
    com o mesmo horário, pra ninguém ver badge falsa de "alterado"."""
    now_iso = datetime.now().isoformat()
    with engine.connect() as conn:
        conn.execute(text("UPDATE cards SET updated_em = :now WHERE updated_em IS NULL OR updated_em = ''"), {"now": now_iso})
        card_ids = [r[0] for r in conn.execute(text("SELECT id FROM cards"))]
        user_ids = [r[0] for r in conn.execute(text("SELECT id FROM users"))]
        for cid in card_ids:
            for uid in user_ids:
                if conn.execute(text("SELECT 1 FROM card_seen WHERE card_id=:cid AND user_id=:uid"), {"cid": cid, "uid": uid}).fetchone():
                    continue
                conn.execute(text("INSERT INTO card_seen (card_id, user_id, visto_em) VALUES (:cid, :uid, :now)"),
                             {"cid": cid, "uid": uid, "now": now_iso})
        conn.commit()


def _backfill_item_notifications(db):
    """Etapas de antes da badge por etapa: ancora notas_versao e marca como vista."""
    user_ids = [u.id for u in db.query(UserDB).all()]
    for card in db.query(CardDB).all():
        changed = False
        new_checklist = []
        for item in card.checklist or []:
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
                if not db.query(ItemSeenDB).filter(ItemSeenDB.card_id == card.id, ItemSeenDB.item_id == item["id"],
                                                   ItemSeenDB.user_id == uid).first():
                    db.add(ItemSeenDB(card_id=card.id, item_id=item["id"], user_id=uid, visto_versao=item["notas_versao"]))
    db.commit()


def _cargos_padrao_para_quem_nao_tem(db):
    """Uma vez por banco: cada usuário sem cargo ganha o do papel legado."""
    if db.query(ConfigDB).filter(ConfigDB.chave == "cargos_padrao_atribuidos").first():
        return
    por_papel = {
        "superadmin": db.query(RoleDB).filter(RoleDB.nome == "Superadmin").first(),
        "admin": db.query(RoleDB).filter(RoleDB.nome == "Admin").first(),
        "user": db.query(RoleDB).filter(RoleDB.nome == "Usuário").first(),
    }
    for user in db.query(UserDB).all():
        if db.query(UserRoleDB).filter(UserRoleDB.user_id == user.id).first():
            continue
        alvo = por_papel.get(user.role) or por_papel["user"]
        if alvo:
            db.add(UserRoleDB(user_id=user.id, role_id=alvo.id))
    db.add(ConfigDB(chave="cargos_padrao_atribuidos", valor=True))
    db.commit()


def _tirar_espacos_dos_nomes(db):
    """Usuário criado antes do cadastro limpar o nome ("lucas ", com espaço)
    virava duas pessoas nos filtros. Renomeia sem o espaço em todo lugar (se
    não bater com outro usuário) e acerta nos cards os nomes que só diferem
    por espaço."""
    from audit import _mk_log
    from renomear import renomear_no_painel
    for user in db.query(UserDB).all():
        limpo = (user.nome or "").strip()
        if limpo and limpo != user.nome and not db.query(UserDB).filter(UserDB.nome == limpo).first():
            antigo = user.nome
            user.nome = limpo
            renomear_no_painel(db, user.id, antigo, limpo)
            _mk_log(db, None, limpo, "sistema", "usuario_renomeado", alvo_tipo="usuario", alvo_id=user.id,
                    valor_antigo=antigo, valor_novo=limpo, detalhe="espaço sobrando no nome removido")
    nomes = {n for (n,) in db.query(UserDB.nome).all()}
    acerta = lambda n: n.strip() if isinstance(n, str) and n not in nomes and n.strip() in nomes else n  # noqa: E731
    for card in db.query(CardDB).all():
        responsaveis = list(dict.fromkeys(acerta(n) for n in (card.responsaveis or [])))  # sem repetir
        if responsaveis != (card.responsaveis or []):
            card.responsaveis = responsaveis
        if acerta(card.autor) != card.autor:
            card.autor = acerta(card.autor)
    db.commit()


def _arquivo_do_banco_antigo():
    """Caminho do demandas.db (ou do DATABASE_URL) se existir e for SQLite."""
    if not LEGADO_URL.startswith("sqlite:///"):
        return None
    caminho = LEGADO_URL[len("sqlite:///"):]
    return caminho if os.path.exists(caminho) and os.path.getsize(caminho) > 0 else None


def _atualizar_copia_antiga(caminho):
    """Deixa a cópia do banco antigo no formato da 2.0 final, com tudo num
    arquivo só (o model central é lido sem o schema "central")."""
    engine = create_engine(f"sqlite:///{caminho}").execution_options(schema_translate_map={"central": None})
    try:
        _migrate_drawings_table(engine)
        BaseConta.metadata.create_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        _copy_legacy_drawings(engine)
        _alterar(engine, ALTER_PAINEL + ALTER_CENTRAL + ALTER_SO_LEGADO)
        _backfill_card_notifications(engine)
        db = Session(bind=engine, autoflush=False)
        try:
            _backfill_item_notifications(db)
            from paineis import semear_cargos
            semear_cargos(db)
            db.commit()
            if db.query(UserDB).count():  # banco que já tinha gente
                _cargos_padrao_para_quem_nao_tem(db)
            _tirar_espacos_dos_nomes(db)
        finally:
            db.close()
    finally:
        engine.dispose()


def _converter_banco_antigo(antigo):
    """Banco único da 2.x -> central + painel "principal".

    1. copia o arquivo antigo pra dados/paineis/principal.db (o antigo não muda);
    2. atualiza a cópia pro formato final da 2.0;
    3. passa contas, notas, desenhos, senhas e sininho pro central;
    4. cria o painel "principal" com todo mundo como membro (chefe e
       permissões pessoais vão junto) e o admin como dono;
    5. apaga da cópia as tabelas que agora moram no central."""
    destino = caminho_do_painel(PAINEL_PRINCIPAL)
    shutil.copy2(antigo, destino)
    _atualizar_copia_antiga(destino)

    BaseConta.metadata.create_all(bind=engine_central)
    _alterar(engine_central, ["ALTER TABLE notificacoes ADD COLUMN painel_id VARCHAR"])
    agora = datetime.now().isoformat()
    with engine_central.connect() as conn:
        conn.execute(text("ATTACH DATABASE :p AS velho"), {"p": destino})
        for tabela in TABELAS_CENTRAIS:
            existe = conn.execute(text("SELECT 1 FROM velho.sqlite_master WHERE type='table' AND name=:t"), {"t": tabela}).fetchone()
            if not existe:
                continue
            novas = [r[1] for r in conn.execute(text(f"PRAGMA main.table_info({tabela})"))]
            velhas = {r[1] for r in conn.execute(text(f"PRAGMA velho.table_info({tabela})"))}
            cols = ", ".join(c for c in novas if c in velhas)
            conn.execute(text(f"INSERT OR IGNORE INTO main.{tabela} ({cols}) SELECT {cols} FROM velho.{tabela}"))
        conn.execute(text("UPDATE notificacoes SET painel_id = :p WHERE painel_id IS NULL"), {"p": PAINEL_PRINCIPAL})
        # membros: todo mundo do banco antigo, com chefe e permissões pessoais
        conn.execute(text(
            "INSERT OR IGNORE INTO velho.membros (user_id, entrou_em, chefe_id, ve_so_subordinados, permissoes_pessoais) "
            "SELECT id, :agora, chefe_id, COALESCE(ve_so_subordinados, 0), permissoes_pessoais FROM velho.users"
        ), {"agora": agora})
        conn.execute(text(
            "INSERT OR IGNORE INTO membros_painel (painel_id, user_id, entrou_em) SELECT :p, id, :agora FROM velho.users"
        ), {"p": PAINEL_PRINCIPAL, "agora": agora})
        dono = conn.execute(text("SELECT id FROM velho.users WHERE role = 'superadmin' ORDER BY nome LIMIT 1")).fetchone()
        conn.execute(text("INSERT INTO paineis (id, nome, cor, dono_id, criado_em) VALUES (:id, 'Principal', '#10b981', :dono, :agora)"),
                     {"id": PAINEL_PRINCIPAL, "dono": dono[0] if dono else None, "agora": agora})
        conn.commit()
        conn.execute(text("DETACH DATABASE velho"))

    # a cópia fica só com o que é do painel
    engine = create_engine(f"sqlite:///{destino}")
    try:
        with engine.connect() as conn:
            for tabela in TABELAS_CENTRAIS + ["drawings_old_singleton", "paineis", "membros_painel"]:
                conn.execute(text(f"DROP TABLE IF EXISTS {tabela}"))
            conn.commit()
            conn.execute(text("VACUUM"))
    finally:
        engine.dispose()


# ------------------------------------------------------------ banco central

INDICE_GITHUB_UNICO = "ux_users_github_login"


def _github_login_unico(engine):
    """Índice único do usuário do GitHub (sem diferenciar maiúsculas): a rota
    confere antes de gravar, mas dois pedidos ao mesmo tempo passavam os dois.

    Banco que já tem o mesmo login em mais de uma conta (corrida antiga, ou
    maiúsculas de antes da normalização): não dá pra saber qual conta é a
    dona de verdade (o Kyndo não verifica o login e a tabela não guarda
    quando cada um foi cadastrado), então o login sai de TODAS elas e fica
    no log. Ninguém fica com os avisos de revisão de outra pessoa; quem é
    dono cadastra de novo em Minha conta. Idempotente: com o índice criado,
    não faz nada."""
    with engine.connect() as conn:
        if conn.execute(text("SELECT 1 FROM sqlite_master WHERE type='index' AND name=:n"),
                        {"n": INDICE_GITHUB_UNICO}).fetchone():
            return
        repetidos = conn.execute(text(
            "SELECT lower(github_login), COUNT(*) FROM users WHERE github_login IS NOT NULL "
            "GROUP BY lower(github_login) HAVING COUNT(*) > 1")).fetchall()
        for login, contas in repetidos:
            conn.execute(text("UPDATE users SET github_login = NULL WHERE lower(github_login) = :l"), {"l": login})
            logger.warning("Usuário do GitHub %r estava em %d contas: tirado de todas (cada pessoa cadastra o seu "
                           "de novo em Minha conta).", login, contas)
        conn.commit()
        try:
            conn.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS {INDICE_GITHUB_UNICO} ON users (lower(github_login)) "
                              "WHERE github_login IS NOT NULL"))
            conn.commit()
        except Exception:  # noqa: BLE001 — sem o índice a rota ainda confere antes de gravar; não para a subida
            conn.rollback()
            logger.exception("Não deu pra criar o índice único do usuário do GitHub")


# ------------------------------------------------------------ cada painel

MARCA_VER_ETAPAS = "ver_etapas_preenchido"


def _backfill_ver_etapas_permission(db):
    """'ver_etapas' chegou depois dos cargos: cargo antigo, que nunca teve a
    chave, ganha True.

    Roda uma vez só por painel (marca no ConfigDB): a tela cria cargo só com
    as chaves marcadas, e um cargo novo sem "Ver etapas" não pode ganhar a
    permissão sozinho no reinício seguinte. E só preenche num banco de antes
    da permissão, em que NENHUM cargo tem a chave: se algum já tem (cargos
    semeados num painel novo, ou banco que já passou por aqui antes da
    marca existir), quem está sem a chave é cargo criado depois, e fica sem."""
    if db.query(ConfigDB).filter(ConfigDB.chave == MARCA_VER_ETAPAS).first():
        return
    roles = db.query(RoleDB).all()
    if not any("ver_etapas" in (r.permissoes or {}) for r in roles):
        for role in roles:
            role.permissoes = {**(role.permissoes or {}), "ver_etapas": True}
    db.add(ConfigDB(chave=MARCA_VER_ETAPAS, valor=True))
    db.flush()  # sem autoflush: uma segunda chamada na mesma sessão precisa achar a marca


def _sync_superadmin_permissions(db):
    """O Superadmin é protegido (não se edita pela tela): ganha toda permissão nova."""
    for role in db.query(RoleDB).filter(RoleDB.protegido == True).all():  # noqa: E712
        perms = role.permissoes or {}
        if not all(perms.get(k) for k in PERMISSIONS):
            role.permissoes = {**perms, **{k: True for k in PERMISSIONS}}


def migrar_painel(painel_id):
    """Tabelas e colunas novas de um painel, e os acertos de cargo."""
    engine = engine_do_painel(painel_id)
    Base.metadata.create_all(bind=engine)
    _alterar(engine, ALTER_PAINEL)
    db = sessao_painel(painel_id)
    try:
        _backfill_ver_etapas_permission(db)
        _sync_superadmin_permissions(db)
        numerar_cards(db)  # código dos cards (PRI-42), ver codigos.py
        db.commit()
    finally:
        db.close()


def run_migrations():
    """Converte o banco antigo (se for a primeira vez), atualiza o central e cada painel."""
    novo_central = not os.path.exists(CENTRAL_PATH) or "paineis" not in inspect(engine_central).get_table_names()
    if novo_central:
        antigo = _arquivo_do_banco_antigo()
        if antigo:
            _converter_banco_antigo(antigo)
    BaseConta.metadata.create_all(bind=engine_central)
    _alterar(engine_central, ALTER_CENTRAL + ["ALTER TABLE notificacoes ADD COLUMN painel_id VARCHAR"])
    _github_login_unico(engine_central)
    central = SessionCentral()
    try:
        dar_prefixos(central)
    finally:
        central.close()
    from paineis import ids_dos_paineis
    for painel_id in ids_dos_paineis():
        if os.path.exists(caminho_do_painel(painel_id)):
            migrar_painel(painel_id)
