"""Clonar e transferir cards entre painéis: quem pode, o que vai junto e o
tempo que fica no painel de origem."""
from datetime import datetime, timedelta

from database import sessao_principal as SessionLocal
from models import TimeEntryDB
from tests.conftest import auth, create_user
from tests.test_attachments import _upload
from tests.test_paineis import _cargo, _no, _painel_da

ETAPAS = [{"id": "e-1", "texto": "Levantar requisitos", "concluido": True, "responsavel": "admin",
           "subetapas": [{"id": "s-1", "texto": "Entrevista", "concluido": False, "responsavel": "fora_do_destino"}]}]


def _card(client, token, **extra):
    payload = {"titulo": "Card viajante", "descricao": "Descrição do card", "status": "col-1", "prioridade": "Alta",
               "autor": "admin", "prazo": "2026-12-31", "checklist": ETAPAS,
               "comentarios": [{"id": "c-1", "texto": "Primeiro comentário"}], "responsaveis": ["admin"], **extra}
    r = client.post("/cards", json=payload, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def _enviar(client, headers, card_id, painel_id, modo, coluna="col-1"):
    return client.post(f"/cards/{card_id}/enviar", json={"painel_id": painel_id, "coluna_id": coluna, "modo": modo}, headers=headers)


def _cards_do(client, painel_id, token):
    return client.get("/cards", headers=_no(painel_id, token)).json()


def test_sem_permissao_nao_clona_nem_ve_destinos(client, admin_token):
    comum = create_user(client, admin_token, "comum_sem_envio")
    pid = _painel_da(client, comum["token"], "Painel do comum")  # mesmo sendo dono do destino
    card = _card(client, admin_token)
    assert client.get(f"/cards/{card['id']}/destinos", headers=auth(comum["token"])).status_code == 403
    assert _enviar(client, auth(comum["token"]), card["id"], pid, "clonar").status_code == 403


def test_clonar_leva_etapas_e_anexos_mas_nao_comentarios_nem_responsaveis(client, admin_token):
    pid = _painel_da(client, admin_token, "Destino do clone")
    card = _card(client, admin_token)
    assert _upload(client, admin_token, card["id"], filename="planta.txt", content=b"conteudo da planta").status_code == 200

    destinos = client.get(f"/cards/{card['id']}/destinos", headers=auth(admin_token)).json()
    assert destinos["pode"] == {"clonar": True, "transferir": True}
    alvo = next(p for p in destinos["paineis"] if p["id"] == pid)
    assert {c["id"] for c in alvo["colunas"]} == {"col-1", "col-2", "col-3", "col-4"}

    r = _enviar(client, auth(admin_token), card["id"], pid, "clonar", coluna="col-2")
    assert r.status_code == 200, r.text
    novo = next(c for c in _cards_do(client, pid, admin_token) if c["id"] == r.json()["card_id"])
    assert novo["titulo"] == "Card viajante" and novo["status"] == "col-2" and novo["prioridade"] == "Alta"
    assert novo["prazo"] == "2026-12-31" and novo["descricao"] == "Descrição do card"
    assert [e["texto"] for e in novo["checklist"]] == ["Levantar requisitos"] and novo["checklist"][0]["concluido"] is True
    assert novo["checklist"][0]["id"] != "e-1"  # ids novos
    assert novo["checklist"][0]["responsavel"] == "" and novo["checklist"][0]["subetapas"][0]["responsavel"] == ""
    assert novo["comentarios"] == [] and novo["responsaveis"] == ["admin"]
    # anexo copiado e baixável no destino
    anexos = client.get(f"/cards/{novo['id']}/attachments", headers=_no(pid, admin_token)).json()
    assert [a["nome_original"] for a in anexos] == ["planta.txt"]
    baixado = client.get(f"/attachments/{anexos[0]['id']}/download", headers=_no(pid, admin_token))
    assert baixado.status_code == 200 and baixado.content == b"conteudo da planta"
    # o original continua onde estava
    assert any(c["id"] == card["id"] for c in _cards_do(client, "principal", admin_token))


def test_transferir_leva_tudo_e_o_tempo_fica_na_origem(client, admin_token):
    ze = create_user(client, admin_token, "ze_transfere")
    pid = _painel_da(client, admin_token, "Destino da transferência")
    client.post("/membros", json={"user_id": ze["id"], "role_ids": [_cargo(client, pid, admin_token, "Usuário")]},
                headers=_no(pid, admin_token))
    card = _card(client, admin_token, responsaveis=["admin", "ze_transfere"])
    # 2h de trabalho do admin no card, já encerradas
    assert client.post(f"/cards/{card['id']}/tempo/iniciar", json={}, headers=auth(admin_token)).status_code == 200
    db = SessionLocal()
    try:
        e = db.query(TimeEntryDB).filter(TimeEntryDB.card_id == card["id"]).first()
        e.inicio = (datetime.now() - timedelta(hours=2)).isoformat()
        db.commit()
    finally:
        db.close()

    r = _enviar(client, auth(admin_token), card["id"], pid, "transferir")
    assert r.status_code == 200, r.text
    # saiu da origem, chegou inteiro no destino (responsável de fora do destino fica de fora)
    assert not any(c["id"] == card["id"] for c in _cards_do(client, "principal", admin_token))
    novo = next(c for c in _cards_do(client, pid, admin_token) if c["id"] == r.json()["card_id"])
    assert [c["texto"] for c in novo["comentarios"]] == ["Primeiro comentário"]
    assert sorted(novo["responsaveis"]) == ["admin", "ze_transfere"]
    assert novo["checklist"][0]["responsavel"] == "admin" and novo["checklist"][0]["subetapas"][0]["responsavel"] == ""
    assert client.get("/tempo/atual", headers=auth(admin_token)).json() is None  # o cronômetro parou

    # o tempo continua na Gestão da origem, com o nome do card e para onde foi
    geral = client.get("/gestao/visao-geral", headers=auth(admin_token)).json()
    admin = next(f for f in geral["funcionarios"] if f["nome"] == "admin")
    assert admin["segundos"] >= 2 * 3600 - 5
    ficha = client.get(f"/gestao/funcionario/{admin['user_id']}", headers=auth(admin_token)).json()
    titulos = [c["titulo"] for c in ficha["por_card"]]
    assert 'Card viajante (transferido para "Destino da transferência")' in titulos
    # no destino o tempo não aparece
    assert client.get(f"/cards/{novo['id']}/tempo", headers=_no(pid, admin_token)).json().get("total_segundos", 0) == 0


def test_transferir_precisa_de_excluir_card_e_destino_precisa_de_coluna(client, admin_token):
    cargo = client.post("/roles", json={"nome": "So envia cards", "permissoes": {"enviar_cards_paineis": True}},
                        headers=auth(admin_token)).json()
    lia = create_user(client, admin_token, "lia_envia")
    client.put(f"/users/{lia['id']}/roles", json={"role_ids": [cargo["id"]]}, headers=auth(admin_token))
    pid = _painel_da(client, admin_token, "Destino da Lia")
    client.post("/membros", json={"user_id": lia["id"], "role_ids": [_cargo(client, pid, admin_token, "Usuário")]},
                headers=_no(pid, admin_token))
    card = _card(client, admin_token)

    destinos = client.get(f"/cards/{card['id']}/destinos", headers=auth(lia["token"])).json()
    assert destinos["pode"] == {"clonar": True, "transferir": False}
    # como Usuário no destino, só a coluna pública aparece e só nela dá pra criar
    alvo = next(p for p in destinos["paineis"] if p["id"] == pid)
    assert [c["id"] for c in alvo["colunas"]] == ["col-1"]
    assert _enviar(client, auth(lia["token"]), card["id"], pid, "clonar", coluna="col-2").status_code == 403
    assert _enviar(client, auth(lia["token"]), card["id"], pid, "transferir").status_code == 403
    assert _enviar(client, auth(lia["token"]), card["id"], pid, "clonar").status_code == 200
    # painel em que ela não está
    fora = _painel_da(client, admin_token, "Painel sem a Lia")
    assert _enviar(client, auth(lia["token"]), card["id"], fora, "clonar").status_code == 403
