"""Usuários: listar, criar, excluir, renomear, trocar senha, os pedidos de
"esqueci a senha", e a parte de equipe/permissões pessoais.
Rotas /users, /users/{id}(/password|/equipe|/permissoes) e /pedidos-senha."""
import uuid
from datetime import datetime
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from audit import _mk_log
from database import get_db
from lixeira import excluir_usuario
import notificacoes
from models import PedidoSenhaDB, RoleDB, TokenSenhaDB, UserDB, UserRoleDB
from equipe import chefe_cria_ciclo, equipe_visivel
from rbac import PERMISSIONS, get_user_permissions, is_superadmin, permissoes_dos_cargos, require_permission
from renomear import renomear_usuario, validar_nome
from schemas import PasswordUpdate, UserCreate, UserRename
from security import create_access_token, definir_senha, get_current_user, get_password_hash, validar_senha_nova, verify_password

router = APIRouter()


# lista usuários com seus cargos — qualquer logado (e-mail só pra quem administra)
@router.get("/users")
def get_users(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    all_roles = {r.id: r for r in db.query(RoleDB).all()}
    roles_by_user = {}
    for ur in db.query(UserRoleDB).all():
        roles_by_user.setdefault(ur.user_id, []).append(ur.role_id)

    # E-mail é dado pessoal, e "está com senha temporária" aponta as contas
    # mais fáceis de invadir: os dois só aparecem pra quem administra usuários.
    minhas = get_user_permissions(db, current_user.id)
    ve_email = bool({"gerenciar_usuarios", "trocar_senha_outros"} & minhas)
    ve_acesso = bool({"gerenciar_usuarios", "gerenciar_cargos"} & minhas)  # equipe e permissões pessoais
    result = []
    for u in db.query(UserDB).all():
        roles = [
            {"id": rid, "nome": all_roles[rid].nome, "cor": all_roles[rid].cor, "protegido": all_roles[rid].protegido}
            for rid in roles_by_user.get(u.id, []) if rid in all_roles
        ]
        result.append({
            "id": u.id, "nome": u.nome, "role": u.role,
            "roles": roles, "chefe_id": u.chefe_id,
            **({"email": u.email, "senha_temporaria": u.senha_temporaria} if ve_email else {}),
            **({"ve_so_subordinados": bool(u.ve_so_subordinados), "permissoes_pessoais": u.permissoes_pessoais or {},
                "permissoes_cargos": sorted(permissoes_dos_cargos(db, u.id))} if ve_acesso else {}),
        })
    return result


# cria usuário com senha temporária — precisa gerenciar_usuarios
@router.post("/users")
def create_user(req: UserCreate, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("gerenciar_usuarios"))):
    # Mesma regra do renomear: sem espaço nas pontas, tamanho máximo, e nunca o
    # nome de alguém na lixeira (herdaria autoria e notas dessa pessoa).
    nome = validar_nome(db, req.nome)
    validar_senha_nova(req.senha)
    from routers.emails import validar_email  # normaliza e confere se o e-mail é único
    email = validar_email(db, req.email)
    # Cargo é obrigatório já na criação: sem cargo a pessoa não vê nada, e
    # antes ela nascia com o "Usuário" automático, sem ninguém escolher.
    cargos = set(req.role_ids or [])
    if not cargos:
        raise HTTPException(status_code=400, detail="Escolha pelo menos um cargo para a pessoa.")
    if len({r.id for r in db.query(RoleDB).filter(RoleDB.id.in_(cargos)).all()}) != len(cargos):
        raise HTTPException(status_code=400, detail="Cargo não encontrado")
    novo_id = str(uuid.uuid4())
    from routers.roles import checar_atribuicao, validar_troca_de_cargos  # mesmas travas de dar cargo depois
    checar_atribuicao(db, current_user, novo_id, cargos)
    validar_troca_de_cargos(db, current_user, novo_id, cargos)
    hashed_pw = get_password_hash(req.senha)
    novo = UserDB(id=novo_id, nome=nome, senha=hashed_pw, role="user", senha_temporaria=True, email=email)
    db.add(novo)
    for role_id in cargos:
        db.add(UserRoleDB(user_id=novo.id, role_id=role_id))
    _mk_log(db, None, novo.nome, current_user.nome, "usuario_criado", alvo_tipo="usuario", alvo_id=novo.id,
            reversao={"user_id": novo.id, "senha_versao": 0})
    db.commit()
    return {"msg": "criado"}


