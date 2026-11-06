"""Hierarquia (chefe direto, subordinados em cascata), gestor limitado à
própria equipe e permissões pessoais por cima do cargo."""
import pytest

import security
from tests.conftest import auth, create_user, login
from tests.test_reversao import _create_card


# Estes testes montam várias pessoas (vários logins): sobe o limite por IP só aqui.
@pytest.fixture(autouse=True)
def _muitos_logins(monkeypatch):
    monkeypatch.setattr(security, "_RATE_MAX", 1000)


# cria um cargo com essas permissões e põe a pessoa nele; devolve o login renovado
def _com_cargo(client, admin_token, pessoa, nome_cargo, permissoes):
    r = client.post("/roles", json={"nome": nome_cargo, "permissoes": permissoes}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    r = client.put(f"/users/{pessoa['id']}/roles", json={"role_ids": [r.json()["id"]]}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    return pessoa


def _equipe(client, token, user_id, chefe_id=None, so_subordinados=False):
    return client.put(f"/users/{user_id}/equipe", json={"chefe_id": chefe_id, "ve_so_subordinados": so_subordinados},
                      headers=auth(token))


# monta: gerente > supervisor_a > func_a1 e supervisor_b > func_b1
def _setor(client, admin_token, sufixo):
    gestao = {"acessar_gestao": True, "ver_tempo_equipe": True}
    gerente = _com_cargo(client, admin_token, create_user(client, admin_token, f"gerente_{sufixo}"), f"Gerente {sufixo}", gestao)
    sup_a = create_user(client, admin_token, f"sup_a_{sufixo}")
    sup_b = create_user(client, admin_token, f"sup_b_{sufixo}")
    cargo_sup = client.post("/roles", json={"nome": f"Supervisor {sufixo}", "permissoes": gestao}, headers=auth(admin_token)).json()
    for s in (sup_a, sup_b):
        client.put(f"/users/{s['id']}/roles", json={"role_ids": [cargo_sup["id"]]}, headers=auth(admin_token))
    f_a1 = create_user(client, admin_token, f"func_a1_{sufixo}")
    f_b1 = create_user(client, admin_token, f"func_b1_{sufixo}")
    for alvo, chefe in ((sup_a, gerente), (sup_b, gerente), (f_a1, sup_a), (f_b1, sup_b)):
        assert _equipe(client, admin_token, alvo["id"], chefe["id"]).status_code == 200
    # os dois supervisores (mesmo cargo) limitados cada um à própria equipe
    for s in (sup_a, sup_b):
        assert _equipe(client, admin_token, s["id"], gerente["id"], True).status_code == 200
    return gerente, sup_a, sup_b, f_a1, f_b1


def _nomes_gestao(client, token, **params):
    r = client.get("/gestao/visao-geral", params=params, headers=auth(token))
    assert r.status_code == 200, r.text
    return {f["nome"] for f in r.json()["funcionarios"]}, r.json()["equipe"]


# Supervisores do mesmo cargo veem só a própria equipe na Gestão; o gerente vê todos.
def test_same_role_supervisors_see_only_their_own_team(client, admin_token):
    gerente, sup_a, sup_b, f_a1, f_b1 = _setor(client, admin_token, "g1")
    nomes_a, info_a = _nomes_gestao(client, sup_a["token"])
    assert nomes_a == {"sup_a_g1", "func_a1_g1"} and info_a["restrito"] is True
    nomes_b, _ = _nomes_gestao(client, sup_b["token"])
    assert nomes_b == {"sup_b_g1", "func_b1_g1"}
    # gerente não está limitado: vê todo mundo; com o filtro, só a árvore dele (em cascata)
    todos, info_g = _nomes_gestao(client, gerente["token"])
    assert {"func_a1_g1", "func_b1_g1", "admin"} <= todos and info_g["tem_subordinados"] is True
    so_minha, _ = _nomes_gestao(client, gerente["token"], so_equipe=True)
    assert so_minha == {"gerente_g1", "sup_a_g1", "sup_b_g1", "func_a1_g1", "func_b1_g1"}
    # ficha de fora da equipe "não existe" pro supervisor limitado
    assert client.get(f"/gestao/funcionario/{f_b1['id']}", headers=auth(sup_a["token"])).status_code == 404
    assert client.get(f"/gestao/funcionario/{f_a1['id']}", headers=auth(sup_a["token"])).status_code == 200


# Relatório: o supervisor limitado só é destinatário (e só recebe) da própria equipe.
def test_reports_respect_the_team(client, admin_token):
    gerente, sup_a, sup_b, f_a1, f_b1 = _setor(client, admin_token, "g2")
    dest_a1 = {d["nome"] for d in client.get("/relatorios/destinatarios", headers=auth(f_a1["token"])).json()}
    assert "sup_a_g2" in dest_a1 and "sup_b_g2" not in dest_a1 and "gerente_g2" in dest_a1
    client.put("/relatorios/dia/2026-11-06", json={"conteudo": "fiz coisas"}, headers=auth(f_b1["token"]))
    # mandar pro supervisor de outra equipe é recusado; pro dele, vai
    assert client.post("/relatorios/dia/2026-11-06/enviar", json={"para": [sup_a["id"]]}, headers=auth(f_b1["token"])).status_code == 400
    r = client.post("/relatorios/dia/2026-11-06/enviar", json={"para": [sup_b["id"]]}, headers=auth(f_b1["token"]))
    assert r.status_code == 200, r.text
    assert not client.get("/relatorios/recebidos", headers=auth(sup_a["token"])).json()
    assert [g["autor_nome"] for g in client.get("/relatorios/recebidos", headers=auth(sup_b["token"])).json()] == ["func_b1_g2"]


# Tempo do card: o supervisor limitado não vê nem filtra quem é de fora da equipe.
def test_card_time_hides_people_outside_the_team(client, admin_token):
    gerente, sup_a, sup_b, f_a1, f_b1 = _setor(client, admin_token, "g3")
    card = _create_card(client, admin_token, titulo="Card do tempo da equipe")
    for p in (f_a1, f_b1):
        client.post(f"/cards/{card['id']}/tempo/iniciar", json={}, headers=auth(p["token"]))
        client.post("/tempo/parar", headers=auth(p["token"]))
    dados = client.get(f"/cards/{card['id']}/tempo", headers=auth(sup_a["token"])).json()
    assert dados["pessoas"] == ["func_a1_g3"]
    assert {r["usuario"] for r in dados["registros"]} == {"func_a1_g3"}
    assert client.get(f"/cards/{card['id']}/tempo", params={"usuario": "func_b1_g3"}, headers=auth(sup_a["token"])).status_code == 403
    assert set(client.get(f"/cards/{card['id']}/tempo", headers=auth(gerente["token"])).json()["pessoas"]) == {"func_a1_g3", "func_b1_g3"}


# Chefia não pode virar ciclo, e ninguém mexe no próprio alcance.
def test_hierarchy_rules(client, admin_token):
    gerente, sup_a, sup_b, f_a1, f_b1 = _setor(client, admin_token, "g4")
    assert _equipe(client, admin_token, gerente["id"], f_a1["id"]).status_code == 400  # f_a1 está abaixo do gerente
    assert _equipe(client, admin_token, sup_a["id"], sup_a["id"]).status_code == 400
    rh = _com_cargo(client, admin_token, create_user(client, admin_token, "rh_equipe_g4"), "RH equipe g4",
                    {"gerenciar_usuarios": True, "acessar_gestao": True})
    assert _equipe(client, rh["token"], rh["id"], None, False).status_code == 403  # o próprio acesso, não
    assert _equipe(client, rh["token"], f_a1["id"], sup_b["id"]).status_code == 200
    # quem está limitado só pendura gente na própria equipe
    assert _equipe(client, admin_token, rh["id"], None, True).status_code == 200
    assert _equipe(client, rh["token"], f_b1["id"], rh["id"]).status_code == 403


# Permissão pessoal: libera ou bloqueia só pra uma pessoa, por cima do cargo.
def test_personal_permissions_override_the_role(client, admin_token):
    pessoa = _com_cargo(client, admin_token, create_user(client, admin_token, "perm_pessoal"), "Cargo perm pessoal",
                        {"ver_etapas": True, "concluir_etapas": True})
    r = client.put(f"/users/{pessoa['id']}/permissoes", json={"permissoes": {"acessar_gestao": True, "concluir_etapas": False}},
                   headers=auth(admin_token))
    assert r.status_code == 200, r.text
    perms = client.get("/me/permissions", headers=auth(pessoa["token"])).json()["permissions"]
    assert "acessar_gestao" in perms and "concluir_etapas" not in perms and "ver_etapas" in perms
    assert client.get("/gestao/visao-geral", headers=auth(pessoa["token"])).status_code == 200
    # null volta a seguir o cargo
    client.put(f"/users/{pessoa['id']}/permissoes", json={"permissoes": {"concluir_etapas": None}}, headers=auth(admin_token))
    assert "concluir_etapas" in client.get("/me/permissions", headers=auth(pessoa["token"])).json()["permissions"]
    usuario = next(u for u in client.get("/users", headers=auth(admin_token)).json() if u["id"] == pessoa["id"])
    assert usuario["permissoes_pessoais"] == {"acessar_gestao": True}
    logs = client.get("/audit-log", headers=auth(admin_token)).json()
    assert any(l["acao"] == "permissoes_pessoais_alteradas" and l["card_titulo"] == "perm_pessoal" for l in logs)


# Só libera/bloqueia o que você tem; nada no próprio usuário nem no Superadmin.
def test_personal_permissions_anti_escalation(client, admin_token):
    chefe_rh = _com_cargo(client, admin_token, create_user(client, admin_token, "rh_perm"), "RH perm",
                          {"gerenciar_cargos": True, "acessar_gestao": True})
    alvo = create_user(client, admin_token, "alvo_perm")
    url = f"/users/{alvo['id']}/permissoes"
    assert client.put(url, json={"permissoes": {"acessar_gestao": True}}, headers=auth(chefe_rh["token"])).status_code == 200
    assert client.put(url, json={"permissoes": {"excluir_usuarios": True}}, headers=auth(chefe_rh["token"])).status_code == 403
    assert client.put(f"/users/{chefe_rh['id']}/permissoes", json={"permissoes": {"excluir_usuarios": True}},
                      headers=auth(chefe_rh["token"])).status_code == 403
    admin_id = next(u["id"] for u in client.get("/users", headers=auth(admin_token)).json() if u["nome"] == "admin")
    assert client.put(f"/users/{admin_id}/permissoes", json={"permissoes": {"acessar_gestao": False}},
                      headers=auth(chefe_rh["token"])).status_code == 403
    assert client.put(url, json={"permissoes": {"inventada": True}}, headers=auth(admin_token)).status_code == 400
    # sem gerenciar_cargos, nem chega a tentar
    assert client.put(url, json={"permissoes": {}}, headers=auth(alvo["token"])).status_code == 403
    assert login(client, "alvo_perm", "senha123")["permissions"].count("acessar_gestao") == 1
