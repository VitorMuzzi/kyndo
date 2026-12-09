"""Seções das etapas: títulos que agrupam as etapas do card. Ficam em
`secoes` e cada etapa aponta pra sua com `secao`. Só quem gerencia etapas mexe;
não contam como etapa; entram na auditoria (com desfazer), na transferência e
na fusão."""
from tests.conftest import auth, create_user
from tests.test_card_merge import _merge
from tests.test_paineis import _no, _painel_da
from tests.test_reversao import _create_card, _desfazer, _get_card, _logs, _put, _ultimo
from tests.test_transferencia import _cards_do, _enviar
from tests.test_usuarios import _cargo_para

SECOES = [{"id": "sec-a", "titulo": "Instalação"}, {"id": "sec-b", "titulo": "Câmeras"}]


def _etapa(iid, texto, secao=None, **extra):
    e = {"id": iid, "texto": texto, "concluido": False, "subetapas": [], **extra}
    if secao:
        e["secao"] = secao
    return e


def _card_com_secoes(client, token):
    return _create_card(client, token, secoes=SECOES, checklist=[
        _etapa("e-1", "Solta"), _etapa("e-2", "Cabos", "sec-a"), _etapa("e-3", "DVR", "sec-b"),
    ])


def test_cria_e_le_card_com_secoes(client, admin_token):
    card = _card_com_secoes(client, admin_token)
    lido = _get_card(client, admin_token, card["id"])
    assert lido["secoes"] == SECOES
    assert [e.get("secao") for e in lido["checklist"]] == [None, "sec-a", "sec-b"]


def test_card_antigo_sem_secoes_vem_com_lista_vazia(client, admin_token):
    card = _create_card(client, admin_token, checklist=[_etapa("e-1", "Uma")])
    assert _get_card(client, admin_token, card["id"])["secoes"] == []


def test_secoes_sao_limpas_no_servidor(client, admin_token):
    card = _create_card(client, admin_token, checklist=[_etapa("e-1", "Uma")])
    _put(client, admin_token, card["id"], secoes=[
        {"id": "sec-ok", "titulo": "  Válida  ", "extra": "some"},
        {"id": "sec-ok", "titulo": "Repetida"},          # id repetido
        {"id": "../fora", "titulo": "Id perigoso"},      # id inválido
        {"id": "sec-vazia", "titulo": "   "},            # sem título
    ], checklist=[_etapa("e-1", "Uma", "sec-ok"), _etapa("e-2", "Outra", "sec-nao-existe")])
    lido = _get_card(client, admin_token, card["id"])
    assert lido["secoes"] == [{"id": "sec-ok", "titulo": "Válida"}]
    # seção que não existe no card não fica gravada na etapa
    assert [e.get("secao") for e in lido["checklist"]] == ["sec-ok", None]


def test_payload_sem_secoes_nao_apaga_as_gravadas(client, admin_token):
    card = _card_com_secoes(client, admin_token)
    _put(client, admin_token, card["id"], titulo="Outro título")  # _put não manda `secoes`
    lido = _get_card(client, admin_token, card["id"])
    assert lido["secoes"] == SECOES and lido["checklist"][1]["secao"] == "sec-a"


def test_secoes_nao_viram_itens_do_checklist(client, admin_token):
    card = _create_card(client, admin_token, secoes=SECOES, checklist=[
        _etapa("e-1", "Feita", "sec-a", concluido=True), _etapa("e-2", "Aberta", "sec-b"),
    ])
    lido = _get_card(client, admin_token, card["id"])
    assert len(lido["checklist"]) == 2  # as seções não viram itens do checklist


def test_sem_gerenciar_etapas_nao_mexe_nas_secoes(client, admin_token):
    pessoa = _cargo_para(client, admin_token, create_user(client, admin_token, "so_conclui_secoes"),
                         "Só conclui (seções)", {"concluir_etapas": True, "editar_card": True})
    card = _card_com_secoes(client, admin_token)
    atual = _get_card(client, pessoa["token"], card["id"])
    checklist = [dict(e) for e in atual["checklist"]]
    checklist[1]["concluido"] = True       # pode: concluir
    checklist[1]["secao"] = "sec-b"        # não pode: trocar de seção
    _put(client, pessoa["token"], card["id"], secoes=[{"id": "sec-z", "titulo": "Invasora"}], checklist=checklist)
    lido = _get_card(client, admin_token, card["id"])
    assert lido["secoes"] == SECOES
    assert lido["checklist"][1]["secao"] == "sec-a" and lido["checklist"][1]["concluido"] is True


def test_sem_gerenciar_etapas_card_novo_nasce_sem_secoes(client, admin_token):
    comum = create_user(client, admin_token, "cria_sem_secoes")
    r = client.post("/cards", json={"titulo": "Do comum", "status": "col-1", "autor": "x", "secoes": SECOES},
                    headers=auth(comum["token"]))
    assert r.status_code == 200, r.text
    assert r.json()["secoes"] == []


