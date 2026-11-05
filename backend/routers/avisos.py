"""Sininho: os avisos de cada pessoa dentro do Kyndo.

Dois estados por aviso:
- vista: já apareceu com o sino aberto — sai do número vermelho do sino;
- lida: a pessoa clicou nele, abriu o card dele ou "marcou todas" — sai o destaque.
Ler também conta como ver.

Rotas: GET /notificacoes, POST /notificacoes/vistas (abriu o sino) e
POST /notificacoes/lidas (umas, as de um card ou todas). Quem cria os
avisos é notificacoes.py."""
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from models import CardDB, NotificacaoDB, UserDB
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
    # Card que a pessoa deixou de ver (mudou de coluna, cargo mudou) ou que foi
    # apagado: o aviso fica, mas sem o link pra abrir.
    visiveis = get_visible_column_ids(db, current_user.id)
    ids = {n.card_id for n in itens if n.card_id}
    status = {c.id: c.status for c in db.query(CardDB).filter(CardDB.id.in_(ids)).all()} if ids else {}
    pode_abrir = lambda cid: cid in status and (visiveis is None or status[cid] in visiveis)  # noqa: E731
    return {
        "itens": [{
            "id": n.id, "tipo": n.tipo, "titulo": n.titulo, "texto": n.texto, "ator": n.ator,
            "criado_em": n.criado_em, "vista": bool(n.vista), "lida": bool(n.lida), "destino": n.destino,
            "card_id": n.card_id if n.card_id and pode_abrir(n.card_id) else None,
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
        q = q.filter(NotificacaoDB.card_id == body.card_id)  # abriu o card: os avisos dele estão lidos
    q.filter((NotificacaoDB.lida == False) | (NotificacaoDB.vista == False)).update(  # noqa: E712
        {"lida": True, "vista": True}, synchronize_session=False)
    db.commit()
    return _contadores(db, current_user)