# exclui usuário (vai pra lixeira) — precisa excluir_usuarios
@router.delete("/users/{user_id}")
def delete_user(user_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("excluir_usuarios"))):
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if user and user.nome != "admin":  # a conta "admin" (recuperação) nunca é excluída
        # excluir_usuarios não pode virar atalho pra derrubar quem está acima:
        # só superadmin remove superadmin, e o último nunca sai.
        if is_superadmin(db, user):
            if not is_superadmin(db, current_user):
                raise HTTPException(status_code=403, detail="Só um Superadmin pode excluir outro Superadmin")
            if sum(1 for u in db.query(UserDB).all() if is_superadmin(db, u)) <= 1:
                raise HTTPException(status_code=400, detail="Não é possível excluir o único Superadmin do sistema")
        db.query(PedidoSenhaDB).filter(PedidoSenhaDB.user_id == user.id).delete()
        lixeira_id = excluir_usuario(db, user, current_user.nome)
        _mk_log(db, None, user.nome, current_user.nome, "usuario_excluido", alvo_tipo="usuario", alvo_id=user.id,
                lixeira_id=lixeira_id, reversao={"lixeira_id": lixeira_id})
        db.commit()
    return {"msg": "deletado"}


# troca senha: a própria (pede a atual) ou de outro (trocar_senha_outros, vira temporária)
@router.put("/users/{user_id}/password")
def update_password(user_id: str, req: PasswordUpdate, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    if current_user.id != user_id and "trocar_senha_outros" not in get_user_permissions(db, current_user.id):
        raise HTTPException(status_code=403, detail="Sem permissão para alterar senha de outro usuário")
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    propria = current_user.id == user_id
    # Trocar a senha do superadmin e logar como ele seria uma escalada completa
    # pra quem só recebeu trocar_senha_outros.
    if not propria and is_superadmin(db, user) and not is_superadmin(db, current_user):
        raise HTTPException(status_code=403, detail="Só um Superadmin pode alterar a senha de outro Superadmin")
    validar_senha_nova(req.nova_senha)
    # Sessão esquecida aberta ou token vazado não bastam pra tomar a conta:
    # trocar a própria senha pede a atual. A temporária do primeiro login
    # acabou de ser digitada, então dispensa.
    if propria and not user.senha_temporaria:
        if not req.senha_atual or not verify_password(req.senha_atual, user.senha):
            raise HTTPException(status_code=400, detail="A senha atual está incorreta.")
    definir_senha(user, req.nova_senha)
    # Senha definida por outra pessoa é conhecida por ela — o dono troca no próximo login.
    user.senha_temporaria = not propria
    # senha nova resolve o pedido pendente e mata links de redefinição antigos
    db.query(PedidoSenhaDB).filter(PedidoSenhaDB.user_id == user.id).delete()
    db.query(TokenSenhaDB).filter(TokenSenhaDB.user_id == user.id).delete()
    if not propria:
        _mk_log(db, None, user.nome, current_user.nome, "senha_redefinida", alvo_tipo="usuario", alvo_id=user.id,
                detalhe="senha temporária definida por outra pessoa")
    db.commit()
    notificacoes.avisar_senha_alterada(user, por_outra_pessoa=not propria)
    resposta = {"msg": "senha atualizada"}
    if propria:
        # A troca invalidou o token desta sessão também; devolve um novo pra
        # quem acabou de trocar não ser jogado pra fora.
        resposta["token"] = create_access_token(user)
    return resposta


# renomeia usuário (atualiza o nome em todo lugar) — precisa gerenciar_usuarios
@router.put("/users/{user_id}")
def rename_user(user_id: str, body: UserRename, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("gerenciar_usuarios"))):
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    # init_data procura a conta de recuperação pelo nome "admin": renomeada,
    # ela seria recriada com a senha padrão no próximo start.
    if user.nome == "admin":
        raise HTTPException(status_code=400, detail="A conta admin é a de recuperação do sistema e não pode ser renomeada.")
    if is_superadmin(db, user) and not is_superadmin(db, current_user):
        raise HTTPException(status_code=403, detail="Só um Superadmin pode renomear outro Superadmin")
    novo = validar_nome(db, body.nome, user.id)
    if novo == user.nome:
        return {"msg": "sem alteração", "nome": novo}
    antigo = renomear_usuario(db, user, novo)
    _mk_log(db, None, novo, current_user.nome, "usuario_renomeado", alvo_tipo="usuario", alvo_id=user.id,
            valor_antigo=antigo, valor_novo=novo, reversao={"user_id": user.id, "antes": antigo, "depois": novo})
    db.commit()
    return {"msg": "renomeado", "nome": novo}


