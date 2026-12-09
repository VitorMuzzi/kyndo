"""Administração do site: lista de painéis e contas, passar a posse de qualquer
painel, criar conta sem painel e senha temporária. Só a conta admin."""
from tests.conftest import auth, create_user, login


def _no(painel_id, token):
    return {**auth(token), "X-Painel": painel_id}


def _sem_painel(token):
    """As rotas do site não usam painel: manda sem o cabeçalho X-Painel."""
    return {**auth(token), "X-Painel": ""}


def test_so_a_administracao_do_site(client, admin_token, maria):
    for metodo, url, corpo in [
        ("get", "/site/paineis", None), ("get", "/site/contas", None),
        ("post", "/site/contas", {"nome": "x_site", "senha": "senha123"}),
        ("post", "/site/paineis/principal/posse", {"user_id": maria["id"]}),
        ("put", f"/site/contas/{maria['id']}/senha", {"nova_senha": "outra123"}),
    ]:
        kwargs = {"headers": _sem_painel(maria["token"])}
        if corpo is not None:
            kwargs["json"] = corpo
        r = getattr(client, metodo)(url, **kwargs)
        assert r.status_code == 403, (url, r.text)


def test_lista_os_paineis_com_dono_e_tamanho(client, admin_token):
    dono = create_user(client, admin_token, "nina_site")
    pid = client.post("/paineis", json={"nome": "Painel da Nina"}, headers=auth(dono["token"])).json()["id"]
    paineis = client.get("/site/paineis", headers=_sem_painel(admin_token)).json()
    meu = next(p for p in paineis if p["id"] == pid)
    assert meu["nome"] == "Painel da Nina"
    assert meu["dono"] == "nina_site"
    assert meu["pessoas"] == 1
    assert meu["cards"] == 0
    assert meu["tamanho"] > 0
    assert any(p["id"] == "principal" for p in paineis)


def test_passar_a_posse_para_quem_nao_esta_no_painel(client, admin_token):
    dono = create_user(client, admin_token, "otto_site")
    novo = create_user(client, admin_token, "paty_site")
    pid = client.post("/paineis", json={"nome": "Painel do Otto"}, headers=auth(dono["token"])).json()["id"]
    r = client.post(f"/site/paineis/{pid}/posse", json={"user_id": novo["id"]}, headers=_sem_painel(admin_token))
    assert r.status_code == 200, r.text
    assert r.json()["entrou"] is True
    # a nova dona entrou no painel como Superadmin; o dono antigo continua
    meus = client.get("/paineis", headers=auth(novo["token"])).json()
    assert next(p for p in meus if p["id"] == pid)["dono"] is True
    assert client.get("/me/permissions", headers=_no(pid, novo["token"])).json()["painel"]["sou_superadmin"] is True
    assert next(p for p in client.get("/paineis", headers=auth(dono["token"])).json() if p["id"] == pid)["dono"] is False
    # log do painel e sininho de quem recebeu
    log = next(l for l in client.get("/audit-log", headers=_no(pid, novo["token"])).json() if l["acao"] == "posse_transferida")
    assert (log["usuario"], log["valor_antigo"], log["valor_novo"]) == ("admin", "otto_site", "paty_site")
    avisos = client.get("/notificacoes", headers=_no(pid, novo["token"])).json()["itens"]
    assert any(n["tipo"] == "painel" and n["titulo"] == "Você agora é o dono do painel Painel do Otto" for n in avisos)
    # para quem já é dono: 400; painel ou conta que não existe: 404
    assert client.post(f"/site/paineis/{pid}/posse", json={"user_id": novo["id"]}, headers=_sem_painel(admin_token)).status_code == 400
    assert client.post("/site/paineis/nao-existe/posse", json={"user_id": novo["id"]}, headers=_sem_painel(admin_token)).status_code == 404
    assert client.post(f"/site/paineis/{pid}/posse", json={"user_id": "ninguem"}, headers=_sem_painel(admin_token)).status_code == 404


def test_criar_conta_sem_painel(client, admin_token):
    r = client.post("/site/contas", json={"nome": "  quim_site ", "senha": "senha123", "email": "Quim@Exemplo.com"},
                    headers=_sem_painel(admin_token))
    assert r.status_code == 200, r.text
    assert r.json()["nome"] == "quim_site"
    conta = next(c for c in client.get("/site/contas", headers=_sem_painel(admin_token)).json() if c["nome"] == "quim_site")
    assert conta["email"] == "quim@exemplo.com"
    assert conta["paineis"] == []
    assert conta["senha_temporaria"] is True
    # entra, troca a senha temporária e fica sem painel nenhum
    primeiro = login(client, "quim_site", "senha123")
    assert primeiro["paineis"] == []
    r = client.put("/conta/senha", json={"nova_senha": "minha_senha1"}, headers=_sem_painel(primeiro["token"]))
    assert r.status_code == 200, r.text
    assert login(client, "quim_site", "minha_senha1")["senha_temporaria"] is False
    # nome repetido, e-mail repetido e senha curta são recusados
    assert client.post("/site/contas", json={"nome": "quim_site", "senha": "senha123"}, headers=_sem_painel(admin_token)).status_code == 400
    assert client.post("/site/contas", json={"nome": "outro_site", "senha": "senha123", "email": "quim@exemplo.com"},
                       headers=_sem_painel(admin_token)).status_code == 400
    assert client.post("/site/contas", json={"nome": "outro_site", "senha": "1"}, headers=_sem_painel(admin_token)).status_code == 400


def test_lista_de_contas_mostra_os_paineis(client, admin_token):
    rui = create_user(client, admin_token, "rui_site")
    pid = client.post("/paineis", json={"nome": "Painel do Rui"}, headers=auth(rui["token"])).json()["id"]
    conta = next(c for c in client.get("/site/contas", headers=_sem_painel(admin_token)).json() if c["nome"] == "rui_site")
    assert {(p["id"], p["dono"]) for p in conta["paineis"]} == {("principal", False), (pid, True)}
    admin = next(c for c in client.get("/site/contas", headers=_sem_painel(admin_token)).json() if c["nome"] == "admin")
    assert admin["admin_site"] is True


def test_senha_temporaria(client, admin_token):
    sol = create_user(client, admin_token, "sol_site")
    r = client.put(f"/site/contas/{sol['id']}/senha", json={"nova_senha": "temporaria1"}, headers=_sem_painel(admin_token))
    assert r.status_code == 200, r.text
    # a sessão antiga caiu e a senha nova entra (como temporária)
    assert client.get("/paineis", headers=auth(sol["token"])).status_code == 401
    novo = login(client, "sol_site", "temporaria1")
    assert novo["senha_temporaria"] is True
    # a própria senha não se troca por aqui
    admin_id = next(c["id"] for c in client.get("/site/contas", headers=_sem_painel(admin_token)).json() if c["nome"] == "admin")
    assert client.put(f"/site/contas/{admin_id}/senha", json={"nova_senha": "qualquer1"}, headers=_sem_painel(admin_token)).status_code == 400
