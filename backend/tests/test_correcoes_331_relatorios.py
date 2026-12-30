"""Correções da revisão de segurança (v3.3.1) nos relatórios: conversa só com
quem o gestor ainda alcança, card em coluna restrita sem título no relatório e
no resumo, envio automático que não dispara ao religar nem repete no dia, e o
agendador que não morre por uma falha."""
import uuid
from datetime import date, datetime, timedelta

import pytest

import security
from database import sessao_principal as SessionLocal
from models import NotificacaoDB, RelatorioAgendamentoDB, RelatorioAutomaticoDB, TimeEntryDB
from routers.relatorios import TITULO_RESTRITO
from tests.conftest import auth, create_user, login
from tests.test_column_visibility import _create_role, _set_user_roles
from tests.test_equipe import _equipe
from tests.test_relatorios import _create_card, _gestor_com_cargo, _processar, _registrar


# Estes testes montam várias pessoas (vários logins): sobe o limite por IP só aqui.
@pytest.fixture(autouse=True)
def _muitos_logins(monkeypatch):
    monkeypatch.setattr(security, "_RATE_MAX", 1000)


def _uid():
    return uuid.uuid4().hex[:6]


def _nao_lidos(client, token):
    return client.get("/me/permissions", headers=auth(token)).json()["relatorios_nao_lidos"]


def _avisos_de_resposta(user_id):
    db = SessionLocal()
    try:
        return db.query(NotificacaoDB).filter(NotificacaoDB.user_id == user_id,
                                              NotificacaoDB.tipo == "relatorio_resposta").count()
    finally:
        db.close()


# ------------------------------------------------- 1. conversa e alcance do gestor

# Gestor que passou a ver só a própria equipe não lê nem escreve na conversa
# de quem está fora dela (404, como abrir o relatório), não é avisado das
# respostas e o pontinho de não lidos não conta o que ele não abre.
def test_conversa_respeita_a_equipe_do_gestor(client, admin_token):
    autor = create_user(client, admin_token, f"conv_autor_{_uid()}")
    gestor = _gestor_com_cargo(client, admin_token, f"conv_gestor_{_uid()}")
    dia = "2026-10-20"
    client.put(f"/relatorios/dia/{dia}", json={"conteudo": "Relatório antigo."}, headers=auth(autor["token"]))
    r = client.post(f"/relatorios/dia/{dia}/enviar", json={"para": [gestor["id"]]}, headers=auth(autor["token"]))
    assert r.status_code == 200, r.text
    corpo = {"autor_id": autor["id"], "data": dia, "gestor_id": gestor["id"], "texto": "Pergunta do gestor"}
    assert client.post("/relatorios/conversa", json=corpo, headers=auth(gestor["token"])).status_code == 200
    assert _nao_lidos(client, gestor["token"]) == 1  # o relatório ainda não aberto

    # O admin limita o gestor à própria equipe; o autor não é subordinado dele.
    assert _equipe(client, admin_token, gestor["id"], None, True).status_code == 200

    assert client.get(f"/relatorios/recebidos/{autor['id']}/{dia}", headers=auth(gestor["token"])).status_code == 404
    r = client.post("/relatorios/conversa", json={**corpo, "texto": "Outra"}, headers=auth(gestor["token"]))
    assert r.status_code == 404 and "mensagens" not in r.json()
    assert _nao_lidos(client, gestor["token"]) == 0

    # O autor ainda responde na própria conversa, mas o gestor não é avisado.
    antes = _avisos_de_resposta(gestor["id"])
    r = client.post("/relatorios/conversa", json={**corpo, "texto": "Resposta do autor"}, headers=auth(autor["token"]))
    assert r.status_code == 200, r.text
    assert _avisos_de_resposta(gestor["id"]) == antes
    assert _nao_lidos(client, gestor["token"]) == 0

    # Voltando a ver todo mundo, tudo reaparece (nada foi apagado).
    assert _equipe(client, admin_token, gestor["id"], None, False).status_code == 200
    assert _nao_lidos(client, gestor["token"]) == 2  # o relatório + a resposta do autor
    r = client.post("/relatorios/conversa", json={**corpo, "texto": "De volta"}, headers=auth(gestor["token"]))
    assert r.status_code == 200
    assert [m["texto"] for m in r.json()["mensagens"]] == ["Pergunta do gestor", "Resposta do autor", "De volta"]


