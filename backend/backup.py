"""Backup dos dados do Kyndo.

Uma vez por dia (e quando a administração do site pede) o servidor gera
backups/kyndo-AAAA-MM-DD.zip com o banco central (kyndo.db) e o banco de cada
painel (paineis/<id>.db). A cópia usa a API de backup do próprio SQLite, então
sai inteira mesmo com gente mexendo no Kyndo na hora.

Os anexos (uploads/) não entram no zip: arquivo grande copiado todo dia
encheria o disco. Eles vão para backups/anexos/, um espelho que só ganha
arquivos (anexo tem nome único gerado pelo servidor e nunca muda; o que sai
da lixeira continua no espelho).

Zips com mais de KYNDO_BACKUP_DIAS dias (padrão 14) são apagados. A pasta muda
com KYNDO_BACKUP no .env: o ideal é apontar para outro disco ou pasta de rede.

Para restaurar: parar o Kyndo, extrair o zip por cima de backend/dados/ (e
copiar backups/anexos/ para uploads/, se precisar) e subir de novo."""
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from datetime import date, datetime, timedelta

from attachment_storage import UPLOAD_DIR
from database import CENTRAL_PATH, PAINEIS_DIR

log = logging.getLogger("kyndo.backup")

_AQUI = os.path.dirname(os.path.abspath(__file__))
BACKUP_DIR = os.getenv("KYNDO_BACKUP") or os.path.join(_AQUI, "backups")
PASTA_ANEXOS = "anexos"  # espelho dos uploads, dentro de BACKUP_DIR


def _dias_guardados() -> int:
    try:
        return max(1, int(os.getenv("KYNDO_BACKUP_DIAS", "14")))
    except ValueError:
        return 14


MANTER_DIAS = _dias_guardados()

# kyndo-2026-12-09.zip (o do dia) ou kyndo-2026-12-09-153012.zip (pedido na hora)
_NOME = re.compile(r"^kyndo-(\d{4}-\d{2}-\d{2})(?:-(\d{6}))?\.zip$")
_trava = threading.Lock()  # um backup por vez (o automático e o do botão não se atropelam)


def nome_valido(nome) -> bool:
    return isinstance(nome, str) and bool(_NOME.match(nome))


def caminho_do_backup(nome: str) -> str:
    if not nome_valido(nome):
        raise ValueError(f"nome de backup inválido: {nome!r}")
    return os.path.join(BACKUP_DIR, nome)


def _bancos():
    """(caminho no disco, caminho dentro do zip) de cada banco que existe."""
    lista = []
    if os.path.exists(CENTRAL_PATH):
        lista.append((CENTRAL_PATH, "kyndo.db"))
    if os.path.isdir(PAINEIS_DIR):
        for arquivo in sorted(os.listdir(PAINEIS_DIR)):
            if arquivo.endswith(".db"):
                lista.append((os.path.join(PAINEIS_DIR, arquivo), f"paineis/{arquivo}"))
    return lista


def _copiar_banco(origem: str, destino: str):
    """Cópia consistente (API de backup do SQLite) e conferência rápida da cópia."""
    fonte = sqlite3.connect(origem)
    try:
        alvo = sqlite3.connect(destino)
        try:
            fonte.backup(alvo)
            resultado = alvo.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            alvo.close()
    finally:
        fonte.close()
    if resultado != "ok":
        raise RuntimeError(f"cópia de {os.path.basename(origem)} saiu com problema: {resultado}")


def espelhar_anexos() -> int:
    """Copia para backups/anexos/ os anexos que ainda não estão lá. Devolve quantos copiou."""
    if not os.path.isdir(UPLOAD_DIR):
        return 0
    destino_raiz = os.path.join(BACKUP_DIR, PASTA_ANEXOS)
    destino_abs = os.path.abspath(destino_raiz)
    copiados = 0
    for pasta, subpastas, arquivos in os.walk(UPLOAD_DIR):
        # se alguém apontar o backup para dentro de uploads/, não copia o espelho nele mesmo
        subpastas[:] = [s for s in subpastas if os.path.abspath(os.path.join(pasta, s)) != destino_abs]
        relativo = os.path.relpath(pasta, UPLOAD_DIR)
        for arquivo in arquivos:
            origem = os.path.join(pasta, arquivo)
            destino = os.path.normpath(os.path.join(destino_raiz, relativo, arquivo))
            if os.path.exists(destino) and os.path.getsize(destino) == os.path.getsize(origem):
                continue
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            shutil.copy2(origem, destino)
            copiados += 1
    return copiados


