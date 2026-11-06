"""Quem participa de um painel.

A conta (UserDB) é do sistema inteiro; a participação num painel mora em dois
lugares que andam juntos: MembroDB, no banco do painel (com chefe e
permissões pessoais), e MembroPainelDB, no central (pra listar "meus painéis").
Entrar e sair passam sempre por aqui pra os dois não se desencontrarem.

Toda lista de "usuários" dentro de um painel é a lista de membros dele:
usar membros_q(db) no lugar de db.query(UserDB)."""
from datetime import datetime

from models import MembroDB, MembroPainelDB, UserDB, UserRoleDB


def painel_da_sessao(db) -> str:
    """Id do painel desta sessão (posto por database.sessao_painel)."""
    return db.info.get("painel_id")


def membros_q(db):
    """Consulta das contas que participam deste painel."""
    return db.query(UserDB).join(MembroDB, MembroDB.user_id == UserDB.id)


def membro(db, user_id):
    """Conta `user_id` se ela participa deste painel; senão None."""
    if not user_id:
        return None
    return membros_q(db).filter(UserDB.id == user_id).first()


def membro_por_nome(db, nome):
    if not nome:
        return None
    return membros_q(db).filter(UserDB.nome == nome).first()


def eh_membro(db, user_id) -> bool:
    return db.query(MembroDB.user_id).filter(MembroDB.user_id == user_id).first() is not None


def dados_do_membro(db, user_id):
    """Linha MembroDB (chefe, permissões pessoais) — None se não participa."""
    return db.query(MembroDB).filter(MembroDB.user_id == user_id).first()


def entrar(db, user_id, cargos=()):
    """Põe a conta no painel (e nos `cargos`, ids). Não faz commit. Idempotente."""
    agora = datetime.now().isoformat()
    if not eh_membro(db, user_id):
        db.add(MembroDB(user_id=user_id, entrou_em=agora))
    painel_id = painel_da_sessao(db)
    if not db.query(MembroPainelDB).filter(MembroPainelDB.painel_id == painel_id, MembroPainelDB.user_id == user_id).first():
        db.add(MembroPainelDB(painel_id=painel_id, user_id=user_id, entrou_em=agora))
    for role_id in cargos:
        if not db.query(UserRoleDB).filter(UserRoleDB.user_id == user_id, UserRoleDB.role_id == role_id).first():
            db.add(UserRoleDB(user_id=user_id, role_id=role_id))


def sair(db, user_id):
    """Tira a conta do painel: participação, cargos daqui e quem a tinha como chefe. Não faz commit."""
    db.query(MembroDB).filter(MembroDB.user_id == user_id).delete()
    db.query(MembroDB).filter(MembroDB.chefe_id == user_id).update({"chefe_id": None})
    db.query(UserRoleDB).filter(UserRoleDB.user_id == user_id).delete()
    db.query(MembroPainelDB).filter(MembroPainelDB.painel_id == painel_da_sessao(db),
                                    MembroPainelDB.user_id == user_id).delete()


def paineis_da_conta(central_ou_painel_db, user_id):
    """Ids dos painéis em que a conta participa (funciona em qualquer sessão)."""
    return [p for (p,) in central_ou_painel_db.query(MembroPainelDB.painel_id).filter(MembroPainelDB.user_id == user_id).all()]
