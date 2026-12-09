"""Administração do site: só quem tem users.role == "superadmin" (a conta admin).

Fora de qualquer painel (sem X-Painel): vê todos os painéis e todas as contas,
passa a posse de um painel para qualquer conta (ex.: o dono saiu da empresa),
cria conta sem precisar estar num painel e define senha temporária.
Os backups têm rotas próprias (routers/backups.py), na mesma tela.

Rotas: GET /site/paineis, POST /site/paineis/{id}/posse,
GET/POST /site/contas, PUT /site/contas/{id}/senha."""
import logging
import os
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

import notificacoes
from audit import _mk_log
from database import caminho_do_painel, get_db_central, sessao_painel
from membros import eh_membro, entrar
from models import (AuditLogDB, CardDB, LixeiraDB, MembroPainelDB, PainelDB, PedidoSenhaDB, RoleDB, TokenSenhaDB,
                    UserDB)
from paineis import CARGO_SUPERADMIN
from renomear import TAMANHO_MAXIMO
from security import definir_senha, eh_admin_do_site, get_conta, get_password_hash, validar_senha_nova

router = APIRouter(prefix="/site")
logger = logging.getLogger(__name__)


def admin_do_site(conta: UserDB = Depends(get_conta)):
    """Dependência: 403 para quem não é da administração do site."""
    if not eh_admin_do_site(conta):
        raise HTTPException(status_code=403, detail="Só a administração do site.")
    return conta


def _resumo_do_painel(painel_id):
    """Cards, tamanho do banco e última alteração registrada no log (abre o banco do painel)."""
    caminho = caminho_do_painel(painel_id)
    if not os.path.exists(caminho):
        return {"cards": None, "tamanho": None, "ultima_atividade": None}
    db = sessao_painel(painel_id)
    try:
        return {
            "cards": db.query(func.count(CardDB.id)).scalar() or 0,
            "tamanho": os.path.getsize(caminho),
            "ultima_atividade": db.query(func.max(AuditLogDB.data)).scalar(),
        }
    finally:
        db.close()


# todos os painéis, com dono, quantas pessoas e o tamanho de cada um
@router.get("/paineis")
def listar_paineis(db: Session = Depends(get_db_central), _admin: UserDB = Depends(admin_do_site)):
    nomes = {u.id: u.nome for u in db.query(UserDB.id, UserDB.nome).all()}
    pessoas = dict(db.query(MembroPainelDB.painel_id, func.count(MembroPainelDB.user_id))
                   .group_by(MembroPainelDB.painel_id).all())
    resultado = []
    for p in db.query(PainelDB).order_by(PainelDB.criado_em).all():
        resultado.append({
            "id": p.id, "nome": p.nome, "cor": p.cor, "criado_em": p.criado_em,
            "dono_id": p.dono_id, "dono": nomes.get(p.dono_id),
            "pessoas": pessoas.get(p.id, 0),
            **_resumo_do_painel(p.id),
        })
    return resultado


class NovaPosse(BaseModel):
    user_id: str


# passa a posse de qualquer painel para qualquer conta. Quem recebe entra no
# painel (se ainda não estava) com o cargo Superadmin; o dono antigo continua.
@router.post("/paineis/{painel_id}/posse")
def passar_posse(painel_id: str, body: NovaPosse, central: Session = Depends(get_db_central),
                 admin: UserDB = Depends(admin_do_site)):
    painel = central.query(PainelDB).filter(PainelDB.id == painel_id).first()
    if painel is None or not os.path.exists(caminho_do_painel(painel_id)):
        raise HTTPException(status_code=404, detail="Painel não encontrado.")
    novo = central.query(UserDB).filter(UserDB.id == body.user_id).first()
    if novo is None:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    if painel.dono_id == novo.id:
        raise HTTPException(status_code=400, detail=f"{novo.nome} já é o dono deste painel.")
    antigo = central.query(UserDB).filter(UserDB.id == painel.dono_id).first()
    db = sessao_painel(painel_id)
    try:
        painel_aqui = db.query(PainelDB).filter(PainelDB.id == painel_id).first()
        cargo = db.query(RoleDB).filter(RoleDB.protegido == True).first()  # noqa: E712
        cargo_id = cargo.id if cargo else CARGO_SUPERADMIN
        entrou = not eh_membro(db, novo.id)
        entrar(db, novo.id, cargos=[cargo_id])  # idempotente: só acrescenta o que falta
        painel_aqui.dono_id = novo.id
        _mk_log(db, None, None, admin.nome, "posse_transferida", alvo_tipo="painel", alvo_id=painel_id,
                valor_antigo=antigo.nome if antigo else None, valor_novo=novo.nome,
                detalhe="pela administração do site" + (f"; {novo.nome} entrou no painel" if entrou else ""))
        notificacoes.registrar(db, novo, "painel", f"Você agora é o dono do painel {painel_aqui.nome}",
                               ["A administração do site passou a posse do painel para você, com o cargo Superadmin."],
                               ator=admin)
        db.commit()
    finally:
        db.close()
    logger.warning("Posse do painel %s passada para %s pela administração do site (%s)", painel_id, novo.nome, admin.nome)
    return {"id": painel_id, "dono_id": novo.id, "dono": novo.nome, "entrou": entrou}


