"""Anexos dos cards: upload, download, exclusão, limite de tamanho e visibilidade."""
from tests.conftest import auth


# Cria um card e devolve o JSON.
def _create_card(client, token, autor, **overrides):
    payload = {"titulo": "Card com anexo", "status": "col-1", "autor": autor, **overrides}
    r = client.post("/cards", json=payload, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


# Envia um arquivo como anexo do card.
def _upload(client, token, card_id, filename="teste.txt", content=b"conteudo do arquivo", content_type="text/plain"):
    return client.post(
        f"/cards/{card_id}/attachments",
        files={"file": (filename, content, content_type)},
        headers=auth(token),
    )


# Upload grava nome, tamanho e quem enviou; aparece na lista.
def test_upload_and_list_attachment(client, admin_token, maria):
    card = _create_card(client, admin_token, "admin")
    r = _upload(client, maria["token"], card["id"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["nome_original"] == "teste.txt"
    assert body["tamanho"] == len(b"conteudo do arquivo")
    assert body["enviado_por"] == maria["nome"]

    r2 = client.get(f"/cards/{card['id']}/attachments", headers=auth(maria["token"]))
    assert r2.status_code == 200
    assert len(r2.json()) == 1


# Download devolve o conteúdo original.
def test_download_attachment_returns_original_content(client, admin_token, maria):
    card = _create_card(client, admin_token, "admin")
    conteudo = b"hello kyndo attachment"
    anexo = _upload(client, maria["token"], card["id"], content=conteudo).json()

    r = client.get(f"/attachments/{anexo['id']}/download", headers=auth(maria["token"]))
    assert r.status_code == 200
    assert r.content == conteudo


# Só quem enviou (ou quem edita card) apaga o anexo.
def test_delete_requires_uploader_or_editar_card(client, admin_token, maria, joao):
    card = _create_card(client, admin_token, "admin")
    anexo = _upload(client, maria["token"], card["id"]).json()

    # joao não enviou o anexo nem tem editar_card
    r_forbidden = client.delete(f"/attachments/{anexo['id']}", headers=auth(joao["token"]))
    assert r_forbidden.status_code == 403

    # maria enviou, então pode apagar o dela
    r_ok = client.delete(f"/attachments/{anexo['id']}", headers=auth(maria["token"]))
    assert r_ok.status_code == 200

    r_list = client.get(f"/cards/{card['id']}/attachments", headers=auth(admin_token))
    assert r_list.json() == []


# Admin apaga anexo de outra pessoa.
def test_admin_with_editar_card_can_delete_others_attachment(client, admin_token, maria):
    card = _create_card(client, admin_token, "admin")
    anexo = _upload(client, maria["token"], card["id"]).json()

    r = client.delete(f"/attachments/{anexo['id']}", headers=auth(admin_token))
    assert r.status_code == 200


# Arquivo acima do limite dá 413 e não é salvo.
def test_upload_rejects_file_over_size_limit(client, admin_token, monkeypatch):
    import routers.attachments as attachments_module
    monkeypatch.setattr(attachments_module, "MAX_UPLOAD_BYTES", 10)

    card = _create_card(client, admin_token, "admin")
    r = _upload(client, admin_token, card["id"], content=b"x" * 11)
    assert r.status_code == 413

    r_list = client.get(f"/cards/{card['id']}/attachments", headers=auth(admin_token))
    assert r_list.json() == []


# Card em coluna escondida: anexos dão 404 pra quem não vê.
def test_attachment_endpoints_404_on_card_outside_visible_columns(client, admin_token, maria):
    import uuid

    from tests.conftest import primeiro_login

    card = _create_card(client, admin_token, "admin", status="col-1")
    anexo = _upload(client, admin_token, card["id"]).json()

    r_role = client.post(
        "/roles",
        json={"nome": f"SoCol2attach-{uuid.uuid4().hex[:6]}", "cor": "#123456", "permissoes": {}, "colunas_restritas": True, "colunas_visiveis": ["col-2"]},
        headers=auth(admin_token),
    )
    assert r_role.status_code == 200, r_role.text
    role = r_role.json()

    nome_novo = f"restrito-{uuid.uuid4().hex[:6]}"
    r_user = client.post("/users", json={"nome": nome_novo, "senha": "senha123", "role_ids": [role["id"]]}, headers=auth(admin_token))
    assert r_user.status_code == 200, r_user.text
    user_id = next(u["id"] for u in client.get("/users", headers=auth(admin_token)).json() if u["nome"] == nome_novo)
    r_set = client.put(f"/users/{user_id}/roles", json={"role_ids": [role["id"]]}, headers=auth(admin_token))
    assert r_set.status_code == 200, r_set.text
    utoken = primeiro_login(client, nome_novo)["token"]

    assert client.get(f"/cards/{card['id']}/attachments", headers=auth(utoken)).status_code == 404
    assert _upload(client, utoken, card["id"]).status_code == 404
    assert client.get(f"/attachments/{anexo['id']}/download", headers=auth(utoken)).status_code == 404
    assert client.delete(f"/attachments/{anexo['id']}", headers=auth(utoken)).status_code == 404
