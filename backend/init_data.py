"""Dados iniciais (seed): a conta admin (administração do site) e, numa
instalação nova, o primeiro painel. Roda a cada subida do servidor (main.py),
depois das migrações."""
import os
import uuid

from database import PAINEL_PRINCIPAL, SessionCentral
from models import PainelDB, UserDB
from security import definir_senha, get_password_hash, verify_password

SENHA_PADRAO_ADMIN = "admin"


def init_db():
    """Garante o admin (com senha segura) e, se não houver painel nenhum, cria o primeiro."""
    db = SessionCentral()
    # SUPERADMIN_PASSWORD no .env é a senha do admin. Sem ela, o admin nasce
    # com "admin" marcada como temporária, então a tela obriga a troca no
    # primeiro login.
    senha_env = os.getenv("SUPERADMIN_PASSWORD") or ""
    admin = db.query(UserDB).filter(UserDB.nome == "admin").first()
    if not admin:
        db.add(UserDB(
            id=str(uuid.uuid4()), nome="admin", senha=get_password_hash(senha_env or SENHA_PADRAO_ADMIN),
            role="superadmin", senha_temporaria=not senha_env,
        ))
    else:
        if admin.role == "admin":
            admin.role = "superadmin"  # bancos antigos: o admin passou a ser o superadmin
        # Banco que já existia com admin/admin: o servidor escuta na rede
        # inteira, então essa senha não pode continuar valendo.
        if senha_env != SENHA_PADRAO_ADMIN and verify_password(SENHA_PADRAO_ADMIN, admin.senha):
            if senha_env:
                definir_senha(admin, senha_env)
                admin.senha_temporaria = False
            else:
                admin.senha_temporaria = True

    db.commit()
    admin_id = db.query(UserDB.id).filter(UserDB.nome == "admin").scalar()
    sem_painel = db.query(PainelDB).count() == 0
    db.close()
    # Instalação nova: o admin já começa com um painel (com cargos e colunas padrão).
    if sem_painel:
        from paineis import criar_painel
        criar_painel("Principal", admin_id, painel_id=PAINEL_PRINCIPAL)
