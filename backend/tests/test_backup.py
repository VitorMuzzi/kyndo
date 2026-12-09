"""Backup dos dados: zip com os bancos, espelho dos anexos, limpeza dos antigos
e as rotas (só a administração do site)."""
import os
import sqlite3
import zipfile
from datetime import datetime

import pytest

import backup
from tests.conftest import auth


@pytest.fixture
def pasta_backup(tmp_path, monkeypatch):
    """Cada teste com a própria pasta de backup (vazia)."""
    pasta = tmp_path / "backups"
    monkeypatch.setattr(backup, "BACKUP_DIR", str(pasta))
    return pasta


def test_backup_tem_o_central_e_cada_painel(client, admin_token, pasta_backup):
    # garante que o painel principal existe e tem alguma coisa gravada
    assert client.get("/columns", headers=auth(admin_token)).status_code == 200
    r = backup.fazer_backup(datetime(2026, 12, 9, 15, 30, 12))
    assert r["nome"] == "kyndo-2026-12-09-153012.zip"
    assert r["automatico"] is False
    with zipfile.ZipFile(pasta_backup / r["nome"]) as z:
        nomes = set(z.namelist())
        assert "kyndo.db" in nomes
        assert "paineis/principal.db" in nomes
        # o banco copiado abre e tem as contas
        z.extract("kyndo.db", pasta_backup / "extraido")
    conn = sqlite3.connect(pasta_backup / "extraido" / "kyndo.db")
    try:
        assert conn.execute("SELECT count(*) FROM users WHERE nome = 'admin'").fetchone()[0] == 1
    finally:
        conn.close()
    # nenhum arquivo pela metade sobra na pasta
    assert not [n for n in os.listdir(pasta_backup) if n.endswith(".parcial")]


def test_backup_do_dia_so_uma_vez(pasta_backup):
    agora = datetime(2026, 12, 9, 3, 0)
    primeiro = backup.backup_do_dia(agora)
    assert primeiro["nome"] == "kyndo-2026-12-09.zip"
    assert primeiro["automatico"] is True
    # mais tarde no mesmo dia não faz de novo
    assert backup.backup_do_dia(datetime(2026, 12, 9, 18, 0)) is None
    # no dia seguinte faz
    assert backup.backup_do_dia(datetime(2026, 12, 10, 0, 5))["nome"] == "kyndo-2026-12-10.zip"


def test_apaga_os_mais_antigos_que_o_prazo(pasta_backup):
    pasta_backup.mkdir()
    for nome in ["kyndo-2026-11-20.zip", "kyndo-2026-11-26.zip", "kyndo-2026-11-26-101010.zip",
                 "kyndo-2026-11-27.zip", "kyndo-2026-12-09.zip", "outra-coisa.zip"]:
        (pasta_backup / nome).write_bytes(b"x")
    apagados = backup.apagar_antigos(datetime(2026, 12, 9).date(), manter_dias=13)
    # 13 dias contando hoje: de 27/11 a 09/12 ficam
    assert apagados == ["kyndo-2026-11-20.zip", "kyndo-2026-11-26-101010.zip", "kyndo-2026-11-26.zip"]
    restantes = set(os.listdir(pasta_backup))
    assert restantes == {"kyndo-2026-11-27.zip", "kyndo-2026-12-09.zip", "outra-coisa.zip"}


def test_espelho_dos_anexos_so_copia_o_que_falta(pasta_backup, tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    (uploads / "paineis" / "abc").mkdir(parents=True)
    (uploads / "a.pdf").write_bytes(b"um")
    (uploads / "paineis" / "abc" / "b.png").write_bytes(b"dois")
    monkeypatch.setattr(backup, "UPLOAD_DIR", str(uploads))
    assert backup.espelhar_anexos() == 2
    assert (pasta_backup / "anexos" / "paineis" / "abc" / "b.png").read_bytes() == b"dois"
    # na segunda vez não copia nada; anexo apagado de uploads continua no espelho
    (uploads / "a.pdf").unlink()
    assert backup.espelhar_anexos() == 0
    assert (pasta_backup / "anexos" / "a.pdf").exists()


def test_rotas_so_para_a_administracao_do_site(client, admin_token, maria, pasta_backup):
    for metodo, url in [("get", "/backups"), ("post", "/backups"), ("get", "/backups/kyndo-2026-12-09.zip")]:
        r = getattr(client, metodo)(url, headers=auth(maria["token"]))
        assert r.status_code == 403, (url, r.text)
    assert client.get("/backups").status_code in (401, 403)  # sem login


def test_gerar_listar_e_baixar(client, admin_token, pasta_backup):
    vazio = client.get("/backups", headers=auth(admin_token)).json()
    assert vazio["backups"] == []
    assert vazio["manter_dias"] == backup.MANTER_DIAS
    novo = client.post("/backups", headers=auth(admin_token))
    assert novo.status_code == 200, novo.text
    nome = novo.json()["nome"]
    lista = client.get("/backups", headers=auth(admin_token)).json()["backups"]
    assert [b["nome"] for b in lista] == [nome]
    assert lista[0]["tamanho"] > 0
    baixado = client.get(f"/backups/{nome}", headers=auth(admin_token))
    assert baixado.status_code == 200
    assert baixado.content[:2] == b"PK"  # é um zip


def test_baixar_nome_estranho_da_404(client, admin_token, pasta_backup):
    for nome in ["kyndo-2026-12-09.zip", "..%2Fkyndo.db", "kyndo.db", "kyndo-2026-12-09.zip.parcial"]:
        r = client.get(f"/backups/{nome}", headers=auth(admin_token))
        assert r.status_code == 404, (nome, r.status_code)
