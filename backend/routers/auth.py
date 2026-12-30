"""Login, permissões do usuário logado e redefinição de senha.

Rotas: /login, /logout, /me/permissions, /esqueci-senha, /redefinir-senha.
Só /me/permissions é de painel; o resto mexe na conta (banco central)."""
import hashlib
import os
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

import email_envio
import notificacoes
import relatorios_envio
from audit import _mk_log

from database import get_db, get_db_central, sessao_painel
from membros import painel_da_sessao, paineis_da_conta
from models import PainelDB, PedidoSenhaDB, TokenSenhaDB, UserDB
from rbac import get_user_permissions, is_superadmin
from routers import avisos
from routers.users import pedidos_que_posso_atender, registrar_pedido_senha
from schemas import EsqueciSenha, LoginRequest
from security import (
    check_rate_limit, checar_conta_travada, create_access_token, definir_senha, eh_admin_do_site, get_conta,
    get_current_user, ip_do_cliente,
    limpar_falhas_conta, registrar_falha_conta, senha_confere, validar_senha_nova,
)

router = APIRouter()


# acha a conta pelo nome de usuário ou, se tiver "@", pelo e-mail cadastrado
def _conta_do_login(db, termo):
    termo = (termo or "").strip()
    user = db.query(UserDB).filter(UserDB.nome == termo).first()
    if user is None and "@" in termo:
        user = db.query(UserDB).filter(func.lower(UserDB.email) == termo.lower()).first()
    return user


# entra com nome (ou e-mail) + senha e devolve o token — público
@router.post("/login")
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db_central)):
    ip = ip_do_cliente(request)
    check_rate_limit(ip)  # trava força bruta por IP...
    user = _conta_do_login(db, req.nome)
    # ...e por conta: errar pelo nome ou pelo e-mail soma no mesmo limite
    chave_trava = user.nome if user else (req.nome or "").strip().lower()
    checar_conta_travada(chave_trava, ip)

    if not senha_confere(user, req.senha):
        registrar_falha_conta(chave_trava, ip)
        raise HTTPException(status_code=401, detail="Credenciais inválidas")
    # admin/admin só vale se alguém pôs essa senha no .env de propósito (testes,
    # banco de demonstração). Sem SUPERADMIN_PASSWORD, qualquer um na internet
    # entraria com a senha padrão antes do dono.
    if user.nome == "admin" and req.senha == "admin" and os.getenv("SUPERADMIN_PASSWORD") != "admin":
        raise HTTPException(status_code=403, detail="O admin ainda está com a senha padrão. Defina SUPERADMIN_PASSWORD "
                                                    "no .env do servidor ou rode backend/redefinir_senha.py.")
    limpar_falhas_conta(chave_trava, ip)
    # Lembrou a senha: o pedido de nova senha, se havia, perdeu o sentido.
    if db.query(PedidoSenhaDB).filter(PedidoSenhaDB.user_id == user.id).delete():
        db.commit()

    # As permissões dependem do painel: a tela escolhe um e pede /me/permissions.
    from routers.paineis import paineis_de
    return {
        "id": user.id,
        "nome": user.nome,
        "role": user.role,
        "admin_site": eh_admin_do_site(user),
        "permissions": [],
        "paineis": paineis_de(db, user),
        "senha_temporaria": user.senha_temporaria,
        "token": create_access_token(user),
    }


# Sair: derruba todos os tokens desta pessoa (inclusive de outras abas/aparelhos)
@router.post("/logout")
def logout(db: Session = Depends(get_db_central), current_user: UserDB = Depends(get_conta)):
    current_user.sessao_versao = (current_user.sessao_versao or 0) + 1
    db.commit()
    return {"msg": "sessão encerrada"}


