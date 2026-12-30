"""Acontecimentos nas pull requests (Etapa 2, parte 2): o que muda entre duas
consultas vira histórico do card e aviso no sininho. Sem rede: API falsa de
test_github.py."""
import pytest

import github_atualizacao
import github_cliente as gh
from database import sessao_principal
from github_eventos import comparar
from models import AuditLogDB, CardDB, CardPrDB, GithubPrDB, NotificacaoDB
from tests.conftest import auth, create_user, login
from tests.test_github import _create_card
from tests.test_github_app import PR_URL, _pr, _respostas_pr, _review, _run, _usa_respostas, modo_app  # noqa: F401


@pytest.fixture(autouse=True)
def _limpa_estado():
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


# --- comparar dois resumos ------------------------------------------------------

def _resumo(estado="aberta", ci=None, sha="a1", aprovaram=(), alteracao=(), pedidos=()):
    return {"repo": "kyndo", "numero": 42, "estado": estado, "sha": sha,
            "ci": {"situacao": ci, "jobs": [{"nome": "testes", "situacao": ci}]} if ci else None,
            "revisao": {"aprovaram": list(aprovaram), "pediram_alteracao": list(alteracao), "pedidos": list(pedidos)}}


def _acoes(antes, depois):
    return [(e.acao, e.texto) for e in comparar(antes, depois)]


def test_primeira_consulta_nao_gera_evento():
    assert comparar(None, _resumo(ci="falha", aprovaram=["ana"])) == []


def test_eventos_de_estado():
    assert _acoes(_resumo(), _resumo(estado="mergeada")) == [("github_pr_mergeado", "kyndo#42 foi mergeado")]
    assert _acoes(_resumo(), _resumo(estado="fechada")) == [("github_pr_fechado", "kyndo#42 foi fechado sem merge")]
    assert _acoes(_resumo(estado="fechada"), _resumo()) == [("github_pr_reaberto", "kyndo#42 foi reaberto")]
    assert _acoes(_resumo(), _resumo()) == []


def test_ci_falhou_so_avisa_de_novo_em_commit_novo():
    assert _acoes(_resumo(ci="sucesso"), _resumo(ci="falha")) == [("github_ci_falhou", "CI falhou no kyndo#42: testes")]
    assert _acoes(_resumo(ci="falha"), _resumo(ci="falha")) == []  # mesma falha, mesmo commit
    assert _acoes(_resumo(ci="falha", sha="a1"), _resumo(ci="falha", sha="b2"))[0][0] == "github_ci_falhou"
    assert _acoes(_resumo(ci="falha"), _resumo(ci="sucesso")) == [("github_ci_passou", "CI voltou a passar no kyndo#42")]
    # resumo guardado antes da 3.3 (sem sha) não dispara aviso repetido
    assert _acoes({**_resumo(ci="falha"), "sha": None}, _resumo(ci="falha", sha="b2")) == []


def test_eventos_de_revisao():
    assert _acoes(_resumo(aprovaram=["ana"]), _resumo(aprovaram=["ana", "caio"], alteracao=["bia"], pedidos=["dani"])) == [
        ("github_pr_aprovado", "caio aprovou o kyndo#42"),
        ("github_alteracao_pedida", "bia pediu alteração no kyndo#42"),
        ("github_revisao_pedida", "Revisão do kyndo#42 pedida a dani"),
    ]


# --- histórico e avisos ---------------------------------------------------------

def _avisos(user_id, card_id):
    db = sessao_principal()
    try:
        return [(n.tipo, n.texto) for n in db.query(NotificacaoDB).filter(NotificacaoDB.user_id == user_id,
                                                                            NotificacaoDB.card_id == card_id,
                                                                            NotificacaoDB.tipo.like("github%")).all()]
    finally:
        db.close()


def _historico(card_id):
    db = sessao_principal()
    try:
        return sorted((l.usuario, l.acao, l.detalhe) for l in db.query(AuditLogDB)
                      .filter(AuditLogDB.card_id == card_id, AuditLogDB.acao.like("github%")).all())
    finally:
        db.close()


def _admin_id(client, admin_token):
    return login(client, "admin", "admin")["id"]


