"""Sininho de avisos, cargo obrigatório ao criar usuário e login pelo e-mail."""
from tests.conftest import auth, cargo_base, create_user, login
from tests.test_reversao import _create_card, _put


# ------------------------------------------------------------- cadastro

# Criar usuário sem nenhum cargo não deixa.
def test_new_user_requires_a_role(client, admin_token):
    r = client.post("/users", json={"nome": "sem_cargo_cadastro", "senha": "senha123"}, headers=auth(admin_token))
    assert r.status_code == 400 and "cargo" in r.json()["detail"]
    r = client.post("/users", json={"nome": "cargo_fantasma", "senha": "senha123", "role_ids": ["nao-existe"]},
                    headers=auth(admin_token))
    assert r.status_code == 400


# Quem gerencia usuários num painel (sem ser da administração do site) não
# cria conta, e ao trazer quem já tem conta não dá cargo com permissão que não
# tem (nem Superadmin).
def test_creating_user_cannot_grant_more_than_you_have(client, admin_token):
    pid = client.post("/paineis", json={"nome": "Painel do RH"}, headers=auth(admin_token)).json()["id"]
    no_painel = lambda token: {**auth(token), "X-Painel": pid}  # noqa: E731
    roles = {r["nome"]: r for r in client.get("/roles", headers=no_painel(admin_token)).json()}
    cargo = client.post("/roles", json={"nome": "So cria usuarios", "permissoes": {"gerenciar_usuarios": True}},
                        headers=no_painel(admin_token)).json()
    rh = create_user(client, admin_token, "rh_cadastra")
    client.post("/membros", json={"user_id": rh["id"], "role_ids": [cargo["id"]]}, headers=no_painel(admin_token))
    alvo = create_user(client, admin_token, "alvo_do_rh")
    nova = {"nome": "cadastrado_pelo_rh", "senha": "senha123", "role_ids": [roles["Usuário"]["id"]]}
    assert client.post("/users", json=nova, headers=no_painel(rh["token"])).status_code == 403
    tentativa = {"user_id": alvo["id"], "role_ids": [roles["Superadmin"]["id"]]}
    assert client.post("/membros", json=tentativa, headers=no_painel(rh["token"])).status_code in (400, 403)
    ok = {"user_id": alvo["id"], "role_ids": [roles["Usuário"]["id"]]}
    assert client.post("/membros", json=ok, headers=no_painel(rh["token"])).status_code == 200
    usuario = next(u for u in client.get("/users", headers=no_painel(admin_token)).json() if u["nome"] == "alvo_do_rh")
    assert [r["nome"] for r in usuario["roles"]] == ["Usuário"]


# ------------------------------------------------------------- login pelo e-mail