def _data_do_nome(nome: str):
    m = _NOME.match(nome)
    return date.fromisoformat(m.group(1)) if m else None


def apagar_antigos(hoje=None, manter_dias=None) -> list:
    """Apaga os zips com mais de `manter_dias` dias. Devolve os nomes apagados."""
    hoje = hoje or date.today()
    limite = hoje - timedelta(days=(manter_dias or MANTER_DIAS) - 1)
    apagados = []
    if not os.path.isdir(BACKUP_DIR):
        return apagados
    for nome in os.listdir(BACKUP_DIR):
        dia = _data_do_nome(nome)
        if dia is not None and dia < limite:
            os.remove(os.path.join(BACKUP_DIR, nome))
            apagados.append(nome)
    return sorted(apagados)


def fazer_backup(agora=None, automatico=False) -> dict:
    """Gera um zip agora. O automático leva só a data no nome (um por dia);
    o pedido na hora leva também a hora, para não sobrescrever nada."""
    agora = agora or datetime.now()
    nome = f"kyndo-{agora:%Y-%m-%d}.zip" if automatico else f"kyndo-{agora:%Y-%m-%d-%H%M%S}.zip"
    with _trava:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        destino = os.path.join(BACKUP_DIR, nome)
        temporario = destino + ".parcial"
        try:
            with tempfile.TemporaryDirectory(prefix="kyndo-backup-") as pasta_temp:
                copias = []
                for origem, dentro_do_zip in _bancos():
                    copia = os.path.join(pasta_temp, dentro_do_zip.replace("/", "_"))
                    _copiar_banco(origem, copia)
                    copias.append((copia, dentro_do_zip))
                # escreve num arquivo à parte e só troca no fim: zip pela metade nunca fica com o nome certo
                with zipfile.ZipFile(temporario, "w", compression=zipfile.ZIP_DEFLATED) as z:
                    for copia, dentro_do_zip in copias:
                        z.write(copia, dentro_do_zip)
            os.replace(temporario, destino)
        finally:
            if os.path.exists(temporario):
                os.remove(temporario)
        anexos = espelhar_anexos()
        apagados = apagar_antigos(agora.date())
    log.info("Backup %s: %d banco(s), %d anexo(s) novo(s), %d antigo(s) apagado(s)",
             nome, len(copias), anexos, len(apagados))
    return {**_descrever(nome), "bancos": len(copias), "anexos_copiados": anexos, "apagados": apagados}


def _descrever(nome: str) -> dict:
    caminho = os.path.join(BACKUP_DIR, nome)
    m = _NOME.match(nome)
    return {
        "nome": nome,
        "data": datetime.fromtimestamp(os.path.getmtime(caminho)).isoformat(timespec="seconds"),
        "tamanho": os.path.getsize(caminho),
        "automatico": m.group(2) is None,
    }


def listar_backups() -> list:
    """Zips da pasta, do mais novo para o mais antigo."""
    if not os.path.isdir(BACKUP_DIR):
        return []
    nomes = [n for n in os.listdir(BACKUP_DIR) if nome_valido(n)]
    return sorted((_descrever(n) for n in nomes), key=lambda b: (b["data"], b["nome"]), reverse=True)


def backup_do_dia(agora=None):
    """Faz o backup automático de hoje se ainda não existe. Devolve o resultado ou None."""
    agora = agora or datetime.now()
    if os.path.exists(os.path.join(BACKUP_DIR, f"kyndo-{agora:%Y-%m-%d}.zip")):
        return None
    return fazer_backup(agora, automatico=True)


def iniciar_backup_diario(intervalo=600):
    """Confere a cada `intervalo` segundos se o backup de hoje já foi feito
    (a primeira conferência é logo que o servidor sobe)."""
    def laco():
        # thread daemon: morre junto com o servidor
        while True:
            try:
                backup_do_dia()
            except Exception:  # noqa: BLE001
                log.exception("Falha no backup diário")
            time.sleep(intervalo)
    threading.Thread(target=laco, name="kyndo-backup", daemon=True).start()