# Subordinado continua conversando normalmente com o gestor limitado.
def test_conversa_com_subordinado_do_gestor_limitado(client, admin_token):
    gestor = _gestor_com_cargo(client, admin_token, f"conv_chefe_{_uid()}")
    sub = create_user(client, admin_token, f"conv_sub_{_uid()}")
    assert _equipe(client, admin_token, sub["id"], gestor["id"]).status_code == 200
    assert _equipe(client, admin_token, gestor["id"], None, True).status_code == 200
    dia = "2026-10-21"
    client.put(f"/relatorios/dia/{dia}", json={"conteudo": "Fiz."}, headers=auth(sub["token"]))
    assert client.post(f"/relatorios/dia/{dia}/enviar", json={"para": [gestor["id"]]}, headers=auth(sub["token"])).status_code == 200
    corpo = {"autor_id": sub["id"], "data": dia, "gestor_id": gestor["id"], "texto": "Valeu"}
    assert client.post("/relatorios/conversa", json=corpo, headers=auth(gestor["token"])).status_code == 200
    antes = _avisos_de_resposta(gestor["id"])
    assert client.post("/relatorios/conversa", json={**corpo, "texto": "De nada"}, headers=auth(sub["token"])).status_code == 200
    assert _avisos_de_resposta(gestor["id"]) == antes + 1


# ------------------------------------------------- 2. card em coluna restrita

# Pessoa cujo cargo só vê a col-2: o card da col-1 em que ela cronometrou
# aparece com título genérico, sem etapas, sem detalhe e sem link.
def test_relatorio_do_dia_esconde_card_de_coluna_restrita(client, admin_token):
    pessoa = create_user(client, admin_token, f"rel_restrita_{_uid()}")
    cargo = _create_role(client, admin_token, f"SoCol2-{_uid()}", colunas_restritas=True, colunas_visiveis=["col-2"])
    assert _set_user_roles(client, admin_token, pessoa["id"], [cargo["id"]]).status_code == 200
    token = login(client, pessoa["nome"], "senha123")["token"]
    segredo = f"Demissao do Fulano {_uid()}"
    card = _create_card(client, admin_token, "admin", titulo=segredo, status="col-1",
                        checklist=[{"id": "s-1", "texto": "Etapa secreta", "concluido": False, "notas": "nota secreta"}])
    etapa = card["checklist"][0]["id"]
    visivel = _create_card(client, admin_token, "admin", titulo=f"Visivel {_uid()}", status="col-2")
    hoje = date.today()
    nove = datetime.combine(hoje, datetime.min.time()) + timedelta(hours=9)
    _registrar(pessoa["id"], card["id"], nove, nove + timedelta(minutes=30), etapa, "minha obs")
    _registrar(pessoa["id"], visivel["id"], nove + timedelta(hours=1), nove + timedelta(hours=2))

    ativ = client.get(f"/relatorios/dia/{hoje.isoformat()}", headers=auth(token)).json()["atividade"]
    assert segredo not in str(ativ) and "Etapa secreta" not in str(ativ) and "nota secreta" not in str(ativ)
    oculto = next(c for c in ativ["cards"] if c["card_id"] == card["id"])
    assert oculto["titulo"] == TITULO_RESTRITO and oculto["existe"] is False and oculto["restrito"] is True
    assert oculto["segundos"] == 1800  # o tempo continua contando
    assert oculto["etapas"] == [{"texto": None, "segundos": 1800, "observacoes": oculto["etapas"][0]["observacoes"], "notas": ""}]
    assert oculto["etapas"][0]["observacoes"][0]["texto"] == "minha obs"  # a observação é da própria pessoa
    normal = next(c for c in ativ["cards"] if c["card_id"] == visivel["id"])
    assert normal["titulo"] == visivel["titulo"] and normal["existe"] and normal["restrito"] is False
    assert ativ["total_segundos"] == 1800 + 3600