def test_acontecimentos_viram_historico_e_aviso(client, admin_token, monkeypatch, modo_app):
    caio = create_user(client, admin_token, "caio_eventos_gh")
    bia = create_user(client, admin_token, "bia_eventos_gh")
    fora = create_user(client, admin_token, "fora_eventos_gh")  # não é responsável nem segue
    # caio é o "ana" no GitHub: não recebe aviso da própria aprovação
    assert client.put("/me/github", json={"login": "@Ana"}, headers=auth(caio["token"])).json()["github_login"] == "ana"
    assert client.put("/me/github", json={"login": "Bia-GH"}, headers=auth(bia["token"])).status_code == 200
    card = _create_card(client, admin_token, "admin", github_url=PR_URL, responsaveis=["admin", "caio_eventos_gh"])

    _usa_respostas(monkeypatch, _respostas_pr(runs=[_run("testes")]))
    github_atualizacao.atualizar_prs_abertas()  # primeira consulta: só guarda
    assert _historico(card["id"]) == []

    _usa_respostas(monkeypatch, _respostas_pr(runs=[_run("testes", conclusion="failure")],
                                              reviews=[_review("ana", "APPROVED")],
                                              pr=_pr(requested_reviewers=[{"login": "Bia-GH"}])))
    github_atualizacao.atualizar_prs_abertas()
    assert _historico(card["id"]) == [
        ("GitHub", "github_ci_falhou", "CI falhou no kyndo#42: testes"),
        ("GitHub", "github_pr_aprovado", "ana aprovou o kyndo#42"),
        ("GitHub", "github_revisao_pedida", "Revisão do kyndo#42 pedida a Bia-GH"),
    ]

    admin_id = _admin_id(client, admin_token)
    assert sorted(t for _, t in _avisos(admin_id, card["id"])) == ["CI falhou no kyndo#42: testes", "ana aprovou o kyndo#42"]
    assert [t for _, t in _avisos(caio["id"], card["id"])] == ["CI falhou no kyndo#42: testes"]
    [(tipo, texto)] = _avisos(bia["id"], card["id"])
    assert tipo == "github_revisao" and "kyndo#42" in texto and "Minha PR" in texto
    assert _avisos(fora["id"], card["id"]) == []

    # nada mudou: nada novo
    github_atualizacao.atualizar_prs_abertas()
    assert len(_historico(card["id"])) == 3

    # o histórico aparece na seção GitHub do card
    d = client.get(f"/cards/{card['id']}/github", headers=auth(admin_token)).json()
    assert {e["acao"] for e in d["eventos"]} == {"github_ci_falhou", "github_pr_aprovado", "github_revisao_pedida"}


def test_abrir_o_card_tambem_registra_o_que_mudou(client, admin_token, monkeypatch, modo_app):
    card = _create_card(client, admin_token, "admin", github_url=PR_URL)
    _usa_respostas(monkeypatch, _respostas_pr())
    client.get(f"/cards/{card['id']}/github", headers=auth(admin_token))
    gh.limpar_caches()  # passou o tempo do cache curto da seção (v3.3.2)
    _usa_respostas(monkeypatch, _respostas_pr(pr=_pr(state="closed", merged=True)))
    d = client.get(f"/cards/{card['id']}/github", headers=auth(admin_token)).json()
    assert [e["texto"] for e in d["eventos"]] == ["kyndo#42 foi mergeado"]
    assert ("github", "kyndo#42 foi mergeado") in _avisos(_admin_id(client, admin_token), card["id"])
    db = sessao_principal()
    try:
        aviso = db.query(NotificacaoDB).filter(NotificacaoDB.card_id == card["id"], NotificacaoDB.tipo == "github").first()
        assert aviso.titulo == 'GitHub: "Card com PR"'
    finally:
        db.close()


def test_usuario_do_github_valida_e_e_unico(client, admin_token):
    a = create_user(client, admin_token, "gh_login_a")
    b = create_user(client, admin_token, "gh_login_b")
    for ruim in ("-ana", "ana-", "an--a", "ana silva", "a" * 40):
        assert client.put("/me/github", json={"login": ruim}, headers=auth(a["token"])).status_code == 400, ruim
    assert client.put("/me/github", json={"login": "Unico-Login"}, headers=auth(a["token"])).status_code == 200
    r = client.put("/me/github", json={"login": "unico-login"}, headers=auth(b["token"]))
    # a mensagem não diz de quem é o login (v3.3.2)
    assert r.status_code == 400 and "já está cadastrado" in r.json()["detail"] and "gh_login_a" not in r.json()["detail"]
    assert client.get("/me/conta", headers=auth(a["token"])).json()["github_login"] == "unico-login"
    assert client.put("/me/github", json={"login": ""}, headers=auth(a["token"])).json()["github_login"] is None
