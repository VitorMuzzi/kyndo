"""Painéis e conta: listar os painéis da pessoa, criar um painel novo, mudar
nome/cor do painel aberto e trocar a própria senha sem estar em painel nenhum.

Rotas: GET/POST /paineis, PUT/DELETE /painel, PUT /conta/senha."""
import logging
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from audit import _mk_log
from database import PAINEL_PRINCIPAL, get_db, get_db_central
from membros import painel_da_sessao
from models import MembroPainelDB, PainelDB, PedidoSenhaDB, TokenSenhaDB, UserDB
from paineis import NOME_MAXIMO, criar_painel, excluir_painel
from rbac import is_superadmin
from security import create_access_token, definir_senha, get_conta, get_current_user, validar_senha_nova, verify_password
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
    return [{"id": p.id, "nome": p.nome, "cor": p.cor, "dono": p.dono_id == user.id} for p, _ in linhas]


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
    return {"id": p.id, "nome": p.nome, "cor": p.cor, "dono": True}


class PainelAlterado(BaseModel):
    nome: Optional[str] = None
    cor: Optional[str] = None


# muda nome/cor do painel aberto — só o Superadmin do painel
@router.put("/painel")
def alterar_painel(body: PainelAlterado, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    if not is_superadmin(db, current_user):
        raise HTTPException(status_code=403, detail="Só o Superadmin do painel pode mudar o nome e a cor dele.")
    painel = db.query(PainelDB).filter(PainelDB.id == painel_da_sessao(db)).first()
    if body.nome is not None:
        nome = _nome_valido(body.nome)
        if nome != painel.nome:
            _mk_log(db, None, nome, current_user.nome, "painel_renomeado", alvo_tipo="painel", alvo_id=painel.id,
                    valor_antigo=painel.nome, valor_novo=nome)
            painel.nome = nome
    if body.cor is not None:
        painel.cor = _cor_valida(body.cor)
    db.commit()
    return {"id": painel.id, "nome": painel.nome, "cor": painel.cor}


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


class SenhaDaConta(BaseModel):
    senha_atual: Optional[str] = None
    nova_senha: str


# troca a própria senha fora de painel (ex.: senha temporária de quem ainda não está em painel nenhum)
@router.put("/conta/senha")
def trocar_minha_senha(body: SenhaDaConta, db: Session = Depends(get_db_central), conta: UserDB = Depends(get_conta)):
    validar_senha_nova(body.nova_senha)
    # A temporária acabou de ser digitada no login; fora isso, pede a atual.
    if not conta.senha_temporaria and (not body.senha_atual or not verify_password(body.senha_atual, conta.senha)):
        raise HTTPException(status_code=400, detail="A senha atual está incorreta.")
    definir_senha(conta, body.nova_senha)
    conta.senha_temporaria = False
    db.query(PedidoSenhaDB).filter(PedidoSenhaDB.user_id == conta.id).delete()
    db.query(TokenSenhaDB).filter(TokenSenhaDB.user_id == conta.id).delete()
    db.commit()
    notificacoes.avisar_senha_alterada(conta)
    return {"msg": "senha atualizada", "token": create_access_token(conta)}