# Resumo automático (dia sem texto): cada gestor recebe o seu, e card em
# coluna que ele não vê sai sem o título; quem vê tudo recebe o título.
def test_resumo_automatico_nao_vaza_titulo_ao_gestor(client, admin_token):
    autor = create_user(client, admin_token, f"resumo_autor_{_uid()}")
    gestor_restrito = create_user(client, admin_token, f"resumo_gr_{_uid()}")
    cargo = _create_role(client, admin_token, f"GestaoCol2-{_uid()}", permissoes={"acessar_gestao": True},
                         colunas_restritas=True, colunas_visiveis=["col-2"])
    assert _set_user_roles(client, admin_token, gestor_restrito["id"], [cargo["id"]]).status_code == 200
    gestor_total = _gestor_com_cargo(client, admin_token, f"resumo_gt_{_uid()}")
    segredo = f"Projeto sigiloso {_uid()}"
    card = _create_card(client, admin_token, "admin", titulo=segredo, status="col-1")
    hoje = date.today()
    inicio = datetime.combine(hoje, datetime.min.time()) + timedelta(minutes=1)
    _registrar(autor["id"], card["id"], inicio, inicio + timedelta(minutes=1))

    cfg = {"ativo": True, "dias": list(range(7)), "hora": "00:00",
           "para": [gestor_restrito["id"], gestor_total["id"]], "sem_texto": "resumo"}
    r = client.put("/relatorios/automatico", json=cfg, headers=auth(autor["token"]))
    assert r.status_code == 200, r.text
    _zerar_ultimo_envio(autor["id"])
    _processar(datetime.now())

    def recebido(gestor):
        r = client.get(f"/relatorios/recebidos/{autor['id']}/{hoje.isoformat()}", headers=auth(gestor["token"]))
        assert r.status_code == 200, r.text
        return r.json()["conteudo"]

    texto_restrito = recebido(gestor_restrito)
    assert segredo not in texto_restrito and TITULO_RESTRITO in texto_restrito
    assert segredo in recebido(gestor_total)


# Cronômetro desligado por falta de resposta num card que foi pra coluna
# escondida: o aviso não diz o título nem linka o card.
def test_aviso_de_cronometro_desligado_nao_mostra_card_escondido(client, admin_token):
    import notificacoes
    pessoa = create_user(client, admin_token, f"crono_restrito_{_uid()}")
    cargo = _create_role(client, admin_token, f"SoCol2d-{_uid()}", colunas_restritas=True, colunas_visiveis=["col-2"])
    assert _set_user_roles(client, admin_token, pessoa["id"], [cargo["id"]]).status_code == 200
    segredo = f"Card escondido {_uid()}"
    card = _create_card(client, admin_token, "admin", titulo=segredo, status="col-1")
    agora = datetime.now().replace(microsecond=0)
    db = SessionLocal()
    try:
        entry = TimeEntryDB(id=f"te-{_uid()}", card_id=card["id"], user_id=pessoa["id"], usuario=pessoa["nome"],
                            inicio=(agora - timedelta(hours=4)).isoformat(), fim=agora.isoformat())
        db.add(entry)
        db.commit()
        notificacoes.avisar_cronometro_desligado(db, entry)
        aviso = (db.query(NotificacaoDB).filter(NotificacaoDB.user_id == pessoa["id"], NotificacaoDB.tipo == "cronometro")
                 .first())
        assert aviso is not None
        assert segredo not in aviso.texto and aviso.card_id is None
    finally:
        db.close()


# ------------------------------------------------- 4. envio automático

def _zerar_ultimo_envio(user_id, valor=None):
    db = SessionLocal()
    try:
        db.query(RelatorioAutomaticoDB).filter(RelatorioAutomaticoDB.user_id == user_id).update({"ultimo_envio": valor})
        db.commit()
    finally:
        db.close()


def _ultimo_envio(user_id):
    db = SessionLocal()
    try:
        return db.query(RelatorioAutomaticoDB).filter(RelatorioAutomaticoDB.user_id == user_id).first().ultimo_envio
    finally:
        db.close()


def _envios_de_hoje(client, token):
    return len(client.get(f"/relatorios/dia/{date.today().isoformat()}", headers=auth(token)).json()["envios"])


