"""A própria pessoa sai de um painel: a conta continua, o dono não sai, o cronômetro ligado para e quem administra traz de volta
pelo log."""
from tests.conftest import auth, create_user


def _no(painel_id, token):
    return {**auth(token), "X-Painel": painel_id}


def _painel_com(client, admin_token, dono_nome, membro_nome, cargo="Usuário"):
    dono = create_user(client, admin_token, dono_nome)
    membro = create_user(client, admin_token, membro_nome)
    pid = client.post("/paineis", json={"nome": f"Painel {dono_nome}"}, headers=auth(dono["token"])).json()["id"]
    cargo_id = next(r["id"] for r in client.get("/roles", headers=_no(pid, dono["token"])).json() if r["nome"] == cargo)
    r = client.post("/membros", json={"user_id": membro["id"], "role_ids": [cargo_id]}, headers=_no(pid, dono["token"]))
    assert r.status_code == 200, r.text
    return pid, dono, membro


def test_sair_tira_do_painel_e_a_conta_continua(client, admin_token):
    pid, dono, gil = _painel_com(client, admin_token, "dono_sair1", "gil_sair")
    r = client.post("/painel/sair", headers=_no(pid, gil["token"]))
    assert r.status_code == 200, r.text
    # devolve os painéis que sobraram (o principal, onde a conta nasceu)
    assert pid not in [p["id"] for p in r.json()["paineis"]]
    assert "principal" in [p["id"] for p in r.json()["paineis"]]
    assert client.get("/cards", headers=_no(pid, gil["token"])).status_code == 403
    assert client.get("/cards", headers=auth(gil["token"])).status_code == 200
    assert "gil_sair" not in {u["nome"] for u in client.get("/users", headers=_no(pid, dono["token"])).json()}
    # entra no log como saída da própria pessoa
    logs = client.get("/audit-log", headers=_no(pid, dono["token"])).json()
    saida = next(l for l in logs if l["acao"] == "usuario_saiu")
    assert saida["usuario"] == "gil_sair"


def test_dono_nao_sai(client, admin_token):
    pid, dono, _ = _painel_com(client, admin_token, "dono_sair2", "hugo_sair")
    r = client.post("/painel/sair", headers=_no(pid, dono["token"]))
    assert r.status_code == 400
    assert "passe a posse" in r.json()["detail"]


def test_superadmin_que_nao_e_dono_sai(client, admin_token):
    # o dono também é Superadmin, então o painel nunca fica sem nenhum
    pid, dono, ivo = _painel_com(client, admin_token, "dono_sair3", "ivo_sair", cargo="Superadmin")
    assert client.post("/painel/sair", headers=_no(pid, ivo["token"])).status_code == 200


def test_cronometro_ligado_para_ao_sair(client, admin_token):
    pid, dono, jo = _painel_com(client, admin_token, "dono_sair4", "jo_sair")
    col = client.get("/columns", headers=_no(pid, dono["token"])).json()[0]["id"]
    card = client.post("/cards", json={"titulo": "Card do cronômetro", "status": col, "responsaveis": ["jo_sair"], "autor": "dono_sair4"},
                       headers=_no(pid, dono["token"]))
    assert card.status_code == 200, card.text
    card_id = card.json()["id"]
    assert client.post(f"/cards/{card_id}/tempo/iniciar", json={}, headers=_no(pid, jo["token"])).status_code == 200
    assert client.post("/painel/sair", headers=_no(pid, jo["token"])).status_code == 200
    registros = client.get(f"/cards/{card_id}/tempo", headers=_no(pid, dono["token"])).json()
    lista = registros["registros"] if isinstance(registros, dict) else registros
    assert lista and all(r.get("fim") for r in lista)


def test_quem_administra_traz_de_volta_pelo_log(client, admin_token):
    pid, dono, lia = _painel_com(client, admin_token, "dono_sair5", "lia_sair")
    assert client.post("/painel/sair", headers=_no(pid, lia["token"])).status_code == 200
    logs = client.get("/audit-log", headers=_no(pid, dono["token"])).json()
    saida = next(l for l in logs if l["acao"] == "usuario_saiu")
    r = client.post(f"/audit-log/{saida['id']}/desfazer", headers=_no(pid, dono["token"]))
    assert r.status_code == 200, r.text
    assert "lia_sair" in {u["nome"] for u in client.get("/users", headers=_no(pid, dono["token"])).json()}
    assert client.get("/cards", headers=_no(pid, lia["token"])).status_code == 200
