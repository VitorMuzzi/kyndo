"""Correções da revisão de segurança (v3.3.2) no domínio dos cards: data do
comentário carimbada pelo servidor, entradas que davam 500 (ordem gigante,
id não-texto no checklist e nos comentários, coluna com id repetido) e
tetos que as colunas e as sugestões furavam."""
import re
import uuid

from database import sessao_principal
from models import CardDB, SuggestionDB
from schemas import ORDEM_MAXIMA, TEXTO_CURTO
from audit import TETO_TEXTO_ETAPA
from tests.conftest import auth
from tests.test_correcoes_331_cards import _card, _criar_card, _pessoa_com_cargo, _salvar
from tests.test_paineis import _no, _painel_da

# formato que o front sempre gravou: toLocaleDateString('pt-BR') com hora
DATA_DO_COMENTARIO = re.compile(r"^\d{2}/\d{2}/\d{4}, \d{2}:\d{2}$")


def _uid():
    return uuid.uuid4().hex[:6]


def _corpo_do_card(client, token, card_id, **campos):
    c = _card(client, token, card_id)
    corpo = {k: c[k] for k in ("titulo", "descricao", "status", "prioridade", "autor", "prazo", "checklist", "secoes",
                               "comentarios", "responsaveis", "ordem", "recorrente", "recorrencia_dias")}
    corpo["github_url"] = c.get("github_url") or ""
    corpo["descricao"] = corpo["descricao"] or ""
    corpo["prazo"] = corpo["prazo"] or ""
    corpo.update(campos)
    return corpo


# ------------------------------------------------------------- data do comentário

# Comentário novo ganha a data do servidor, não a que veio no payload.
def test_comentario_novo_tem_a_data_do_servidor(client, admin_token):
    card = _criar_card(client, admin_token, comentarios=[{"id": "c-criado", "texto": "oi", "data": "01/01/1999, 00:00"}])
    criado = _card(client, admin_token, card["id"])["comentarios"][0]
    assert criado["data"] != "01/01/1999, 00:00"
    assert DATA_DO_COMENTARIO.match(criado["data"])

    _salvar(client, admin_token, card["id"], comentarios=[criado, {"id": "c-novo", "texto": "outro", "data": "forjada"}])
    novo = next(c for c in _card(client, admin_token, card["id"])["comentarios"] if c["id"] == "c-novo")
    assert DATA_DO_COMENTARIO.match(novo["data"])


# Comentário que já existe mantém a data gravada, mesmo quando o próprio
# autor edita o texto e manda outra data junto.
def test_comentario_existente_mantem_a_data_gravada(client, admin_token):
    card = _criar_card(client, admin_token, comentarios=[{"id": "c-1", "texto": "original"}])
    gravado = _card(client, admin_token, card["id"])["comentarios"][0]

    _salvar(client, admin_token, card["id"],
            comentarios=[{**gravado, "texto": "editado", "data": "31/12/2099, 23:59"}])
    depois = _card(client, admin_token, card["id"])["comentarios"][0]
    assert depois["texto"] == "editado"
    assert depois["data"] == gravado["data"]


# ------------------------------------------------------------- entradas que davam 500

# `ordem` fora do intervalo é recusada na validação (422), nunca 500.
def test_ordem_gigante_ou_negativa_e_recusada(client, admin_token):
    card = _criar_card(client, admin_token)
    for ordem in (2 ** 63 + 1, ORDEM_MAXIMA + 1, -1):
        corpo = _corpo_do_card(client, admin_token, card["id"], ordem=ordem)
        assert client.put(f"/cards/{card['id']}", json=corpo, headers=auth(admin_token)).status_code == 422
        r = client.put("/cards/reorder", json=[{"id": card["id"], "ordem": ordem}], headers=auth(admin_token))
        assert r.status_code == 422
    r = client.put("/cards/reorder", json=[{"id": card["id"], "ordem": 3}], headers=auth(admin_token))
    assert r.status_code == 200
    assert _card(client, admin_token, card["id"])["ordem"] == 3