# Religar depois da hora não dispara na hora: começa no próximo dia.
def test_religar_automatico_depois_da_hora_nao_dispara_hoje(client, admin_token):
    autor = create_user(client, admin_token, f"religa_{_uid()}")
    gestor = _gestor_com_cargo(client, admin_token, f"religa_g_{_uid()}")
    hoje = date.today()
    client.put(f"/relatorios/dia/{hoje.isoformat()}", json={"conteudo": "Texto do dia"}, headers=auth(autor["token"]))
    cfg = {"ativo": True, "dias": list(range(7)), "hora": "00:00", "para": [gestor["id"]], "sem_texto": "nada"}
    assert client.put("/relatorios/automatico", json=cfg, headers=auth(autor["token"])).status_code == 200
    # Último envio foi ontem; desliga e religa com a mesma hora, que já passou.
    _zerar_ultimo_envio(autor["id"], (hoje - timedelta(days=1)).isoformat())
    assert client.put("/relatorios/automatico", json={**cfg, "ativo": False}, headers=auth(autor["token"])).status_code == 200
    assert client.put("/relatorios/automatico", json=cfg, headers=auth(autor["token"])).status_code == 200
    assert _ultimo_envio(autor["id"]) == hoje.isoformat()
    _processar(datetime.now())
    assert _envios_de_hoje(client, autor["token"]) == 0
    # No dia seguinte sai normalmente.
    amanha = datetime.combine(hoje + timedelta(days=1), datetime.min.time()) + timedelta(hours=1)
    client.put(f"/relatorios/dia/{amanha.date().isoformat()}", json={"conteudo": "Amanhã"}, headers=auth(autor["token"]))
    _processar(amanha)
    r = client.get(f"/relatorios/dia/{amanha.date().isoformat()}", headers=auth(autor["token"])).json()
    assert len(r["envios"]) == 1 and r["envios"][0]["origem"] == "automatico"


# Trocar a hora depois de já ter enviado hoje não manda de novo no mesmo dia.
def test_trocar_a_hora_depois_de_enviar_nao_repete_no_dia(client, admin_token):
    autor = create_user(client, admin_token, f"troca_hora_{_uid()}")
    gestor = _gestor_com_cargo(client, admin_token, f"troca_hora_g_{_uid()}")
    hoje = date.today()
    client.put(f"/relatorios/dia/{hoje.isoformat()}", json={"conteudo": "Primeiro texto"}, headers=auth(autor["token"]))
    cfg = {"ativo": True, "dias": list(range(7)), "hora": "00:00", "para": [gestor["id"]], "sem_texto": "nada"}
    assert client.put("/relatorios/automatico", json=cfg, headers=auth(autor["token"])).status_code == 200
    _zerar_ultimo_envio(autor["id"])
    _processar(datetime.now())
    assert _envios_de_hoje(client, autor["token"]) == 1
    # Muda o texto (senão pular_repetidos esconderia o bug) e a hora para mais tarde.
    client.put(f"/relatorios/dia/{hoje.isoformat()}", json={"conteudo": "Texto mudou"}, headers=auth(autor["token"]))
    assert client.put("/relatorios/automatico", json={**cfg, "hora": "23:59"}, headers=auth(autor["token"])).status_code == 200
    assert _ultimo_envio(autor["id"]) == hoje.isoformat()  # nunca volta a None
    _processar(datetime.combine(hoje, datetime.min.time()) + timedelta(hours=23, minutes=59))
    assert _envios_de_hoje(client, autor["token"]) == 1


# Ligar antes da hora continua enviando hoje, na hora marcada.
def test_ligar_antes_da_hora_envia_hoje(client, admin_token):
    if datetime.now().strftime("%H:%M") >= "23:59":
        pytest.skip("precisa de um horário ainda por vir hoje")
    autor = create_user(client, admin_token, f"liga_antes_{_uid()}")
    gestor = _gestor_com_cargo(client, admin_token, f"liga_antes_g_{_uid()}")
    hoje = date.today()
    client.put(f"/relatorios/dia/{hoje.isoformat()}", json={"conteudo": "Hoje"}, headers=auth(autor["token"]))
    cfg = {"ativo": True, "dias": list(range(7)), "hora": "23:59", "para": [gestor["id"]], "sem_texto": "nada"}
    assert client.put("/relatorios/automatico", json=cfg, headers=auth(autor["token"])).status_code == 200
    assert _ultimo_envio(autor["id"]) is None
    _processar(datetime.combine(hoje, datetime.min.time()) + timedelta(hours=23, minutes=59))
    assert _envios_de_hoje(client, autor["token"]) == 1