def test_auditoria_registra_e_desfaz_mudancas_de_secao(client, admin_token):
    card = _card_com_secoes(client, admin_token)
    atual = _get_card(client, admin_token, card["id"])
    checklist = [dict(e) for e in atual["checklist"]]
    checklist[1]["secao"] = "sec-c"  # Cabos vai pra seção nova
    _put(client, admin_token, card["id"], checklist=checklist, secoes=[
        {"id": "sec-a", "titulo": "Instalação elétrica"},   # renomeada
        {"id": "sec-c", "titulo": "Entrega"},               # nova
    ])                                                       # sec-b removida
    log = _ultimo(client, admin_token, "secoes_alteradas", card["id"])
    for trecho in ('criou a seção "Entrega"', 'removeu a seção "Câmeras"',
                   'renomeou a seção "Instalação" para "Instalação elétrica"', "1 etapa mudou de seção"):
        assert trecho in log["detalhe"]
    lido = _get_card(client, admin_token, card["id"])
    assert [e.get("secao") for e in lido["checklist"]] == [None, "sec-c", None]  # DVR ficou sem seção

    assert _desfazer(client, admin_token, log["id"]).status_code == 200
    volta = _get_card(client, admin_token, card["id"])
    assert volta["secoes"] == SECOES
    assert [e.get("secao") for e in volta["checklist"]] == [None, "sec-a", "sec-b"]


def test_desfazer_secoes_bloqueia_se_mudaram_depois(client, admin_token):
    card = _card_com_secoes(client, admin_token)
    _put(client, admin_token, card["id"], secoes=[{"id": "sec-a", "titulo": "Primeira mudança"}, SECOES[1]])
    primeira = _ultimo(client, admin_token, "secoes_alteradas", card["id"])
    _put(client, admin_token, card["id"], secoes=[{"id": "sec-a", "titulo": "Segunda mudança"}, SECOES[1]])
    assert _desfazer(client, admin_token, primeira["id"]).status_code == 409


def test_organizar_secoes_nao_acende_o_nao_visto(client, admin_token, maria):
    card = _card_com_secoes(client, admin_token)
    client.post(f"/cards/{card['id']}/seen", headers=auth(admin_token))
    _put(client, admin_token, card["id"], secoes=[SECOES[1], SECOES[0]])  # só reordena as seções
    assert "reordenou as seções" in _ultimo(client, admin_token, "secoes_alteradas", card["id"])["detalhe"]
    assert _get_card(client, admin_token, card["id"])["alteracoes_nao_vistas"] == 0


def test_salvar_sem_mudar_secoes_nao_gera_log(client, admin_token):
    card = _card_com_secoes(client, admin_token)
    _put(client, admin_token, card["id"], secoes=SECOES)
    assert _logs(client, admin_token, card["id"], "secoes_alteradas") == []


def test_clonar_leva_as_secoes(client, admin_token):
    pid = _painel_da(client, admin_token, "Destino com seções")
    card = _card_com_secoes(client, admin_token)
    r = _enviar(client, auth(admin_token), card["id"], pid, "clonar")
    assert r.status_code == 200, r.text
    novo = next(c for c in _cards_do(client, pid, admin_token) if c["id"] == r.json()["card_id"])
    assert novo["secoes"] == SECOES
    assert [e.get("secao") for e in novo["checklist"]] == [None, "sec-a", "sec-b"]
    assert client.get("/cards", headers=_no(pid, admin_token)).status_code == 200


def test_fundir_junta_as_secoes_sem_colidir_ids(client, admin_token):
    destino = _card_com_secoes(client, admin_token)
    origem = _create_card(client, admin_token, secoes=[{"id": "sec-a", "titulo": "Da origem"}],
                          checklist=[_etapa("o-1", "Etapa da origem", "sec-a")])
    r = _merge(client, admin_token, origem["id"], destino["id"])
    assert r.status_code == 200, r.text
    lido = _get_card(client, admin_token, destino["id"])
    assert [s["titulo"] for s in lido["secoes"]] == ["Instalação", "Câmeras", "Da origem"]
    nova = lido["secoes"][2]
    assert nova["id"] != "sec-a"  # colidia com a do destino: ganhou outro id
    etapa_origem = next(e for e in lido["checklist"] if e["texto"] == "Etapa da origem")
    assert etapa_origem["secao"] == nova["id"]
    # a etapa do destino continua na seção original
    assert next(e for e in lido["checklist"] if e["texto"] == "Cabos")["secao"] == "sec-a"

    # desfazer a fusão devolve as seções do destino como eram
    log = _ultimo(client, admin_token, "card_fundido", destino["id"])
    assert _desfazer(client, admin_token, log["id"]).status_code == 200
    assert _get_card(client, admin_token, destino["id"])["secoes"] == SECOES