# todas as contas, com os painéis de cada uma
@router.get("/contas")
def listar_contas(db: Session = Depends(get_db_central), _admin: UserDB = Depends(admin_do_site)):
    paineis = {p.id: p for p in db.query(PainelDB).all()}
    por_conta = {}
    for m in db.query(MembroPainelDB).order_by(MembroPainelDB.entrou_em).all():
        p = paineis.get(m.painel_id)
        if p:
            por_conta.setdefault(m.user_id, []).append({"id": p.id, "nome": p.nome, "cor": p.cor})
    pedidos = {uid for (uid,) in db.query(PedidoSenhaDB.user_id).all()}
    contas = []
    for u in db.query(UserDB).order_by(func.lower(UserDB.nome)).all():
        meus = por_conta.get(u.id, [])
        contas.append({
            "id": u.id, "nome": u.nome, "email": u.email, "admin_site": eh_admin_do_site(u),
            "senha_temporaria": bool(u.senha_temporaria), "pediu_senha": u.id in pedidos,
            "paineis": [{**p, "dono": paineis[p["id"]].dono_id == u.id} for p in meus],
        })
    return contas


def _nome_livre(central, nome):
    """Mesma regra do renomear (renomear.validar_nome), mas olhando a lixeira de todos os painéis."""
    nome = (nome or "").strip()
    if not nome:
        raise HTTPException(status_code=400, detail="O nome não pode ficar vazio.")
    if len(nome) > TAMANHO_MAXIMO:
        raise HTTPException(status_code=400, detail=f"O nome pode ter no máximo {TAMANHO_MAXIMO} caracteres.")
    if central.query(UserDB).filter(UserDB.nome == nome).first():
        raise HTTPException(status_code=400, detail=f'Já existe um usuário chamado "{nome}".')
    for (painel_id,) in central.query(PainelDB.id).all():
        if not os.path.exists(caminho_do_painel(painel_id)):
            continue
        db = sessao_painel(painel_id)
        try:
            if db.query(LixeiraDB).filter(LixeiraDB.tipo == "usuario", LixeiraDB.titulo == nome).first():
                raise HTTPException(status_code=400, detail=f'Há um usuário excluído chamado "{nome}" na lixeira de um painel — escolha outro nome.')
        finally:
            db.close()
    return nome


class ContaNova(BaseModel):
    nome: str
    senha: str
    email: str = ""


# cria uma conta sem painel nenhum: depois, quem administra um painel traz a
# pessoa com "Adicionar quem já tem conta". A senha nasce temporária.
@router.post("/contas")
def criar_conta(body: ContaNova, db: Session = Depends(get_db_central), admin: UserDB = Depends(admin_do_site)):
    nome = _nome_livre(db, body.nome)
    validar_senha_nova(body.senha)
    from routers.emails import validar_email  # normaliza e confere se o e-mail é único
    email = validar_email(db, body.email)
    conta = UserDB(id=str(uuid.uuid4()), nome=nome, senha=get_password_hash(body.senha), role="user",
                   senha_temporaria=True, email=email)
    db.add(conta)
    db.commit()
    logger.info("Conta %s criada pela administração do site (%s)", nome, admin.nome)
    return {"id": conta.id, "nome": conta.nome}


class SenhaTemporaria(BaseModel):
    nova_senha: str


# define uma senha temporária (a pessoa troca no próximo login) e derruba as
# sessões abertas dela. A própria senha se troca em Minha conta.
@router.put("/contas/{user_id}/senha")
def definir_senha_temporaria(user_id: str, body: SenhaTemporaria, db: Session = Depends(get_db_central),
                             admin: UserDB = Depends(admin_do_site)):
    conta = db.query(UserDB).filter(UserDB.id == user_id).first()
    if conta is None:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    if conta.id == admin.id:
        raise HTTPException(status_code=400, detail="Para trocar a sua própria senha, use Minha conta.")
    validar_senha_nova(body.nova_senha)
    definir_senha(conta, body.nova_senha)
    conta.senha_temporaria = True
    db.query(PedidoSenhaDB).filter(PedidoSenhaDB.user_id == conta.id).delete()
    db.query(TokenSenhaDB).filter(TokenSenhaDB.user_id == conta.id).delete()
    db.commit()
    logger.info("Senha temporária de %s definida pela administração do site (%s) em %s", conta.nome, admin.nome,
                datetime.now().isoformat(timespec="seconds"))
    notificacoes.avisar_senha_alterada(conta, por_outra_pessoa=True)
    return {"msg": "senha definida"}
