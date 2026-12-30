"""Membros do painel: listar, criar conta (só a administração do site), adicionar conta que já existe,
tirar do painel, renomear, trocar senha, os pedidos de "esqueci a senha", e a
parte de equipe/permissões pessoais.
Rotas /users, /users/{id}(/password|/equipe|/permissoes), /membros e /pedidos-senha.

Nome, senha e e-mail são da CONTA e valem em todos os painéis da pessoa. Por
isso, de outra pessoa, só a administração do site mexe (ou, no painel
principal, quem tem a permissão, se a pessoa só participa dele) — ver
pode_mexer_na_conta."""
import uuid
from datetime import datetime
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from audit import _mk_log
from database import PAINEL_PRINCIPAL, get_db
from lixeira import excluir_usuario
import notificacoes
from membros import dados_do_membro, entrar, membro, membros_q, painel_da_sessao, paineis_da_conta
from models import MembroDB, PainelDB, PedidoSenhaDB, RoleDB, TokenSenhaDB, UserDB, UserRoleDB
from equipe import chefe_cria_ciclo, equipe_visivel
from rbac import PERMISSIONS, get_user_permissions, is_superadmin, permissoes_dos_cargos, require_permission
from renomear import propagar_renomeacao, renomear_usuario, validar_nome
from schemas import PasswordUpdate, UserCreate, UserRename
from security import (conferir_senha_atual, create_access_token, definir_senha, eh_admin_do_site, get_current_user,
                      get_password_hash, validar_senha_nova)

router = APIRouter()


def pode_mexer_na_conta(db, actor, alvo) -> bool:
    """Nome, senha e e-mail de outra pessoa valem em todos os painéis dela:
    a administração do site sempre pode; fora ela, só no painel principal e
    só se a pessoa participa apenas dele.

    Painel criado por qualquer conta não serve: quem cria um painel vira
    Superadmin dele e pode pôr lá uma conta que não está em painel nenhum
    (toda conta nasce assim na administração do site), deixando a pessoa
    "só neste painel" e tomando a conta dela pela senha."""
    if eh_admin_do_site(actor):
        return True
    if eh_admin_do_site(alvo):
        return False
    painel = painel_da_sessao(db)
    return painel == PAINEL_PRINCIPAL and set(paineis_da_conta(db, alvo.id)) == {painel}


def _checar_conta(db, actor, alvo, o_que):
    if not pode_mexer_na_conta(db, actor, alvo):
        raise HTTPException(status_code=403, detail=f"Só a administração do site pode alterar {o_que} de {alvo.nome}.")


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
    membros_daqui = {m.user_id: m for m in db.query(MembroDB).all()}
    for u in membros_q(db).all():
        m = membros_daqui.get(u.id)
        roles = [
            {"id": rid, "nome": all_roles[rid].nome, "cor": all_roles[rid].cor, "protegido": all_roles[rid].protegido}
            for rid in roles_by_user.get(u.id, []) if rid in all_roles
        ]
        result.append({
            "id": u.id, "nome": u.nome, "role": u.role,
            "roles": roles, "chefe_id": m.chefe_id,
            **({"email": u.email, "senha_temporaria": u.senha_temporaria} if ve_email else {}),
            **({"ve_so_subordinados": bool(m.ve_so_subordinados), "permissoes_pessoais": m.permissoes_pessoais or {},
                "permissoes_cargos": sorted(permissoes_dos_cargos(db, u.id))} if ve_acesso else {}),
        })
    return result


# cria conta nova (senha temporária) já dentro deste painel — só a administração
# do site, e com gerenciar_usuarios aqui
@router.post("/users")
def create_user(req: UserCreate, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("gerenciar_usuarios"))):
    # O site é fechado: só entra quem a administração cadastrou. Como qualquer
    # conta pode criar painel (e vira Superadmin dele), deixar o chefe de
    # painel criar conta abriria a porta pra qualquer um trazer gente de fora.
    # Chefe de painel traz quem já tem conta (POST /membros).
    if not eh_admin_do_site(current_user):
        raise HTTPException(status_code=403, detail="Só a administração do site cria contas novas. Para trazer alguém "
                                                    "que já usa o Kyndo, use \"Adicionar quem já tem conta\".")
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
    entrar(db, novo.id, cargos=cargos)  # a conta nasce já dentro deste painel
    _mk_log(db, None, novo.nome, current_user.nome, "usuario_criado", alvo_tipo="usuario", alvo_id=novo.id,
            reversao={"user_id": novo.id, "senha_versao": 0})
    db.commit()
    return {"msg": "criado"}


