"""GitHub App, revisões, CI e o sinal do card no quadro (Etapa 1 da integração).
Tudo com a API falsa de test_github.py, sem rede."""
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

import github_atualizacao
import github_cliente as gh
from database import sessao_principal
from models import CardDB, CardPrDB, GithubPrDB
from tests.conftest import auth
from tests.test_github import _FakeClient, _FakeResponse, _create_card, _mock_github_api

PR_URL = "https://github.com/acme/kyndo/pull/42"


# Cada teste começa sem instalação/token guardados, sem cache de PR e sem
# cards de outros testes apontando pro GitHub (a atualização passa por todos).
@pytest.fixture(autouse=True)
def _limpa_estado():
    gh._instalacoes.clear()
    gh._tokens.clear()
    db = sessao_principal()
    db.query(GithubPrDB).delete()
    db.query(CardPrDB).delete()
    db.query(CardDB).update({"github_url": None})
    db.commit()
    db.close()
    yield
    gh._instalacoes.clear()
    gh._tokens.clear()


# Liga o modo App com uma chave RSA de verdade num arquivo temporário.
@pytest.fixture
def modo_app(monkeypatch, tmp_path):
    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = tmp_path / "github-app.pem"
    pem.write_bytes(chave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
    monkeypatch.setattr(gh, "GITHUB_APP_ID", "123")
    monkeypatch.setattr(gh, "GITHUB_APP_CHAVE", str(pem))
    monkeypatch.setattr(gh, "GITHUB_TOKEN", "")


def _usa_respostas(monkeypatch, responses):
    chamadas = []
    monkeypatch.setattr(gh.httpx, "Client", lambda *a, **kw: _FakeClient(responses, chamadas))
    return chamadas


def _pr(**extra):
    return {"state": "open", "merged": False, "draft": False, "mergeable": True, "title": "Minha PR",
            "html_url": PR_URL, "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-02T10:00:00Z",
            "user": {"login": "fulano"}, "head": {"sha": "abc123", "ref": "feature/x"}, "base": {"ref": "main"},
            "requested_reviewers": [], "requested_teams": [], **extra}


def _run(nome, status="completed", conclusion="success"):
    return {"name": nome, "status": status, "conclusion": conclusion, "html_url": f"https://github.com/run/{nome}",
            "started_at": "2026-12-02T10:00:00Z", "completed_at": "2026-12-02T10:01:30Z"}


# Respostas da PR 42, da mais específica pra menos (o fake casa por substring).
def _respostas_pr(pr=None, reviews=None, runs=None, instalacao=True):
    r = {
        "/orgs/acme/installation": _FakeResponse(200 if instalacao else 404, {"id": 99}),
        "/users/acme/installation": _FakeResponse(404, {}),
        "/app/installations/99/access_tokens": _FakeResponse(201, {"token": "tok-da-instalacao",
                                                                   "expires_at": "2099-01-01T00:00:00Z"}),
        "/app/installations": _FakeResponse(200, []),  # varredura por código: nenhum repositório
        "/pulls/42/reviews": _FakeResponse(200, reviews or []),
        "/pulls/42/commits": _FakeResponse(200, []),
        "/check-runs": _FakeResponse(200, {"total_count": len(runs or []), "check_runs": runs or []}),
        "/pulls/42": _FakeResponse(200, pr or _pr()),
    }
    return r


def _github_do_card(client, token, card_id):
    r = client.get(f"/cards/{card_id}/github", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def _sinal_no_quadro(client, token, card_id):
    cards = client.get("/cards", headers=auth(token)).json()
    return next(c for c in cards if c["id"] == card_id)["github"]


# --- GitHub App ---------------------------------------------------------------

def test_app_troca_o_jwt_pelo_token_da_instalacao_e_le_o_ci(client, admin_token, monkeypatch, modo_app):
    chamadas = _usa_respostas(monkeypatch, _respostas_pr(runs=[_run("testes"), _run("lint")]))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)

    d = _github_do_card(client, admin_token, card["id"])
    assert d["ci_disponivel"] is True
    assert d["ci"]["situacao"] == "sucesso"
    assert [j["nome"] for j in d["ci"]["jobs"]] == ["lint", "testes"]
    assert d["ci"]["jobs"][0]["duracao"] == 90
    assert d["sinal"]["cor"] == "verde"
    # a instalação é achada com o JWT e o resto vai com o token da instalação
    inst = next(c for c in chamadas if "/orgs/acme/installation" in c[1])
    assert inst[2].startswith("Bearer ey")  # JWT
    assert all(c[2] == "Bearer tok-da-instalacao" for c in chamadas if "/repos/acme/kyndo" in c[1])

    # segunda consulta reaproveita o token (não pede outro)
    _github_do_card(client, admin_token, card["id"])
    assert sum(1 for c in chamadas if "access_tokens" in c[1]) == 1


def test_app_nao_instalado_na_organizacao_explica(client, admin_token, monkeypatch, modo_app):
    _usa_respostas(monkeypatch, _respostas_pr(instalacao=False))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    d = _github_do_card(client, admin_token, card["id"])
    assert "não está instalado" in d["erro"] and "acme" in d["erro"]


# O aviso diz que a chave falta; o caminho dela no servidor fica só no log (v3.3.2).
def test_app_id_sem_a_chave_avisa_sem_mostrar_o_caminho(client, admin_token, monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(gh, "GITHUB_APP_ID", "123")
    monkeypatch.setattr(gh, "GITHUB_APP_CHAVE", str(tmp_path / "nao-existe.pem"))
    monkeypatch.setattr(gh, "GITHUB_TOKEN", "")
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    with caplog.at_level("WARNING", logger="kyndo.github"):
        d = _github_do_card(client, admin_token, card["id"])
    assert d["configurado"] is False
    assert "chave do App não foi encontrada" in d["aviso"]
    assert "nao-existe.pem" not in d["aviso"] and str(tmp_path) not in d["aviso"]
    assert "nao-existe.pem" in caplog.text


def test_token_pessoal_nao_tenta_ler_o_ci(client, admin_token, monkeypatch):
    chamadas = _mock_github_api(monkeypatch, _respostas_pr(runs=[_run("testes", conclusion="failure")]))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    d = _github_do_card(client, admin_token, card["id"])
    assert d["ci_disponivel"] is False and d["ci"] is None
    assert not any("check-runs" in c[1] for c in chamadas)


# --- revisões, CI e o sinal ------------------------------------------------

def _review(login, state):
    return {"user": {"login": login}, "state": state}


@pytest.mark.parametrize("pr, reviews, runs, cor, motivo", [
    (_pr(), [], [_run("testes", conclusion="failure")], "vermelho", "CI falhou"),
    (_pr(), [_review("ana", "CHANGES_REQUESTED")], [], "vermelho", "Alteração pedida por ana"),
    (_pr(mergeable=False), [], [], "vermelho", "Conflito com o branch de destino"),
    (_pr(), [], [_run("testes", status="in_progress", conclusion=None)], "amarelo", "CI rodando"),
    (_pr(requested_reviewers=[{"login": "bia"}]), [], [], "amarelo", "Esperando revisão de bia"),
    (_pr(draft=True), [], [], "amarelo", "Rascunho"),
    (_pr(), [_review("ana", "APPROVED")], [_run("testes")], "verde", "Aprovada por ana"),
    (_pr(), [], [], "verde", "Aberta, sem pendências"),
    (_pr(state="closed", merged=True), [], [], "roxo", "Mergeada"),
    (_pr(state="closed"), [], [], "cinza", "Fechada sem merge"),
])
def test_sinal_da_pr(client, admin_token, monkeypatch, modo_app, pr, reviews, runs, cor, motivo):
    _usa_respostas(monkeypatch, _respostas_pr(pr=pr, reviews=reviews, runs=runs))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    d = _github_do_card(client, admin_token, card["id"])
    assert d["sinal"]["cor"] == cor
    assert motivo in d["sinal"]["motivos"]


def test_sinal_vermelho_tambem_conta_o_que_esta_esperando(client, admin_token, monkeypatch, modo_app):
    _usa_respostas(monkeypatch, _respostas_pr(pr=_pr(requested_reviewers=[{"login": "bia"}]),
                                              runs=[_run("testes", conclusion="failure")]))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    sinal = _github_do_card(client, admin_token, card["id"])["sinal"]
    assert sinal == {"cor": "vermelho", "motivos": ["CI falhou", "Esperando revisão de bia"]}


def test_revisao_usa_a_ultima_decisao_e_quem_foi_chamado_de_novo_fica_pendente(client, admin_token, monkeypatch, modo_app):
    reviews = [
        _review("ana", "CHANGES_REQUESTED"), _review("ana", "COMMENTED"), _review("ana", "APPROVED"),  # ana aprovou no fim
        _review("caio", "APPROVED"),  # caio aprovou, mas foi chamado de novo
    ]
    _usa_respostas(monkeypatch, _respostas_pr(pr=_pr(requested_reviewers=[{"login": "caio"}]), reviews=reviews))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    rev = _github_do_card(client, admin_token, card["id"])["revisao"]
    assert rev == {"situacao": "pendente", "pedidos": ["caio"], "aprovaram": ["ana"], "pediram_alteracao": []}


def test_ci_mostra_primeiro_o_job_que_falhou(client, admin_token, monkeypatch, modo_app):
    runs = [_run("build"), _run("testes", conclusion="failure"), _run("deploy", conclusion="skipped")]
    _usa_respostas(monkeypatch, _respostas_pr(runs=runs))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    ci = _github_do_card(client, admin_token, card["id"])["ci"]
    assert ci["situacao"] == "falha"
    assert [(j["nome"], j["situacao"]) for j in ci["jobs"]] == [("testes", "falha"), ("build", "sucesso"), ("deploy", "pulado")]


# --- quadro ---------------------------------------------------------------------

def test_quadro_mostra_o_sinal_guardado_sem_chamar_o_github(client, admin_token, monkeypatch, modo_app):
    _usa_respostas(monkeypatch, _respostas_pr(runs=[_run("testes", conclusion="failure")]))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    assert _sinal_no_quadro(client, admin_token, card["id"]) is None  # nada guardado ainda

    _github_do_card(client, admin_token, card["id"])  # abrir o card guarda o resumo

    # a lista do quadro não pode chamar o GitHub
    monkeypatch.setattr(gh.httpx, "Client", lambda *a, **kw: pytest.fail("o quadro chamou o GitHub"))
    sinal = _sinal_no_quadro(client, admin_token, card["id"])
    assert sinal["cor"] == "vermelho" and sinal["motivos"] == ["CI falhou"] and sinal["url"] == PR_URL
    assert sinal["prs"] == [{"estado": "aberta", "cor": "vermelho", "motivos": ["CI falhou"], "ci": "falha",
                             "revisao": "sem", "url": PR_URL, "nome": "kyndo#42"}]


def test_card_com_link_de_repositorio_nao_tem_sinal(client, admin_token):
    card = _create_card(client, admin_token, "admin", github_url="https://github.com/acme/kyndo")
    assert _sinal_no_quadro(client, admin_token, card["id"]) is None


# --- atualização em segundo plano ---------------------------------------------

def test_atualizacao_guarda_as_prs_abertas_e_pula_as_mergeadas(client, admin_token, monkeypatch, modo_app):
    aberta = _create_card(client, admin_token, "admin", github_url=PR_URL)
    mergeada = _create_card(client, admin_token, "admin", github_url="https://github.com/acme/kyndo/pull/7")
    respostas = {
        **_respostas_pr(reviews=[_review("ana", "APPROVED")]),
        "/pulls/7/reviews": _FakeResponse(200, []),
        "/pulls/7": _FakeResponse(200, _pr(state="closed", merged=True)),
    }
    respostas = {k: respostas[k] for k in ["/orgs/acme/installation", "/app/installations/99/access_tokens",
                                            "/app/installations",
                                            "/pulls/42/reviews", "/pulls/7/reviews", "/check-runs",
                                            "/pulls/42", "/pulls/7"]}
    chamadas = _usa_respostas(monkeypatch, respostas)

    assert github_atualizacao.atualizar_prs_abertas() >= 2
    assert _sinal_no_quadro(client, admin_token, aberta["id"])["cor"] == "verde"
    assert _sinal_no_quadro(client, admin_token, mergeada["id"])["cor"] == "roxo"

    # na rodada seguinte a mergeada não é buscada de novo; a aberta é
    chamadas.clear()
    github_atualizacao.atualizar_prs_abertas()
    assert any(c[1].endswith("/pulls/42") for c in chamadas)
    assert not any("/pulls/7" in c[1] for c in chamadas)


def test_atualizacao_tira_do_cache_a_pr_que_nenhum_card_aponta(client, admin_token, monkeypatch, modo_app):
    _usa_respostas(monkeypatch, _respostas_pr())
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    github_atualizacao.atualizar_prs_abertas()
    db = sessao_principal()
    try:
        assert db.query(GithubPrDB).filter(GithubPrDB.chave == "acme/kyndo#42").first() is not None
        # todos os cards com essa PR passam a apontar pro repositório
        db.query(CardDB).filter(CardDB.github_url == PR_URL).update({"github_url": "https://github.com/acme/kyndo"})
        db.commit()
    finally:
        db.close()

    github_atualizacao.atualizar_prs_abertas()
    db = sessao_principal()
    try:
        assert db.query(GithubPrDB).filter(GithubPrDB.chave == "acme/kyndo#42").first() is None
    finally:
        db.close()
    assert _sinal_no_quadro(client, admin_token, card["id"]) is None


def test_erro_na_atualizacao_mantem_o_ultimo_sinal(client, admin_token, monkeypatch, modo_app):
    _usa_respostas(monkeypatch, _respostas_pr(runs=[_run("testes")]))
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    github_atualizacao.atualizar_prs_abertas()
    assert _sinal_no_quadro(client, admin_token, card["id"])["cor"] == "verde"

    _usa_respostas(monkeypatch, {**_respostas_pr(), "/pulls/42/reviews": _FakeResponse(200, []),
                                 "/pulls/42": _FakeResponse(500, {})})
    github_atualizacao.atualizar_prs_abertas()
    assert _sinal_no_quadro(client, admin_token, card["id"])["cor"] == "verde"


def test_sem_app_nem_token_a_atualizacao_nao_faz_nada(monkeypatch):
    monkeypatch.setattr(gh, "GITHUB_APP_ID", "")
    monkeypatch.setattr(gh, "GITHUB_TOKEN", "")
    monkeypatch.setattr(gh.httpx, "Client", lambda *a, **kw: pytest.fail("chamou o GitHub sem configuração"))
    assert github_atualizacao.atualizar_prs_abertas() == 0
