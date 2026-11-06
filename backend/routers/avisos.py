"""Sininho: os avisos de cada pessoa dentro do Kyndo.

Dois estados por aviso:
- vista: já apareceu com o sino aberto — sai do número vermelho do sino;
- lida: a pessoa clicou nele, abriu o card dele ou "marcou todas" — sai o destaque.
Ler também conta como ver.

Rotas: GET /notificacoes, POST /notificacoes/vistas (abriu o sino) e
POST /notificacoes/lidas (umas, as de um card ou todas). Quem cria os
avisos é notificacoes.py.

O sininho é um só pra todos os painéis: os avisos ficam no banco central com
o painel de onde vieram, e a lista diz o nome e a cor do painel de cada um."""
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db, sessao_painel
from membros import eh_membro, painel_da_sessao
from models import CardDB, NotificacaoDB, PainelDB, UserDB
from rbac import get_visible_column_ids
from security import get_current_user

router = APIRouter()

GUARDAR_POR = timedelta(days=90)  # aviso mais velho que isso some sozinho


# avisos da pessoa ainda não vistos — o número do sino (vai na sincronização da tela)
def novas(db, user):
    return db.query(NotificacaoDB).filter(NotificacaoDB.user_id == user.id, NotificacaoDB.vista == False).count()  # noqa: E712


# avisos ainda destacados (não lidos)
def nao_lidas(db, user):
    return db.query(NotificacaoDB).filter(NotificacaoDB.user_id == user.id, NotificacaoDB.lida == False).count()  # noqa: E712


# {painel_id: avisos não lidos} — a bolinha de cada painel na barra da esquerda
def nao_lidas_por_painel(db, user):
    from sqlalchemy import func
    linhas = (db.query(NotificacaoDB.painel_id, func.count()).filter(NotificacaoDB.user_id == user.id, NotificacaoDB.lida == False)  # noqa: E712
              .group_by(NotificacaoDB.painel_id).all())
    return {pid: n for pid, n in linhas if pid}


# os dois contadores juntos, pra tela atualizar depois de cada ação
def _contadores(db, user):
    return {"novas": novas(db, user), "nao_lidas": nao_lidas(db, user)}


# lista os avisos da pessoa, mais novos primeiro — só os dela
@router.get("/notificacoes")
def listar(limite: int = 60, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    # faxina: o que passou do prazo sai antes de listar
    corte = (datetime.now() - GUARDAR_POR).isoformat()
    db.query(NotificacaoDB).filter(NotificacaoDB.user_id == current_user.id, NotificacaoDB.criado_em < corte).delete()
    db.commit()

    itens = (db.query(NotificacaoDB).filter(NotificacaoDB.user_id == current_user.id)
             .order_by(NotificacaoDB.criado_em.desc()).limit(max(1, min(limite, 200))).all())
    # Card que a pessoa deixou de ver (mudou de coluna, cargo mudou, saiu do
    # painel) ou que foi apagado: o aviso fica, mas sem o link pra abrir.
    aqui = painel_da_sessao(db)
    abriveis = set()
    for pid in {n.painel_id or aqui for n in itens if n.card_id}:
        ids = {n.card_id for n in itens if n.card_id and (n.painel_id or aqui) == pid}
        outro = db if pid == aqui else sessao_painel(pid)
        try:
            if pid != aqui and not eh_membro(outro, current_user.id):
                continue
            visiveis = get_visible_column_ids(outro, current_user.id)
            for cid, status in outro.query(CardDB.id, CardDB.status).filter(CardDB.id.in_(ids)).all():
                if visiveis is None or status in visiveis:
                    abriveis.add((pid, cid))
        except Exception:  # noqa: BLE001 — painel apagado: os avisos dele ficam sem link
            continue
        finally:
            if outro is not db:
                outro.close()
    paineis = {p.id: p for p in db.query(PainelDB).all()}
    return {
        "itens": [{
            "id": n.id, "tipo": n.tipo, "titulo": n.titulo, "texto": n.texto, "ator": n.ator,
            "criado_em": n.criado_em, "vista": bool(n.vista), "lida": bool(n.lida), "destino": n.destino,
            "card_id": n.card_id if n.card_id and ((n.painel_id or aqui), n.card_id) in abriveis else None,
            "painel_id": n.painel_id or aqui,
            "painel_nome": paineis[n.painel_id].nome if n.painel_id in paineis else None,
            "painel_cor": paineis[n.painel_id].cor if n.painel_id in paineis else None,
        } for n in itens],
        **_contadores(db, current_user),
    }


# abriu o sino: tudo que estava lá foi visto (zera o número; o destaque continua)
@router.post("/notificacoes/vistas")
def marcar_vistas(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    (db.query(NotificacaoDB).filter(NotificacaoDB.user_id == current_user.id, NotificacaoDB.vista == False)  # noqa: E712
     .update({"vista": True}, synchronize_session=False))
    db.commit()
    return _contadores(db, current_user)


# corpo do marcar como lidas: ids, os de um card, ou nada = todas
class MarcarLidas(BaseModel):
    ids: Optional[List[str]] = Field(None, max_length=500)
    card_id: Optional[str] = Field(None, max_length=100)


# marca avisos como lidos (e vistos) — só os da própria pessoa
@router.post("/notificacoes/lidas")
def marcar_lidas(body: MarcarLidas, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    q = db.query(NotificacaoDB).filter(NotificacaoDB.user_id == current_user.id)
    if body.ids is not None:
        q = q.filter(NotificacaoDB.id.in_(body.ids))
    if body.card_id is not None:
        # abriu o card: os avisos dele (deste painel) estão lidos
        q = q.filter(NotificacaoDB.card_id == body.card_id, NotificacaoDB.painel_id == painel_da_sessao(db))
    q.filter((NotificacaoDB.lida == False) | (NotificacaoDB.vista == False)).update(  # noqa: E712
        {"lida": True, "vista": True}, synchronize_session=False)
    db.commit()
    return _contadores(db, current_user)
