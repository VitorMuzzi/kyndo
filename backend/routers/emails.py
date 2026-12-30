"""E-mail do usuário, preferências de aviso e configuração dos e-mails automáticos.

Rotas: /me/conta, /me/preferencias, /me/github, /users/{id}/email e /config/emails (+ /teste)."""
import re
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import email_envio
import notificacoes
from audit import _mk_log
from database import get_db
from membros import membro
from models import TokenSenhaDB, UserDB
from rbac import get_user_permissions, is_superadmin, require_permission
from security import conferir_senha_atual, get_current_user

router = APIRouter()

_FORMATO_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")  # checagem básica: algo@algo.algo
# usuário do GitHub: letras, números e hífen (não no começo, no fim nem dois seguidos), até 39
_FORMATO_GITHUB = re.compile(r"^[a-z0-9](?:[a-z0-9]|-(?=[a-z0-9])){0,38}$")


# corpo do PUT /users/{id}/email
class EmailUpdate(BaseModel):
    email: Optional[str] = None  # vazio/nulo = tirar o e-mail
    senha_atual: Optional[str] = None  # obrigatória ao trocar o próprio


# corpo do PUT /config/emails: tipo de aviso -> modo
class ModosUpdate(BaseModel):
    modos: Dict[str, str]


def validar_email(db, email, user_id=None):
    """E-mail normalizado (minúsculo, sem espaços) ou None. Único entre os
    usuários: dois com o mesmo e-mail deixariam o "esqueci a senha" ambíguo."""
    email = (email or "").strip().lower()
    if not email:
        return None
    if len(email) > 254 or not _FORMATO_EMAIL.match(email):
        raise HTTPException(status_code=400, detail="E-mail inválido.")
    outro = db.query(UserDB).filter(func.lower(UserDB.email) == email).first()
    if outro and outro.id != user_id:
        raise HTTPException(status_code=400, detail="Esse e-mail já está no cadastro de outro usuário.")
    return email


def trocar_email(db, user, novo, ator, detalhe=None):
    """Grava, invalida links de redefinição pendentes (iam pro e-mail antigo)
    e registra na auditoria. Não faz commit nem manda os avisos."""
    antigo = user.email
    user.email = novo
    db.query(TokenSenhaDB).filter(TokenSenhaDB.user_id == user.id).delete()
    _mk_log(db, None, user.nome, ator.nome, "email_alterado", alvo_tipo="usuario", alvo_id=user.id,
            valor_antigo=antigo, valor_novo=novo, detalhe=detalhe,
            reversao={"user_id": user.id, "antes": antigo, "depois": novo})
    return antigo


# ------------------------------------------------------------- minha conta