# Entra com o e-mail (sem diferenciar maiúsculas) além do nome de usuário.
def test_login_with_email(client, admin_token):
    r = client.post("/users", json={"nome": "entra_por_email", "senha": "senha123", "email": "Entra.Por@Email.Teste",
                                    "role_ids": cargo_base(client, admin_token)}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert login(client, "entra.por@email.teste", "senha123")["nome"] == "entra_por_email"
    assert login(client, "entra_por_email", "senha123")["nome"] == "entra_por_email"
    assert client.post("/login", json={"nome": "entra.por@email.teste", "senha": "errada"}).status_code == 401
    assert client.post("/login", json={"nome": "ninguem@email.teste", "senha": "senha123"}).status_code == 401


# Errar pelo nome e pelo e-mail soma na mesma trava da conta.
def test_email_and_name_share_the_lockout(client, admin_token):
    r = client.post("/users", json={"nome": "trava_compartilhada", "senha": "senha123", "email": "trava@email.teste",
                                    "role_ids": cargo_base(client, admin_token)}, headers=auth(admin_token))
    assert r.status_code == 200
    for i in range(10):
        termo = "trava@email.teste" if i % 2 else "trava_compartilhada"
        client.post("/login", json={"nome": termo, "senha": "errada"}, headers={"CF-Connecting-IP": f"203.0.113.{i}"})
    r = client.post("/login", json={"nome": "trava@email.teste", "senha": "senha123"}, headers={"CF-Connecting-IP": "198.51.100.1"})
    assert r.status_code == 429


# ------------------------------------------------------------- sininho

def _avisos(client, token):
    r = client.get("/notificacoes", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


# Comentário num card chega no sininho do responsável (sem e-mail configurado).
def test_comment_reaches_the_bell_of_the_responsible(client, admin_token):
    pessoa = create_user(client, admin_token, "recebe_no_sininho")
    card = _create_card(client, admin_token, titulo="Card do sininho", responsaveis=["recebe_no_sininho"])
    _put(client, admin_token, card["id"], comentarios=[{"id": "c-sino", "autor": "admin", "texto": "Olha isso", "data": "x"}])

    dados = _avisos(client, pessoa["token"])
    aviso = next(n for n in dados["itens"] if n["card_id"] == card["id"] and n["tipo"] == "comentario")
    assert "Olha isso" in aviso["texto"] and aviso["ator"] == "admin" and aviso["lida"] is False
    assert dados["nao_lidas"] >= 1 and dados["novas"] >= 1
    assert client.get("/me/permissions", headers=auth(pessoa["token"])).json()["notificacoes_novas"] == dados["novas"]
    # quem fez a ação não recebe aviso dela
    assert not [n for n in _avisos(client, admin_token)["itens"] if n["card_id"] == card["id"] and n["tipo"] == "comentario"]


# Virar responsável também avisa, e marcar como lida zera.
def test_mark_notifications_as_read(client, admin_token):
    pessoa = create_user(client, admin_token, "le_avisos")
    card = _create_card(client, admin_token, titulo="Card pra ler aviso")
    _put(client, admin_token, card["id"], responsaveis=["le_avisos"])
    dados = _avisos(client, pessoa["token"])
    aviso = next(n for n in dados["itens"] if n["tipo"] == "responsavel" and n["card_id"] == card["id"])

    r = client.post("/notificacoes/lidas", json={"ids": [aviso["id"]]}, headers=auth(pessoa["token"]))
    assert r.status_code == 200
    assert next(n for n in _avisos(client, pessoa["token"])["itens"] if n["id"] == aviso["id"])["lida"] is True
    client.post("/notificacoes/lidas", json={}, headers=auth(pessoa["token"]))
    assert _avisos(client, pessoa["token"])["nao_lidas"] == 0


# Ninguém lê nem marca o aviso de outra pessoa.
def test_notifications_are_private(client, admin_token, maria):
    pessoa = create_user(client, admin_token, "aviso_privado")
    card = _create_card(client, admin_token, titulo="Card do aviso privado")
    _put(client, admin_token, card["id"], responsaveis=["aviso_privado"])
    aviso = _avisos(client, pessoa["token"])["itens"][0]
    assert all(n["id"] != aviso["id"] for n in _avisos(client, maria["token"])["itens"])
    client.post("/notificacoes/lidas", json={"ids": [aviso["id"]]}, headers=auth(maria["token"]))
    assert next(n for n in _avisos(client, pessoa["token"])["itens"] if n["id"] == aviso["id"])["lida"] is False


# Quem desligou um tipo de aviso não recebe no sininho também.
def test_preferences_also_apply_to_the_bell(client, admin_token):
    pessoa = create_user(client, admin_token, "nao_quer_comentario")
    client.put("/me/preferencias", json={"avisos": {"comentario": "nenhum"}}, headers=auth(pessoa["token"]))
    card = _create_card(client, admin_token, titulo="Card sem aviso", responsaveis=["nao_quer_comentario"])
    _put(client, admin_token, card["id"], comentarios=[{"id": "c-mudo", "autor": "admin", "texto": "psiu", "data": "x"}])
    assert not [n for n in _avisos(client, pessoa["token"])["itens"] if n["tipo"] == "comentario"]


# Abrir o sino zera o número (vistas), mas o destaque (lida) continua.
def test_opening_the_bell_clears_the_count_but_keeps_unread(client, admin_token):
    pessoa = create_user(client, admin_token, "abre_o_sino")
    card = _create_card(client, admin_token, titulo="Card visto no sino")
    _put(client, admin_token, card["id"], responsaveis=["abre_o_sino"])
    assert _avisos(client, pessoa["token"])["novas"] == 1
    r = client.post("/notificacoes/vistas", headers=auth(pessoa["token"]))
    assert r.json() == {"novas": 0, "nao_lidas": 1}
    assert client.get("/me/permissions", headers=auth(pessoa["token"])).json()["notificacoes_novas"] == 0
    assert _avisos(client, pessoa["token"])["itens"][0]["lida"] is False


# Entrar no card (por qualquer caminho) marca os avisos dele como lidos e vistos.
def test_opening_the_card_reads_its_notifications(client, admin_token):
    pessoa = create_user(client, admin_token, "entra_no_card")
    card = _create_card(client, admin_token, titulo="Card aberto direto")
    outro = _create_card(client, admin_token, titulo="Outro card")
    _put(client, admin_token, card["id"], responsaveis=["entra_no_card"])
    _put(client, admin_token, outro["id"], responsaveis=["entra_no_card"])
    r = client.post("/notificacoes/lidas", json={"card_id": card["id"]}, headers=auth(pessoa["token"]))
    assert r.json() == {"novas": 1, "nao_lidas": 1}  # sobra só o aviso do outro card
    itens = {n["card_id"]: n for n in _avisos(client, pessoa["token"])["itens"]}
    assert itens[card["id"]]["lida"] and itens[card["id"]]["vista"]
    assert not itens[outro["id"]]["lida"]
