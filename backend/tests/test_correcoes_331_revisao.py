"""Achados da revisão final da v3.3.1 nos cards: fusão em cadeia, clone para
painel próprio, etapas no log e nota da etapa recém-criada."""
from tests.conftest import auth, login
from tests.test_correcoes_331_cards import _criar_card, _salvar, _merge, _pessoa_com_cargo, _card


# Fusão em cadeia (A escondido -> B -> C): o histórico de A não aparece em C.
def test_fusao_encadeada_nao_vaza_historico_escondido(client, admin_token):
    restrito = _pessoa_com_cargo(client, admin_token, {"ver_log_auditoria": True},
                                 colunas_restritas=True, colunas_visiveis=["col-2"])
    a = _criar_card(client, admin_token, status="col-3", titulo="SEGREDO-A")
    b = _criar_card(client, admin_token, status="col-2", titulo="B-visivel")
    c = _criar_card(client, admin_token, status="col-2", titulo="C-visivel")
    _salvar(client, admin_token, a["id"], prioridade="Alta")
    assert _merge(client, admin_token, a["id"], b["id"]).status_code == 200
    logs = client.get(f"/audit-log?card_id={b['id']}", headers=auth(restrito["token"])).json()
    assert "SEGREDO-A" not in {l["card_titulo"] for l in logs}
    assert _merge(client, admin_token, b["id"], c["id"]).status_code == 200
    logs = client.get(f"/audit-log?card_id={c['id']}", headers=auth(restrito["token"])).json()
    assert "SEGREDO-A" not in {l["card_titulo"] for l in logs}


