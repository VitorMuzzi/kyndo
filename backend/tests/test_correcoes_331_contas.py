"""Correções da revisão de segurança (v3.3.1), parte de contas: corpo chunked
sem teto, senha temporária trocando a senha de outra pessoa, nome repetido
com outras maiúsculas (ou de alguém na lixeira de outro painel), responsável
de etapa no renomear e cargo com nome repetido."""
import json
import uuid
from datetime import datetime

from tests.conftest import auth, cargo_base, create_user, login
from tests.test_column_visibility import _create_role
from tests.test_paineis import _no, _painel_da
from tests.test_reversao import _desfazer, _get_card, _put, _ultimo

MB = 1024 * 1024


def _uid():
    return uuid.uuid4().hex[:6]


def _em_pedacos(total, bloco=MB):
    """Corpo em pedaços: o httpx manda como Transfer-Encoding: chunked, sem Content-Length."""
    while total > 0:
        n = min(bloco, total)
        yield b"a" * n
        total -= n


# ------------------------------------------------------------------ corpo sem Content-Length

# Sem token: o /login com 21 MB chunked era lido inteiro (respondia 422);
# agora a leitura para no teto e a resposta é 413, como com Content-Length.
def test_corpo_chunked_acima_do_teto_da_413(client):
    r = client.post("/login", content=_em_pedacos(21 * MB), headers={"Content-Type": "application/json"})
    assert "content-length" not in r.request.headers  # o teste só vale se o corpo foi mesmo chunked
    assert r.status_code == 413, r.text[:200]
    assert r.json()["detail"] == "Requisição grande demais."
    assert r.headers.get("x-content-type-options") == "nosniff"  # passa pelos cabeçalhos de segurança
    # Com Content-Length continua recusando antes de ler.
    r = client.post("/login", content=b"a" * (21 * MB), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


# Upload multipart chunked sem token: antes o arquivo inteiro ia pro disco
# antes do 401. O teto do anexo (25 MB) também vale pro corpo chunked.
def test_upload_chunked_acima_do_teto_da_413_sem_gravar(client):
    inicio = (b'--xx\r\nContent-Disposition: form-data; name="file"; filename="a.bin"\r\n'
              b"Content-Type: application/octet-stream\r\n\r\n")

    def multipart():
        yield inicio
        yield from _em_pedacos(26 * MB)
        yield b"\r\n--xx--\r\n"

    r = client.post("/cards/qualquer/attachments", content=multipart(),
                    headers={"Content-Type": "multipart/form-data; boundary=xx"})
    assert r.status_code == 413, r.text[:200]


# Corpo chunked dentro do teto continua funcionando normalmente.
def test_corpo_chunked_pequeno_continua_valendo(client, admin_token):
    corpo = json.dumps({"nome": "admin", "senha": "admin"}).encode()
    r = client.post("/login", content=(corpo[i:i + 5] for i in range(0, len(corpo), 5)),
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 200, r.text
    # Upload legítimo (chunked, 1 MB) num card: passa pelo limite e grava.
    card = client.post("/cards", json={"titulo": "anexo chunked", "status": "col-1", "autor": "admin"},
                       headers=auth(admin_token)).json()
    inicio = (b'--xx\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n'
              b"Content-Type: text/plain\r\n\r\n")

    def multipart():
        yield inicio
        yield from _em_pedacos(MB, bloco=64 * 1024)
        yield b"\r\n--xx--\r\n"

    r = client.post(f"/cards/{card['id']}/attachments", content=multipart(),
                    headers={**auth(admin_token), "Content-Type": "multipart/form-data; boundary=xx"})
    assert r.status_code == 200, r.text


# ------------------------------------------------------------------ senha temporária

# Com senha temporária só se troca a PRÓPRIA senha: quem conhece a temporária
# (quem a definiu) não usa o trocar_senha_outros da pessoa antes da troca.
def test_senha_temporaria_nao_troca_senha_de_outra_pessoa(client, admin_token):
    cargo = _create_role(client, admin_token, f"TrocaSenha-{_uid()}", permissoes={"trocar_senha_outros": True})
    nome = f"temp_{_uid()}"
    r = client.post("/users", json={"nome": nome, "senha": "senha123", "role_ids": [cargo["id"], *cargo_base(client, admin_token)]},
                    headers=auth(admin_token))
    assert r.status_code == 200, r.text
    vitima = create_user(client, admin_token, f"alvo_temp_{_uid()}")
    temp = login(client, nome, "senha123")

    r = client.put(f"/users/{vitima['id']}/password", json={"nova_senha": "tomada123"}, headers=auth(temp["token"]))
    assert r.status_code == 403
    assert "senha temporária" in r.json()["detail"]
    login(client, vitima["nome"], "senha123")  # a senha da vítima não mudou

    # A própria continua liberada; depois da troca, a permissão volta a valer.
    r = client.put(f"/users/{temp['id']}/password", json={"nova_senha": "minha1234"}, headers=auth(temp["token"]))
    assert r.status_code == 200, r.text
    token = login(client, nome, "minha1234")["token"]
    r = client.put(f"/users/{vitima['id']}/password", json={"nova_senha": "definida123"}, headers=auth(token))
    assert r.status_code == 200, r.text


# ------------------------------------------------------------------ renomear

def _renomear(client, headers, user_id, nome):
    return client.put(f"/users/{user_id}", json={"nome": nome}, headers=headers)


# No próprio painel a pessoa é Superadmin e pode se renomear, mas não pra
# "Admin" (existe "admin") nem pro nome de um colega com outras maiúsculas.
def test_nao_se_renomeia_para_nome_existente_com_outras_maiusculas(client, admin_token, maria):
    u = create_user(client, admin_token, f"imitador_{_uid()}")
    pid = _painel_da(client, u["token"], f"Painel {_uid()}")
    for nome in ("Admin", "  ADMIN  ", maria["nome"].upper(), f" {maria['nome'].capitalize()}"):
        r = _renomear(client, _no(pid, u["token"]), u["id"], nome)
        assert r.status_code == 400, (nome, r.text)
        assert "Já existe" in r.json()["detail"]
    # Trocar só as maiúsculas do próprio nome continua valendo.
    r = _renomear(client, _no(pid, u["token"]), u["id"], u["nome"].upper())
    assert r.status_code == 200, r.text
    assert r.json()["nome"] == u["nome"].upper()


# A mesma regra vale pra quem renomeia outra pessoa e pra conta nova da administração do site.
def test_renomear_outra_pessoa_e_conta_nova_sem_diferenciar_maiusculas(client, admin_token, maria):
    u = create_user(client, admin_token, f"renomeada_{_uid()}")
    assert _renomear(client, auth(admin_token), u["id"], maria["nome"].upper()).status_code == 400
    r = client.post("/site/contas", json={"nome": maria["nome"].upper(), "senha": "senha1234"},
                    headers={**auth(admin_token), "X-Painel": ""})
    assert r.status_code == 400 and "Já existe" in r.json()["detail"]


# Nome de usuário na lixeira de OUTRO painel (conta apagada de antes da 3.0)
# não pode ser pego: quem pegasse herdaria a autoria dele lá.
def test_nome_na_lixeira_de_outro_painel_nao_pode_ser_usado(client, admin_token):
    from database import sessao_painel
    from models import LixeiraDB
    dono = create_user(client, admin_token, f"dono_lix_{_uid()}")
    pid = _painel_da(client, dono["token"], f"Painel {_uid()}")
    fantasma = f"Fantasma_{_uid()}"
    db = sessao_painel(pid)
    try:
        db.add(LixeiraDB(id=str(uuid.uuid4()), tipo="usuario", alvo_id=str(uuid.uuid4()), titulo=fantasma,
                         dados={"usuario": {"id": "x", "nome": fantasma}}, excluido_por="admin",
                         excluido_em=datetime.now().isoformat()))
        db.commit()
    finally:
        db.close()

    u = create_user(client, admin_token, f"quer_nome_{_uid()}")
    r = _renomear(client, auth(admin_token), u["id"], fantasma.lower())  # no painel principal, pelo admin
    assert r.status_code == 400 and "lixeira" in r.json()["detail"]
    r = client.post("/site/contas", json={"nome": fantasma.upper(), "senha": "senha1234"},
                    headers={**auth(admin_token), "X-Painel": ""})
    assert r.status_code == 400 and "lixeira" in r.json()["detail"]
    # No próprio painel de quem quer o nome (onde é Superadmin) também não.
    pid2 = _painel_da(client, u["token"], f"Painel {_uid()}")
    r = _renomear(client, _no(pid2, u["token"]), u["id"], fantasma)
    assert r.status_code == 400 and "lixeira" in r.json()["detail"]


# A própria pessoa tirada de um painel (fica na lixeira de lá com o nome) não
# é barrada pelo próprio registro.
def test_proprio_registro_na_lixeira_nao_barra(client, admin_token):
    dono = create_user(client, admin_token, f"dono_{_uid()}")
    membro = create_user(client, admin_token, f"saiu_{_uid()}")
    pid = _painel_da(client, dono["token"], f"Painel {_uid()}")
    usuario = next(r["id"] for r in client.get("/roles", headers=_no(pid, dono["token"])).json() if r["nome"] == "Usuário")
    assert client.post("/membros", json={"user_id": membro["id"], "role_ids": [usuario]},
                       headers=_no(pid, dono["token"])).status_code == 200
    assert client.delete(f"/users/{membro['id']}", headers=_no(pid, dono["token"])).status_code == 200
    r = _renomear(client, auth(admin_token), membro["id"], membro["nome"].upper())
    assert r.status_code == 200, r.text


# O responsável (singular) da etapa e da sub-etapa troca junto no renomear,
# e o histórico da troca de responsável continua desfazível.
def test_renomear_troca_responsavel_da_etapa_e_da_subetapa(client, admin_token):
    from database import sessao_principal
    from models import AuditLogDB
    u = create_user(client, admin_token, f"resp_{_uid()}")
    checklist = [{"id": "e1", "texto": "Etapa", "concluido": False, "responsavel": u["nome"],
                  "subetapas": [{"id": "s1", "texto": "Sub", "concluido": False, "responsavel": u["nome"]}]},
                 {"id": "e2", "texto": "Outra", "concluido": False, "subetapas": []}]
    r = client.post("/cards", json={"titulo": "Etapas com responsável", "status": "col-1", "autor": "admin",
                                    "checklist": checklist}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    card_id = r.json()["id"]
    # troca de responsável registrada no histórico (pra conferir o desfazer depois)
    card = _get_card(client, admin_token, card_id)
    card["checklist"][1]["responsavel"] = u["nome"]
    _put(client, admin_token, card_id, checklist=card["checklist"])
    log_id = _ultimo(client, admin_token, "etapa_responsavel_alterado", card_id)["id"]

    novo = f"resp_novo_{_uid()}"
    assert _renomear(client, auth(admin_token), u["id"], novo).status_code == 200

    card = _get_card(client, admin_token, card_id)
    e1, e2 = card["checklist"]
    assert e1["responsavel"] == novo and e1["subetapas"][0]["responsavel"] == novo
    assert e2["responsavel"] == novo
    db = sessao_principal()
    try:
        log = db.query(AuditLogDB).filter(AuditLogDB.id == log_id).first()
        assert log.valor_novo == novo and log.reversao["depois"] == novo
    finally:
        db.close()
    r = _desfazer(client, admin_token, log_id)
    assert r.status_code == 200, r.text
    assert not _get_card(client, admin_token, card_id)["checklist"][1].get("responsavel")


# ------------------------------------------------------------------ cargos

# Nome repetido (com ou sem as mesmas maiúsculas) era IntegrityError → 500.
def test_cargo_com_nome_repetido_ou_vazio_da_400(client, admin_token):
    def criar(**campos):
        return client.post("/roles", json={"nome": "x", "cor": "#123456", "permissoes": {}, **campos}, headers=auth(admin_token))

    for nome in ("Admin", "admin", "  ADMIN ", "", "   ", "x" * 51):
        r = criar(nome=nome)
        assert r.status_code == 400, (nome, r.text)
    assert criar(nome=f"Cor ruim {_uid()}", cor="red").status_code == 400
    assert criar(nome=f"Cor ruim {_uid()}", cor="#12345g").status_code == 400

    cargo = _create_role(client, admin_token, f"  Renomeável {_uid()}  ")
    assert cargo["nome"] == cargo["nome"].strip()
    r = client.put(f"/roles/{cargo['id']}", json={"nome": "usuário"}, headers=auth(admin_token))
    assert r.status_code == 400 and "Já existe" in r.json()["detail"]
    r = client.put(f"/roles/{cargo['id']}", json={"nome": " "}, headers=auth(admin_token))
    assert r.status_code == 400
    # o próprio nome (mesmo com outras maiúsculas) e cor #rgb continuam valendo
    r = client.put(f"/roles/{cargo['id']}", json={"nome": cargo["nome"].upper(), "cor": "#abc"}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert r.json()["nome"] == cargo["nome"].upper() and r.json()["cor"] == "#abc"


# ------------------------------------------------------------------ revisão final

# Trava da conta inteira (30 erros de vários IPs de fora) não vale para a
# rede interna: um atacante não tranca o admin para quem está no escritório.
# Um IP novo de fora continua barrado, e a trava por IP vale para todos.
def test_trava_total_nao_barra_a_rede_interna(client, admin_token):
    import security
    alvo = create_user(client, admin_token, f"trava_rede_{_uid()}")
    for i in range(30):
        client.post("/login", json={"nome": alvo["nome"], "senha": "errada"}, headers={"CF-Connecting-IP": f"203.0.113.{i}"})
    r = client.post("/login", json={"nome": alvo["nome"], "senha": "senha123"}, headers={"CF-Connecting-IP": "198.51.100.77"})
    assert r.status_code == 429
    r = client.post("/login", json={"nome": alvo["nome"], "senha": "senha123"}, headers={"CF-Connecting-IP": "192.168.0.15"})
    assert r.status_code == 200, r.text
    assert security._ip_da_rede_interna("10.1.2.3") and security._ip_da_rede_interna("172.20.0.1")
    assert not security._ip_da_rede_interna("172.32.0.1") and not security._ip_da_rede_interna("203.0.113.5")
    assert not security._ip_da_rede_interna("127.0.0.1") and not security._ip_da_rede_interna("lixo")


# Erros antigos (nomes inventados) saem dos dicionários da trava.
def test_trava_de_login_faz_faxina(monkeypatch):
    import security
    velho = 1000.0
    security._falhas_conta[("nome_inventado", "203.0.113.1")] = [velho]
    security._falhas_total["nome_inventado"] = [velho]
    monkeypatch.setattr(security.time, "time", lambda: velho + security._JANELA_CONTA + 1)
    security.registrar_falha_conta("outro_nome", "203.0.113.2")
    assert ("nome_inventado", "203.0.113.1") not in security._falhas_conta
    assert "nome_inventado" not in security._falhas_total
    assert security._falhas_total["outro_nome"]


# O desfazer pela auditoria segue a regra de quem pode mexer na conta de
# outra pessoa: um Superadmin de painel novo não volta o nome de outra pessoa
# (que vale em todos os painéis dela); a própria pessoa pode.
def test_desfazer_renomeacao_segue_a_regra_da_conta(client, admin_token):
    pessoa = create_user(client, admin_token, f"pessoa_desfaz_{_uid()}")
    colega = create_user(client, admin_token, f"colega_desfaz_{_uid()}")
    pid = _painel_da(client, pessoa["token"], f"Painel desfaz {_uid()}")
    r = client.post("/membros", json={"user_id": colega["id"], "role_ids": ["role-superadmin"]},
                    headers=_no(pid, pessoa["token"]))
    assert r.status_code == 200, r.text
    novo = f"pessoa_nova_{_uid()}"
    r = client.put(f"/users/{pessoa['id']}", json={"nome": novo}, headers=_no(pid, pessoa["token"]))
    assert r.status_code == 200, r.text
    logs = client.get("/audit-log", headers=_no(pid, colega["token"])).json()
    log_id = next(l["id"] for l in logs if l["acao"] == "usuario_renomeado")
    r = client.post(f"/audit-log/{log_id}/desfazer", headers=_no(pid, colega["token"]))
    assert r.status_code == 409 and "administração do site" in r.json()["detail"], r.text
    r = client.post(f"/audit-log/{log_id}/desfazer", headers=_no(pid, pessoa["token"]))
    assert r.status_code == 200, r.text


# Dados antigos com nomes que só diferem nas maiúsculas: salvar sem mudar o
# nome (o front manda nome e cor em todo PUT) não pode dar erro.
def test_nome_repetido_antigo_nao_trava_quem_salva_sem_mudar(client, admin_token):
    from database import sessao_principal
    from models import RoleDB, UserDB
    a = _create_role(client, admin_token, f"Dev{_uid()}")
    b = create_user(client, admin_token, f"Ana{_uid()}")
    b2 = create_user(client, admin_token, f"outra_{_uid()}")
    db = sessao_principal()
    try:  # cria os repetidos direto no banco, como num painel antigo
        db.add(RoleDB(id=f"role-{_uid()}", nome=a["nome"].lower(), cor="red", permissoes={}))
        db.query(UserDB).filter(UserDB.id == b2["id"]).update({"nome": b["nome"].lower()})
        db.query(RoleDB).filter(RoleDB.id == a["id"]).update({"cor": "red"})
        db.commit()
    finally:
        db.close()
    r = client.put(f"/roles/{a['id']}", json={"nome": a["nome"], "cor": "red", "permissoes": {"criar_card": True}},
                   headers=auth(admin_token))
    assert r.status_code == 200, r.text
    r = client.put(f"/users/{b['id']}", json={"nome": b["nome"]}, headers=auth(admin_token))
    assert r.status_code == 200 and r.json()["msg"] == "sem alteração", r.text
