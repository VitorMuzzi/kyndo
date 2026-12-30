"""Correções da revisão de segurança (v3.3.2), contas e GitHub: senha atual
com a trava de tentativas do login, usuário do GitHub único no banco (e sem
dizer de quem é), cache curto e limite de uso da API na seção do card, e o
caminho da chave do App fora da resposta."""
import time
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, literal, text

import github_atualizacao
import github_cliente as gh
from database import sessao_principal
from models import AuditLogDB, CardDB, CardPrDB, GithubPrDB
from tests.conftest import auth, create_user, login
from tests.test_github import _FakeResponse, _create_card
from tests.test_github_app import PR_URL, _pr, _respostas_pr, _run, _usa_respostas, modo_app  # noqa: F401
from tests.test_posse_do_painel import _painel_com

IP_DE_FORA = {"CF-Connecting-IP": "203.0.113.50"}
OUTRO_IP = {"CF-Connecting-IP": "198.51.100.60"}


def _uid():
    return uuid.uuid4().hex[:6]


# ------------------------------------------------------------------ senha atual

# Trocar a própria senha com a atual errada conta como erro da conta, como
# no /login: com 10 erros do mesmo IP, esse IP fica travado (até com a senha
# certa, e no login também). De outro IP a pessoa continua entrando.
def test_senha_atual_errada_trava_como_no_login(client, admin_token):
    u = create_user(client, admin_token, f"senha_trava_{_uid()}")
    cab = {**auth(u["token"]), **IP_DE_FORA}
    for _ in range(10):
        r = client.put(f"/users/{u['id']}/password", json={"nova_senha": "nova12345", "senha_atual": "errada"}, headers=cab)
        assert r.status_code == 400 and r.json()["detail"] == "A senha atual está incorreta."
    r = client.put(f"/users/{u['id']}/password", json={"nova_senha": "nova12345", "senha_atual": "senha123"}, headers=cab)
    assert r.status_code == 429, r.text
    # é a mesma trava do login
    r = client.post("/login", json={"nome": u["nome"], "senha": "senha123"}, headers=IP_DE_FORA)
    assert r.status_code == 429
    assert client.post("/login", json={"nome": u["nome"], "senha": "senha123"}, headers=OUTRO_IP).status_code == 200


# A senha certa zera os erros daquele IP; campo vazio não conta como erro.
def test_senha_atual_certa_zera_os_erros(client, admin_token):
    u = create_user(client, admin_token, f"senha_zera_{_uid()}")
    cab = {**auth(u["token"]), **IP_DE_FORA}

    def trocar_email(senha):
        return client.put(f"/users/{u['id']}/email", json={"email": f"{_uid()}@empresa.com", "senha_atual": senha},
                          headers=cab)

    for _ in range(9):
        assert trocar_email("errada").status_code == 400
    for _ in range(5):
        assert trocar_email("").status_code == 400  # vazio: não soma
    assert trocar_email("senha123").status_code == 200
    for _ in range(9):
        assert trocar_email("errada").status_code == 400  # ainda não chegou a 10 de novo
    assert trocar_email("senha123").status_code == 200


# Trocar o e-mail, passar a posse do painel e trocar a senha fora de painel
# usam a mesma trava.
def test_email_posse_e_conta_senha_tambem_travam(client, admin_token):
    u = create_user(client, admin_token, f"email_trava_{_uid()}")
    cab = {**auth(u["token"]), **IP_DE_FORA}
    for _ in range(10):
        r = client.put(f"/users/{u['id']}/email", json={"email": "x@empresa.com", "senha_atual": "errada"}, headers=cab)
        assert r.status_code == 400
    assert client.put(f"/users/{u['id']}/email", json={"email": "x@empresa.com", "senha_atual": "senha123"},
                      headers=cab).status_code == 429

    pid, dono, outro = _painel_com(client, admin_token, f"posse_trava_{_uid()}", f"posse_alvo_{_uid()}")
    cab = {**auth(dono["token"]), "X-Painel": pid, **IP_DE_FORA}
    for _ in range(10):
        r = client.post("/painel/posse", json={"user_id": outro["id"], "senha": "errada"}, headers=cab)
        assert r.status_code == 400 and r.json()["detail"] == "Senha incorreta."
    r = client.post("/painel/posse", json={"user_id": outro["id"], "senha": "senha123"}, headers=cab)
    assert r.status_code == 429

    c = create_user(client, admin_token, f"conta_trava_{_uid()}")
    cab = {**auth(c["token"]), "X-Painel": "", **IP_DE_FORA}
    for _ in range(10):
        r = client.put("/conta/senha", json={"nova_senha": "nova12345", "senha_atual": "errada"}, headers=cab)
        assert r.status_code == 400
    r = client.put("/conta/senha", json={"nova_senha": "nova12345", "senha_atual": "senha123"}, headers=cab)
    assert r.status_code == 429
    login(client, c["nome"], "senha123")  # a senha não mudou (pelo IP de sempre)


