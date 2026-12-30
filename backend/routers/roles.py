"""Cargos (RBAC): listar, criar, editar, excluir cargo e trocar os cargos de um
usuário. Rotas /roles, /permissions e /users/{id}/roles. As travas contra
alguém subir o próprio acesso ficam nos checar_* abaixo."""
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from audit import _mk_log
from database import get_db
from lixeira import excluir_cargo
from membros import membro
from models import RoleDB, UserDB, UserRoleDB
from rbac import PERMISSIONS, get_user_permissions, get_visible_column_ids, is_superadmin, require_permission
from schemas import RoleCreate, RoleUpdate, UserRolesUpdate
from security import get_current_user

router = APIRouter()


CAMPOS_CARGO = ("nome", "cor", "permissoes", "colunas_visiveis")  # o que entra no log/desfazer


# retrato do cargo pro log de auditoria
def cargo_de(r: RoleDB):
    return {c: getattr(r, c) for c in CAMPOS_CARGO}


# ------------------------------------------------------------------
# Quem gerencia cargos não pode usar isso pra subir o próprio acesso:
#  1. não mexe em cargo que tem, nem nos próprios cargos;
#  2. só concede (ou retira) permissão e coluna que ele mesmo tem.
# Assim o máximo que alguém consegue é repassar o que já tem. O Superadmin
# fica de fora das duas regras — ele já tem tudo. Usadas também ao desfazer
# pela auditoria (reversao.py), pra que desfazer não vire atalho.

# conjunto das permissões marcadas como True
def _ligadas(permissoes):
    return {k for k, v in (permissoes or {}).items() if v}


# atalho pra 403
def _negar(detalhe):
    raise HTTPException(status_code=403, detail=detalhe)


# regra 1: não edita/exclui cargo que ele mesmo tem
def checar_cargo_proprio(db, actor, role_id):
    if is_superadmin(db, actor):
        return
    if db.query(UserRoleDB).filter(UserRoleDB.user_id == actor.id, UserRoleDB.role_id == role_id).first():
        _negar("Você não pode alterar um cargo que você mesmo tem — peça a outra pessoa.")


def checar_concessao(db, actor, novas, antigas=None):
    """Toda permissão que muda de estado (ligada ou desligada) tem que ser
    uma que o actor tem."""
    if is_superadmin(db, actor):
        return
    # ^ = diferença simétrica: o que ligou + o que desligou
    fora = sorted((_ligadas(novas) ^ _ligadas(antigas)) - get_user_permissions(db, actor.id))
    if fora:
        nomes = ", ".join(f'"{PERMISSIONS.get(k, k)}"' for k in fora)
        _negar(f"Você não pode conceder nem retirar permissões que você não tem: {nomes}.")


def checar_colunas(db, actor, colunas_visiveis):
    """Quem só enxerga algumas colunas não cria cargo que enxergue mais que ele."""
    if is_superadmin(db, actor):
        return
    minhas = get_visible_column_ids(db, actor.id)
    if minhas is None:  # actor vê tudo
        return
    # None = cargo sem restrição (vê tudo), o que é mais do que ele vê
    if colunas_visiveis is None or set(colunas_visiveis) - minhas:
        _negar("Você não pode dar acesso a colunas que você mesmo não vê.")


# regras 1 e 2 na troca de cargos de um usuário: não mexe nos próprios e só
# dá/tira cargo cujas permissões e colunas ele também tem
def checar_atribuicao(db, actor, user_id, novos_ids):
    if is_superadmin(db, actor):
        return
    if user_id == actor.id:
        _negar("Você não pode alterar os próprios cargos — peça a outra pessoa.")
    # só confere os cargos que entram ou saem
    atuais = {v.role_id for v in db.query(UserRoleDB).filter(UserRoleDB.user_id == user_id).all()}
    for role in db.query(RoleDB).filter(RoleDB.id.in_(atuais ^ set(novos_ids))).all():
        try:
            checar_concessao(db, actor, role.permissoes)
            checar_colunas(db, actor, role.colunas_visiveis)
        except HTTPException:
            _negar(f'O cargo "{role.nome}" tem permissões ou colunas que você não tem — '
                   "você não pode dar nem tirar esse cargo de ninguém.")


