"""Passar a posse do painel: só o dono, para alguém do painel, com a senha.
Quem recebe vira Superadmin e dono; quem passou continua e pode sair."""
from tests.conftest import auth, create_user


def _no(painel_id, token):
    return {**auth(token), "X-Painel": painel_id}


def _painel_com(client, admin_token, dono_nome, membro_nome):
    dono = create_user(client, admin_token, dono_nome)
    membro = create_user(client, admin_token, membro_nome)
    pid = client.post("/paineis", json={"nome": f"Painel {dono_nome}"}, headers=auth(dono["token"])).json()["id"]
    usuario = next(r["id"] for r in client.get("/roles", headers=_no(pid, dono["token"])).json() if r["nome"] == "Usuário")
    assert client.post("/membros", json={"user_id": membro["id"], "role_ids": [usuario]},
                       headers=_no(pid, dono["token"])).status_code == 200
    return pid, dono, membro


def _dono(client, token, pid):
    return next(p["dono"] for p in client.get("/paineis", headers=auth(token)).json() if p["id"] == pid)


def test_passar_a_posse(client, admin_token):
    pid, ana, beto = _painel_com(client, admin_token, "ana_posse", "beto_posse")
    r = client.post("/painel/posse", json={"user_id": beto["id"], "senha": "senha123"}, headers=_no(pid, ana["token"]))
    assert r.status_code == 200, r.text
    assert r.json()["dono_id"] == beto["id"]
    assert _dono(client, beto["token"], pid) is True
    assert _dono(client, ana["token"], pid) is False
    # quem recebeu virou Superadmin; quem passou continua com o que tinha
    me = client.get("/me/permissions", headers=_no(pid, beto["token"])).json()
    assert me["painel"]["sou_superadmin"] is True
    assert client.get("/me/permissions", headers=_no(pid, ana["token"])).json()["painel"]["sou_superadmin"] is True
    # entra no log e no sininho de quem recebeu
    log = next(l for l in client.get("/audit-log", headers=_no(pid, beto["token"])).json() if l["acao"] == "posse_transferida")
    assert (log["usuario"], log["valor_antigo"], log["valor_novo"]) == ("ana_posse", "ana_posse", "beto_posse")
    avisos = client.get("/notificacoes", headers=_no(pid, beto["token"])).json()["itens"]
    aviso = next(n for n in avisos if n["tipo"] == "painel")
    assert aviso["titulo"] == "ana_posse passou para você a posse do painel Painel ana_posse"
    assert aviso["painel_id"] == pid
    # agora quem passou pode sair, e o novo dono não
    assert client.post("/painel/sair", headers=_no(pid, beto["token"])).status_code == 400
    assert client.post("/painel/sair", headers=_no(pid, ana["token"])).status_code == 200


def test_so_o_dono_passa_a_posse(client, admin_token):
    pid, caca, davi = _painel_com(client, admin_token, "caca_posse", "davi_posse")
    r = client.post("/painel/posse", json={"user_id": davi["id"], "senha": "senha123"}, headers=_no(pid, davi["token"]))
    assert r.status_code == 403
    assert _dono(client, caca["token"], pid) is True


def test_senha_errada_nao_passa(client, admin_token):
    pid, edu, fabi = _painel_com(client, admin_token, "edu_posse", "fabi_posse")
    for senha in ["", "errada"]:
        r = client.post("/painel/posse", json={"user_id": fabi["id"], "senha": senha}, headers=_no(pid, edu["token"]))
        assert r.status_code == 400
        assert r.json()["detail"] == "Senha incorreta."
    assert _dono(client, edu["token"], pid) is True


def test_so_para_quem_esta_no_painel(client, admin_token):
    pid, gabi, _ = _painel_com(client, admin_token, "gabi_posse", "hilda_posse")
    fora = create_user(client, admin_token, "ivan_posse")
    r = client.post("/painel/posse", json={"user_id": fora["id"], "senha": "senha123"}, headers=_no(pid, gabi["token"]))
    assert r.status_code == 404
    r = client.post("/painel/posse", json={"user_id": gabi["id"], "senha": "senha123"}, headers=_no(pid, gabi["token"]))
    assert r.status_code == 400