# Ligou depois da hora (hoje ficou "pulado") e logo corrigiu para uma hora
# ainda por vir: como nada saiu hoje, o envio sai na hora nova.
def test_corrigir_a_hora_para_mais_tarde_ainda_envia_hoje(client, admin_token):
    if datetime.now().strftime("%H:%M") >= "23:59":
        pytest.skip("precisa de um horário ainda por vir hoje")
    autor = create_user(client, admin_token, f"corrige_hora_{_uid()}")
    gestor = _gestor_com_cargo(client, admin_token, f"corrige_hora_g_{_uid()}")
    hoje = date.today()
    client.put(f"/relatorios/dia/{hoje.isoformat()}", json={"conteudo": "Hoje"}, headers=auth(autor["token"]))
    cfg = {"ativo": True, "dias": list(range(7)), "hora": "00:00", "para": [gestor["id"]], "sem_texto": "nada"}
    assert client.put("/relatorios/automatico", json=cfg, headers=auth(autor["token"])).status_code == 200
    assert _ultimo_envio(autor["id"]) == hoje.isoformat()  # 00:00 já passou: hoje pulado
    assert client.put("/relatorios/automatico", json={**cfg, "hora": "23:59"}, headers=auth(autor["token"])).status_code == 200
    assert _ultimo_envio(autor["id"]) is None
    _processar(datetime.combine(hoje, datetime.min.time()) + timedelta(hours=23, minutes=59))
    assert _envios_de_hoje(client, autor["token"]) == 1


# Observação do cronômetro num card que o gestor não vê não vai no resumo dele.
def test_resumo_automatico_nao_leva_observacao_de_card_escondido(client, admin_token):
    autor = create_user(client, admin_token, f"obs_autor_{_uid()}")
    gestor = create_user(client, admin_token, f"obs_gr_{_uid()}")
    cargo = _create_role(client, admin_token, f"GestaoObs-{_uid()}", permissoes={"acessar_gestao": True},
                         colunas_restritas=True, colunas_visiveis=["col-2"])
    assert _set_user_roles(client, admin_token, gestor["id"], [cargo["id"]]).status_code == 200
    card = _create_card(client, admin_token, "admin", titulo=f"Escondido {_uid()}", status="col-1")
    hoje = date.today()
    inicio = datetime.combine(hoje, datetime.min.time()) + timedelta(minutes=1)
    _registrar(autor["id"], card["id"], inicio, inicio + timedelta(minutes=1), None, "obs sigilosa do card")
    cfg = {"ativo": True, "dias": list(range(7)), "hora": "00:00", "para": [gestor["id"]], "sem_texto": "resumo"}
    assert client.put("/relatorios/automatico", json=cfg, headers=auth(autor["token"])).status_code == 200
    _zerar_ultimo_envio(autor["id"])
    _processar(datetime.now())
    r = client.get(f"/relatorios/recebidos/{autor['id']}/{hoje.isoformat()}", headers=auth(gestor["token"]))
    assert r.status_code == 200, r.text
    assert TITULO_RESTRITO in r.json()["conteudo"] and "obs sigilosa" not in r.json()["conteudo"]


# ------------------------------------------------- 3. agendador

# A volta do agendador não deixa escapar exceção da lista de painéis.
def test_volta_do_agendador_sobrevive_a_falha_na_lista_de_paineis(monkeypatch):
    import notificacoes
    import paineis

    def quebra():
        raise RuntimeError("database is locked")
    monkeypatch.setattr(paineis, "ids_dos_paineis", quebra)
    notificacoes.volta_do_agendador()  # não levanta