@router.get("/me/permissions")
def minhas_permissoes(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    """O login entrega as permissões uma vez; a tela consulta isto na
    sincronização pra que um cargo dado ou tirado valha sem sair e entrar.
    Qualquer membro do painel."""
    painel = db.query(PainelDB).filter(PainelDB.id == painel_da_sessao(db)).first()
    return {
        "permissions": sorted(get_user_permissions(db, current_user.id)),
        "painel": {"id": painel.id, "nome": painel.nome, "cor": painel.cor, "dono_id": painel.dono_id,
                   "prefixo": painel.prefixo,
                   "sou_superadmin": is_superadmin(db, current_user)},
        "admin_site": eh_admin_do_site(current_user),
        # Pode ter sido renomeado por outra pessoa enquanto estava logado.
        "nome": current_user.nome,
        "pedidos_senha": len(pedidos_que_posso_atender(db, current_user)),
        "relatorios_nao_lidos": relatorios_envio.nao_lidos(db, current_user),
        "notificacoes_novas": avisos.novas(db, current_user),  # número do sininho
        "nao_lidos_por_painel": avisos.nao_lidas_por_painel(db, current_user),  # bolinha de cada painel na barra
    }


VALIDADE_LINK = timedelta(hours=1)             # link do e-mail vale 1h
INTERVALO_ENTRE_LINKS = timedelta(minutes=2)   # no máximo um e-mail a cada 2 min


# corpo do POST /redefinir-senha (token vem do link do e-mail)
class RedefinirSenha(BaseModel):
    token: str
    nova_senha: str


# no banco só fica o hash do token, nunca o token em si
def _hash_token(token):
    return hashlib.sha256((token or "").encode()).hexdigest()


@router.post("/esqueci-senha")
def esqueci_senha(req: EsqueciSenha, request: Request, db: Session = Depends(get_db_central)):
    """Com e-mail cadastrado (e envio configurado), manda um link de
    redefinição; senão, registra o pedido pra quem pode trocar senhas.
    Aceita o usuário ou o e-mail. A resposta é sempre a mesma, pra não
    servir de teste de quais nomes ou e-mails existem. Público."""
    check_rate_limit(ip_do_cliente(request))
    termo = (req.nome or "").strip()
    user = db.query(UserDB).filter(UserDB.nome == termo).first()
    if user is None and "@" in termo:
        user = db.query(UserDB).filter(func.lower(UserDB.email) == termo.lower()).first()
    if user:
        if user.email and email_envio.configurado() and email_envio.url_kyndo():
            agora = datetime.now()
            recente = db.query(TokenSenhaDB).filter(
                TokenSenhaDB.user_id == user.id,
                TokenSenhaDB.criado_em > (agora - INTERVALO_ENTRE_LINKS).isoformat()).first()
            # Vários cliques seguidos não viram vários e-mails.
            if not recente:
                token = secrets.token_urlsafe(32)
                db.add(TokenSenhaDB(id=_hash_token(token), user_id=user.id, criado_em=agora.isoformat(),
                                    expira_em=(agora + VALIDADE_LINK).isoformat()))
                db.commit()
                notificacoes.enviar_link_de_redefinicao(user, email_envio.link(f"/?redefinir={token}"))
        else:  # sem e-mail: vira pedido pra um admin trocar a senha
            registrar_pedido_senha(db, user)
            db.commit()
    return {"msg": "Pronto. Se esse usuário tiver e-mail cadastrado, o link para criar uma nova senha chega em "
                   "alguns minutos (confira também o spam). Se não tiver, um administrador recebeu o pedido e vai "
                   "definir uma senha temporária para você."}


# troca a senha usando o token do link do e-mail — público
@router.post("/redefinir-senha")
def redefinir_senha(req: RedefinirSenha, request: Request, db: Session = Depends(get_db_central)):
    check_rate_limit(ip_do_cliente(request))
    registro = db.query(TokenSenhaDB).filter(TokenSenhaDB.id == _hash_token(req.token)).first()
    user = db.query(UserDB).filter(UserDB.id == registro.user_id).first() if registro else None
    if not registro or not user or registro.expira_em < datetime.now().isoformat():
        raise HTTPException(status_code=400, detail='Este link expirou ou já foi usado. Peça um novo em "Esqueci a senha".')
    validar_senha_nova(req.nova_senha)
    definir_senha(user, req.nova_senha)
    user.senha_temporaria = False
    # link é de uso único: apaga todos os tokens e pedidos dessa pessoa
    db.query(TokenSenhaDB).filter(TokenSenhaDB.user_id == user.id).delete()
    db.query(PedidoSenhaDB).filter(PedidoSenhaDB.user_id == user.id).delete()
    db.commit()
    # o log de auditoria é de cada painel: registra em todos os da pessoa
    for painel_id in paineis_da_conta(db, user.id):
        p = sessao_painel(painel_id)
        try:
            _mk_log(p, None, user.nome, user.nome, "senha_redefinida_por_email", alvo_tipo="usuario", alvo_id=user.id)
            p.commit()
        finally:
            p.close()
    notificacoes.avisar_senha_alterada(user)
    return {"msg": "Senha redefinida. Entre com a nova senha."}
