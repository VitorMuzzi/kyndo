"""Cards: aviso de "não visto" ao editar e reordenação."""
from tests.conftest import auth


# Cria um card e devolve o JSON.
def _create_card(client, token, autor, **overrides):
    payload = {"titulo": "Card teste", "status": "col-1", "autor": autor, **overrides}
    r = client.post("/cards", json=payload, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


# Busca um card na lista, como o usuário do token vê.
def _get_card(client, token, card_id):
    r = client.get("/cards", headers=auth(token))
    assert r.status_code == 200
    return next(c for c in r.json() if c["id"] == card_id)


# Card recém-criado não tem badge.
def test_new_card_has_no_badge_until_edited(client, maria, joao):
    # O badge conta EDIÇÕES não vistas — card novo, sem nenhuma edição, não tem badge.
    card = _create_card(client, maria["token"], maria["nome"])
    assert _get_card(client, maria["token"], card["id"])["nao_visto"] is False
    assert _get_card(client, joao["token"], card["id"])["nao_visto"] is False


# Edição acende badge pros outros; marcar visto apaga.
def test_edit_notifies_others_and_seen_clears_badge(client, maria, joao):
    card = _create_card(client, maria["token"], maria["nome"])
    client.post(f"/cards/{card['id']}/seen", headers=auth(joao["token"]))

    r = client.put(
        f"/cards/{card['id']}",
        json={"titulo": "Editado", "status": "col-1", "autor": maria["nome"]},
        headers=auth(maria["token"]),
    )
    assert r.status_code == 200

    assert _get_card(client, maria["token"], card["id"])["nao_visto"] is False
    joao_view = _get_card(client, joao["token"], card["id"])
    assert joao_view["nao_visto"] is True
    assert joao_view["alteracoes_nao_vistas"] == 1

    client.post(f"/cards/{card['id']}/seen", headers=auth(joao["token"]))
    assert _get_card(client, joao["token"], card["id"])["nao_visto"] is False


# Usuário comum não reordena cards.
def test_reorder_requires_admin(client, maria):
    r = client.put(
        "/cards/reorder",
        json=[{"id": "card-qualquer", "ordem": 0}],
        headers=auth(maria["token"]),
    )
    assert r.status_code == 403