# ------------------------------------------------------------------ usuário do GitHub

# A mensagem de login já usado não diz quem o cadastrou.
def test_github_ja_usado_nao_diz_de_quem_e(client, admin_token):
    a = create_user(client, admin_token, f"gh_dono_{_uid()}")
    b = create_user(client, admin_token, f"gh_outro_{_uid()}")
    login_gh = f"dev-{_uid()}"
    assert client.put("/me/github", json={"login": login_gh}, headers=auth(a["token"])).status_code == 200
    r = client.put("/me/github", json={"login": login_gh.upper()}, headers=auth(b["token"]))
    assert r.status_code == 400
    assert a["nome"] not in r.json()["detail"] and "outra pessoa" not in r.json()["detail"]
    # a própria pessoa grava de novo o mesmo login sem problema
    assert client.put("/me/github", json={"login": login_gh}, headers=auth(a["token"])).status_code == 200


# O banco tem índice único (sem diferenciar maiúsculas): dois pedidos ao
# mesmo tempo não gravam o mesmo login. Simula o pedido que passou pela
# conferência antes do outro gravar: o commit bate no índice e vira 400.
def test_github_login_unico_no_banco(client, admin_token, monkeypatch):
    from database import engine_central
    from routers import emails
    with engine_central.connect() as conn:
        assert conn.execute(text("SELECT 1 FROM sqlite_master WHERE type='index' AND name='ux_users_github_login'")).fetchone()

    a = create_user(client, admin_token, f"gh_corrida_a_{_uid()}")
    b = create_user(client, admin_token, f"gh_corrida_b_{_uid()}")
    login_gh = f"corrida-{_uid()}"
    assert client.put("/me/github", json={"login": login_gh}, headers=auth(a["token"])).status_code == 200
    # a conferência da rota "não vê" o login gravado (como no pedido simultâneo)
    monkeypatch.setattr(emails, "func", SimpleNamespace(lower=lambda coluna: literal("§nunca§")))
    r = client.put("/me/github", json={"login": login_gh}, headers=auth(b["token"]))
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == emails.GITHUB_JA_USADO
    assert client.get("/me/conta", headers=auth(b["token"])).json()["github_login"] is None
    assert client.get("/me/conta", headers=auth(a["token"])).json()["github_login"] == login_gh


# Banco que já tinha o mesmo login em duas contas (com outras maiúsculas):
# a migração não quebra a subida, tira o login repetido de todas (não dá pra
# saber de quem é) e cria o índice. Rodar de novo não muda nada.
def test_migracao_trata_login_repetido_e_e_idempotente(tmp_path):
    from migrations import INDICE_GITHUB_UNICO, _github_login_unico
    engine = create_engine(f"sqlite:///{tmp_path / 'central.db'}")
    try:
        with engine.connect() as conn:
            conn.execute(text("CREATE TABLE users (id VARCHAR PRIMARY KEY, nome VARCHAR, github_login VARCHAR)"))
            conn.execute(text("INSERT INTO users VALUES ('1', 'ana', 'Ana-GH'), ('2', 'beto', 'ana-gh'), "
                              "('3', 'caio', 'caio'), ('4', 'davi', NULL), ('5', 'eva', NULL)"))
            conn.commit()
        _github_login_unico(engine)
        _github_login_unico(engine)  # idempotente
        with engine.connect() as conn:
            logins = dict(conn.execute(text("SELECT nome, github_login FROM users")).fetchall())
            assert logins == {"ana": None, "beto": None, "caio": "caio", "davi": None, "eva": None}
            assert conn.execute(text("SELECT 1 FROM sqlite_master WHERE name=:n"), {"n": INDICE_GITHUB_UNICO}).fetchone()
            with pytest.raises(Exception):
                conn.execute(text("UPDATE users SET github_login = 'CAIO' WHERE id = '4'"))
    finally:
        engine.dispose()


# ------------------------------------------------------------------ GitHub: cache curto e limite de uso

@pytest.fixture
def _sem_cards_no_github():
    def limpar():
        gh._instalacoes.clear()
        gh._tokens.clear()
        db = sessao_principal()
        db.query(GithubPrDB).delete()
        db.query(CardPrDB).delete()
        db.query(CardDB).update({"github_url": None})
        db.commit()
        db.close()
    limpar()
    yield
    limpar()


class _RespostaComCabecalhos(_FakeResponse):
    def __init__(self, status_code, json_data, headers=None):
        super().__init__(status_code, json_data)
        self.headers = headers or {}


