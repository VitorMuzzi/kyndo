"""Auditoria e aviso de "não visto": o que gera log, o que acende o badge e o que não."""
from database import sessao_principal as SessionLocal
from models import CardDB
from tests.conftest import auth, create_user


# Cria um card e devolve o JSON.
def _create_card(client, token, autor, **overrides):
    payload = {"titulo": "Card teste", "status": "col-1", "autor": autor, **overrides}
    r = client.post("/cards", json=payload, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


# Pessoa com cargo que vê etapas (o cargo Usuário não vê: a API manda a lista vazia).
def _leitor_de_etapas(client, admin_token, nome):
    from tests.conftest import login
    pessoa = create_user(client, admin_token, nome)
    cargo = client.post("/roles", json={"nome": f"Ve etapas {nome}", "permissoes": {"ver_etapas": True}}, headers=auth(admin_token))
    assert cargo.status_code == 200, cargo.text
    r = client.put(f"/users/{pessoa['id']}/roles", json={"role_ids": [cargo.json()["id"]]}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    return login(client, nome, "senha123")


# Busca um card na lista, como o usuário do token vê.
def _get_card(client, token, card_id):
    r = client.get("/cards", headers=auth(token))
    assert r.status_code == 200
    return next(c for c in r.json() if c["id"] == card_id)


# Salva o card mandando todos os campos (com overrides).
def _put_card(client, token, card, **overrides):
    payload = {
        "titulo": card["titulo"], "descricao": card.get("descricao") or "",
        "status": card["status"], "prioridade": card.get("prioridade") or "Normal",
        "autor": card["autor"], "prazo": card.get("prazo") or "",
        "checklist": card.get("checklist") or [], "comentarios": card.get("comentarios") or [],
        "responsaveis": card.get("responsaveis") or [], "github_url": card.get("github_url") or "",
        "ordem": card.get("ordem", 0),
    }
    payload.update(overrides)
    r = client.put(f"/cards/{card['id']}", json=payload, headers=auth(token))
    assert r.status_code == 200, r.text
    return {**payload, "id": card["id"]}


# Lê o log de auditoria (opcionalmente de um card).
def _audit_log(client, token, card_id=None):
    url = "/audit-log" + (f"?card_id={card_id}" if card_id else "")
    r = client.get(url, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


# Trocar o título gera log e acende o badge pros outros.
def test_title_edit_logs_and_badges(client, admin_token, maria, joao):
    card = _create_card(client, maria["token"], maria["nome"])
    _put_card(client, maria["token"], card, titulo="Novo Título")

    assert _get_card(client, joao["token"], card["id"])["nao_visto"] is True
    logs = _audit_log(client, admin_token, card["id"])
    assert any(
        l["acao"] == "titulo_alterado" and l["valor_antigo"] == "Card teste" and l["valor_novo"] == "Novo Título"
        for l in logs
    )


# Excluir etapa só loga, não acende badge.
def test_delete_etapa_does_not_badge_but_logs(client, admin_token, maria, joao):
    # Mexer no checklist exige gerenciar_etapas (RBAC), que usuário comum
    # como a maria não tem — por isso é feito com o admin_token
    # (Superadmin, tem tudo), pra testar só auditoria/badge sem passar
    # também pela trava de permissão.
    card = _create_card(client, maria["token"], maria["nome"])
    step = {"id": "sub-del-1", "texto": "Etapa 1", "concluido": False, "criador": maria["nome"]}
    card = _put_card(client, admin_token, card, checklist=[step])
    client.post(f"/cards/{card['id']}/seen", headers=auth(joao["token"]))

    card = _put_card(client, admin_token, card, checklist=[])

    assert _get_card(client, joao["token"], card["id"])["nao_visto"] is False
    logs = _audit_log(client, admin_token, card["id"])
    assert any(l["acao"] == "etapa_excluida" for l in logs)


# Excluir etapa junto com edição de título ainda acende badge.
def test_delete_etapa_plus_title_edit_still_badges(client, admin_token, maria, joao):
    card = _create_card(client, maria["token"], maria["nome"])
    step = {"id": "sub-del-2", "texto": "Etapa X", "concluido": False, "criador": maria["nome"]}
    card = _put_card(client, maria["token"], card, checklist=[step])
    client.post(f"/cards/{card['id']}/seen", headers=auth(joao["token"]))

    _put_card(client, maria["token"], card, checklist=[], titulo="Outro Título")

    assert _get_card(client, joao["token"], card["id"])["nao_visto"] is True


# Salvar sem mudar nada não loga nem acende badge.
def test_noop_save_does_not_badge_or_log(client, admin_token, maria, joao):
    card = _create_card(client, maria["token"], maria["nome"])
    client.post(f"/cards/{card['id']}/seen", headers=auth(joao["token"]))
    logs_before = _audit_log(client, admin_token, card["id"])

    _put_card(client, maria["token"], card)

    assert _get_card(client, joao["token"], card["id"])["nao_visto"] is False
    logs_after = _audit_log(client, admin_token, card["id"])
    assert len(logs_after) == len(logs_before)


# Prazo/GitHub de None pra "" não conta como alteração.
def test_prazo_none_to_empty_does_not_spurious_log(client, admin_token, maria):
    card = _create_card(client, maria["token"], maria["nome"])
    db = SessionLocal()
    try:
        db_card = db.query(CardDB).filter(CardDB.id == card["id"]).first()
        db_card.prazo = None
        db_card.github_url = None
        db.commit()
    finally:
        db.close()

    logs_before = _audit_log(client, admin_token, card["id"])
    _put_card(client, maria["token"], card, prazo="", github_url="")
    logs_after = _audit_log(client, admin_token, card["id"])
    assert len(logs_after) == len(logs_before)


# Só superadmin lê o log de auditoria.
def test_audit_log_requires_superadmin(client, admin_token, maria):
    assert client.get("/audit-log", headers=auth(maria["token"])).status_code == 403
    assert client.get("/audit-log", headers=auth(admin_token)).status_code == 200


# Nota nova da etapa acende aviso; marcar visto apaga; quem editou não vê.
def test_item_seen_clears_badge_and_editor_never_sees_own(client, admin_token, maria):
    # Mesma observação de RBAC de cima: o checklist é editado com o admin_token,
    # então o "quem editou nunca vê o próprio aviso" lá embaixo vale
    # pro admin_token, não pra maria.
    joao = _leitor_de_etapas(client, admin_token, "leitor_etapas_1")
    card = _create_card(client, maria["token"], maria["nome"])
    step = {"id": "sub-notas-1", "texto": "Etapa com nota", "concluido": False, "criador": maria["nome"], "notas": "observação importante"}
    card = _put_card(client, admin_token, card, checklist=[step])

    joao_view = _get_card(client, joao["token"], card["id"])
    joao_item = next(i for i in joao_view["checklist"] if i["id"] == "sub-notas-1")
    assert joao_item["notas_nao_vista"] is True

    r = client.post(f"/cards/{card['id']}/items/sub-notas-1/seen", headers=auth(joao["token"]))
    assert r.status_code == 200

    joao_view2 = _get_card(client, joao["token"], card["id"])
    joao_item2 = next(i for i in joao_view2["checklist"] if i["id"] == "sub-notas-1")
    assert joao_item2["notas_nao_vista"] is False

    admin_view = _get_card(client, admin_token, card["id"])
    admin_item = next(i for i in admin_view["checklist"] if i["id"] == "sub-notas-1")
    assert admin_item["notas_nao_vista"] is False


# Mesmo aviso de nota vale pra sub-etapa, e é logado.
def test_substep_description_badge_and_seen(client, admin_token):
    joao = _leitor_de_etapas(client, admin_token, "leitor_etapas_2")
    sub = {"id": "s-desc", "texto": "Sub", "concluido": False}
    card = _create_card(client, admin_token, "admin", checklist=[{"id": "p", "texto": "Pai", "concluido": False, "subetapas": [sub]}])
    card = _put_card(client, admin_token, card, checklist=[
        {"id": "p", "texto": "Pai", "concluido": False, "subetapas": [{**sub, "notas": "detalhe da sub-etapa"}]}])

    sub_joao = lambda: _get_card(client, joao["token"], card["id"])["checklist"][0]["subetapas"][0]  # noqa: E731
    assert sub_joao()["notas"] == "detalhe da sub-etapa"
    assert sub_joao()["notas_nao_vista"] is True
    assert client.post(f"/cards/{card['id']}/items/s-desc/seen", headers=auth(joao["token"])).status_code == 200
    assert sub_joao()["notas_nao_vista"] is False
    admin_sub = _get_card(client, admin_token, card["id"])["checklist"][0]["subetapas"][0]
    assert admin_sub["notas_nao_vista"] is False
    assert any(l["acao"] == "subetapa_observacao_editada" for l in _audit_log(client, admin_token, card["id"]))


# Responsável e prazo da etapa: inválidos somem, válidos são logados.
def test_step_assignee_and_deadline_are_validated_and_logged(client, admin_token, maria):
    card = _create_card(client, admin_token, "admin", checklist=[
        {"id": "p", "texto": "Pai", "concluido": False, "subetapas": [{"id": "s", "texto": "Sub", "concluido": False}]}])
    card = _put_card(client, admin_token, card, checklist=[
        {"id": "p", "texto": "Pai", "concluido": False, "responsavel": maria["nome"], "prazo": "2026-12-01",
         "subetapas": [{"id": "s", "texto": "Sub", "concluido": False, "responsavel": "  ", "prazo": "amanhã"}]},
    ])
    item = _get_card(client, admin_token, card["id"])["checklist"][0]
    assert (item["responsavel"], item["prazo"]) == (maria["nome"], "2026-12-01")
    assert "responsavel" not in item["subetapas"][0] and "prazo" not in item["subetapas"][0]
    acoes = {l["acao"] for l in _audit_log(client, admin_token, card["id"])}
    assert {"etapa_responsavel_alterado", "etapa_prazo_alterado"} <= acoes


# Quem só conclui etapa não consegue definir responsável/prazo.
def test_complete_only_role_cannot_assign_steps(client, admin_token):
    pessoa = create_user(client, admin_token, "so_conclui_etapa")
    card = _create_card(client, admin_token, "admin", checklist=[{"id": "p", "texto": "Pai", "concluido": False}])
    perfil = client.post("/roles", json={"nome": "So conclui etapa", "permissoes": {"ver_etapas": True, "concluir_etapas": True}},
                         headers=auth(admin_token))
    assert perfil.status_code == 200, perfil.text
    uid = next(u["id"] for u in client.get("/users", headers=auth(admin_token)).json() if u["nome"] == "so_conclui_etapa")
    r = client.put(f"/users/{uid}/roles", json={"role_ids": [perfil.json()["id"]]}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    atual = _get_card(client, admin_token, card["id"])
    r = client.put(f"/cards/{card['id']}", headers=auth(pessoa["token"]), json={
        **{k: atual[k] for k in ("titulo", "status", "autor", "comentarios", "responsaveis")},
        "checklist": [{"id": "p", "texto": "Pai", "concluido": True, "responsavel": "so_conclui_etapa", "prazo": "2026-12-01"}],
    })
    assert r.status_code == 200, r.text
    item = _get_card(client, admin_token, card["id"])["checklist"][0]
    assert item["concluido"] is True
    assert "responsavel" not in item and "prazo" not in item
