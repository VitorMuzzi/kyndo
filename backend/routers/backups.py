"""Backups dos dados: só a administração do site (users.role == "superadmin").

O backup diário roda sozinho (backup.iniciar_backup_diario); aqui dá para ver
a lista, gerar um na hora e baixar um zip para guardar em outro lugar.

Rotas: GET/POST /backups, GET /backups/{nome}."""
import os

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

import backup
from models import UserDB
from security import eh_admin_do_site, get_conta

router = APIRouter()


def _admin_do_site(conta: UserDB = Depends(get_conta)):
    if not eh_admin_do_site(conta):
        raise HTTPException(status_code=403, detail="Só a administração do site cuida dos backups.")
    return conta


# lista dos zips, do mais novo para o mais antigo, e onde ficam
@router.get("/backups")
def listar(_conta: UserDB = Depends(_admin_do_site)):
    return {"pasta": os.path.abspath(backup.BACKUP_DIR), "manter_dias": backup.MANTER_DIAS,
            "backups": backup.listar_backups()}


# gera um backup agora (não substitui o automático do dia)
@router.post("/backups")
def gerar(_conta: UserDB = Depends(_admin_do_site)):
    return backup.fazer_backup()


# baixa um zip (tem senhas criptografadas e todos os dados: só o admin do site)
@router.get("/backups/{nome}")
def baixar(nome: str, _conta: UserDB = Depends(_admin_do_site)):
    if not backup.nome_valido(nome):
        raise HTTPException(status_code=404, detail="Backup não encontrado.")
    caminho = backup.caminho_do_backup(nome)
    if not os.path.isfile(caminho):
        raise HTTPException(status_code=404, detail="Backup não encontrado.")
    return FileResponse(caminho, media_type="application/zip", filename=nome)