def validar_troca_de_cargos(db, actor, user_id, novos_ids):
    """Regras do Superadmin: só quem já é concede ou revoga, e o último nunca
    sai. Usada aqui e ao desfazer uma troca de cargos pela auditoria."""
    # o cargo protegido é o Superadmin
    superadmin_role = db.query(RoleDB).filter(RoleDB.protegido == True).first()  # noqa: E712
    if not superadmin_role:
        return
    current_role_ids = {r.role_id for r in db.query(UserRoleDB).filter(UserRoleDB.user_id == user_id).all()}
    had_super = superadmin_role.id in current_role_ids
    will_have_super = superadmin_role.id in novos_ids

    if had_super != will_have_super:
        actor_role_ids = {r.role_id for r in db.query(UserRoleDB).filter(UserRoleDB.user_id == actor.id).all()}
        if superadmin_role.id not in actor_role_ids:
            raise HTTPException(status_code=400, detail="Só quem já é Superadmin pode conceder ou revogar esse cargo")

    if had_super and not will_have_super:
        holders = db.query(UserRoleDB).filter(UserRoleDB.role_id == superadmin_role.id).count()
        if holders <= 1:
            raise HTTPException(status_code=400, detail="Não é possível remover o único Superadmin do sistema")


TAMANHO_MAXIMO_NOME = 50  # nome de cargo
_COR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")  # #rgb ou #rrggbb (o seletor de cor da tela manda #rrggbb)


def validar_nome_cargo(db, nome, role_id=None):
    """Nome de cargo sem espaços nas pontas, não vazio, com tamanho máximo e
    único no painel sem diferenciar maiúsculas. Antes o nome repetido só
    esbarrava no unique do banco e virava erro 500."""
    nome = (nome or "").strip()
    if not nome:
        raise HTTPException(status_code=400, detail="O nome do cargo não pode ficar vazio.")
    if len(nome) > TAMANHO_MAXIMO_NOME:
        raise HTTPException(status_code=400, detail=f"O nome do cargo pode ter no máximo {TAMANHO_MAXIMO_NOME} caracteres.")
    chave = nome.casefold()
    for outro_id, outro_nome in db.query(RoleDB.id, RoleDB.nome).all():
        if outro_id != role_id and (outro_nome or "").strip().casefold() == chave:
            raise HTTPException(status_code=400, detail=f'Já existe um cargo chamado "{outro_nome}".')
    return nome


def validar_cor(cor):
    if not _COR.match(cor or ""):
        raise HTTPException(status_code=400, detail="Cor inválida: use o formato #rrggbb.")
    return cor


# JSON do cargo (colunas_visiveis None = vê todas)
def _serialize_role(r: RoleDB):
    return {
        "id": r.id, "nome": r.nome, "cor": r.cor, "protegido": r.protegido,
        "permissoes": r.permissoes or {}, "ordem": r.ordem,
        "colunas_visiveis": r.colunas_visiveis,
    }


# lista todos os cargos — qualquer logado
@router.get("/roles")
def list_roles(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    return [_serialize_role(r) for r in db.query(RoleDB).order_by(RoleDB.ordem).all()]


# lista as permissões que existem (chave + rótulo) — qualquer logado
@router.get("/permissions")
def list_permissions(current_user: UserDB = Depends(get_current_user)):
    return [{"key": k, "label": v} for k, v in PERMISSIONS.items()]


# cria cargo — precisa gerenciar_cargos (e só repassa o que já tem)
@router.post("/roles")
def create_role(body: RoleCreate, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("gerenciar_cargos"))):
    checar_concessao(db, current_user, body.permissoes)
    checar_colunas(db, current_user, body.colunas_visiveis if body.colunas_restritas else None)
    nome = validar_nome_cargo(db, body.nome)
    novo = RoleDB(
        id=f"role-{uuid.uuid4().hex[:8]}", nome=nome, cor=validar_cor(body.cor),
        permissoes=body.permissoes, protegido=False, ordem=db.query(RoleDB).count(),
        colunas_visiveis=(body.colunas_visiveis if body.colunas_restritas else None),
    )
    db.add(novo)
    _mk_log(db, None, novo.nome, current_user.nome, "cargo_criado", alvo_tipo="cargo", alvo_id=novo.id,
            reversao={"role_id": novo.id})
    db.commit()
    db.refresh(novo)
    return _serialize_role(novo)