# Um painel que falha não pula os outros.
def test_volta_do_agendador_segue_para_o_proximo_painel(monkeypatch):
    import database
    import notificacoes
    import paineis
    import relatorios_envio

    rodados = []
    monkeypatch.setattr(paineis, "ids_dos_paineis", lambda: ["quebrado", "bom"])

    def fabrica(painel_id):
        if painel_id == "quebrado":
            raise RuntimeError("painel sumiu")
        return painel_id
    monkeypatch.setattr(database, "fabrica_do_painel", fabrica)
    monkeypatch.setattr(relatorios_envio, "processar_com_log", lambda f: rodados.append(("relatorios", f)))
    monkeypatch.setattr(notificacoes, "rodar_agendados", lambda f: rodados.append(("resumos", f)))
    notificacoes.volta_do_agendador()
    assert rodados == [("relatorios", "bom"), ("resumos", "bom")]


# O laço continua vivo depois de uma volta que levanta exceção.
def test_laco_do_agendador_continua_depois_de_uma_falha(monkeypatch):
    import notificacoes

    voltas = []

    def volta():
        voltas.append(1)
        if len(voltas) == 1:
            raise RuntimeError("falha na primeira volta")
    monkeypatch.setattr(notificacoes, "volta_do_agendador", volta)
    dormidas = []
    notificacoes.laco_do_agendador(intervalo=60, dormir=dormidas.append, voltas=3)
    assert len(voltas) == 3 and dormidas == [60, 60, 60]


# processar_agendados: um envio agendado que falha (ou cuja linha sumiu no
# meio) não derruba os outros nem o automático do painel.
def test_agendado_que_falha_nao_derruba_os_outros(client, admin_token, monkeypatch):
    import relatorios_envio
    gestor = _gestor_com_cargo(client, admin_token, f"ag_falha_g_{_uid()}")
    quebra, some, bom, auto = (create_user(client, admin_token, f"ag_{n}_{_uid()}") for n in ("quebra", "some", "bom", "auto"))
    hoje = date.today().isoformat()
    futuro = (datetime.now() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
    for p in (quebra, some, bom):
        client.put(f"/relatorios/dia/{hoje}", json={"conteudo": f"Texto de {p['nome']}"}, headers=auth(p["token"]))
        r = client.put(f"/relatorios/dia/{hoje}/agendamento", json={"para": [gestor["id"]], "enviar_em": futuro},
                       headers=auth(p["token"]))
        assert r.status_code == 200, r.text
    client.put(f"/relatorios/dia/{hoje}", json={"conteudo": "Automático"}, headers=auth(auto["token"]))
    cfg = {"ativo": True, "dias": list(range(7)), "hora": "00:00", "para": [gestor["id"]], "sem_texto": "nada"}
    assert client.put("/relatorios/automatico", json=cfg, headers=auth(auto["token"])).status_code == 200
    _zerar_ultimo_envio(auto["id"])

    enviar_de_verdade = relatorios_envio.enviar

    def enviar(db, autor, data, para_ids, conteudo, **kw):
        if autor.id == quebra["id"]:
            raise RuntimeError("falha no envio")
        enviados = enviar_de_verdade(db, autor, data, para_ids, conteudo, **kw)
        if autor.id == some["id"]:
            # A pessoa cancela no meio da passada: a linha some antes de apagar.
            outra = SessionLocal()
            try:
                outra.query(RelatorioAgendamentoDB).filter(RelatorioAgendamentoDB.user_id == some["id"]).delete()
                outra.commit()
            finally:
                outra.close()
        return enviados
    monkeypatch.setattr(relatorios_envio, "enviar", enviar)
    _processar(datetime.now() + timedelta(hours=3))

    def dia(p):
        return client.get(f"/relatorios/dia/{hoje}", headers=auth(p["token"])).json()
    assert dia(quebra)["agendamento"]["status"] == "pendente" and dia(quebra)["envios"] == []  # tenta de novo depois
    assert len(dia(some)["envios"]) == 1 and dia(some)["agendamento"] is None
    assert len(dia(bom)["envios"]) == 1 and dia(bom)["agendamento"] is None
    assert [e["origem"] for e in dia(auto)["envios"]] == ["automatico"]
