"""Painéis e conta: listar os painéis da pessoa, criar um painel novo, mudar
nome/cor/prefixo dos códigos do painel aberto, passar a posse dele, sair dele e trocar a própria
senha sem estar em painel nenhum.

Rotas: GET/POST /paineis, PUT/DELETE /painel, POST /painel/posse,
POST /painel/sair, PUT /conta/senha."""
import logging
import re
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from audit import _mk_log
from codigos import validar_prefixo
from database import PAINEL_PRINCIPAL, get_db, get_db_central
from lixeira import excluir_usuario
from membros import membro, membros_q, painel_da_sessao
from models import MembroPainelDB, PainelDB, PedidoSenhaDB, TimeEntryDB, RoleDB, TokenSenhaDB, UserDB, UserRoleDB
from paineis import CARGO_SUPERADMIN, NOME_MAXIMO, criar_painel, excluir_painel
from rbac import is_superadmin
from security import (conferir_senha_atual, create_access_token, definir_senha, get_conta, get_current_user,
                      validar_senha_nova)
import notificacoes

router = APIRouter()
logger = logging.getLogger(__name__)

_COR = re.compile(r"^#[0-9a-fA-F]{6}$")


def paineis_de(db, user):
    """Painéis em que a pessoa participa, na ordem em que entrou."""
    linhas = (db.query(PainelDB, MembroPainelDB.entrou_em)
              .join(MembroPainelDB, MembroPainelDB.painel_id == PainelDB.id)
              .filter(MembroPainelDB.user_id == user.id)
              .order_by(MembroPainelDB.entrou_em, PainelDB.nome).all())
    return [{"id": p.id, "nome": p.nome, "cor": p.cor, "prefixo": p.prefixo, "dono": p.dono_id == user.id}
            for p, _ in linhas]


def _nome_valido(nome):
    nome = (nome or "").strip()
    if not nome:
        raise HTTPException(status_code=400, detail="Dê um nome ao painel.")
    if len(nome) > NOME_MAXIMO:
        raise HTTPException(status_code=400, detail=f"O nome do painel pode ter no máximo {NOME_MAXIMO} caracteres.")
    return nome


def _cor_valida(cor):
    if cor is None:
        return None
    if not _COR.match(cor):
        raise HTTPException(status_code=400, detail="Cor inválida.")
    return cor.lower()


# os painéis de quem está logado — qualquer conta
@router.get("/paineis")
def meus_paineis(db: Session = Depends(get_db_central), conta: UserDB = Depends(get_conta)):
    return paineis_de(db, conta)


class PainelNovo(BaseModel):
    nome: str
    cor: Optional[str] = None


# cria um painel novo (quem cria vira dono e Superadmin dele) — qualquer conta
@router.post("/paineis")
def novo_painel(body: PainelNovo, db: Session = Depends(get_db_central), conta: UserDB = Depends(get_conta)):
    nome = _nome_valido(body.nome)
    painel_id = criar_painel(nome, conta.id, cor=_cor_valida(body.cor) or "#10b981")
    p = db.query(PainelDB).filter(PainelDB.id == painel_id).first()
    return {"id": p.id, "nome": p.nome, "cor": p.cor, "prefixo": p.prefixo, "dono": True}


class PainelAlterado(BaseModel):
    nome: Optional[str] = None
    cor: Optional[str] = None
    prefixo: Optional[str] = None


