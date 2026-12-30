"""Código dos cards (PRI-42) e PRs que se ligam sozinhas ao card por citar o
código no título ou no branch (Etapa 2, parte 1). Sem rede: API falsa de
test_github.py."""
import pytest

import github_atualizacao
import github_cliente as gh
from codigos import codigos_no_texto, numerar_cards, sugerir_prefixo
from database import sessao_painel, sessao_principal
from models import AuditLogDB, CardDB, CardPrDB, GithubPrDB
from tests.conftest import auth, create_user
from tests.test_github import _FakeResponse, _create_card, _mock_github_api
from tests.test_github_app import _pr, _respostas_pr, _usa_respostas, modo_app  # noqa: F401 — modo_app é fixture
from tests.test_paineis import _no, _painel_da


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


def _card(client, token, titulo="Card com código", **extra):
    return _create_card(client, token, "admin", titulo=titulo, **extra)


def _do_quadro(client, token, card_id, painel="principal"):
    cards = client.get("/cards", headers=_no(painel, token)).json()
    return next(c for c in cards if c["id"] == card_id)


def _url(numero):
    return f"https://github.com/acme/kyndo/pull/{numero}"


def _respostas_varredura(prs_listadas, detalhes):
    """Instalação + repositório acme/kyndo listando `prs_listadas`, e o
    detalhe de cada PR em `detalhes` ({número: pr}). O fake casa por
    substring na ordem do dict: o específico vem antes da lista de PRs."""
    r = {
        "/app/installations/99/access_tokens": _FakeResponse(201, {"token": "tok", "expires_at": "2099-01-01T00:00:00Z"}),
        "/app/installations": _FakeResponse(200, [{"id": 99, "account": {"login": "acme"}}]),
        "/installation/repositories": _FakeResponse(200, {"repositories": [{"name": "kyndo", "owner": {"login": "acme"}}]}),
        "/check-runs": _FakeResponse(200, {"check_runs": []}),
    }
    for n, pr in detalhes.items():
        r[f"/pulls/{n}/reviews"] = _FakeResponse(200, [])
        r[f"/pulls/{n}/commits"] = _FakeResponse(200, [])
        r[f"/pulls/{n}"] = _FakeResponse(200, pr)
    r["/repos/acme/kyndo/pulls"] = _FakeResponse(200, prs_listadas)
    return r


def _listada(numero, titulo, branch="feature/x"):
    return {"number": numero, "title": titulo, "head": {"ref": branch}}


def _ligadas(card_id, so_ativas=True):
    db = sessao_principal()
    try:
        q = db.query(CardPrDB).filter(CardPrDB.card_id == card_id)
        if so_ativas:
            q = q.filter(CardPrDB.desligado_por == None)  # noqa: E711
        return sorted(p.chave for p in q.all())
    finally:
        db.close()


def _logs(card_id, acao):
    db = sessao_principal()
    try:
        return db.query(AuditLogDB).filter(AuditLogDB.card_id == card_id, AuditLogDB.acao == acao).all()
    finally:
        db.close()


# --- prefixo e número ---------------------------------------------------------

def test_sugestao_de_prefixo():
    assert sugerir_prefixo("Principal") == "PRI"
    assert sugerir_prefixo("Área Técnica") == "ARE"
    assert sugerir_prefixo("123 Obras") == "OBR"
    assert sugerir_prefixo("!!") == "PNL" and sugerir_prefixo("x") == "PNL"
    assert sugerir_prefixo("Principal", {"PRI"}) == "PRI2"
    assert sugerir_prefixo("Primeiro", {"pri", "PRI2"}) == "PRI3"


def test_codigo_citado_no_titulo_ou_no_branch():
    assert codigos_no_texto("Corrige envio PRI-42", "feature/pri-7-ajuste") == {("PRI", 42), ("PRI", 7)}
    assert codigos_no_texto("PRI-42_ajuste") == {("PRI", 42)}
    assert codigos_no_texto("[PRI-3] e PRI-4") == {("PRI", 3), ("PRI", 4)}
    assert codigos_no_texto("XPRI-42") == {("XPRI", 42)}  # outro prefixo, não o PRI
    assert codigos_no_texto("PRI-420") == {("PRI", 420)}  # é o 420, não o 42
    assert codigos_no_texto("sem código", "", None) == set()


def test_card_novo_ganha_o_proximo_numero_e_o_codigo(client, admin_token):
    painel = client.get("/me/permissions", headers=auth(admin_token)).json()["painel"]
    assert painel["prefixo"] == "PRI"
    a = _card(client, admin_token)
    b = _card(client, admin_token)
    assert b["numero"] == a["numero"] + 1
    assert _do_quadro(client, admin_token, b["id"])["codigo"] == f"PRI-{b['numero']}"


