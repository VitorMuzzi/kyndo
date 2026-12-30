"""Vários painéis (3.0): cada painel é isolado, conta é do sistema inteiro,
membros entram/saem por painel e o banco antigo vira o painel principal."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import uuid

from tests.conftest import auth, create_user, login

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _no(painel_id, token):
    """Cabeçalhos pra chamar a API dentro de outro painel."""
    return {**auth(token), "X-Painel": painel_id}


def _cargo(client, painel_id, token, nome):
    return next(r["id"] for r in client.get("/roles", headers=_no(painel_id, token)).json() if r["nome"] == nome)


def _painel_da(client, token, nome="Painel da Bia"):
    r = client.post("/paineis", json={"nome": nome, "cor": "#3366ff"}, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_criar_painel_dono_e_isolamento(client, admin_token):
    bia = create_user(client, admin_token, "bia_painel")
    pid = _painel_da(client, bia["token"])
    # quem cria é dona e Superadmin do painel novo
    meus = client.get("/paineis", headers=auth(bia["token"])).json()
    meu = next(p for p in meus if p["id"] == pid)
    # prefixo: PAI, ou PAI2, PAI3... se outro teste já criou um "Painel ..." antes
    assert meu["prefixo"].startswith("PAI")
    assert {**meu, "prefixo": None} == {"id": pid, "nome": "Painel da Bia", "cor": "#3366ff", "prefixo": None, "dono": True}
    perms = client.get("/me/permissions", headers=_no(pid, bia["token"])).json()
    assert perms["painel"]["sou_superadmin"] is True and "gerenciar_cargos" in perms["permissions"]
    # painel novo já vem com as colunas e os cargos padrão, e só ela de membro
    assert len(client.get("/columns", headers=_no(pid, bia["token"])).json()) == 4
    assert [u["nome"] for u in client.get("/users", headers=_no(pid, bia["token"])).json()] == ["bia_painel"]

    # card criado lá não aparece no principal, e vice-versa
    card = client.post("/cards", json={"titulo": "Só no painel da Bia", "descricao": "", "status": "col-2", "prioridade": "Normal",
                                       "autor": "bia_painel", "checklist": [], "comentarios": [], "responsaveis": []},
                       headers=_no(pid, bia["token"])).json()
    assert any(c["id"] == card["id"] for c in client.get("/cards", headers=_no(pid, bia["token"])).json())
    assert not any(c["id"] == card["id"] for c in client.get("/cards", headers=auth(admin_token)).json())

    # o admin do site não é membro: não entra no painel dela
    assert client.get("/cards", headers=_no(pid, admin_token)).status_code == 403


def test_cabecalho_do_painel_obrigatorio(client, admin_token):
    sem = {"Authorization": f"Bearer {admin_token}", "X-Painel": ""}
    assert client.get("/cards", headers=sem).status_code == 400
    assert client.get("/cards", headers=_no("nao-existe", admin_token)).status_code == 404
    assert client.get("/cards", headers=_no("../../etc", admin_token)).status_code == 400


def test_adicionar_e_tirar_membro(client, admin_token):
    caio = create_user(client, admin_token, "caio_painel")
    duda = create_user(client, admin_token, "duda_painel")
    pid = _painel_da(client, caio["token"], "Painel do Caio")
    # só acha pelo nome inteiro (sem ligar pra maiúsculas): pedaço do nome não lista ninguém
    assert client.get("/membros/procurar?q=duda_p", headers=_no(pid, caio["token"])).json() == []
    assert client.get("/membros/procurar?q=ad", headers=_no(pid, caio["token"])).json() == []
    achados = client.get("/membros/procurar?q=DUDA_PAINEL", headers=_no(pid, caio["token"])).json()
    assert achados == [{"id": duda["id"], "nome": "duda_painel"}]
    # sem cargo não entra
    assert client.post("/membros", json={"user_id": duda["id"], "role_ids": []}, headers=_no(pid, caio["token"])).status_code == 400
    usuario = _cargo(client, pid, caio["token"], "Usuário")
    r = client.post("/membros", json={"user_id": duda["id"], "role_ids": [usuario]}, headers=_no(pid, caio["token"]))
    assert r.status_code == 200, r.text
    assert any(p["id"] == pid for p in client.get("/paineis", headers=auth(duda["token"])).json())
    assert {u["nome"] for u in client.get("/users", headers=_no(pid, caio["token"])).json()} == {"caio_painel", "duda_painel"}
    # a lista de membros de um painel não vaza pro outro
    assert "caio_painel" in {u["nome"] for u in client.get("/users", headers=auth(admin_token)).json()}
    assert "admin" not in {u["nome"] for u in client.get("/users", headers=_no(pid, caio["token"])).json()}

    # tirar do painel não apaga a conta; o dono não pode ser tirado
    assert client.delete(f"/users/{caio['id']}", headers=_no(pid, caio["token"])).status_code == 400
    assert client.delete(f"/users/{duda['id']}", headers=_no(pid, caio["token"])).status_code == 200
    assert client.get("/cards", headers=_no(pid, duda["token"])).status_code == 403
    assert client.get("/cards", headers=auth(duda["token"])).status_code == 200  # continua no principal


def test_conta_de_quem_esta_em_outros_paineis_so_pelo_admin_do_site(client, admin_token):
    eva = create_user(client, admin_token, "eva_painel")
    fred = create_user(client, admin_token, "fred_painel")
    pid = _painel_da(client, eva["token"], "Painel da Eva")
    client.post("/membros", json={"user_id": fred["id"], "role_ids": [_cargo(client, pid, eva["token"], "Usuário")]},
                headers=_no(pid, eva["token"]))
    # Fred também está no principal: a dona do painel novo não mexe na conta dele
    for url, corpo in [(f"/users/{fred['id']}/password", {"nova_senha": "outrasenha1"}),
                       (f"/users/{fred['id']}", {"nome": "fred_hackeado"}),
                       (f"/users/{fred['id']}/email", {"email": "eva@exemplo.com"})]:
        r = client.put(url, json=corpo, headers=_no(pid, eva["token"]))
        assert r.status_code == 403, (url, r.text)
        assert "administração do site" in r.json()["detail"]
    # nem de quem só está num painel criado por alguém: quem cria painel vira
    # Superadmin dele, e isso não pode dar poder sobre a conta de ninguém
    pid_admin = _painel_da(client, admin_token, "Painel do admin com a Eva")
    r = client.post("/users", json={"nome": "gil_so_daqui", "senha": "senha123", "role_ids": [_cargo(client, pid_admin, admin_token, "Usuário")]},
                    headers=_no(pid_admin, admin_token))
    assert r.status_code == 200, r.text
    client.post("/membros", json={"user_id": eva["id"], "role_ids": [_cargo(client, pid_admin, admin_token, "Admin")]},
                headers=_no(pid_admin, admin_token))
    gil = next(u for u in client.get("/users", headers=_no(pid_admin, eva["token"])).json() if u["nome"] == "gil_so_daqui")
    assert client.put(f"/users/{gil['id']}/password", json={"nova_senha": "senha456"}, headers=_no(pid_admin, eva["token"])).status_code == 403
    # e o admin do site pode mexer na de quem está em vários (pelo painel em que os dois estão)
    assert client.put(f"/users/{fred['id']}/password", json={"nova_senha": "senha789"}, headers=auth(admin_token)).status_code == 200


# A conta nasce sem painel na administração do site. Quem cria um painel não
# pode trazer essa conta e tomar ela pela senha, pelo nome ou pelo e-mail.
def test_conta_sem_painel_nao_e_tomada_por_quem_cria_painel(client, admin_token):
    r = client.post("/site/contas", json={"nome": "conta_nova_vitima", "senha": "senha123"}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    vitima_id = r.json()["id"]
    atacante = create_user(client, admin_token, "atacante_painel")
    pid = _painel_da(client, atacante["token"], "Painel do atacante")
    achada = client.get("/membros/procurar", params={"q": "conta_nova_vitima"}, headers=_no(pid, atacante["token"])).json()
    assert [c["id"] for c in achada] == [vitima_id]
    r = client.post("/membros", json={"user_id": vitima_id, "role_ids": [_cargo(client, pid, atacante["token"], "Usuário")]},
                    headers=_no(pid, atacante["token"]))
    assert r.status_code == 200, r.text
    for url, corpo in [(f"/users/{vitima_id}/password", {"nova_senha": "tomada123"}),
                       (f"/users/{vitima_id}", {"nome": "vitima_renomeada"}),
                       (f"/users/{vitima_id}/email", {"email": "atacante@exemplo.com"})]:
        r = client.put(url, json=corpo, headers=_no(pid, atacante["token"]))
        assert r.status_code == 403, (url, r.text)
    assert client.post("/login", json={"nome": "conta_nova_vitima", "senha": "tomada123"}).status_code == 401


def test_so_admin_do_site_cria_conta(client, admin_token):
    # qualquer conta cria painel e vira Superadmin dele, mas isso não dá o
    # poder de cadastrar gente nova no site
    nina = create_user(client, admin_token, "nina_painel")
    pid = _painel_da(client, nina["token"], "Painel da Nina")
    r = client.post("/users", json={"nome": "intruso_da_nina", "senha": "senha123",
                                    "role_ids": [_cargo(client, pid, nina["token"], "Usuário")]}, headers=_no(pid, nina["token"]))
    assert r.status_code == 403 and "administração do site" in r.json()["detail"]
    assert client.post("/login", json={"nome": "intruso_da_nina", "senha": "senha123"}).status_code == 401
    # nem pelo painel principal, mesmo com cargo que gerencia usuários
    client.put(f"/users/{nina['id']}/roles", json={"role_ids": [_cargo(client, "principal", admin_token, "Admin")]},
               headers=auth(admin_token))
    r = client.post("/users", json={"nome": "intruso_da_nina", "senha": "senha123",
                                    "role_ids": [_cargo(client, "principal", admin_token, "Usuário")]}, headers=auth(nina["token"]))
    assert r.status_code == 403


def test_renomear_vale_em_todos_os_paineis(client, admin_token):
    hugo = create_user(client, admin_token, "hugo_painel")
    pid = _painel_da(client, hugo["token"], "Painel do Hugo")
    card = client.post("/cards", json={"titulo": "Card do Hugo", "descricao": "", "status": "col-2", "prioridade": "Normal",
                                       "autor": "hugo_painel", "checklist": [], "comentarios": [], "responsaveis": ["hugo_painel"]},
                       headers=_no(pid, hugo["token"])).json()
    # o admin do site renomeia pelo principal
    assert client.put(f"/users/{hugo['id']}", json={"nome": "hugo_novo"}, headers=auth(admin_token)).status_code == 200
    salvo = next(c for c in client.get("/cards", headers=_no(pid, hugo["token"])).json() if c["id"] == card["id"])
    assert salvo["autor"] == "hugo_novo" and salvo["responsaveis"] == ["hugo_novo"]


def test_sininho_junta_os_paineis_com_o_nome(client, admin_token):
    ivo = create_user(client, admin_token, "ivo_painel")
    jade = create_user(client, admin_token, "jade_painel")
    pid = _painel_da(client, ivo["token"], "Painel do Ivo")
    client.post("/membros", json={"user_id": jade["id"], "role_ids": [_cargo(client, pid, ivo["token"], "Admin")]},
                headers=_no(pid, ivo["token"]))
    jade = login(client, "jade_painel", "senha123")
    # Ivo cria um card lá com a Jade de responsável: o aviso dela diz de qual painel é
    client.post("/cards", json={"titulo": "Card no painel do Ivo", "descricao": "", "status": "col-2", "prioridade": "Normal",
                                "autor": "ivo_painel", "checklist": [], "comentarios": [], "responsaveis": ["jade_painel"]},
                headers=_no(pid, ivo["token"]))
    itens = client.get("/notificacoes", headers=auth(jade["token"])).json()["itens"]  # vendo pelo principal
    aviso = next(n for n in itens if "Card no painel do Ivo" in (n["titulo"] + n["texto"]))
    assert aviso["painel_id"] == pid and aviso["painel_nome"] == "Painel do Ivo" and aviso["card_id"]


def test_mudar_nome_do_painel_so_superadmin(client, admin_token):
    kim = create_user(client, admin_token, "kim_painel")
    pid = _painel_da(client, kim["token"], "Painel da Kim")
    assert client.put("/painel", json={"nome": "Kim & cia", "cor": "#112233"}, headers=_no(pid, kim["token"])).status_code == 200
    assert client.get("/paineis", headers=auth(kim["token"])).json()[-1]["nome"] == "Kim & cia"
    # no principal ela é só usuária
    assert client.put("/painel", json={"nome": "Tomado"}, headers=auth(kim["token"])).status_code == 403


def _excluir(client, headers, palavra="DELETAR"):
    return client.request("DELETE", "/painel", json={"confirmacao": palavra}, headers=headers)


def test_excluir_painel_so_o_dono_escrevendo_deletar(client, admin_token):
    from database import caminho_do_painel
    from paineis import EXCLUIDOS_DIR
    olga = create_user(client, admin_token, "olga_painel")
    pedro = create_user(client, admin_token, "pedro_painel")
    pid = _painel_da(client, olga["token"], "Painel da Olga")
    client.post("/membros", json={"user_id": pedro["id"], "role_ids": [_cargo(client, pid, olga["token"], "Superadmin")]},
                headers=_no(pid, olga["token"]))
    # Superadmin que não é o dono não exclui
    assert _excluir(client, _no(pid, pedro["token"])).status_code == 403
    # sem a palavra exata, não
    for palavra in ["", "deletar", "EXCLUIR", "DELETA"]:
        assert _excluir(client, _no(pid, olga["token"]), palavra).status_code == 400
    # o principal nunca sai, nem pelo dono
    assert _excluir(client, auth(admin_token)).status_code == 400

    r = _excluir(client, _no(pid, olga["token"]))
    assert r.status_code == 200, r.text
    # sumiu pra todo mundo e não abre mais
    for pessoa in (olga, pedro):
        assert pid not in {p["id"] for p in client.get("/paineis", headers=auth(pessoa["token"])).json()}
    assert client.get("/cards", headers=_no(pid, olga["token"])).status_code == 404
    # o banco não foi apagado de vez: foi guardado na pasta de excluídos
    assert not os.path.exists(caminho_do_painel(pid))
    assert any(n.startswith(f"{pid}-") for n in os.listdir(EXCLUIDOS_DIR))
    # as contas continuam
    assert client.get("/cards", headers=auth(olga["token"])).status_code == 200


def test_senha_temporaria_trocada_fora_de_painel(client, admin_token):
    pid = _painel_da(client, admin_token, "Painel do admin")
    r = client.post("/users", json={"nome": "lia_sem_principal", "senha": "senha123",
                                    "role_ids": [_cargo(client, pid, admin_token, "Usuário")]}, headers=_no(pid, admin_token))
    assert r.status_code == 200
    lia = login(client, "lia_sem_principal", "senha123")
    assert lia["senha_temporaria"] and [p["id"] for p in lia["paineis"]] == [pid]
    r = client.put("/conta/senha", json={"nova_senha": "senhanova1"}, headers=auth(lia["token"]))
    assert r.status_code == 200, r.text
    assert login(client, "lia_sem_principal", "senhanova1")["senha_temporaria"] is False


# ------------------------------------------------------------ conversão do banco antigo

def _banco_antigo(caminho):
    """Um banco da 2.0 bem pequeno: duas pessoas (uma chefe da outra), cargos, um card, uma nota e um aviso."""
    c = sqlite3.connect(caminho)
    c.executescript("""
    CREATE TABLE users (id VARCHAR PRIMARY KEY, nome VARCHAR UNIQUE, senha VARCHAR, role VARCHAR, senha_temporaria BOOLEAN,
        senha_versao INTEGER, sessao_versao INTEGER, email VARCHAR, email_prefs TEXT, chefe_id VARCHAR,
        ve_so_subordinados BOOLEAN, permissoes_pessoais TEXT);
    CREATE TABLE roles (id VARCHAR PRIMARY KEY, nome VARCHAR UNIQUE, cor VARCHAR, protegido BOOLEAN, permissoes TEXT,
        ordem INTEGER, colunas_visiveis TEXT);
    CREATE TABLE user_roles (user_id VARCHAR, role_id VARCHAR, PRIMARY KEY (user_id, role_id));
    CREATE TABLE cards (id VARCHAR PRIMARY KEY, titulo VARCHAR, descricao VARCHAR, status VARCHAR, prioridade VARCHAR,
        autor VARCHAR, prazo VARCHAR, data_criacao VARCHAR, checklist TEXT, comentarios TEXT, responsaveis TEXT);
    CREATE TABLE user_notes (id VARCHAR PRIMARY KEY, user_id VARCHAR, titulo VARCHAR, conteudo VARCHAR, tipo VARCHAR,
        canvas_data TEXT, criado_em VARCHAR);
    CREATE TABLE notificacoes (id VARCHAR PRIMARY KEY, user_id VARCHAR, tipo VARCHAR, titulo VARCHAR, texto VARCHAR,
        card_id VARCHAR, destino VARCHAR, ator VARCHAR, criado_em VARCHAR, lida BOOLEAN);
    INSERT INTO users VALUES ('u-admin', 'admin', 'x', 'superadmin', 0, 0, 0, NULL, NULL, NULL, 0, NULL);
    INSERT INTO users VALUES ('u-ana', 'Ana', 'x', 'user', 0, 0, 0, 'ana@x.com', NULL, 'u-admin', 1, '{"acessar_gestao": true}');
    INSERT INTO roles VALUES ('role-superadmin', 'Superadmin', '#f97316', 1, '{}', 0, NULL);
    INSERT INTO user_roles VALUES ('u-admin', 'role-superadmin');
    INSERT INTO cards VALUES ('c1', 'Card antigo', '', 'col-1', 'Normal', 'Ana', NULL, '01/01/2026', '[]', '[]', '["Ana"]');
    INSERT INTO user_notes VALUES ('n1', 'u-ana', 'Nota da Ana', 'oi', 'texto', NULL, '');
    INSERT INTO notificacoes VALUES ('a1', 'u-ana', 'card', 'Aviso antigo', '', 'c1', NULL, 'admin', '2026-01-01', 0);
    """)
    c.commit()
    c.close()


def test_banco_antigo_vira_painel_principal():
    pasta = os.path.join(tempfile.gettempdir(), f"kyndo_conv_{uuid.uuid4().hex}")
    os.makedirs(pasta)
    antigo = os.path.join(pasta, "demandas.db")
    _banco_antigo(antigo)
    script = """