# dados da tela "Minha conta" — qualquer logado (só os próprios)
@router.get("/me/conta")
def minha_conta(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    return {
        "nome": current_user.nome,
        "email": current_user.email,
        "github_login": current_user.github_login,
        "email_ativo": email_envio.configurado(),
        "entrega": notificacoes.entrega(current_user),
        "hora_resumo_avisos": notificacoes.HORA_DO_RESUMO_DE_AVISOS,
        "preferencias": notificacoes.preferencias(db, current_user),
    }


# corpo do PUT /me/preferencias
class PreferenciasUpdate(BaseModel):
    avisos: Dict[str, str] = {}  # tipo -> alcance (nenhum/meus/seguidos/todos)
    entrega: Optional[str] = None  # imediato | resumo


# salva quais avisos a pessoa quer e como recebe — qualquer logado (só os próprios)
@router.put("/me/preferencias")
def minhas_preferencias(body: PreferenciasUpdate, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    notificacoes.gravar_preferencias(db, current_user, body.avisos, body.entrega)
    db.commit()
    return {"entrega": notificacoes.entrega(current_user), "preferencias": notificacoes.preferencias(db, current_user)}


# corpo do PUT /me/github
class GithubLoginUpdate(BaseModel):
    login: Optional[str] = None  # vazio/nulo = tirar


# Login do GitHub já usado: a mensagem não diz de quem é (senão servia pra
# descobrir quem cadastrou cada login).
GITHUB_JA_USADO = "Esse usuário do GitHub já está cadastrado no Kyndo. Se ele é seu, fale com a administração."


# Usuário do GitHub da própria pessoa — qualquer logado. Serve pro aviso
# "pediram sua revisão" e pra não receber aviso do que ela mesma fez no
# GitHub (github_eventos.py). Único entre as contas: conferido aqui e pelo
# índice único do banco (migrations.py), que segura dois pedidos ao mesmo tempo.
# Não há verificação de que o login é mesmo da pessoa (OAuth do GitHub).
@router.put("/me/github")
def meu_github(body: GithubLoginUpdate, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    login = (body.login or "").strip().lstrip("@").lower()
    if login and not _FORMATO_GITHUB.match(login):
        raise HTTPException(status_code=400, detail="Usuário do GitHub inválido (só letras, números e hífen, até 39).")
    if login:
        outro = db.query(UserDB.id).filter(func.lower(UserDB.github_login) == login, UserDB.id != current_user.id).first()
        if outro:
            raise HTTPException(status_code=400, detail=GITHUB_JA_USADO)
    current_user.github_login = login or None
    try:
        db.commit()
    except IntegrityError:  # outro pedido gravou o mesmo login entre a conferência e o commit
        db.rollback()
        raise HTTPException(status_code=400, detail=GITHUB_JA_USADO)
    return {"github_login": current_user.github_login}


# troca e-mail: o próprio (com senha atual) ou de outro (trocar_senha_outros)
@router.put("/users/{user_id}/email")
def alterar_email(user_id: str, body: EmailUpdate, request: Request, db: Session = Depends(get_db),
                  current_user: UserDB = Depends(get_current_user)):
    user = current_user if user_id == current_user.id else membro(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    if user.id == current_user.id:
        # Com o e-mail dá pra redefinir a senha: uma sessão esquecida aberta
        # não pode bastar pra tomar a conta (nem testar senhas sem limite).
        conferir_senha_atual(request, user, body.senha_atual)
    else:
        # Pôr o próprio e-mail na conta de outra pessoa e pedir "esqueci a
        # senha" é o mesmo que trocar a senha dela — exige a mesma permissão.
        if "trocar_senha_outros" not in get_user_permissions(db, current_user.id):
            raise HTTPException(status_code=403, detail="Sem permissão para alterar o e-mail de outro usuário")
        if is_superadmin(db, user) and not is_superadmin(db, current_user):
            raise HTTPException(status_code=403, detail="Só um Superadmin pode alterar o e-mail de outro Superadmin")
        from routers.users import _checar_conta  # e-mail é da conta: vale em todos os painéis dela
        _checar_conta(db, current_user, user, "o e-mail")
    novo = validar_email(db, body.email, user.id)
    if novo == user.email:
        return {"email": novo}
    antigo = trocar_email(db, user, novo, current_user)
    db.commit()
    notificacoes.avisar_email_alterado(user, antigo, novo)
    return {"email": novo}


# ------------------------------------------------------- configuração geral

# estado da config de e-mails pra tela (servidor, horários e modo de cada tipo)
def _visao_config(db):
    atuais = notificacoes.modos(db)
    return {
        "configurado": email_envio.configurado(),
        "remetente": email_envio.remetente(),
        "url": email_envio.url_kyndo(),
        "hora_resumo": notificacoes.HORA_DO_RESUMO,
        "hora_resumo_avisos": notificacoes.HORA_DO_RESUMO_DE_AVISOS,
        "tipos": [{"tipo": t, "rotulo": info[0], "grupo": info[1], "modo": atuais[t]} for t, info in notificacoes.TIPOS.items()],
    }


# mostra a config dos e-mails automáticos — precisa configurar_emails
@router.get("/config/emails")
def config_emails(db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("configurar_emails"))):
    return _visao_config(db)


# muda o modo de cada tipo de aviso — precisa configurar_emails
@router.put("/config/emails")
def alterar_config_emails(body: ModosUpdate, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("configurar_emails"))):
    antes = notificacoes.modos(db)
    depois = dict(antes)
    for tipo, modo in body.modos.items():
        if tipo not in notificacoes.TIPOS or modo not in notificacoes.MODOS:
            raise HTTPException(status_code=400, detail="Tipo de aviso ou modo inválido.")
        depois[tipo] = modo
    if depois != antes:
        notificacoes.gravar_modos(db, depois)
        mudou = [f'{notificacoes.TIPOS[t][0]}: {depois[t]}' for t in notificacoes.TIPOS if antes[t] != depois[t]]
        _mk_log(db, None, "E-mails automáticos", current_user.nome, "config_emails_alterada",
                alvo_tipo="config", alvo_id=notificacoes.CHAVE_MODOS, detalhe="; ".join(mudou),
                reversao={"antes": antes, "depois": depois})
        db.commit()
    return _visao_config(db)


# manda um e-mail de teste pro próprio e-mail — precisa configurar_emails
@router.post("/config/emails/teste")
def testar_email(db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("configurar_emails"))):
    if not current_user.email:
        raise HTTPException(status_code=400, detail="Cadastre o seu e-mail em Minha conta para receber o teste.")
    erro = email_envio.enviar_agora(
        current_user.email, "Teste de e-mail do Kyndo",
        [f"Olá, {current_user.nome}.", "Se você está lendo isto, o envio de e-mails do Kyndo está funcionando."],
        botao=("Abrir o Kyndo", email_envio.link("/")),
    )
    if erro:
        raise HTTPException(status_code=400, detail=erro)
    return {"msg": f"E-mail de teste enviado para {current_user.email}."}