def test_numero_de_card_excluido_nao_volta(client, admin_token):
    a = _card(client, admin_token)
    assert client.delete(f"/cards/{a['id']}", headers=auth(admin_token)).status_code == 200
    b = _card(client, admin_token)
    assert b["numero"] == a["numero"] + 1


def test_cards_antigos_sao_numerados_na_ordem_de_criacao():
    db = sessao_principal()
    try:
        # inseridos fora de ordem: o dia manda; no mesmo dia, a ordem de inserção
        for cid, dia in [("antigo-c", "05/03/2025"), ("antigo-a", "01/02/2025"), ("antigo-d", "05/03/2025"),
                         ("antigo-b", "10/02/2025")]:
            db.add(CardDB(id=cid, titulo=cid, status="col-1", data_criacao=dia, checklist=[], comentarios=[],
                          responsaveis=[]))
        db.commit()
        assert numerar_cards(db) == 4
        db.commit()
        nums = {c.id: c.numero for c in db.query(CardDB).filter(CardDB.id.like("antigo-%")).all()}
        assert nums["antigo-a"] < nums["antigo-b"] < nums["antigo-c"] < nums["antigo-d"]
        assert numerar_cards(db) == 0  # idempotente
    finally:
        db.query(CardDB).filter(CardDB.id.like("antigo-%")).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_superadmin_muda_o_prefixo_e_ele_e_unico(client, admin_token):
    outro = _painel_da(client, admin_token, "Zebra Prefixo")
    prefixo_do_outro = client.get("/me/permissions", headers=_no(outro, admin_token)).json()["painel"]["prefixo"]
    assert prefixo_do_outro == "ZEB"
    card = _card(client, admin_token)
    try:
        for ruim in ("x", "1AB", "ABCDEFG", "PR-1"):
            assert client.put("/painel", json={"prefixo": ruim}, headers=auth(admin_token)).status_code == 400, ruim
        r = client.put("/painel", json={"prefixo": "zeb"}, headers=auth(admin_token))
        assert r.status_code == 400 and "outro painel" in r.json()["detail"]

        r = client.put("/painel", json={"prefixo": "kyn"}, headers=auth(admin_token))
        assert r.status_code == 200 and r.json()["prefixo"] == "KYN"
        assert _do_quadro(client, admin_token, card["id"])["codigo"] == f"KYN-{card['numero']}"
    finally:
        assert client.put("/painel", json={"prefixo": "PRI"}, headers=auth(admin_token)).status_code == 200

    comum = create_user(client, admin_token, "comum_prefixo")
    assert client.put("/painel", json={"prefixo": "ABC"}, headers=auth(comum["token"])).status_code == 403


# --- PRs ligadas pelo código -----------------------------------------------------

def test_varredura_liga_as_prs_que_citam_o_codigo(client, admin_token, monkeypatch, modo_app):
    card = _card(client, admin_token)
    codigo = f"PRI-{card['numero']}"
    _usa_respostas(monkeypatch, _respostas_varredura(
        [_listada(42, f"Ajusta envio {codigo}"), _listada(43, "Outra coisa", branch=f"fix/{codigo.lower()}-teste"),
         _listada(44, "Sem código nenhum"), _listada(45, "ZZQ-1 é de painel que não existe")],
        {42: _pr(html_url=_url(42)), 43: _pr(html_url=_url(43), draft=True)},
    ))

    github_atualizacao.atualizar_prs_abertas()
    assert _ligadas(card["id"]) == ["acme/kyndo#42", "acme/kyndo#43"]
    assert len(_logs(card["id"], "github_pr_ligado")) == 2

    # o quadro junta as duas: cor da pior (rascunho = amarelo) e uma linha por PR
    sinal = _do_quadro(client, admin_token, card["id"])["github"]
    assert sinal["cor"] == "amarelo" and sinal["url"] == _url(43)
    assert [p["nome"] for p in sinal["prs"]] == ["kyndo#43", "kyndo#42"]
    assert sinal["motivos"] == ["kyndo#43: Rascunho", "kyndo#42: Aberta, sem pendências"]

    # rodar de novo não duplica nada
    github_atualizacao.atualizar_prs_abertas()
    assert _ligadas(card["id"]) == ["acme/kyndo#42", "acme/kyndo#43"]
    assert len(_logs(card["id"], "github_pr_ligado")) == 2


def test_pr_do_link_do_card_nao_aparece_duas_vezes(client, admin_token, monkeypatch, modo_app):
    card = _card(client, admin_token, github_url=_url(42))
    _usa_respostas(monkeypatch, _respostas_varredura([_listada(42, f"PRI-{card['numero']} envio")],
                                                     {42: _pr(html_url=_url(42))}))
    github_atualizacao.atualizar_prs_abertas()
    assert _ligadas(card["id"]) == []
    assert len(_do_quadro(client, admin_token, card["id"])["github"]["prs"]) == 1