def _limite(status=403, **cabecalhos):
    return _RespostaComCabecalhos(status, {"message": "API rate limit exceeded for installation ID 99."},
                                  {"x-ratelimit-remaining": "0", **cabecalhos})


def _github_do_card(client, token, card_id):
    r = client.get(f"/cards/{card_id}/github", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def _no_github(chamadas):
    return [c for c in chamadas if "/repos/" in c[1]]


# Abrir o mesmo card de novo logo em seguida não chama o GitHub outra vez.
def test_secao_do_card_usa_cache_curto(client, admin_token, monkeypatch, modo_app, _sem_cards_no_github):
    chamadas = _usa_respostas(monkeypatch, _respostas_pr(runs=[_run("testes")]))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    primeira = _github_do_card(client, admin_token, card["id"])
    assert primeira["ci"]["situacao"] == "sucesso" and len(_no_github(chamadas)) == 4  # PR, revisões, CI, commits
    chamadas.clear()
    segunda = _github_do_card(client, admin_token, card["id"])
    assert _no_github(chamadas) == []
    assert segunda["ci"] == primeira["ci"] and segunda["titulo"] == "Minha PR"
    # passou a validade: busca de novo
    monkeypatch.setattr(gh.cache_ao_vivo, "validade", 0)
    _github_do_card(client, admin_token, card["id"])
    assert len(_no_github(chamadas)) == 4


# Link de repositório também usa o cache curto.
def test_link_de_repositorio_usa_cache_curto(client, admin_token, monkeypatch, modo_app, _sem_cards_no_github):
    respostas = {**_respostas_pr(),
                 "/repos/acme/kyndo/commits": _FakeResponse(200, []),
                 "/repos/acme/kyndo": _FakeResponse(200, {"full_name": "acme/kyndo", "default_branch": "main"})}
    chamadas = _usa_respostas(monkeypatch, respostas)
    card = _create_card(client, admin_token, "admin", github_url="https://github.com/acme/kyndo")
    assert _github_do_card(client, admin_token, card["id"])["nome_completo"] == "acme/kyndo"
    assert len(_no_github(chamadas)) == 2
    chamadas.clear()
    assert _github_do_card(client, admin_token, card["id"])["nome_completo"] == "acme/kyndo"
    assert _no_github(chamadas) == []


# A atualização em segundo plano não usa o cache da seção: busca no GitHub,
# decide os eventos pelo que veio de lá e o card aberto depois mostra o novo.
def test_atualizacao_ignora_o_cache_da_secao(client, admin_token, monkeypatch, modo_app, _sem_cards_no_github):
    _usa_respostas(monkeypatch, _respostas_pr(runs=[_run("testes")]))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    assert _github_do_card(client, admin_token, card["id"])["ci"]["situacao"] == "sucesso"  # guarda no cache curto

    _usa_respostas(monkeypatch, _respostas_pr(runs=[_run("testes", conclusion="failure")]))
    github_atualizacao.atualizar_prs_abertas()
    db = sessao_principal()
    try:
        acoes = [l.acao for l in db.query(AuditLogDB).filter(AuditLogDB.card_id == card["id"]).all()]
    finally:
        db.close()
    assert "github_ci_falhou" in acoes
    assert _github_do_card(client, admin_token, card["id"])["ci"]["situacao"] == "falha"


# Cota estourada: o card mostra o último resultado (com aviso) e as próximas
# aberturas não chamam o GitHub até a pausa passar; a atualização em segundo
# plano também espera, e o último resumo bom continua no quadro.
def test_limite_de_uso_serve_o_ultimo_resultado_e_pausa(client, admin_token, monkeypatch, modo_app, _sem_cards_no_github):
    _usa_respostas(monkeypatch, _respostas_pr(runs=[_run("testes")]))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    _github_do_card(client, admin_token, card["id"])
    monkeypatch.setattr(gh.cache_ao_vivo, "validade", 0)  # vencido: só serve como "último resultado"

    estourado = {**_respostas_pr(), "/pulls/42": _limite(**{"x-ratelimit-reset": str(int(time.time()) + 600)})}
    chamadas = _usa_respostas(monkeypatch, estourado)
    d = _github_do_card(client, admin_token, card["id"])
    assert d["titulo"] == "Minha PR" and d["ci"]["situacao"] == "sucesso"
    assert "limite de uso" in d["aviso_limite"] and "erro" not in d
    assert len(_no_github(chamadas)) == 1
    assert 590 <= gh.pausado("acme") <= 600

    chamadas.clear()
    d = _github_do_card(client, admin_token, card["id"])
    assert d["titulo"] == "Minha PR" and _no_github(chamadas) == []
    github_atualizacao.atualizar_prs_abertas()
    assert _no_github(chamadas) == []
    db = sessao_principal()
    try:
        linha = db.query(GithubPrDB).filter(GithubPrDB.chave == "acme/kyndo#42").first()
        assert linha.resumo["titulo"] == "Minha PR" and "Limite de uso" in linha.erro
    finally:
        db.close()


# Sem resultado guardado: erro amigável (e 429 também conta como limite).
def test_limite_de_uso_sem_cache_da_erro_amigavel(client, admin_token, monkeypatch, modo_app, _sem_cards_no_github):
    _usa_respostas(monkeypatch, {**_respostas_pr(), "/pulls/42": _limite(429, **{"retry-after": "30"})})
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    d = _github_do_card(client, admin_token, card["id"])
    assert d["erro"] == gh.msg_limite(429)
    assert 20 <= gh.pausado("acme") <= 30
    chamadas = _usa_respostas(monkeypatch, _respostas_pr())
    d = _github_do_card(client, admin_token, card["id"])
    assert "Limite de uso" in d["erro"] and _no_github(chamadas) == []


# 403 por falta de permissão (não de limite) continua como era: não pausa.
def test_403_sem_ser_limite_nao_pausa(client, admin_token, monkeypatch, modo_app, _sem_cards_no_github):
    _usa_respostas(monkeypatch, {**_respostas_pr(), "/pulls/42": _RespostaComCabecalhos(403, {"message": "Forbidden"})})
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    assert _github_do_card(client, admin_token, card["id"])["erro"] == "GitHub retornou 403"
    assert gh.pausado("acme") == 0


# O cache tem tamanho máximo (sai o mais antigo), validade e prazo do "último resultado".
def test_cache_curto_tamanho_e_expiracao(monkeypatch):
    agora = [1000.0]
    monkeypatch.setattr(gh.time, "time", lambda: agora[0])
    cache = gh.CacheCurto(validade=60, velho=600, maximo=2)
    cache.guardar("a", {"n": 1})
    cache.guardar("b", {"n": 2})
    cache.guardar("c", {"n": 3})
    assert cache.fresco("a") is None and cache.fresco("b") == {"n": 2}
    copia = cache.fresco("c")
    copia["n"] = 99  # mexer no que voltou não estraga o guardado
    assert cache.fresco("c") == {"n": 3}
    agora[0] += 61
    assert cache.fresco("c") is None and cache.ultimo("c") == {"n": 3}
    agora[0] += 600
    assert cache.ultimo("c") is None


# ------------------------------------------------------------------ chave do App

# O aviso de chave faltando não mostra o caminho do servidor.
def test_aviso_da_chave_sem_caminho(monkeypatch, tmp_path):
    monkeypatch.setattr(gh, "GITHUB_APP_ID", "123")
    monkeypatch.setattr(gh, "GITHUB_APP_CHAVE", str(tmp_path / "sumiu.pem"))
    aviso = gh.aviso_de_configuracao()
    assert "não foi encontrada" in aviso and "sumiu.pem" not in aviso and str(tmp_path) not in aviso


# Limite secundário sem retry-after traz o reset da cota da hora (que ainda
# sobra): a pausa é a padrão, não a hora inteira. Cota esgotada usa o reset.
def test_limite_secundario_pausa_pouco():
    reset = str(int(time.time()) + 3000)
    secundario = _RespostaComCabecalhos(403, {"message": "You have exceeded a secondary rate limit."},
                                        {"x-ratelimit-remaining": "4000", "x-ratelimit-reset": reset})
    assert gh._segundos_de_pausa(secundario) == gh.PAUSA_PADRAO
    esgotado = _RespostaComCabecalhos(403, {"message": "API rate limit exceeded"},
                                      {"x-ratelimit-remaining": "0", "x-ratelimit-reset": reset})
    assert 2900 <= gh._segundos_de_pausa(esgotado) <= 3000


# PR cuja lista de commits falhou não fica no cache curto: a próxima
# abertura busca de novo, em vez de mostrar a PR sem commits por 90 s.
def test_pr_sem_commits_por_falha_nao_vai_pro_cache(client, admin_token, monkeypatch, modo_app, _sem_cards_no_github):
    respostas = _respostas_pr()
    respostas["/pulls/42/commits"] = _FakeResponse(502, {})
    chamadas = _usa_respostas(monkeypatch, respostas)
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    primeira = _github_do_card(client, admin_token, card["id"])
    assert primeira["titulo"] == "Minha PR" and primeira["commits"] == []
    assert "commits_incompletos" not in primeira
    chamadas.clear()
    _github_do_card(client, admin_token, card["id"])
    assert _no_github(chamadas)  # buscou de novo
