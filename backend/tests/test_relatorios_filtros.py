"""Filtros da caixa de relatórios recebidos do gestor: pessoa, período,
texto e situação (não lidos / resposta nova)."""
from tests.conftest import auth, create_user
from tests.test_relatorios import _gestor_com_cargo


def _enviar(client, autor, gestor, dia, texto):
    client.put(f"/relatorios/dia/{dia}", json={"conteudo": texto}, headers=auth(autor["token"]))
    r = client.post(f"/relatorios/dia/{dia}/enviar", json={"para": [gestor["id"]]}, headers=auth(autor["token"]))
    assert r.status_code == 200, r.text


def _caixa(client, gestor, **filtros):
    r = client.get("/relatorios/recebidos", params=filtros, headers=auth(gestor["token"]))
    assert r.status_code == 200, r.text
    return [(g["autor_nome"], g["data"]) for g in r.json()]


def test_filtros_dos_recebidos(client, admin_token):
    gestor = _gestor_com_cargo(client, admin_token, "filtro_gestor")
    ana = create_user(client, admin_token, "filtro_ana")
    beto = create_user(client, admin_token, "filtro_beto")
    _enviar(client, ana, gestor, "2026-11-03", "Vistoria no condomínio Jardins.")
    _enviar(client, ana, gestor, "2026-12-10", "Instalação das câmeras.")
    _enviar(client, beto, gestor, "2026-12-11", "Orçamento do interfone.")

    assert len(_caixa(client, gestor)) == 3
    # pessoa
    assert _caixa(client, gestor, autor_id=ana["id"]) == [("filtro_ana", "2026-12-10"), ("filtro_ana", "2026-11-03")]
    # período (dia do relatório, com as duas pontas incluídas)
    assert _caixa(client, gestor, de="2026-12-01") == [("filtro_beto", "2026-12-11"), ("filtro_ana", "2026-12-10")]
    assert _caixa(client, gestor, de="2026-11-03", ate="2026-12-10") == [("filtro_ana", "2026-12-10"), ("filtro_ana", "2026-11-03")]
    # texto: no relatório (sem diferenciar maiúscula) e no nome de quem escreveu
    assert _caixa(client, gestor, busca="CÂMERAS") == [("filtro_ana", "2026-12-10")]
    assert _caixa(client, gestor, busca="beto") == [("filtro_beto", "2026-12-11")]
    # combinados
    assert _caixa(client, gestor, autor_id=ana["id"], busca="interfone") == []

    # situação: abrir um tira dos não lidos; resposta do autor aparece em "resposta nova"
    client.get(f"/relatorios/recebidos/{ana['id']}/2026-12-10", headers=auth(gestor["token"]))
    assert ("filtro_ana", "2026-12-10") not in _caixa(client, gestor, situacao="nao_lidos")
    assert len(_caixa(client, gestor, situacao="nao_lidos")) == 2
    corpo = {"autor_id": ana["id"], "data": "2026-12-10", "gestor_id": gestor["id"], "texto": "Fotos enviadas."}
    assert client.post("/relatorios/conversa", json=corpo, headers=auth(ana["token"])).status_code == 200
    assert _caixa(client, gestor, situacao="resposta_nova") == [("filtro_ana", "2026-12-10")]

    # opções do filtro de pessoa: quem já mandou, por nome
    pessoas = client.get("/relatorios/recebidos/pessoas", headers=auth(gestor["token"])).json()
    assert [p["nome"] for p in pessoas] == ["filtro_ana", "filtro_beto"]
    assert pessoas[0]["id"] == ana["id"]


def test_filtro_invalido_responde_400(client, admin_token):
    gestor = _gestor_com_cargo(client, admin_token, "filtro_gestor_400")
    for filtros in ({"de": "10/12/2026"}, {"ate": "ontem"}, {"situacao": "todos"}):
        r = client.get("/relatorios/recebidos", params=filtros, headers=auth(gestor["token"]))
        assert r.status_code == 400, filtros


def test_quem_nao_recebeu_nada_nao_ve_pessoas(client, admin_token):
    comum = create_user(client, admin_token, "filtro_sem_recebidos")
    assert client.get("/relatorios/recebidos/pessoas", headers=auth(comum["token"])).json() == []
