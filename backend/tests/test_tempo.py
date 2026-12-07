"""Cronômetro dos cards: iniciar/parar, tempo por etapa e por pessoa, filtros, observação do período e permissões."""
from database import sessao_principal as SessionLocal
from models import TimeEntryDB
from tests.conftest import auth, create_user


# Cria um card e devolve o JSON.
def _create_card(client, token, autor, **overrides):
    payload = {"titulo": "Card cronometrado", "status": "col-1", "autor": autor, **overrides}
    r = client.post("/cards", json=payload, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


# Liga o cronômetro no card (ou numa etapa dele).
def _iniciar(client, token, card_id, item_id=None):
    return client.post(f"/cards/{card_id}/tempo/iniciar", json={"item_id": item_id}, headers=auth(token))


# Cronômetro ligado do usuário (None se nenhum).
def _atual(client, token):
    r = client.get("/tempo/atual", headers=auth(token))
    assert r.status_code == 200
    return r.json()


# Resumo de tempo do card.
def _tempo(client, token, card_id):
    r = client.get(f"/cards/{card_id}/tempo", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def _recuar_inicio(entry_id, segundos):
    """Empurra o início pro passado pra ter duração mensurável sem sleep."""
    from datetime import datetime, timedelta
    db = SessionLocal()
    try:
        e = db.query(TimeEntryDB).filter(TimeEntryDB.id == entry_id).first()
        e.inicio = (datetime.fromisoformat(e.inicio) - timedelta(seconds=segundos)).isoformat()
        db.commit()
    finally:
        db.close()


# Liga, para e o tempo fica registrado no card.
def test_start_and_stop_timer(client, admin_token):
    pessoa = create_user(client, admin_token, "crono_basico")
    card = _create_card(client, pessoa["token"], pessoa["nome"])
    r = _iniciar(client, pessoa["token"], card["id"])
    assert r.status_code == 200, r.text
    atual = _atual(client, pessoa["token"])
    assert atual["card_id"] == card["id"]
    assert atual["card_titulo"] == "Card cronometrado"

    _recuar_inicio(atual["id"], 90)
    assert client.post("/tempo/parar", headers=auth(pessoa["token"])).status_code == 200
    assert _atual(client, pessoa["token"]) is None

    tempo = _tempo(client, pessoa["token"], card["id"])
    assert 90 <= tempo["total_segundos"] < 100
    assert tempo["meu_total_segundos"] == tempo["total_segundos"]
    assert len(tempo["registros"]) == 1 and tempo["registros"][0]["fim"] is not None


# Ligar em outro card desliga o anterior (um só rodando).
def test_starting_another_timer_stops_the_previous_one(client, admin_token):
    pessoa = create_user(client, admin_token, "crono_troca")
    a = _create_card(client, pessoa["token"], pessoa["nome"], titulo="A")
    b = _create_card(client, pessoa["token"], pessoa["nome"], titulo="B")
    _iniciar(client, pessoa["token"], a["id"])
    _iniciar(client, pessoa["token"], b["id"])

    assert _atual(client, pessoa["token"])["card_id"] == b["id"]
    db = SessionLocal()
    try:
        rodando = db.query(TimeEntryDB).filter(TimeEntryDB.user_id == pessoa["id"], TimeEntryDB.fim == None).all()  # noqa: E711
        assert [e.card_id for e in rodando] == [b["id"]]
    finally:
        db.close()


# Cronômetro numa sub-etapa conta no tempo dela.
def test_timer_on_a_step_counts_per_step(client, admin_token):
    pessoa = create_user(client, admin_token, "crono_etapa")
    card = _create_card(client, admin_token, "admin", checklist=[
        {"id": "e-1", "texto": "Etapa um", "concluido": False, "subetapas": [
            {"id": "s-1", "texto": "Sub", "concluido": False}]},
    ])
    atual = _iniciar(client, pessoa["token"], card["id"], item_id="s-1").json()
    assert atual["item_id"] == "s-1"
    assert atual["etapa_texto"] == "Sub"
    _recuar_inicio(atual["id"], 60)
    client.post("/tempo/parar", headers=auth(pessoa["token"]))

    assert _tempo(client, pessoa["token"], card["id"])["por_etapa"]["s-1"] >= 60


def test_timer_accepts_step_not_saved_yet(client, admin_token):
    # A etapa acabou de ser criada na tela e só chega no "Salvar Tudo".
    pessoa = create_user(client, admin_token, "crono_etapa_nova")
    card = _create_card(client, admin_token, "admin")
    atual = _iniciar(client, pessoa["token"], card["id"], item_id="nova-1").json()
    assert atual["item_id"] == "nova-1"
    assert atual["etapa_texto"] is None

    payload = {"titulo": card["titulo"], "status": card["status"], "autor": card["autor"],
               "checklist": [{"id": "nova-1", "texto": "Etapa nova", "concluido": False}]}
    assert client.put(f"/cards/{card['id']}", json=payload, headers=auth(admin_token)).status_code == 200
    assert _atual(client, pessoa["token"])["etapa_texto"] == "Etapa nova"


# Total por pessoa é público; os registros dos outros exigem permissão.
def test_everyone_sees_time_per_person_but_entries_need_permission(client, admin_token):
    ana = create_user(client, admin_token, "crono_ana")
    bia = create_user(client, admin_token, "crono_bia")
    card = _create_card(client, admin_token, "admin")
    for p in (ana, bia):
        atual = _iniciar(client, p["token"], card["id"]).json()
        _recuar_inicio(atual["id"], 30)
        client.post("/tempo/parar", headers=auth(p["token"]))

    visao_ana = _tempo(client, ana["token"], card["id"])
    assert visao_ana["pode_ver_equipe"] is False
    # Quanto cada um trabalhou é visível a todos; quando, só os próprios.
    assert {p["usuario"] for p in visao_ana["por_pessoa"]} == {"crono_ana", "crono_bia"}
    assert {r["usuario"] for r in visao_ana["registros"]} == {"crono_ana"}
    # O total do card continua sendo de todo mundo.
    assert visao_ana["total_segundos"] >= 60

    visao_admin = _tempo(client, admin_token, card["id"])
    assert visao_admin["pode_ver_equipe"] is True
    assert {r["usuario"] for r in visao_admin["registros"]} == {"crono_ana", "crono_bia"}


# Card em coluna escondida: cronômetro e tempo dão 404.
def test_timer_respects_column_visibility(client, admin_token):
    restrito = create_user(client, admin_token, "crono_restrito")
    cargo = client.post("/roles", json={"nome": "So col-1 crono", "permissoes": {},
                                        "colunas_restritas": True, "colunas_visiveis": ["col-1"]},
                        headers=auth(admin_token)).json()
    client.put(f"/users/{restrito['id']}/roles", json={"role_ids": [cargo["id"]]}, headers=auth(admin_token))
    escondido = _create_card(client, admin_token, "admin", status="col-2")

    assert _iniciar(client, restrito["token"], escondido["id"]).status_code == 404
    assert client.get(f"/cards/{escondido['id']}/tempo", headers=auth(restrito["token"])).status_code == 404


# Só o dono apaga o próprio registro de tempo.
def test_only_own_entry_can_be_deleted(client, admin_token):
    dono = create_user(client, admin_token, "crono_dono")
    outro = create_user(client, admin_token, "crono_outro")
    card = _create_card(client, admin_token, "admin")
    entry_id = _iniciar(client, dono["token"], card["id"]).json()["id"]

    assert client.delete(f"/tempo/{entry_id}", headers=auth(outro["token"])).status_code == 403
    assert client.delete(f"/tempo/{entry_id}", headers=auth(dono["token"])).status_code == 200
    assert _atual(client, dono["token"]) is None


# Registro encerrado pode ser ligado a uma etapa depois (só pelo dono).
def test_finished_entry_can_be_linked_to_a_step_later(client, admin_token):
    dono = create_user(client, admin_token, "crono_vincula")
    outro = create_user(client, admin_token, "crono_vincula_outro")
    card = _create_card(client, admin_token, "admin", checklist=[
        {"id": "v-1", "texto": "Etapa", "concluido": False, "subetapas": [
            {"id": "v-1a", "texto": "Sub", "concluido": False}]},
    ])
    entry_id = _iniciar(client, dono["token"], card["id"]).json()["id"]
    _recuar_inicio(entry_id, 120)
    client.post("/tempo/parar", headers=auth(dono["token"]))
    assert _tempo(client, dono["token"], card["id"])["por_etapa"] == {}

    url = f"/tempo/{entry_id}"
    assert client.put(url, json={"item_id": "v-1a"}, headers=auth(outro["token"])).status_code == 403
    assert client.put(url, json={"item_id": "v-1a"}, headers=auth(dono["token"])).status_code == 200
    tempo = _tempo(client, dono["token"], card["id"])
    assert tempo["por_etapa"]["v-1a"] >= 120
    assert tempo["registros"][0]["item_id"] == "v-1a"

    # Voltar para o card inteiro.
    assert client.put(url, json={"item_id": None}, headers=auth(dono["token"])).status_code == 200
    assert _tempo(client, dono["token"], card["id"])["por_etapa"] == {}


# Observação do período: só o dono escreve, até 200 caracteres, numa linha; vazio apaga.
def test_period_note_is_own_short_and_shows_up(client, admin_token):
    dono = create_user(client, admin_token, "crono_obs")
    outro = create_user(client, admin_token, "crono_obs_outro")
    card = _create_card(client, admin_token, "admin")
    entry_id = _iniciar(client, dono["token"], card["id"]).json()["id"]
    assert _atual(client, dono["token"])["observacao"] == ""

    url = f"/tempo/{entry_id}/observacao"
    assert client.put(url, json={"observacao": "x"}, headers=auth(outro["token"])).status_code == 403
    assert client.put(url, json={"observacao": "a" * 201}, headers=auth(dono["token"])).status_code == 400
    r = client.put(url, json={"observacao": "  Revisando\n o layout  "}, headers=auth(dono["token"]))
    assert r.status_code == 200 and r.json()["observacao"] == "Revisando o layout"
    assert _atual(client, dono["token"])["observacao"] == "Revisando o layout"

    # Depois de parar continua no registro e dá pra trocar.
    client.post("/tempo/parar", headers=auth(dono["token"]))
    assert _tempo(client, dono["token"], card["id"])["registros"][0]["observacao"] == "Revisando o layout"
    assert client.put(url, json={"observacao": "b" * 200}, headers=auth(dono["token"])).status_code == 200
    assert client.put(url, json={"observacao": "   "}, headers=auth(dono["token"])).json()["observacao"] == ""
    assert _tempo(client, dono["token"], card["id"])["registros"][0]["observacao"] == ""
    assert client.put("/tempo/nao-existe/observacao", json={"observacao": "x"},
                      headers=auth(dono["token"])).status_code == 404


# Excluir o card para o cronômetro que rodava nele.
def test_deleting_card_removes_its_time_entries(client, admin_token):
    card = _create_card(client, admin_token, "admin")
    _iniciar(client, admin_token, card["id"])
    assert client.delete(f"/cards/{card['id']}", headers=auth(admin_token)).status_code == 200
    assert _atual(client, admin_token) is None


# Merge leva os registros de tempo pro destino.
def test_merge_moves_time_entries_to_destination(client, admin_token):
    origem = _create_card(client, admin_token, "admin", titulo="Origem crono")
    destino = _create_card(client, admin_token, "admin", titulo="Destino crono")
    entry_id = _iniciar(client, admin_token, origem["id"]).json()["id"]
    client.post("/tempo/parar", headers=auth(admin_token))

    r = client.post(f"/cards/{origem['id']}/merge", json={"destino_id": destino["id"], "confirmacao": "CONFIRMO"},
                    headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert r.json()["resumo"]["registros_tempo"] == 1
    assert [x["id"] for x in _tempo(client, admin_token, destino["id"])["registros"]] == [entry_id]


# Superadmin já ganha as permissões novas (ver_tempo_equipe).
def test_superadmin_gets_permissions_added_later(client):
    from tests.conftest import login
    assert "ver_tempo_equipe" in login(client, "admin", "admin")["permissions"]


# Grava um registro de tempo encerrado direto no banco.
def _registro(user, card_id, inicio, minutos, item_id=None):
    from datetime import datetime, timedelta
    import uuid
    db = SessionLocal()
    try:
        ini = datetime.fromisoformat(inicio)
        db.add(TimeEntryDB(id=f"tempo-{uuid.uuid4().hex[:10]}", card_id=card_id, item_id=item_id, user_id=user["id"],
                           usuario=user["nome"], inicio=ini.isoformat(), fim=(ini + timedelta(minutes=minutos)).isoformat()))
        db.commit()
    finally:
        db.close()


# Filtro por data e pessoa; sem permissão só filtra a si mesmo.
def test_time_can_be_filtered_by_date_and_person(client, admin_token):
    ana = create_user(client, admin_token, "crono_filtro_ana")
    bia = create_user(client, admin_token, "crono_filtro_bia")
    card = _create_card(client, admin_token, "admin", checklist=[{"id": "f-1", "texto": "Etapa", "concluido": False}])
    _registro(ana, card["id"], "2026-03-01T09:00:00", 60, "f-1")
    _registro(ana, card["id"], "2026-03-05T09:00:00", 30)
    _registro(bia, card["id"], "2026-03-05T14:00:00", 45, "f-1")

    def tempo(token, **filtro):
        r = client.get(f"/cards/{card['id']}/tempo", params=filtro, headers=auth(token))
        assert r.status_code == 200, r.text
        return r.json()

    assert tempo(admin_token)["total_segundos"] == 135 * 60
    dia5 = tempo(admin_token, desde="2026-03-02", ate="2026-03-05")
    assert dia5["total_segundos"] == 75 * 60
    assert dia5["por_etapa"] == {"f-1": 45 * 60}
    assert {r["usuario"] for r in dia5["registros"]} == {"crono_filtro_ana", "crono_filtro_bia"}
    # A lista de pessoas do filtro não encolhe com o filtro.
    assert dia5["pessoas"] == ["crono_filtro_ana", "crono_filtro_bia"]

    so_bia = tempo(admin_token, usuario="crono_filtro_bia")
    assert so_bia["total_segundos"] == 45 * 60
    assert [p["usuario"] for p in so_bia["por_pessoa"]] == ["crono_filtro_bia"]

    # Sem ver_tempo_equipe: filtra a si mesma, mas não outra pessoa.
    assert tempo(ana["token"], usuario="crono_filtro_ana")["total_segundos"] == 90 * 60
    r = client.get(f"/cards/{card['id']}/tempo", params={"usuario": "crono_filtro_bia"}, headers=auth(ana["token"]))
    assert r.status_code == 403


# Quadro marca o card que tem cronômetro rodando.
def test_board_shows_cards_with_a_running_timer(client, admin_token):
    pessoa = create_user(client, admin_token, "crono_quadro")
    card = _create_card(client, admin_token, "admin")

    def trabalhando():
        cards = client.get("/cards", headers=auth(admin_token)).json()
        return next(c for c in cards if c["id"] == card["id"])["trabalhando_agora"]

    assert trabalhando() is False
    _iniciar(client, pessoa["token"], card["id"])
    assert trabalhando() is True
    client.post("/tempo/parar", headers=auth(pessoa["token"]))
    assert trabalhando() is False


# ------------------------------------------------------------ "ainda está aí?"

def _mexer_no_registro(entry_id, **campos):
    """Grava campos (já em ISO) direto no registro de tempo."""
    db = SessionLocal()
    try:
        e = db.query(TimeEntryDB).filter(TimeEntryDB.id == entry_id).first()
        for k, v in campos.items():
            setattr(e, k, v)
        db.commit()
    finally:
        db.close()


def _o_registro(entry_id):
    db = SessionLocal()
    try:
        return db.query(TimeEntryDB).filter(TimeEntryDB.id == entry_id).first()
    finally:
        db.close()


def _ha(horas=0, segundos=0):
    from datetime import datetime, timedelta
    return (datetime.now() - timedelta(hours=horas, seconds=segundos)).isoformat()


# Antes das 4h não pergunta; às 4h a pergunta abre e "continuar" zera a contagem.
def test_still_there_question_after_4_hours_and_continue_resets(client, admin_token):
    pessoa = create_user(client, admin_token, "crono_ainda_ai")
    card = _create_card(client, admin_token, "admin", titulo="Card do ainda ai")
    entry_id = _iniciar(client, pessoa["token"], card["id"]).json()["id"]
    atual = _atual(client, pessoa["token"])
    assert 4 * 3600 - 5 <= atual["pergunta_em_segundos"] <= 4 * 3600
    assert atual["responder_ate_segundos"] == atual["pergunta_em_segundos"] + 60

    _mexer_no_registro(entry_id, inicio=_ha(4, 20))  # pergunta aberta há 20s
    atual = _atual(client, pessoa["token"])
    assert atual is not None and atual["pergunta_em_segundos"] == 0 and 35 <= atual["responder_ate_segundos"] <= 40

    r = client.post("/tempo/continuar", headers=auth(pessoa["token"]))
    assert r.status_code == 200, r.text
    assert r.json()["pergunta_em_segundos"] >= 4 * 3600 - 5  # mais 4h até perguntar de novo
    assert r.json()["decorrido_segundos"] >= 4 * 3600  # o tempo já contado continua
    assert _o_registro(entry_id).fim is None
    client.post("/tempo/parar", headers=auth(pessoa["token"]))


# Sem resposta no prazo: desliga no fim do prazo (4h + 60s), não na hora em que alguém olha.
def test_no_answer_turns_timer_off_at_the_deadline(client, admin_token):
    from datetime import datetime, timedelta
    pessoa = create_user(client, admin_token, "crono_sem_resposta")
    card = _create_card(client, admin_token, "admin", titulo="Card sem resposta")
    entry_id = _iniciar(client, pessoa["token"], card["id"]).json()["id"]
    inicio = _ha(5)
    _mexer_no_registro(entry_id, inicio=inicio)
    assert _atual(client, pessoa["token"]) is None  # consultar já desliga
    fim = datetime.fromisoformat(_o_registro(entry_id).fim)
    assert fim == datetime.fromisoformat(inicio) + timedelta(hours=4, seconds=60)
    # responder depois do prazo não religa
    assert client.post("/tempo/continuar", headers=auth(pessoa["token"])).status_code == 409


# Responder tarde (cronômetro ainda não desligado por ninguém) também não vale.
def test_late_continue_turns_timer_off(client, admin_token):
    pessoa = create_user(client, admin_token, "crono_tarde")
    card = _create_card(client, admin_token, "admin", titulo="Card respondido tarde")
    entry_id = _iniciar(client, pessoa["token"], card["id"]).json()["id"]
    _mexer_no_registro(entry_id, confirmado_em=_ha(4, 90))
    r = client.post("/tempo/continuar", headers=auth(pessoa["token"]))
    assert r.status_code == 409 and "desligado" in r.json()["detail"]
    assert _o_registro(entry_id).fim is not None


# Ligar outro (ou parar) depois do prazo fecha o anterior no prazo, não agora.
def test_switching_after_deadline_closes_previous_at_deadline(client, admin_token):
    from datetime import datetime, timedelta
    pessoa = create_user(client, admin_token, "crono_troca_tarde")
    card = _create_card(client, admin_token, "admin", titulo="Card da troca tarde")
    outro = _create_card(client, admin_token, "admin", titulo="Outro card da troca")
    entry_id = _iniciar(client, pessoa["token"], card["id"]).json()["id"]
    confirmado = _ha(6)
    _mexer_no_registro(entry_id, inicio=_ha(9), confirmado_em=confirmado)
    assert _iniciar(client, pessoa["token"], outro["id"]).status_code == 200
    fim = datetime.fromisoformat(_o_registro(entry_id).fim)
    assert fim == datetime.fromisoformat(confirmado) + timedelta(hours=4, seconds=60)
    assert _atual(client, pessoa["token"])["card_id"] == outro["id"]
    client.post("/tempo/parar", headers=auth(pessoa["token"]))