import json, migrations
migrations.run_migrations()
from database import SessionCentral, sessao_painel
from models import *
c = SessionCentral(); p = sessao_painel("principal")
print(json.dumps({
  "contas": sorted(u.nome for u in c.query(UserDB)),
  "painel": [(x.id, x.dono_id) for x in c.query(PainelDB)],
  "membros_central": c.query(MembroPainelDB).count(),
  "nota": c.query(UserNoteDB).first().titulo,
  "aviso_painel": c.query(NotificacaoDB).first().painel_id,
  "card": p.query(CardDB).first().titulo,
  "ana": [(m.chefe_id, bool(m.ve_so_subordinados), m.permissoes_pessoais) for m in p.query(MembroDB).filter(MembroDB.user_id == "u-ana")],
  "cargos_ana": [r.role_id for r in p.query(UserRoleDB).filter(UserRoleDB.user_id == "u-ana")],
}))
"""
    env = {**os.environ, "KYNDO_DADOS": os.path.join(pasta, "dados"), "DATABASE_URL": f"sqlite:///{antigo}"}
    r = subprocess.run([sys.executable, "-c", script], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    dados = json.loads(r.stdout.strip().splitlines()[-1])
    assert dados["contas"] == ["Ana", "admin"]
    assert dados["painel"] == [["principal", "u-admin"]]
    assert dados["membros_central"] == 2
    assert dados["nota"] == "Nota da Ana" and dados["aviso_painel"] == "principal" and dados["card"] == "Card antigo"
    assert dados["ana"] == [["u-admin", True, {"acessar_gestao": True}]]
    assert dados["cargos_ana"] == ["role-usuario"]  # quem não tinha cargo ganhou o do papel antigo
    # o arquivo antigo fica como estava (cópia de segurança)
    con = sqlite3.connect(antigo)
    assert con.execute("SELECT count(*) FROM users").fetchone()[0] == 2
    con.close()