# muda nome, cor e prefixo dos códigos (PRI-42) do painel aberto — só o
# Superadmin do painel. Trocar o prefixo muda o código de todos os cards; PR
# já ligada continua ligada (a ligação é pelo card, não pelo texto).
@router.put("/painel")
def alterar_painel(body: PainelAlterado, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    if not is_superadmin(db, current_user):
        raise HTTPException(status_code=403, detail="Só o Superadmin do painel pode mudar o nome, a cor e o prefixo dele.")
    painel = db.query(PainelDB).filter(PainelDB.id == painel_da_sessao(db)).first()
    if body.nome is not None:
        nome = _nome_valido(body.nome)
        if nome != painel.nome:
            _mk_log(db, None, nome, current_user.nome, "painel_renomeado", alvo_tipo="painel", alvo_id=painel.id,
                    valor_antigo=painel.nome, valor_novo=nome)
            painel.nome = nome
    if body.cor is not None:
        painel.cor = _cor_valida(body.cor)
    if body.prefixo is not None:
        prefixo = validar_prefixo(db, body.prefixo, painel.id)
        if prefixo != painel.prefixo:
            _mk_log(db, None, painel.nome, current_user.nome, "painel_prefixo_alterado", alvo_tipo="painel",
                    alvo_id=painel.id, valor_antigo=painel.prefixo, valor_novo=prefixo)
            painel.prefixo = prefixo
    db.commit()
    return {"id": painel.id, "nome": painel.nome, "cor": painel.cor, "prefixo": painel.prefixo}


PALAVRA_PARA_EXCLUIR = "DELETAR"


class ExclusaoDoPainel(BaseModel):
    confirmacao: str = ""


# exclui o painel aberto — só o dono, escrevendo DELETAR (a tela ainda pede
# duas confirmações antes de mandar)
@router.delete("/painel")
def apagar_painel(body: ExclusaoDoPainel, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    painel_id = painel_da_sessao(db)
    painel = db.query(PainelDB).filter(PainelDB.id == painel_id).first()
    if painel.dono_id != current_user.id:
        raise HTTPException(status_code=403, detail="Só o dono do painel pode excluí-lo.")
    # O principal é o quadro que veio da 2.0 (e o que a instalação nova cria):
    # tem o histórico da empresa e os anexos na pasta raiz.
    if painel_id == PAINEL_PRINCIPAL:
        raise HTTPException(status_code=400, detail="O painel principal não pode ser excluído.")
    if (body.confirmacao or "").strip() != PALAVRA_PARA_EXCLUIR:
        raise HTTPException(status_code=400, detail=f"Para excluir, escreva {PALAVRA_PARA_EXCLUIR} na caixa de confirmação.")
    logger.warning("Painel %s (%s) excluído por %s", painel_id, painel.nome, current_user.nome)
    db.close()  # solta a conexão deste painel antes de mover o arquivo
    excluir_painel(painel_id)
    return {"msg": "excluído"}


class NovaPosse(BaseModel):
    user_id: str
    senha: str = ""


# o dono passa o painel aberto para outra pessoa dele. Pede a senha (sessão
# esquecida aberta não basta para entregar o painel). Quem recebe ganha o
# cargo Superadmin; quem passou continua no painel com os cargos que tinha.
@router.post("/painel/posse")
def passar_posse(body: NovaPosse, request: Request, db: Session = Depends(get_db),
                 current_user: UserDB = Depends(get_current_user)):
    painel = db.query(PainelDB).filter(PainelDB.id == painel_da_sessao(db)).first()
    if painel.dono_id != current_user.id:
        raise HTTPException(status_code=403, detail="Só o dono do painel pode passar a posse.")
    novo = membro(db, body.user_id)
    if novo is None:
        raise HTTPException(status_code=404, detail="Essa pessoa não participa deste painel.")
    if novo.id == current_user.id:
        raise HTTPException(status_code=400, detail="Você já é o dono deste painel.")
    conferir_senha_atual(request, current_user, body.senha, "Senha incorreta.")  # com a trava de tentativas do login
    cargo = db.query(RoleDB).filter(RoleDB.protegido == True).first()  # noqa: E712
    cargo_id = cargo.id if cargo else CARGO_SUPERADMIN
    if not db.query(UserRoleDB).filter(UserRoleDB.user_id == novo.id, UserRoleDB.role_id == cargo_id).first():
        db.add(UserRoleDB(user_id=novo.id, role_id=cargo_id))
    painel.dono_id = novo.id
    _mk_log(db, None, None, current_user.nome, "posse_transferida", alvo_tipo="painel", alvo_id=painel.id,
            valor_antigo=current_user.nome, valor_novo=novo.nome)
    notificacoes.registrar(db, novo, "painel", f"{current_user.nome} passou para você a posse do painel {painel.nome}",
                           ["Agora você é o dono do painel e tem o cargo Superadmin dele."], ator=current_user)
    db.commit()
    logger.info("Posse do painel %s passada de %s para %s", painel.id, current_user.nome, novo.nome)
    return {"id": painel.id, "dono_id": painel.dono_id, "dono": novo.nome}


# a própria pessoa sai do painel aberto. Vai para a lixeira como "tirar do
# painel" (quem administra traz de volta pelo log em 30 dias); a conta continua.
@router.post("/painel/sair")
def sair_do_painel(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    painel = db.query(PainelDB).filter(PainelDB.id == painel_da_sessao(db)).first()
    if painel.dono_id == current_user.id:
        raise HTTPException(status_code=400, detail="Você é o dono deste painel: passe a posse para outra pessoa antes de sair.")
    if is_superadmin(db, current_user) and sum(1 for u in membros_q(db).all() if is_superadmin(db, u)) <= 1:
        raise HTTPException(status_code=400, detail="Você é o único Superadmin deste painel: dê o cargo a outra pessoa antes de sair.")
    # cronômetro ligado aqui não fica rodando num painel que a pessoa nem enxerga mais
    from routers.tempo import parar_ou_desligar  # import tardio: tempo importa muita coisa
    for entry in db.query(TimeEntryDB).filter(TimeEntryDB.user_id == current_user.id, TimeEntryDB.fim == None).all():  # noqa: E711
        parar_ou_desligar(db, entry, datetime.now())
    lixeira_id = excluir_usuario(db, current_user, current_user.nome)
    _mk_log(db, None, None, current_user.nome, "usuario_saiu", alvo_tipo="usuario", alvo_id=current_user.id,
            lixeira_id=lixeira_id, reversao={"lixeira_id": lixeira_id})
    db.commit()
    return {"msg": "saiu", "paineis": paineis_de(db, current_user)}


class SenhaDaConta(BaseModel):
    senha_atual: Optional[str] = None
    nova_senha: str


# troca a própria senha fora de painel (ex.: senha temporária de quem ainda não está em painel nenhum)
@router.put("/conta/senha")
def trocar_minha_senha(body: SenhaDaConta, request: Request, db: Session = Depends(get_db_central),
                       conta: UserDB = Depends(get_conta)):
    validar_senha_nova(body.nova_senha)
    # A temporária acabou de ser digitada no login; fora isso, pede a atual
    # (com a trava de tentativas do login).
    if not conta.senha_temporaria:
        conferir_senha_atual(request, conta, body.senha_atual)
    definir_senha(conta, body.nova_senha)
    conta.senha_temporaria = False
    db.query(PedidoSenhaDB).filter(PedidoSenhaDB.user_id == conta.id).delete()
    db.query(TokenSenhaDB).filter(TokenSenhaDB.user_id == conta.id).delete()
    db.commit()
    notificacoes.avisar_senha_alterada(conta)
    return {"msg": "senha atualizada", "token": create_access_token(conta)}
