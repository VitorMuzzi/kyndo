"""Hierarquia: chefe direto e subordinados (em cascata), e quem cada gestor
pode ver da equipe.

Cada pessoa tem no máximo um chefe direto por painel (membros.chefe_id). "Meus
subordinados" são todos abaixo, em qualquer número de níveis. Quem está com
ve_so_subordinados ligado só enxerga a si mesmo e os subordinados na Gestão,
nos relatórios, no tempo do card e no resumo semanal."""
from models import MembroDB, UserDB


def _filhos_por_chefe(db):
    """{chefe_id: [ids dos subordinados diretos]} de uma vez só."""
    mapa = {}
    for uid, chefe in db.query(MembroDB.user_id, MembroDB.chefe_id).filter(MembroDB.chefe_id != None).all():  # noqa: E711
        mapa.setdefault(chefe, []).append(uid)
    return mapa


def subordinados(db, user_id, _mapa=None):
    """ids de todos abaixo de `user_id`, em cascata (sem ele mesmo)."""
    mapa = _mapa if _mapa is not None else _filhos_por_chefe(db)
    achados, fila = set(), list(mapa.get(user_id, []))
    while fila:
        uid = fila.pop()
        if uid in achados:
            continue  # trava contra ciclo vindo de dado antigo/estranho
        achados.add(uid)
        fila.extend(mapa.get(uid, []))
    return achados


def tem_subordinados(db, user_id):
    return db.query(MembroDB.user_id).filter(MembroDB.chefe_id == user_id).first() is not None


def equipe_visivel(db, user, so_equipe=False):
    """None = vê todo mundo. Um set = só esses ids (ele mesmo + subordinados).
    Restringe quando a pessoa está limitada (ve_so_subordinados) ou quando ela
    mesma pediu o filtro "Só minha equipe" (`so_equipe`)."""
    limitado = db.query(MembroDB.ve_so_subordinados).filter(MembroDB.user_id == user.id).scalar()
    if limitado or so_equipe:
        return {user.id} | subordinados(db, user.id)
    return None


def ve_pessoa(db, user, alvo_id, so_equipe=False):
    """Atalho: `user` pode ver os dados de equipe de `alvo_id`?"""
    equipe = equipe_visivel(db, user, so_equipe)
    return equipe is None or alvo_id in equipe


def nomes_visiveis(db, user):
    """Mesma coisa que equipe_visivel, só que em nomes (o tempo guarda o nome)."""
    equipe = equipe_visivel(db, user)
    if equipe is None:
        return None
    return {n for (n,) in db.query(UserDB.nome).filter(UserDB.id.in_(equipe)).all()}


def chefe_cria_ciclo(db, user_id, chefe_id):
    """True se `chefe_id` virar chefe de `user_id` fecha um ciclo (ele mesmo ou
    alguém que já está abaixo dele)."""
    return chefe_id == user_id or chefe_id in subordinados(db, user_id)