# edita cargo (só os campos enviados) — precisa gerenciar_cargos; cargo protegido não
@router.put("/roles/{role_id}")
def update_role(role_id: str, body: RoleUpdate, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("gerenciar_cargos"))):
    role = db.query(RoleDB).filter(RoleDB.id == role_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Cargo não encontrado")
    if role.protegido:
        raise HTTPException(status_code=400, detail="Este cargo é protegido e não pode ser editado")
    checar_cargo_proprio(db, current_user, role.id)
    if body.permissoes is not None:
        checar_concessao(db, current_user, body.permissoes, role.permissoes)
    if body.colunas_restritas is not None:
        checar_colunas(db, current_user, (body.colunas_visiveis or []) if body.colunas_restritas else None)
    # O front manda nome e cor em todo PUT: o que veio igual ao gravado não é
    # validado de novo (banco antigo pode ter "Dev" e "dev", ou cor em outro
    # formato, e editar só as permissões não pode passar a dar erro).
    mudou_nome = body.nome is not None and body.nome.strip() != role.nome
    nome = validar_nome_cargo(db, body.nome, role.id) if mudou_nome else None
    cor = validar_cor(body.cor) if body.cor is not None and body.cor != role.cor else None
    antes = cargo_de(role)
    if nome is not None:
        role.nome = nome
    if cor is not None:
        role.cor = cor
    if body.permissoes is not None:
        role.permissoes = body.permissoes
    if body.colunas_restritas is True:
        role.colunas_visiveis = body.colunas_visiveis or []
    elif body.colunas_restritas is False:
        role.colunas_visiveis = None
    depois = cargo_de(role)
    if depois != antes:
        _mk_log(db, None, role.nome, current_user.nome, "cargo_alterado", alvo_tipo="cargo", alvo_id=role.id,
                reversao={"role_id": role.id, "antes": antes, "depois": depois})
    db.commit()
    return _serialize_role(role)


# exclui cargo (vai pra lixeira) — precisa gerenciar_cargos; cargo protegido não
@router.delete("/roles/{role_id}")
def delete_role(role_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("gerenciar_cargos"))):
    role = db.query(RoleDB).filter(RoleDB.id == role_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Cargo não encontrado")
    if role.protegido:
        raise HTTPException(status_code=400, detail="Este cargo é protegido e não pode ser excluído")
    checar_cargo_proprio(db, current_user, role.id)
    # Excluir tira as permissões de quem tem o cargo — vale a mesma regra de concessão.
    checar_concessao(db, current_user, {}, role.permissoes)
    lixeira_id = excluir_cargo(db, role, current_user.nome)
    _mk_log(db, None, role.nome, current_user.nome, "cargo_excluido", alvo_tipo="cargo", alvo_id=role.id,
            lixeira_id=lixeira_id, reversao={"lixeira_id": lixeira_id})
    db.commit()
    return {"ok": True}


# troca a lista inteira de cargos de um usuário — precisa gerenciar_cargos
@router.put("/users/{user_id}/roles")
def set_user_roles(user_id: str, body: UserRolesUpdate, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("gerenciar_cargos"))):
    user = membro(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    new_role_ids = set(body.role_ids)
    existentes = {r.id for r in db.query(RoleDB).filter(RoleDB.id.in_(new_role_ids)).all()} if new_role_ids else set()
    if new_role_ids - existentes:
        raise HTTPException(status_code=400, detail="Cargo não encontrado")
    checar_atribuicao(db, current_user, user_id, new_role_ids)
    validar_troca_de_cargos(db, current_user, user_id, new_role_ids)

    antes = sorted(r.role_id for r in db.query(UserRoleDB).filter(UserRoleDB.user_id == user_id).all())
    # apaga tudo e regrava a lista nova
    db.query(UserRoleDB).filter(UserRoleDB.user_id == user_id).delete()
    for role_id in new_role_ids:
        db.add(UserRoleDB(user_id=user_id, role_id=role_id))
    if sorted(new_role_ids) != antes:
        nomes = {r.id: r.nome for r in db.query(RoleDB).all()}
        _mk_log(db, None, user.nome, current_user.nome, "cargos_do_usuario_alterados", alvo_tipo="usuario", alvo_id=user.id,
                valor_antigo=", ".join(nomes.get(i, i) for i in antes) or None,
                valor_novo=", ".join(nomes.get(i, i) for i in sorted(new_role_ids)) or None,
                reversao={"user_id": user.id, "antes": antes, "depois": sorted(new_role_ids)})
    db.commit()
    return {"ok": True}
