"""Correções da revisão de segurança (v3.3.1): card com etapas malformadas,
transferência que respeita as permissões do destino."""
import uuid

from tests.conftest import auth, create_user, login
from tests.test_column_visibility import _create_role, _set_user_roles
from tests.test_paineis import _no, _painel_da


def _uid():
    return uuid.uuid4().hex[:6]


# Etapas que não são etapas (sub-etapas em texto, id em lista, chaves
# inventadas) são limpas na criação, como já eram na edição, e o quadro
# continua abrindo pra todo mundo.
def test_card_com_etapas_malformadas_nao_derruba_o_quadro(client, admin_token):
    u = create_user(client, admin_token, f"etapas_{_uid()}")
    cargo = _create_role(client, admin_token, f"Etapas-{_uid()}", permissoes={"gerenciar_etapas": True})
    assert _set_user_roles(client, admin_token, u["id"], [cargo["id"]]).status_code == 200
    token = login(client, u["nome"], "senha123")["token"]
    checklist = [
        {"id": "e1", "texto": "t", "subetapas": "ab", "notas_versao": 99, "inventada": "x"},
        {"id": ["nao", "e", "texto"], "texto": "id ruim"},
        {"id": "e2", "texto": "ok", "subetapas": [{"id": "s1", "texto": "sub"}, 5, {"id": 7}]},
    ]
    r = client.post("/cards", json={"titulo": "etapas estranhas", "status": "col-1", "autor": "x", "checklist": checklist},
                    headers=auth(token))
    assert r.status_code == 200, r.text
    card_id = r.json()["id"]

    r = client.get("/cards", headers=auth(admin_token))
    assert r.status_code == 200
    card = next(c for c in r.json() if c["id"] == card_id)
    assert [e["id"] for e in card["checklist"]] == ["e1", "e2"]
    e1, e2 = card["checklist"]
    assert e1["subetapas"] == [] and "inventada" not in e1 and e1["notas_versao"] == 0  # o 99 do cliente não vale
    assert [s["id"] for s in e2["subetapas"]] == ["s1"]


# Lixo que já estivesse gravado (de antes da limpeza na criação) também não
# derruba o quadro: o que não é etapa fica de fora da resposta.
def test_quadro_ignora_etapa_estragada_ja_gravada(client, admin_token):
    from database import sessao_principal
    from models import CardDB
    r = client.post("/cards", json={"titulo": "estragado no banco", "status": "col-1", "autor": "x"}, headers=auth(admin_token))
    card_id = r.json()["id"]
    db = sessao_principal()
    try:
        db.query(CardDB).filter(CardDB.id == card_id).update(
            {"checklist": [{"id": "e1", "texto": "t", "subetapas": "ab", "notas": 5}, "texto solto"]})
        db.commit()
    finally:
        db.close()
    r = client.get("/cards", headers=auth(admin_token))
    assert r.status_code == 200
    card = next(c for c in r.json() if c["id"] == card_id)
    assert [e["id"] for e in card["checklist"]] == ["e1"] and card["checklist"][0]["subetapas"] == []


# Quem não tem permissão no destino não consegue, criando o card no próprio
# painel (onde é Superadmin) e transferindo, chegar com prioridade, prazo,
# responsáveis, etapas e link do GitHub que o POST /cards de lá não deixaria.
def test_transferir_respeita_as_permissoes_do_destino(client, admin_token):
    comum = create_user(client, admin_token, f"comum_{_uid()}")  # cargo Usuário no principal
    vitima = create_user(client, admin_token, f"vitima_{_uid()}")
    pid = _painel_da(client, comum["token"], f"Painel {_uid()}")
    r = client.post("/cards", json={"titulo": "injetado", "status": "col-1", "autor": "x", "prioridade": "Urgente",
                                    "prazo": "2020-01-01", "responsaveis": [vitima["nome"], comum["nome"]],
                                    "github_url": "https://github.com/acme/kyndo/pull/42",
                                    "checklist": [{"id": "e1", "texto": "etapa"}]}, headers=_no(pid, comum["token"]))
    assert r.status_code == 200, r.text
    for modo in ("clonar", "transferir"):
        card_id = r.json()["id"] if modo == "clonar" else card_id
        r2 = client.post(f"/cards/{card_id}/enviar", json={"painel_id": "principal", "coluna_id": "col-1", "modo": modo},
                         headers=_no(pid, comum["token"]))
        assert r2.status_code == 200, r2.text
        novo = next(c for c in client.get("/cards", headers=auth(admin_token)).json() if c["id"] == r2.json()["card_id"])
        assert novo["prioridade"] == "Normal" and novo["prazo"] == ""
        assert novo["responsaveis"] == [comum["nome"]]
        assert novo["checklist"] == [] and novo.get("github_url", "") == ""


# Com as permissões no destino, tudo vai junto como antes.
def test_transferir_com_permissao_no_destino_leva_tudo(client, admin_token):
    vitima = create_user(client, admin_token, f"junto_{_uid()}")
    pid = _painel_da(client, admin_token, f"Origem {_uid()}")
    client.post("/membros", json={"user_id": vitima["id"], "role_ids": [
        next(c["id"] for c in client.get("/roles", headers=_no(pid, admin_token)).json() if c["nome"] == "Usuário")]},
        headers=_no(pid, admin_token))
    r = client.post("/cards", json={"titulo": "com tudo", "status": "col-1", "autor": "x", "prioridade": "Alta",
                                    "prazo": "2027-01-10", "responsaveis": [vitima["nome"]],
                                    "github_url": "https://github.com/acme/kyndo/pull/7",
                                    "checklist": [{"id": "e1", "texto": "etapa"}]}, headers=_no(pid, admin_token))
    assert r.status_code == 200, r.text
    r2 = client.post(f"/cards/{r.json()['id']}/enviar", json={"painel_id": "principal", "coluna_id": "col-1", "modo": "transferir"},
                     headers=_no(pid, admin_token))
    assert r2.status_code == 200, r2.text
    novo = next(c for c in client.get("/cards", headers=auth(admin_token)).json() if c["id"] == r2.json()["card_id"])
    assert novo["prioridade"] == "Alta" and novo["prazo"] == "2027-01-10"
    assert novo["responsaveis"] == [vitima["nome"]]
    assert [e["texto"] for e in novo["checklist"]] == ["etapa"]
    assert novo["github_url"] == "https://github.com/acme/kyndo/pull/7"


# Editar ou excluir um card que não existe (aba aberta em outro painel, card
# já apagado) responde 404 em vez de "atualizado"/"deletado".
def test_card_que_nao_existe_responde_404(client, admin_token):
    r = client.put("/cards/card-nao-existe", json={"titulo": "x", "status": "col-1", "autor": "x"}, headers=auth(admin_token))
    assert r.status_code == 404
    assert client.delete("/cards/card-nao-existe", headers=auth(admin_token)).status_code == 404
