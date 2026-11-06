"""Anexos dos cards: listar, enviar, baixar e excluir (vai pra lixeira).

Rotas /cards/{id}/attachments e /attachments/{id}. Quem não vê a coluna do
card não vê os anexos dele."""
import os
import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from attachment_storage import MAX_UPLOAD_BYTES, pasta_de_anexos
from audit import _mk_log
from database import get_db
import notificacoes
from lixeira import excluir_linha
from models import AttachmentDB, CardDB, UserDB
from rbac import get_user_permissions, get_visible_column_ids
from security import get_current_user

router = APIRouter()


def _assert_card_visible(db, current_user, db_card):
    """Mesma trava do routers/cards.py: card numa coluna que a pessoa não vê
    não existe pra ela (responde 404)."""
    visible = get_visible_column_ids(db, current_user.id)
    if visible is not None and db_card.status not in visible:
        raise HTTPException(status_code=404, detail="Card não encontrado")


# JSON do anexo (sem o nome interno do arquivo no disco)
def _serialize(a: AttachmentDB):
    return {
        "id": a.id, "card_id": a.card_id, "nome_original": a.nome_original,
        "content_type": a.content_type, "tamanho": a.tamanho,
        "enviado_por": a.enviado_por, "enviado_em": a.enviado_em,
    }


# lista anexos do card — qualquer logado que veja o card
@router.get("/cards/{card_id}/attachments")
def list_attachments(card_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)
    rows = db.query(AttachmentDB).filter(AttachmentDB.card_id == card_id).order_by(AttachmentDB.enviado_em.asc()).all()
    return [_serialize(a) for a in rows]


# envia anexo pro card — qualquer logado que veja o card
@router.post("/cards/{card_id}/attachments")
async def upload_attachment(card_id: str, file: UploadFile = File(...), db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)

    pasta = pasta_de_anexos(db.info.get("painel_id"))
    os.makedirs(pasta, exist_ok=True)
    # O nome no disco nunca é o que o cliente mandou: evita path traversal e
    # colisão. Só a extensão é mantida (cortada, caso venha algo absurdo tipo
    # uma "extensão" de 300 caracteres).
    ext = os.path.splitext(file.filename or "")[1]
    if not re.fullmatch(r"\.[A-Za-z0-9]{1,10}", ext):
        ext = ""  # extensão estranha ("a:b", espaço, ponto solto...) não vai pro disco
    nome_arquivo = f"{uuid.uuid4().hex}{ext}"
    dest_path = os.path.join(pasta, nome_arquivo)

    # grava em pedaços de 1MB e corta se passar do limite
    size = 0
    try:
        with open(dest_path, "wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail=f"Arquivo maior que {MAX_UPLOAD_BYTES // (1024 * 1024)}MB")
                out.write(chunk)
    except HTTPException:  # estourou o tamanho: apaga o pedaço já gravado
        if os.path.exists(dest_path):
            os.remove(dest_path)
        raise

    now_iso = datetime.now().isoformat()
    nova = AttachmentDB(
        id=f"anexo-{uuid.uuid4().hex[:10]}", card_id=card_id,
        nome_original=file.filename or nome_arquivo, nome_arquivo=nome_arquivo,
        content_type=file.content_type, tamanho=size,
        enviado_por=current_user.nome, enviado_em=now_iso,
    )
    db.add(nova)
    _mk_log(db, card_id, db_card.titulo, current_user.nome, "anexo_adicionado", detalhe=nova.nome_original,
            reversao={"anexo_id": nova.id})
    db.commit()
    db.refresh(nova)
    notificacoes.anexo_adicionado(db, db_card, current_user, nova.nome_original)
    return _serialize(nova)


# baixa o arquivo — qualquer logado que veja o card do anexo
@router.get("/attachments/{attachment_id}/download")
def download_attachment(attachment_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    a = db.query(AttachmentDB).filter(AttachmentDB.id == attachment_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Anexo não encontrado")
    db_card = db.query(CardDB).filter(CardDB.id == a.card_id).first()
    # Anexo sem card é órfão: não há como provar que quem pede tem acesso, então
    # não se entrega. Antes isso caía num `if db_card:` que simplesmente pulava a
    # checagem e liberava o arquivo pra qualquer usuário autenticado.
    if not db_card:
        raise HTTPException(status_code=404, detail="Anexo não encontrado")
    _assert_card_visible(db, current_user, db_card)
    path = os.path.join(pasta_de_anexos(db.info.get("painel_id")), a.nome_arquivo)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Arquivo não encontrado no servidor")
    # Sempre como download genérico: o tipo que veio do upload é do cliente, e
    # um HTML/SVG servido com o tipo dele rodaria script no endereço do Kyndo.
    return FileResponse(path, media_type="application/octet-stream", filename=a.nome_original)


# exclui anexo (vai pra lixeira) — quem enviou ou quem tem editar_card
@router.delete("/attachments/{attachment_id}")
def delete_attachment(attachment_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    a = db.query(AttachmentDB).filter(AttachmentDB.id == attachment_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Anexo não encontrado")
    db_card = db.query(CardDB).filter(CardDB.id == a.card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Anexo não encontrado")
    _assert_card_visible(db, current_user, db_card)
    perms = get_user_permissions(db, current_user.id)
    # dono comparado pelo nome (enviado_por guarda o nome, não o id)
    if a.enviado_por != current_user.nome and "editar_card" not in perms:
        raise HTTPException(status_code=403, detail="Sem permissão para excluir este anexo")

    # O arquivo fica no disco até a lixeira expirar; sem a linha em
    # AttachmentDB o download já não o encontra.
    nome = a.nome_original
    lixeira_id = excluir_linha(db, "anexo", a, current_user.nome)
    _mk_log(db, db_card.id, db_card.titulo, current_user.nome, "anexo_removido", detalhe=nome,
            lixeira_id=lixeira_id, reversao={"lixeira_id": lixeira_id})
    db.commit()
    return {"ok": True}
