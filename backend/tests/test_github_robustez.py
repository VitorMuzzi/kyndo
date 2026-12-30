"""GitHub instável (v3.3.1): falha parcial da API não vira aviso repetido,
uma PR com resposta estranha não derruba a rodada do painel e chave .pem
inválida vira mensagem, não erro 500."""
import pytest

import github_atualizacao
import github_cliente as gh
import tests.test_github as tg
from database import sessao_principal
from models import AuditLogDB, CardDB, CardPrDB, GithubPrDB
from tests.test_github import _FakeResponse, _create_card
from tests.test_github_app import PR_URL, _pr, _respostas_pr, _review, _run, _usa_respostas, modo_app  # noqa: F401


@pytest.fixture(autouse=True)
def _limpa():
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


def _historico(card_id):
    db = sessao_principal()
    try:
        return [(l.acao, l.detalhe) for l in db.query(AuditLogDB)
                .filter(AuditLogDB.card_id == card_id, AuditLogDB.acao.like("github\\_%", escape="\\")).all()
                if l.acao != "github_url_alterado"]
    finally:
        db.close()


def _cache():
    db = sessao_principal()
    try:
        return {g.chave: (g.resumo, g.erro) for g in db.query(GithubPrDB).all()}
    finally:
        db.close()


# Revisões e CI que não vêm numa rodada (limite da API, 502) não podem gravar
# "sem revisão"/"sem CI" como verdade: na rodada seguinte, sem nada ter
# mudado no GitHub, saíam de novo "CI falhou" e "aprovado".
def test_falha_parcial_da_api_nao_repete_avisos(client, admin_token, monkeypatch, modo_app):
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    bom = dict(runs=[_run("testes", conclusion="failure")], reviews=[_review("ana", "APPROVED")])
    _usa_respostas(monkeypatch, _respostas_pr(**bom))
    github_atualizacao.atualizar_prs_abertas()  # primeira: só guarda
    assert _historico(card["id"]) == []
    resumo_bom = _cache()["acme/kyndo#42"][0]

    ruim = _respostas_pr(**bom)
    ruim["/pulls/42/reviews"] = _FakeResponse(502, {})
    ruim["/check-runs"] = _FakeResponse(403, {"message": "API rate limit exceeded"})
    _usa_respostas(monkeypatch, ruim)
    github_atualizacao.atualizar_prs_abertas()
    resumo, erro = _cache()["acme/kyndo#42"]
    assert erro and "502" in erro
    assert resumo == resumo_bom  # o último resumo bom continua no quadro

    _usa_respostas(monkeypatch, _respostas_pr(**bom))  # nada mudou no GitHub
    github_atualizacao.atualizar_prs_abertas()
    assert _historico(card["id"]) == []
    assert _cache()["acme/kyndo#42"][1] is None


class _RespostaSemJson(_FakeResponse):
    def json(self):
        raise ValueError("Expecting value: line 1 column 1 (char 0)")


# Uma PR que responde algo que não é JSON vira erro só dela: as outras PRs do
# painel são atualizadas e a PR ligada pelo código fica ligada.
def test_uma_pr_estranha_nao_derruba_o_painel(client, admin_token, monkeypatch, modo_app):
    a = _create_card(client, admin_token, "admin", github_url=PR_URL)
    _create_card(client, admin_token, "admin", github_url="https://github.com/acme/kyndo/pull/7")
    db = sessao_principal()
    numero_a = db.query(CardDB).filter(CardDB.id == a["id"]).first().numero
    db.close()
    base = _respostas_pr()
    respostas = {
        "/app/installations/99/access_tokens": base["/app/installations/99/access_tokens"],
        "/app/installations": _FakeResponse(200, [{"id": 99, "account": {"login": "acme"}}]),
        "/installation/repositories": _FakeResponse(200, {"repositories": [{"name": "kyndo", "owner": {"login": "acme"}}]}),
        "/pulls/7": _RespostaSemJson(200, None),
        **{k: v for k, v in base.items() if k not in ("/app/installations/99/access_tokens", "/app/installations")},
    }
    lista = _FakeResponse(200, [{"number": 99, "title": f"PRI-{numero_a} ajuste", "head": {"ref": "x"}}])

    class Cliente(tg._FakeClient):
        def get(self, url, headers=None, params=None):
            if url.endswith("/repos/acme/kyndo/pulls"):
                return lista
            return super().get(url, headers, params)
    monkeypatch.setattr(gh.httpx, "Client", lambda *x, **k: Cliente(respostas))

    github_atualizacao.atualizar_prs_abertas()
    cache = _cache()
    db = sessao_principal()
    ligadas = db.query(CardPrDB).filter(CardPrDB.card_id == a["id"]).count()
    db.close()
    assert ligadas == 1
    assert "acme/kyndo#42" in cache and cache["acme/kyndo#42"][1] is None
    assert cache["acme/kyndo#7"][1] == "Resposta inesperada do GitHub"


# Arquivo .pem que não é chave privada: mensagem de acesso, não erro 500.
def test_chave_pem_invalida_vira_mensagem(tmp_path, monkeypatch):
    pem = tmp_path / "chave.pem"
    pem.write_bytes(b"isto nao e uma chave")
    monkeypatch.setattr(gh, "GITHUB_APP_ID", "1")
    monkeypatch.setattr(gh, "GITHUB_APP_CHAVE", str(pem))
    with pytest.raises(gh.SemAcessoGithub):
        gh._jwt_do_app()


# App instalado antes de ganhar a permissão Checks: o GitHub dá 403 no CI.
# A PR fica sem CI (como antes), não com erro em toda rodada. 403 por limite
# de uso continua erro (o último resumo bom fica).
def test_ci_sem_permissao_fica_sem_ci_e_limite_continua_erro(client, admin_token, monkeypatch, modo_app):
    _create_card(client, admin_token, "admin", github_url=PR_URL)
    sem_permissao = _respostas_pr()
    sem_permissao["/check-runs"] = _FakeResponse(403, {"message": "Resource not accessible by integration"})
    _usa_respostas(monkeypatch, sem_permissao)
    github_atualizacao.atualizar_prs_abertas()
    resumo, erro = _cache()["acme/kyndo#42"]
    assert erro is None and resumo["ci"] is None

    limite = _respostas_pr()
    limite["/check-runs"] = _FakeResponse(403, {"message": "API rate limit exceeded for installation"})
    _usa_respostas(monkeypatch, limite)
    github_atualizacao.atualizar_prs_abertas()
    assert "403" in (_cache()["acme/kyndo#42"][1] or "")