# tira a pessoa do painel (vai pra lixeira daqui; a conta continua) — precisa excluir_usuarios
@router.delete("/users/{user_id}")
def delete_user(user_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("excluir_usuarios"))):
    user = membro(db, user_id)
    if user:
        painel = db.query(PainelDB).filter(PainelDB.id == painel_da_sessao(db)).first()
        if painel and painel.dono_id == user.id:
            raise HTTPException(status_code=400, detail="O dono do painel não pode ser tirado dele.")
        # excluir_usuarios não pode virar atalho pra derrubar quem está acima:
        # só superadmin remove superadmin, e o último nunca sai.
        if is_superadmin(db, user):
            if not is_superadmin(db, current_user):
                raise HTTPException(status_code=403, detail="Só um Superadmin pode excluir outro Superadmin")
            if sum(1 for u in membros_q(db).all() if is_superadmin(db, u)) <= 1:
                raise HTTPException(status_code=400, detail="Não é possível excluir o único Superadmin do painel")
        lixeira_id = excluir_usuario(db, user, current_user.nome)
        _mk_log(db, None, user.nome, current_user.nome, "usuario_excluido", alvo_tipo="usuario", alvo_id=user.id,
                lixeira_id=lixeira_id, reversao={"lixeira_id": lixeira_id})
        db.commit()
    return {"msg": "deletado"}