# ------------------------------------------------------------ esqueci a senha

def pedidos_que_posso_atender(db, actor):
    """Pedidos de nova senha que `actor` consegue resolver: nenhum sem
    trocar_senha_outros, e os de Superadmin só pra outro Superadmin."""
    if "trocar_senha_outros" not in get_user_permissions(db, actor.id):
        return []
    sou_super = is_superadmin(db, actor)
    resultado = []
    for p in db.query(PedidoSenhaDB).order_by(PedidoSenhaDB.criado_em).all():
        user = db.query(UserDB).filter(UserDB.id == p.user_id).first()
        if user is None or user.id == actor.id or (is_superadmin(db, user) and not sou_super):
            continue
        resultado.append({"id": p.id, "user_id": user.id, "nome": user.nome, "criado_em": p.criado_em})
    return resultado


# cria o pedido de nova senha, se ainda não tiver um (não faz commit)
def registrar_pedido_senha(db, user):
    if not db.query(PedidoSenhaDB).filter(PedidoSenhaDB.user_id == user.id).first():
        db.add(PedidoSenhaDB(id=str(uuid.uuid4()), user_id=user.id, criado_em=datetime.now().isoformat()))


# lista os pedidos de senha que dá pra atender — precisa trocar_senha_outros
@router.get("/pedidos-senha")
def listar_pedidos_senha(db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("trocar_senha_outros"))):
    return pedidos_que_posso_atender(db, current_user)


# descarta um pedido sem trocar a senha — trocar_senha_outros, só os que pode atender
@router.delete("/pedidos-senha/{pedido_id}")
def descartar_pedido_senha(pedido_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("trocar_senha_outros"))):
    if pedido_id not in {p["id"] for p in pedidos_que_posso_atender(db, current_user)}:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    db.query(PedidoSenhaDB).filter(PedidoSenhaDB.id == pedido_id).delete()
    db.commit()
    return {"msg": "descartado"}


# ------------------------------------------------------------ equipe e permissões pessoais

def _alvo_editavel(db, actor, user_id):
    """Usuário que `actor` pode mexer na equipe/permissões: nunca a si mesmo
    (seria se dar acesso), Superadmin só por outro Superadmin, e quem está
    limitado à própria equipe só mexe em gente dela."""
    alvo = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not alvo:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    if alvo.id == actor.id and not is_superadmin(db, actor):
        raise HTTPException(status_code=403, detail="Você não pode alterar o próprio acesso — peça a outra pessoa.")
    if is_superadmin(db, alvo) and not is_superadmin(db, actor):
        raise HTTPException(status_code=403, detail="Só um Superadmin pode alterar outro Superadmin")
    equipe = equipe_visivel(db, actor)
    if equipe is not None and alvo.id not in equipe:
        raise HTTPException(status_code=403, detail="Você só pode alterar pessoas da sua equipe")
    return alvo


# corpo do PUT /users/{id}/equipe
class EquipeUpdate(BaseModel):
    chefe_id: Optional[str] = None  # None = sem chefe
    ve_so_subordinados: bool = False