# id/secao que não são texto no checklist não derrubam o PUT: a etapa (ou a
# seção dela) é descartada.
def test_checklist_com_id_ou_secao_nao_texto(client, admin_token):
    card = _criar_card(client, admin_token, checklist=[{"id": "e1", "texto": "etapa"}])
    checklist = [
        {"id": "e1", "texto": "etapa", "secao": ["x"]},
        {"id": ["lista"], "texto": "ruim"},
        {"id": "e2", "texto": "boa", "secao": {"a": 1}, "subetapas": [{"id": {"b": 2}, "texto": "s"}]},
    ]
    corpo = _corpo_do_card(client, admin_token, card["id"], checklist=checklist)
    r = client.put(f"/cards/{card['id']}", json=corpo, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    etapas = _card(client, admin_token, card["id"])["checklist"]
    assert [e["id"] for e in etapas] == ["e1", "e2"]
    assert all("secao" not in e for e in etapas)
    assert etapas[1]["subetapas"] == []

    # criar com seção lista também não dá 500
    r = client.post("/cards", json={"titulo": "c", "status": "col-1", "autor": "x",
                                    "checklist": [{"id": "e9", "texto": "t", "secao": [1]}]},
                    headers=auth(admin_token))
    assert r.status_code == 200, r.text


# Quem só conclui etapas passava por outro caminho (filtro do rbac), que
# também quebrava com id lista.
def test_checklist_com_id_lista_de_quem_so_conclui(client, admin_token):
    card = _criar_card(client, admin_token, checklist=[{"id": "e1", "texto": "etapa", "subetapas": [{"id": "s1", "texto": "sub"}]}])
    p = _pessoa_com_cargo(client, admin_token, {"concluir_etapas": True, "ver_etapas": True})
    checklist = [
        {"id": ["x"], "texto": "ruim"},
        {"id": "e1", "texto": "etapa", "concluido": True, "subetapas": 5},
    ]
    corpo = _corpo_do_card(client, p["token"], card["id"], checklist=checklist)
    r = client.put(f"/cards/{card['id']}", json=corpo, headers=auth(p["token"]))
    assert r.status_code == 200, r.text
    etapas = _card(client, admin_token, card["id"])["checklist"]
    assert [e["id"] for e in etapas] == ["e1"]
    assert etapas[0]["concluido"] is True
    assert [s["id"] for s in etapas[0]["subetapas"]] == ["s1"]  # a estrutura gravada fica


# Comentário com id lista/dict é descartado, com e sem editar_card.
def test_comentario_com_id_nao_texto(client, admin_token):
    card = _criar_card(client, admin_token, comentarios=[{"id": "c-1", "texto": "oi"}])
    p = _pessoa_com_cargo(client, admin_token, {})
    for token in (admin_token, p["token"]):
        gravados = _card(client, admin_token, card["id"])["comentarios"]
        corpo = _corpo_do_card(client, token, card["id"],
                               comentarios=gravados + [{"id": ["x"], "texto": "a"}, {"id": {"y": 1}, "texto": "b"}])
        r = client.put(f"/cards/{card['id']}", json=corpo, headers=auth(token))
        assert r.status_code == 200, r.text
    assert [c["id"] for c in _card(client, admin_token, card["id"])["comentarios"]] == ["c-1"]


# ------------------------------------------------------------- colunas

def _coluna(cid, **campos):
    return {"id": cid, "titulo": "Coluna", "cor": "#ebecf0", "ordem": 5, **campos}


# Id repetido responde 400 (antes IntegrityError, 500), inclusive de coluna arquivada.
def test_coluna_com_id_repetido_e_400(client, admin_token):
    pid = _painel_da(client, admin_token, f"Colunas {_uid()}")
    h = _no(pid, admin_token)
    assert client.post("/columns", json=_coluna("col-1"), headers=h).status_code == 400
    assert client.post("/columns", json=_coluna("col-nova"), headers=h).status_code == 200
    assert client.post("/columns", json=_coluna("col-nova", titulo="outra"), headers=h).status_code == 400
    assert client.put("/columns/col-nova", json=_coluna("col-nova", arquivado=True), headers=h).status_code == 200
    assert client.post("/columns", json=_coluna("col-nova"), headers=h).status_code == 400
    titulos = [c["titulo"] for c in client.get("/columns", headers=h).json()]
    assert "outra" not in titulos


# Coluna sem teto em id/título/cor e com ordem fora do intervalo: 422.
def test_coluna_tem_tetos(client, admin_token):
    pid = _painel_da(client, admin_token, f"Tetos {_uid()}")
    h = _no(pid, admin_token)
    for corpo in (_coluna("c" * 101), _coluna("col-x", titulo="t" * (TEXTO_CURTO + 1)),
                  _coluna("col-x", cor="#" * 51), _coluna("col-x", ordem=2 ** 63 + 1), _coluna("col-x", ordem=-1)):
        assert client.post("/columns", json=corpo, headers=h).status_code == 422
        assert client.put("/columns/col-1", json=corpo, headers=h).status_code == 422


# Editar coluna que não existe responde 404 (antes 200 sem fazer nada).
def test_editar_coluna_inexistente_e_404(client, admin_token):
    pid = _painel_da(client, admin_token, f"Inexistente {_uid()}")
    r = client.put("/columns/col-nao-existe", json=_coluna("col-nao-existe"), headers=_no(pid, admin_token))
    assert r.status_code == 404
    ids = [c["id"] for c in client.get("/columns", headers=_no(pid, admin_token)).json()]
    assert "col-nao-existe" not in ids


# ------------------------------------------------------------- sugestões

def _sugerir(client, token, card_id, campo_alvo, valor):
    return client.post(f"/cards/{card_id}/suggestions",
                       json={"texto": "proposta", "identificacao": "eu", "campo_alvo": campo_alvo, "valor_proposto": valor},
                       headers=auth(token))


# A sugestão segue os mesmos tetos do card: título até 300, etapa até 500.
def test_sugestao_respeita_os_tetos_do_card(client, admin_token):
    card = _criar_card(client, admin_token, checklist=[{"id": "e1", "texto": "etapa"}])
    assert _sugerir(client, admin_token, card["id"], "titulo", "t" * (TEXTO_CURTO + 1)).status_code == 400
    assert _sugerir(client, admin_token, card["id"], "etapa:e1", "e" * (TETO_TEXTO_ETAPA + 1)).status_code == 400
    assert _sugerir(client, admin_token, card["id"], "prazo", "2026-12-31" * 3).status_code == 400
    assert _sugerir(client, admin_token, card["id"], "github_url", "https://github.com/" + "a" * TEXTO_CURTO).status_code == 400

    ok = _sugerir(client, admin_token, card["id"], "titulo", "t" * TEXTO_CURTO)
    assert ok.status_code == 200, ok.text
    r = client.patch(f"/cards/{card['id']}/suggestions/{ok.json()['id']}",
                     json={"status": "aceita", "prazo_entrega": "amanhã"}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert _card(client, admin_token, card["id"])["titulo"] == "t" * TEXTO_CURTO


# Sugestão gravada acima do teto (de antes da correção) não é aplicada: aceitar
# responde 400 e o card fica como estava. Recusar continua possível.
def test_aceitar_sugestao_antiga_acima_do_teto(client, admin_token):
    card = _criar_card(client, admin_token, checklist=[{"id": "e1", "texto": "etapa"}])
    db = sessao_principal()
    try:
        for sid, campo, valor in ((f"sug-t{_uid()}", "titulo", "x" * 5000), (f"sug-e{_uid()}", "etapa:e1", "y" * 5000)):
            db.add(SuggestionDB(id=sid, card_id=card["id"], autor="admin", identificacao="eu", texto="antiga",
                                campo_alvo=campo, valor_proposto=valor, status="pendente", data="2026-01-01T00:00:00"))
        db.commit()
        ids = [s.id for s in db.query(SuggestionDB).filter(SuggestionDB.card_id == card["id"]).all()]
    finally:
        db.close()

    for sid in ids:
        r = client.patch(f"/cards/{card['id']}/suggestions/{sid}",
                         json={"status": "aceita", "prazo_entrega": "amanhã"}, headers=auth(admin_token))
        assert r.status_code == 400
    db = sessao_principal()
    try:
        c = db.query(CardDB).filter(CardDB.id == card["id"]).one()
        assert c.titulo == card["titulo"]
        assert c.checklist[0]["texto"] == "etapa"
        assert {s.status for s in db.query(SuggestionDB).filter(SuggestionDB.id.in_(ids)).all()} == {"pendente"}
    finally:
        db.close()
    r = client.patch(f"/cards/{card['id']}/suggestions/{ids[0]}",
                     json={"status": "rejeitada", "motivo_recusa": "grande demais"}, headers=auth(admin_token))
    assert r.status_code == 200


# Prazo de entrega e motivo da recusa têm teto (422).
def test_decisao_da_sugestao_tem_teto(client, admin_token):
    card = _criar_card(client, admin_token)
    sid = _sugerir(client, admin_token, card["id"], None, None).json()["id"]
    url = f"/cards/{card['id']}/suggestions/{sid}"
    assert client.patch(url, json={"status": "aceita", "prazo_entrega": "p" * (TEXTO_CURTO + 1)},
                        headers=auth(admin_token)).status_code == 422
    assert client.patch(url, json={"status": "rejeitada", "motivo_recusa": "m" * 10_001},
                        headers=auth(admin_token)).status_code == 422
    assert client.patch(url, json={"status": "rejeitada", "motivo_recusa": "m" * 10_000},
                        headers=auth(admin_token)).status_code == 200