# troca senha: a própria (pede a atual) ou de outro (trocar_senha_outros, vira temporária)
@router.put("/users/{user_id}/password")
def update_password(user_id: str, req: PasswordUpdate, request: Request, db: Session = Depends(get_db),
                    current_user: UserDB = Depends(get_current_user)):
    if current_user.id != user_id and "trocar_senha_outros" not in get_user_permissions(db, current_user.id):
        raise HTTPException(status_code=403, detail="Sem permissão para alterar senha de outro usuário")
    user = current_user if current_user.id == user_id else membro(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    propria = current_user.id == user_id
    if not propria:
        _checar_conta(db, current_user, user, "a senha")
    # Trocar a senha do superadmin e logar como ele seria uma escalada completa
    # pra quem só recebeu trocar_senha_outros.
    if not propria and is_superadmin(db, user) and not is_superadmin(db, current_user):
        raise HTTPException(status_code=403, detail="Só um Superadmin pode alterar a senha de outro Superadmin")
    validar_senha_nova(req.nova_senha)
    # Sessão esquecida aberta ou token vazado não bastam pra tomar a conta:
    # trocar a própria senha pede a atual. A temporária do primeiro login
    # acabou de ser digitada, então dispensa.
    # Com a trava de tentativas do login (token vazado não testa senhas à vontade).
    if propria and not user.senha_temporaria:
        conferir_senha_atual(request, user, req.senha_atual)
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
    user = membro(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    if user.id != current_user.id:
        _checar_conta(db, current_user, user, "o nome")
    # init_data procura a conta de recuperação pelo nome "admin": renomeada,
    # ela seria recriada com a senha padrão no próximo start.
    if user.nome == "admin":
        raise HTTPException(status_code=400, detail="A conta admin é a de recuperação do sistema e não pode ser renomeada.")
    if is_superadmin(db, user) and not is_superadmin(db, current_user):
        raise HTTPException(status_code=403, detail="Só um Superadmin pode renomear outro Superadmin")
    # Mesmo nome de antes: nada a validar (banco antigo pode ter "Ana" e
    # "ana", e salvar sem mudar não pode dar erro).
    if (body.nome or "").strip() == user.nome:
        return {"msg": "sem alteração", "nome": user.nome}
    novo = validar_nome(db, body.nome, user.id)
    antigo = renomear_usuario(db, user, novo)
    _mk_log(db, None, novo, current_user.nome, "usuario_renomeado", alvo_tipo="usuario", alvo_id=user.id,
            valor_antigo=antigo, valor_novo=novo, reversao={"user_id": user.id, "antes": antigo, "depois": novo})
    db.commit()
    propagar_renomeacao(painel_da_sessao(db), user.id, antigo, novo)  # os outros painéis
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
        user = membro(db, p.user_id)
        if user is None or user.id == actor.id or (is_superadmin(db, user) and not sou_super) or not pode_mexer_na_conta(db, actor, user):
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
    alvo = membro(db, user_id)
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
    m = dados_do_membro(db, alvo.id)
    chefe_id = body.chefe_id or None
    if chefe_id:
        chefe = membro(db, chefe_id)
        if not chefe:
            raise HTTPException(status_code=400, detail="Chefe não encontrado")
        if chefe_cria_ciclo(db, alvo.id, chefe_id):
            raise HTTPException(status_code=400, detail=f'{chefe.nome} já está abaixo de {alvo.nome} — isso faria um ciclo.')
        # quem está limitado à equipe não pendura gente em chefe de fora dela
        equipe = equipe_visivel(db, current_user)
        if equipe is not None and chefe_id not in equipe:
            raise HTTPException(status_code=403, detail="O chefe precisa ser da sua equipe")
    nomes = {u.id: u.nome for u in membros_q(db).all()}
    if m.chefe_id != chefe_id:
        _mk_log(db, None, alvo.nome, current_user.nome, "chefe_alterado", alvo_tipo="usuario", alvo_id=alvo.id,
                valor_antigo=nomes.get(m.chefe_id), valor_novo=nomes.get(chefe_id))
        m.chefe_id = chefe_id
    if bool(m.ve_so_subordinados) != body.ve_so_subordinados:
        _mk_log(db, None, alvo.nome, current_user.nome, "alcance_equipe_alterado", alvo_tipo="usuario", alvo_id=alvo.id,
                valor_antigo="só os subordinados" if m.ve_so_subordinados else "toda a equipe",
                valor_novo="só os subordinados" if body.ve_so_subordinados else "toda a equipe")
        m.ve_so_subordinados = body.ve_so_subordinados
    db.commit()
    return {"chefe_id": m.chefe_id, "ve_so_subordinados": bool(m.ve_so_subordinados)}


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
    m = dados_do_membro(db, alvo.id)
    atuais = dict(m.permissoes_pessoais or {})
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
        m.permissoes_pessoais = novas or None
        db.commit()
    return {"permissoes_pessoais": m.permissoes_pessoais or {}, "permissoes": sorted(get_user_permissions(db, alvo.id))}


# ------------------------------------------------------------ contas que já existem

# acha a conta (que ainda não está no painel) pelo nome de usuário inteiro ou
# pelo e-mail inteiro — precisa gerenciar_usuarios
@router.get("/membros/procurar")
def procurar_contas(q: str = "", db: Session = Depends(get_db),
                    current_user: UserDB = Depends(require_permission("gerenciar_usuarios"))):
    # Só acerto exato (sem diferenciar maiúsculas): qualquer conta pode criar
    # um painel e virar chefe dele, e uma busca por pedaço do nome deixaria
    # essa pessoa levantar a lista de usuários do sistema digitando letras.
    termo = (q or "").strip().lower()
    if len(termo) < 2:
        return []
    daqui = {uid for (uid,) in db.query(MembroDB.user_id).all()}
    achados = []
    for u in db.query(UserDB).filter(or_(func.lower(UserDB.nome) == termo, func.lower(UserDB.email) == termo)).all():
        if u.id not in daqui:
            # e-mail só serve pra achar; não aparece pra quem procura
            achados.append({"id": u.id, "nome": u.nome})
    return achados


# corpo do POST /membros
class NovoMembro(BaseModel):
    user_id: str
    role_ids: list = Field(default_factory=list)


# põe no painel uma conta que já existe (com pelo menos um cargo) — precisa gerenciar_usuarios
@router.post("/membros")
def adicionar_membro(body: NovoMembro, db: Session = Depends(get_db),
                     current_user: UserDB = Depends(require_permission("gerenciar_usuarios"))):
    conta = db.query(UserDB).filter(UserDB.id == body.user_id).first()
    if not conta:
        raise HTTPException(status_code=404, detail="Conta não encontrada")
    if membro(db, conta.id):
        raise HTTPException(status_code=400, detail=f"{conta.nome} já está neste painel.")
    cargos = set(body.role_ids or [])
    if not cargos:
        raise HTTPException(status_code=400, detail="Escolha pelo menos um cargo para a pessoa.")
    if len({r.id for r in db.query(RoleDB).filter(RoleDB.id.in_(cargos)).all()}) != len(cargos):
        raise HTTPException(status_code=400, detail="Cargo não encontrado")
    from routers.roles import checar_atribuicao, validar_troca_de_cargos  # mesmas travas de dar cargo
    checar_atribuicao(db, current_user, conta.id, cargos)
    validar_troca_de_cargos(db, current_user, conta.id, cargos)
    entrar(db, conta.id, cargos=cargos)
    _mk_log(db, None, conta.nome, current_user.nome, "membro_adicionado", alvo_tipo="usuario", alvo_id=conta.id)
    db.commit()
    return {"msg": "adicionado", "id": conta.id, "nome": conta.nome}