# Desfazer B -> C devolve a marca de origem dos registros de A, em vez de zerar.
def test_desfazer_fusao_encadeada_mantem_a_origem_de_a(client, admin_token):
    restrito = _pessoa_com_cargo(client, admin_token, {"ver_log_auditoria": True},
                                 colunas_restritas=True, colunas_visiveis=["col-2"])
    a = _criar_card(client, admin_token, status="col-3", titulo="SEGREDO-A2")
    b = _criar_card(client, admin_token, status="col-2", titulo="B2")
    c = _criar_card(client, admin_token, status="col-2", titulo="C2")
    _salvar(client, admin_token, a["id"], prioridade="Alta")
    assert _merge(client, admin_token, a["id"], b["id"]).status_code == 200
    assert _merge(client, admin_token, b["id"], c["id"]).status_code == 200
    log = next(l for l in client.get(f"/audit-log?card_id={c['id']}", headers=auth(admin_token)).json() if l["acao"] == "card_fundido" and l["valor_antigo"] == "B2")
    r = client.post(f"/audit-log/{log['id']}/desfazer", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    logs = client.get(f"/audit-log?card_id={b['id']}", headers=auth(restrito["token"])).json()
    adm = client.get(f"/audit-log?card_id={b['id']}", headers=auth(admin_token)).json()
    assert "SEGREDO-A2" not in {l["card_titulo"] for l in logs}


# Quem cria o card não vê a própria nota de etapa como "não vista".
def test_criador_nao_ve_badge_da_propria_nota(client, admin_token):
    card = _criar_card(client, admin_token, checklist=[{"id": "e-n1", "texto": "x", "concluido": False, "notas": "minha nota"}])
    c = _card(client, admin_token, card["id"])
    assert c["checklist"][0]["notas_nao_vista"] is False


# Clonar para um painel próprio não leva etapas que a pessoa não vê na origem.
def test_clonar_para_painel_proprio_nao_revela_etapas(client, admin_token):
    from tests.test_paineis import _painel_da, _no
    card = _criar_card(client, admin_token, checklist=[{"id": "e-sec", "texto": "ETAPA SECRETA", "concluido": False, "notas": "nota secreta"}])
    p = _pessoa_com_cargo(client, admin_token, {"enviar_cards_paineis": True})
    assert _card(client, p["token"], card["id"])["checklist"] == []
    pid = _painel_da(client, p["token"], "Meu painel prova")
    r = client.post(f"/cards/{card['id']}/enviar", json={"painel_id": pid, "coluna_id": "col-1", "modo": "clonar"}, headers=auth(p["token"]))
    assert r.status_code == 200, r.text  # o clone saiu (só sem as etapas)
    cards = client.get("/cards", headers=_no(pid, p["token"])).json()
    assert any(c["titulo"] == card["titulo"] for c in cards)
    textos = [e["texto"] for c in cards for e in c["checklist"]]
    assert "ETAPA SECRETA" not in textos


# Sem permissão de etapas, o log de auditoria não mostra o texto delas.
def test_log_nao_revela_etapa(client, admin_token):
    card = _criar_card(client, admin_token)
    _salvar(client, admin_token, card["id"], checklist=[{"id": "e-log", "texto": "ETAPA NO LOG", "concluido": False}])
    p = _pessoa_com_cargo(client, admin_token, {"ver_log_auditoria": True})
    logs = client.get(f"/audit-log?card_id={card['id']}", headers=auth(p["token"])).json()
    assert "ETAPA NO LOG" not in str(logs)


# "Etapa concluída: <texto>" no sininho só para quem enxerga as etapas.
def test_aviso_de_etapa_concluida_so_para_quem_ve_etapas(client, admin_token, monkeypatch):
    import notificacoes
    from database import sessao_principal
    from models import CardDB, NotificacaoDB, UserDB
    sem = _pessoa_com_cargo(client, admin_token, {"criar_card": True})
    com = _pessoa_com_cargo(client, admin_token, {"ver_etapas": True})
    card = _criar_card(client, admin_token)
    monkeypatch.setattr(notificacoes, "alcance", lambda *a, **k: "todos")
    db = sessao_principal()
    try:
        c = db.query(CardDB).filter(CardDB.id == card["id"]).first()
        pessoas = db.query(UserDB).filter(UserDB.id.in_([sem["id"], com["id"]])).all()
        notificacoes.avisar_card(db, c, None, [("etapa", "Etapa concluída: ETAPA SIGILOSA")], candidatos=pessoas)
        recebeu = {n.user_id for n in db.query(NotificacaoDB).filter(NotificacaoDB.card_id == card["id"]).all()}
    finally:
        db.close()
    assert com["id"] in recebeu and sem["id"] not in recebeu


# Resumo automático para um gestor sem permissão de etapas: o tempo vai, o
# texto da etapa não.
def test_resumo_para_gestor_sem_etapas_nao_leva_o_texto_delas(client, admin_token):
    from datetime import date, datetime, timedelta
    from tests.conftest import create_user
    from tests.test_column_visibility import _create_role, _set_user_roles
    from tests.test_correcoes_331_relatorios import _zerar_ultimo_envio
    from tests.test_relatorios import _processar, _registrar
    autor = create_user(client, admin_token, "autor_etapa_sigilosa")
    gestor = create_user(client, admin_token, "gestor_sem_etapas")
    cargo = _create_role(client, admin_token, "Só gestão", permissoes={"acessar_gestao": True})
    assert _set_user_roles(client, admin_token, gestor["id"], [cargo["id"]]).status_code == 200
    card = _criar_card(client, admin_token, titulo="Card visível",
                       checklist=[{"id": "e-sig", "texto": "ETAPA SIGILOSA", "concluido": False}])
    hoje = date.today()
    inicio = datetime.combine(hoje, datetime.min.time()) + timedelta(minutes=1)
    _registrar(autor["id"], card["id"], inicio, inicio + timedelta(minutes=1), card["checklist"][0]["id"])
    cfg = {"ativo": True, "dias": list(range(7)), "hora": "00:00", "para": [gestor["id"]], "sem_texto": "resumo"}
    assert client.put("/relatorios/automatico", json=cfg, headers=auth(autor["token"])).status_code == 200
    _zerar_ultimo_envio(autor["id"])
    _processar(datetime.now())
    r = client.get(f"/relatorios/recebidos/{autor['id']}/{hoje.isoformat()}", headers=auth(gestor["token"]))
    assert r.status_code == 200, r.text
    assert "Card visível" in r.json()["conteudo"] and "ETAPA SIGILOSA" not in r.json()["conteudo"]