def test_secao_do_card_traz_as_prs_ligadas_pelo_codigo(client, admin_token, monkeypatch, modo_app):
    card = _card(client, admin_token)
    _usa_respostas(monkeypatch, _respostas_varredura([_listada(42, f"PRI-{card['numero']}")],
                                                     {42: _pr(html_url=_url(42), title="Envio de e-mail")}))
    github_atualizacao.atualizar_prs_abertas()

    d = client.get(f"/cards/{card['id']}/github", headers=auth(admin_token)).json()
    assert d["linked"] is False and d["configurado"] is True and d["pode_desligar"] is True
    assert d["codigo"] == f"PRI-{card['numero']}"
    [pr] = d["automaticas"]
    assert pr["chave"] == "acme/kyndo#42" and pr["titulo"] == "Envio de e-mail" and pr["url"] == _url(42)
    assert pr["estado"] == "aberta" and pr["commits"] == []


def test_desligar_tira_a_pr_e_a_varredura_nao_liga_de_novo(client, admin_token, monkeypatch, modo_app):
    card = _card(client, admin_token)
    _usa_respostas(monkeypatch, _respostas_varredura([_listada(42, f"PRI-{card['numero']}")],
                                                     {42: _pr(html_url=_url(42))}))
    github_atualizacao.atualizar_prs_abertas()
    assert _ligadas(card["id"]) == ["acme/kyndo#42"]

    comum = create_user(client, admin_token, "comum_desliga_pr")
    corpo = {"chave": "acme/kyndo#42"}
    assert client.post(f"/cards/{card['id']}/github/desligar", json=corpo, headers=auth(comum["token"])).status_code == 403
    assert client.post(f"/cards/{card['id']}/github/desligar", json={"chave": "acme/kyndo#1"},
                       headers=auth(admin_token)).status_code == 404
    assert client.post(f"/cards/{card['id']}/github/desligar", json=corpo, headers=auth(admin_token)).status_code == 200

    assert _ligadas(card["id"]) == []
    assert len(_logs(card["id"], "github_pr_desligado")) == 1
    github_atualizacao.atualizar_prs_abertas()
    assert _ligadas(card["id"]) == [] and _ligadas(card["id"], so_ativas=False) == ["acme/kyndo#42"]
    assert _do_quadro(client, admin_token, card["id"])["github"] is None


def test_token_pessoal_nao_varre_repositorios(client, admin_token, monkeypatch):
    card = _card(client, admin_token)
    chamadas = _mock_github_api(monkeypatch, _respostas_pr())
    github_atualizacao.atualizar_prs_abertas()
    assert not any("/app/installations" in c[1] or c[1].endswith("/pulls") for c in chamadas)
    assert _ligadas(card["id"]) == []


def test_clonar_para_outro_painel_leva_as_prs_ligadas(client, admin_token):
    pid = _painel_da(client, admin_token, "Quokka das PRs")
    card = _card(client, admin_token)
    db = sessao_principal()
    try:
        db.add(CardPrDB(card_id=card["id"], chave="acme/kyndo#42", url=_url(42), ligado_em="2026-12-18T10:00:00"))
        db.commit()
    finally:
        db.close()

    r = client.post(f"/cards/{card['id']}/enviar", json={"painel_id": pid, "coluna_id": "col-1", "modo": "clonar"},
                    headers=auth(admin_token))
    assert r.status_code == 200, r.text
    novo = _do_quadro(client, admin_token, r.json()["card_id"], painel=pid)
    assert novo["codigo"] == "QUO-1"  # numeração própria do painel de destino
    destino = sessao_painel(pid)
    try:
        assert [p.chave for p in destino.query(CardPrDB).filter(CardPrDB.card_id == novo["id"]).all()] == ["acme/kyndo#42"]
    finally:
        destino.close()


def test_sinal_de_varias_prs():
    def resumo(numero, cor, motivos, estado="aberta"):
        return {"repo": "kyndo", "numero": numero, "url": _url(numero), "estado": estado,
                "sinal": {"cor": cor, "motivos": motivos}}
    assert gh.sinal_dos_prs([None]) is None
    s = gh.sinal_dos_prs([resumo(1, "roxo", ["Mergeada"], "mergeada"), resumo(2, "vermelho", ["CI falhou", "Rascunho"]), None])
    assert s["cor"] == "vermelho" and s["url"] == _url(2)
    assert s["motivos"] == ["kyndo#2: CI falhou, Rascunho", "kyndo#1: Mergeada"]
