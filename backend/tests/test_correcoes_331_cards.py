"""Correções da revisão de segurança (v3.3.1) no domínio dos cards: fusão só
pelo Superadmin do painel e sem perder vínculos, número do card sem
repetir, comentário alheio que não se reescreve, `ver_etapas` valendo na
API, desfazer que não manda card pra coluna escondida e log do painel sem
notas/desenhos pessoais nem histórico de card escondido."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from database import sessao_principal
from models import AuditLogDB, CardDB, CardPrDB, CardSeguidorDB, ConfigDB, SuggestionDB
from tests.conftest import PAINEL, auth, create_user, login
from tests.test_column_visibility import _create_role, _set_user_roles
from tests.test_paineis import _cargo, _no, _painel_da


def _uid():
    return uuid.uuid4().hex[:6]


def _criar_card(client, token, **campos):
    r = client.post("/cards", json={"titulo": f"card {_uid()}", "status": "col-1", "autor": "x", **campos},
                    headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def _card(client, token, card_id):
    return next((c for c in client.get("/cards", headers=auth(token)).json() if c["id"] == card_id), None)


def _salvar(client, token, card_id, **campos):
    """PUT partindo do card como a pessoa o recebe (igual à tela)."""
    c = _card(client, token, card_id)
    corpo = {k: c[k] for k in ("titulo", "descricao", "status", "prioridade", "autor", "prazo", "checklist", "secoes",
                               "comentarios", "responsaveis", "ordem", "recorrente", "recorrencia_dias")}
    corpo["github_url"] = c.get("github_url") or ""
    corpo["descricao"] = corpo["descricao"] or ""
    corpo["prazo"] = corpo["prazo"] or ""
    corpo.update(campos)
    r = client.put(f"/cards/{card_id}", json=corpo, headers=auth(token))
    assert r.status_code == 200, r.text
    return r


def _merge(client, token, origem_id, destino_id, headers=None):
    return client.post(f"/cards/{origem_id}/merge", json={"destino_id": destino_id, "confirmacao": "CONFIRMO"},
                       headers=headers or auth(token))


def _pessoa_com_cargo(client, admin_token, permissoes=None, **cargo):
    u = create_user(client, admin_token, f"p{_uid()}")
    role = _create_role(client, admin_token, f"Cargo-{_uid()}", permissoes=permissoes or {}, **cargo)
    assert _set_user_roles(client, admin_token, u["id"], [role["id"]]).status_code == 200
    return {**u, "token": login(client, u["nome"], "senha123")["token"], "role_id": role["id"]}


# ------------------------------------------------------------- fusão

# O `role` da conta (admin do site) não manda no painel: no painel alheio,
# com cargo Usuário, a conta admin não funde nada.
def test_fusao_nao_aceita_o_papel_da_conta(client, admin_token):
    dono = create_user(client, admin_token, f"dono{_uid()}")
    pid = _painel_da(client, dono["token"], f"Alheio {_uid()}")
    eu = login(client, "admin", "admin")
    r = client.post("/membros", json={"user_id": eu["id"], "role_ids": [_cargo(client, pid, dono["token"], "Usuário")]},
                    headers=_no(pid, dono["token"]))
    assert r.status_code == 200, r.text
    a = client.post("/cards", json={"titulo": "A", "status": "col-1", "autor": "x"}, headers=_no(pid, dono["token"])).json()
    b = client.post("/cards", json={"titulo": "B", "status": "col-1", "autor": "x"}, headers=_no(pid, dono["token"])).json()

    assert _merge(client, admin_token, a["id"], b["id"], headers=_no(pid, admin_token)).status_code == 403
    ids = {c["id"] for c in client.get("/cards", headers=_no(pid, dono["token"])).json()}
    assert {a["id"], b["id"]} <= ids
    # o Superadmin do painel (o dono) funde
    assert _merge(client, dono["token"], a["id"], b["id"], headers=_no(pid, dono["token"])).status_code == 200


# Card que quem funde não enxerga responde 404, na origem e no destino.
def test_fusao_com_card_escondido_e_404(client, admin_token, monkeypatch):
    import routers.cards as rotas
    visivel = _criar_card(client, admin_token, status="col-1")
    escondido = _criar_card(client, admin_token, status="col-3")
    monkeypatch.setattr(rotas, "get_visible_column_ids", lambda db, uid: {"col-1"})
    assert _merge(client, admin_token, escondido["id"], visivel["id"]).status_code == 404
    assert _merge(client, admin_token, visivel["id"], escondido["id"]).status_code == 404
    monkeypatch.undo()
    assert _card(client, admin_token, visivel["id"]) and _card(client, admin_token, escondido["id"])


# PRs ligadas pelo código, seguidores e sugestões de etapa vão junto na
# fusão (sem duplicar) e voltam quando ela é desfeita.
def test_fusao_leva_prs_seguidores_e_sugestoes_e_desfazer_devolve(client, admin_token, maria):
    etapa = {"id": "etapa-igual", "texto": "texto da origem", "concluido": False, "subetapas": []}
    origem = _criar_card(client, admin_token, checklist=[etapa])
    destino = _criar_card(client, admin_token, checklist=[{**etapa, "texto": "texto do destino"}])
    o, d = origem["id"], destino["id"]

    db = sessao_principal()
    try:
        db.add_all([
            CardPrDB(card_id=o, chave="dono/repo#1", url="u1", ligado_em="2026-01-01"),
            CardPrDB(card_id=o, chave="dono/repo#2", url="u2", ligado_em="2026-01-01"),
            CardPrDB(card_id=d, chave="dono/repo#2", url="u2", ligado_em="2026-01-01"),
        ])
        db.commit()
    finally:
        db.close()
    for card_id in (o, d):
        assert client.put(f"/cards/{card_id}/seguir", json={"seguir": True}, headers=auth(admin_token)).status_code == 200
    assert client.put(f"/cards/{o}/seguir", json={"seguir": True}, headers=auth(maria["token"])).status_code == 200
    r = client.post(f"/cards/{o}/suggestions", json={"texto": "muda", "identificacao": "admin",
                                                     "campo_alvo": "etapa:etapa-igual", "valor_proposto": "novo"},
                    headers=auth(admin_token))
    assert r.status_code == 200, r.text
    sug_id = r.json()["id"]

    assert _merge(client, admin_token, o, d).status_code == 200

    def estado():
        s = sessao_principal()
        try:
            prs = sorted((p.card_id, p.chave) for p in s.query(CardPrDB).filter(CardPrDB.card_id.in_([o, d])).all())
            seg = sorted((x.card_id, x.user_id) for x in s.query(CardSeguidorDB).filter(CardSeguidorDB.card_id.in_([o, d])).all())
            sug = s.query(SuggestionDB).filter(SuggestionDB.id == sug_id).one()
            return prs, seg, (sug.card_id, sug.campo_alvo)
        finally:
            s.close()

    prs, seg, sug = estado()
    assert prs == [(d, "dono/repo#1"), (d, "dono/repo#2")]
    assert seg == sorted([(d, maria["id"]), (d, login(client, "admin", "admin")["id"])])
    # a etapa da origem colidiu e ganhou id novo: a sugestão aponta pra ela, não pra do destino
    assert sug[0] == d and sug[1] != "etapa:etapa-igual"
    novo_id = sug[1].split(":", 1)[1]
    etapa_movida = next(e for e in _card(client, admin_token, d)["checklist"] if e["id"] == novo_id)
    assert etapa_movida["texto"] == "texto da origem"

    log = next(l for l in client.get(f"/audit-log?card_id={d}", headers=auth(admin_token)).json() if l["acao"] == "card_fundido")
    r = client.post(f"/audit-log/{log['id']}/desfazer", headers=auth(admin_token))
    assert r.status_code == 200, r.text

    admin_id = login(client, "admin", "admin")["id"]
    prs, seg, sug = estado()
    assert prs == sorted([(o, "dono/repo#1"), (o, "dono/repo#2"), (d, "dono/repo#2")])
    assert seg == sorted([(o, admin_id), (o, maria["id"]), (d, admin_id)])
    assert sug == (o, "etapa:etapa-igual")


# ------------------------------------------------------------- número do card

# Vários cards criados ao mesmo tempo nunca saem com o mesmo número.
def test_numero_do_card_nao_repete_com_criacoes_simultaneas(client, admin_token):
    _criar_card(client, admin_token)

    def cria(i):
        r = client.post("/cards", json={"titulo": f"corrida {i}", "status": "col-1", "autor": "x"}, headers=auth(admin_token))
        return r.status_code, r.json().get("numero")

    with ThreadPoolExecutor(max_workers=8) as ex:
        res = list(ex.map(cria, range(24)))
    assert {s for s, _ in res} == {200}
    numeros = [n for _, n in res]
    assert len(set(numeros)) == len(numeros)


# Painel sem a linha do contador: ela nasce do maior número que já existe.
def test_contador_some_e_recomeca_do_maior_numero(client, admin_token):
    ultimo = _criar_card(client, admin_token)["numero"]
    db = sessao_principal()
    try:
        db.query(ConfigDB).filter(ConfigDB.chave == "proximo_numero_card").delete()
        db.commit()
    finally:
        db.close()
    a = _criar_card(client, admin_token)["numero"]
    b = _criar_card(client, admin_token)["numero"]
    assert (a, b) == (ultimo + 1, ultimo + 2)


# ------------------------------------------------------------- comentários

# Com editar_card dá pra remover o comentário dos outros, mas não reescrever:
# o texto do comentário alheio volta como estava. O próprio, o autor edita.
def test_comentario_de_outra_pessoa_nao_e_reescrito(client, admin_token, maria):
    card = _criar_card(client, admin_token)
    _salvar(client, maria["token"], card["id"], comentarios=[{"id": "c-maria", "texto": "não aprovo", "data": "01/01"}])
    _salvar(client, admin_token, card["id"], comentarios=[
        {"id": "c-maria", "texto": "aprovo", "data": "01/01", "autor": "admin"},
        {"id": "c-admin", "texto": "meu", "data": "02/01"},
    ])
    coments = {c["id"]: c for c in _card(client, admin_token, card["id"])["comentarios"]}
    assert coments["c-maria"]["texto"] == "não aprovo" and coments["c-maria"]["autor"] == "maria"

    # o autor muda o próprio texto
    _salvar(client, admin_token, card["id"], comentarios=[coments["c-maria"], {**coments["c-admin"], "texto": "meu, corrigido"}])
    coments = {c["id"]: c for c in _card(client, admin_token, card["id"])["comentarios"]}
    assert coments["c-admin"]["texto"] == "meu, corrigido"

    # remover o comentário de outra pessoa continua valendo (e fica no log)
    _salvar(client, admin_token, card["id"], comentarios=[coments["c-admin"]])
    assert [c["id"] for c in _card(client, admin_token, card["id"])["comentarios"]] == ["c-admin"]
    acoes = [l["acao"] for l in client.get(f"/audit-log?card_id={card['id']}", headers=auth(admin_token)).json()]
    assert "comentario_removido" in acoes


# ------------------------------------------------------------- ver_etapas

ETAPAS = [{"id": "e-ver", "texto": "etapa secreta", "concluido": False, "notas": "detalhe", "secao": "sec-ver",
           "subetapas": [{"id": "s-ver", "texto": "sub secreta", "concluido": False}]}]
SECOES = [{"id": "sec-ver", "titulo": "Fase 1"}]


# Sem ver_etapas (nem concluir/gerenciar), a API não entrega etapas nem
# seções, e salvar o card com a lista vazia que recebeu não apaga nada.
def test_sem_ver_etapas_a_api_nao_entrega_nem_apaga_etapas(client, admin_token):
    card = _criar_card(client, admin_token, checklist=ETAPAS, secoes=SECOES)
    sem = _pessoa_com_cargo(client, admin_token, {"editar_card": True})
    visto = _card(client, sem["token"], card["id"])
    assert visto["checklist"] == [] and visto["secoes"] == []

    _salvar(client, sem["token"], card["id"], titulo="título novo", checklist=[], secoes=[])
    do_admin = _card(client, admin_token, card["id"])
    assert do_admin["titulo"] == "título novo"
    assert [e["id"] for e in do_admin["checklist"]] == ["e-ver"]
    assert do_admin["checklist"][0]["subetapas"][0]["id"] == "s-ver"
    assert [s["id"] for s in do_admin["secoes"]] == ["sec-ver"]


# ver_etapas, concluir_etapas ou gerenciar_etapas: vê as etapas.
def test_quem_ve_conclui_ou_gerencia_etapas_recebe_as_etapas(client, admin_token):
    card = _criar_card(client, admin_token, checklist=ETAPAS, secoes=SECOES)
    for perm in ("ver_etapas", "concluir_etapas", "gerenciar_etapas"):
        p = _pessoa_com_cargo(client, admin_token, {perm: True})
        visto = _card(client, p["token"], card["id"])
        assert [e["id"] for e in visto["checklist"]] == ["e-ver"], perm
        assert [s["id"] for s in visto["secoes"]] == ["sec-ver"], perm


# O preenchimento de ver_etapas roda uma vez só: cargo criado depois sem a
# chave não ganha a permissão sozinho quando o servidor reinicia.
def test_cargo_novo_sem_ver_etapas_nao_ganha_a_permissao_no_reinicio(client, admin_token):
    from migrations import migrar_painel
    role = _create_role(client, admin_token, f"SemVer-{_uid()}", permissoes={"decidir_sugestoes": True})
    migrar_painel(PAINEL)
    migrar_painel(PAINEL)
    roles = {r["id"]: r for r in client.get("/roles", headers=auth(admin_token)).json()}
    assert roles[role["id"]]["permissoes"].get("ver_etapas") is not True


# ------------------------------------------------------------- desfazer reinício

# Desfazer o reinício da tarefa recorrente não manda o card de volta pra
# uma coluna que quem desfaz não vê.
def test_desfazer_reinicio_nao_leva_card_pra_coluna_escondida(client, admin_token):
    card = _criar_card(client, admin_token, status="col-2", recorrente=True, recorrencia_dias=1)
    _salvar(client, admin_token, card["id"], status="col-3")  # reinício continua voltando pra col-2
    db = sessao_principal()
    try:
        c = db.query(CardDB).filter(CardDB.id == card["id"]).one()
        c.recorrencia_proximo_reset = (datetime.now() - timedelta(minutes=1)).isoformat()
        db.commit()
    finally:
        db.close()
    assert _card(client, admin_token, card["id"])["status"] == "col-2"  # a leitura reiniciou

    restrito = _pessoa_com_cargo(client, admin_token, {"ver_log_auditoria": True, "restaurar_alteracoes": True},
                                 colunas_restritas=True, colunas_visiveis=["col-2"])
    log = next(l for l in client.get(f"/audit-log?card_id={card['id']}", headers=auth(restrito["token"])).json()
               if l["acao"] == "tarefa_recorrente_reiniciada")
    r = client.post(f"/audit-log/{log['id']}/desfazer", headers=auth(restrito["token"]))
    assert r.status_code == 409 and "não pode ver" in r.json()["detail"]
    assert _card(client, admin_token, card["id"])["status"] == "col-2"


# ------------------------------------------------------------- auditoria

# Desenho (como nota) é pessoal: fora do log do painel e do desfazer de lá.
def test_desenho_excluido_fica_fora_do_log_do_painel(client, admin_token):
    dono = create_user(client, admin_token, f"des{_uid()}")
    r = client.post("/drawings", json={"titulo": f"Rabisco {_uid()}", "data": ""}, headers=auth(dono["token"]))
    assert r.status_code == 200, r.text
    desenho = r.json()
    assert client.delete(f"/drawings/{desenho['id']}", headers=auth(dono["token"])).status_code == 200

    logs = client.get("/audit-log", headers=auth(admin_token)).json()
    assert not any(l["alvo_tipo"] in ("nota", "desenho") for l in logs)
    db = sessao_principal()
    try:
        log_id = db.query(AuditLogDB).filter(AuditLogDB.acao == "desenho_excluido", AuditLogDB.alvo_id == desenho["id"]).one().id
    finally:
        db.close()
    assert client.post(f"/audit-log/{log_id}/desfazer", headers=auth(admin_token)).status_code == 404
    # a dona ainda recupera pela própria lixeira
    item = next(i for i in client.get("/lixeira?tipo=desenho", headers=auth(dono["token"])).json() if i["alvo_id"] == desenho["id"])
    assert client.post(f"/lixeira/{item['id']}/recuperar", headers=auth(dono["token"])).status_code == 200


# Depois de uma fusão, quem só vê a coluna do destino não passa a ler o
# histórico da origem que estava numa coluna escondida dele. Se a origem
# estava numa coluna que ele vê, o histórico dela aparece.
def test_historico_de_card_escondido_nao_vaza_pela_fusao(client, admin_token):
    restrito = _pessoa_com_cargo(client, admin_token, {"ver_log_auditoria": True},
                                 colunas_restritas=True, colunas_visiveis=["col-2"])
    destino = _criar_card(client, admin_token, status="col-2")
    escondida = _criar_card(client, admin_token, status="col-3", titulo=f"segredo {_uid()}")
    visivel = _criar_card(client, admin_token, status="col-2", titulo=f"aberto {_uid()}")
    _salvar(client, admin_token, escondida["id"], prioridade="Alta")
    _salvar(client, admin_token, visivel["id"], prioridade="Alta")
    assert _merge(client, admin_token, escondida["id"], destino["id"]).status_code == 200
    assert _merge(client, admin_token, visivel["id"], destino["id"]).status_code == 200

    logs = client.get(f"/audit-log?card_id={destino['id']}", headers=auth(restrito["token"])).json()
    titulos = {l["card_titulo"] for l in logs if l["acao"] in ("card_criado", "prioridade_alterada")}
    assert escondida["titulo"] not in titulos
    assert visivel["titulo"] in titulos
    # quem vê tudo continua vendo o histórico inteiro
    logs_admin = client.get(f"/audit-log?card_id={destino['id']}", headers=auth(admin_token)).json()
    assert escondida["titulo"] in {l["card_titulo"] for l in logs_admin}