# define o chefe direto e se a pessoa só vê os subordinados — precisa gerenciar_usuarios
@router.put("/users/{user_id}/equipe")
def definir_equipe(user_id: str, body: EquipeUpdate, db: Session = Depends(get_db),
                   current_user: UserDB = Depends(require_permission("gerenciar_usuarios"))):
    alvo = _alvo_editavel(db, current_user, user_id)
    chefe_id = body.chefe_id or None
    if chefe_id:
        chefe = db.query(UserDB).filter(UserDB.id == chefe_id).first()
        if not chefe:
            raise HTTPException(status_code=400, detail="Chefe não encontrado")
        if chefe_cria_ciclo(db, alvo.id, chefe_id):
            raise HTTPException(status_code=400, detail=f'{chefe.nome} já está abaixo de {alvo.nome} — isso faria um ciclo.')
        # quem está limitado à equipe não pendura gente em chefe de fora dela
        equipe = equipe_visivel(db, current_user)
        if equipe is not None and chefe_id not in equipe:
            raise HTTPException(status_code=403, detail="O chefe precisa ser da sua equipe")
    nomes = {u.id: u.nome for u in db.query(UserDB).all()}
    if alvo.chefe_id != chefe_id:
        _mk_log(db, None, alvo.nome, current_user.nome, "chefe_alterado", alvo_tipo="usuario", alvo_id=alvo.id,
                valor_antigo=nomes.get(alvo.chefe_id), valor_novo=nomes.get(chefe_id))
        alvo.chefe_id = chefe_id
    if bool(alvo.ve_so_subordinados) != body.ve_so_subordinados:
        _mk_log(db, None, alvo.nome, current_user.nome, "alcance_equipe_alterado", alvo_tipo="usuario", alvo_id=alvo.id,
                valor_antigo="só os subordinados" if alvo.ve_so_subordinados else "toda a equipe",
                valor_novo="só os subordinados" if body.ve_so_subordinados else "toda a equipe")
        alvo.ve_so_subordinados = body.ve_so_subordinados
    db.commit()
    return {"chefe_id": alvo.chefe_id, "ve_so_subordinados": bool(alvo.ve_so_subordinados)}


# corpo do PUT /users/{id}/permissoes: {permissão: true | false | null}
class PermissoesPessoais(BaseModel):
    permissoes: Dict[str, Optional[bool]] = Field(default_factory=dict)


# libera/bloqueia permissões só pra esta pessoa (null = volta a seguir o cargo) — precisa gerenciar_cargos
@router.put("/users/{user_id}/permissoes")
def definir_permissoes(user_id: str, body: PermissoesPessoais, db: Session = Depends(get_db),
                       current_user: UserDB = Depends(require_permission("gerenciar_cargos"))):
    alvo = _alvo_editavel(db, current_user, user_id)
    if is_superadmin(db, alvo):
        raise HTTPException(status_code=400, detail="O Superadmin já tem todas as permissões.")
    desconhecidas = [k for k in body.permissoes if k not in PERMISSIONS]
    if desconhecidas:
        raise HTTPException(status_code=400, detail=f"Permissão desconhecida: {', '.join(desconhecidas)}")
    atuais = dict(alvo.permissoes_pessoais or {})
    novas = dict(atuais)
    for chave, valor in body.permissoes.items():
        if valor is None:
            novas.pop(chave, None)
        else:
            novas[chave] = valor
    mudaram = sorted(k for k in set(atuais) | set(novas) if atuais.get(k) != novas.get(k))
    # mesma regra dos cargos: só mexe numa permissão que você mesmo tem
    if not is_superadmin(db, current_user):
        fora = [k for k in mudaram if k not in get_user_permissions(db, current_user.id)]
        if fora:
            nomes = ", ".join(f'"{PERMISSIONS[k]}"' for k in fora)
            raise HTTPException(status_code=403, detail=f"Você não pode liberar nem bloquear permissões que você não tem: {nomes}.")
    if mudaram:
        rotulo = lambda v: "liberada" if v is True else "bloqueada" if v is False else "como o cargo"  # noqa: E731
        _mk_log(db, None, alvo.nome, current_user.nome, "permissoes_pessoais_alteradas", alvo_tipo="usuario", alvo_id=alvo.id,
                detalhe="; ".join(f"{PERMISSIONS[k]}: {rotulo(atuais.get(k))} → {rotulo(novas.get(k))}" for k in mudaram))
        alvo.permissoes_pessoais = novas or None
        db.commit()
    return {"permissoes_pessoais": alvo.permissoes_pessoais or {}, "permissoes": sorted(get_user_permissions(db, alvo.id))}
