"""Base dos testes: banco SQLite temporário, cliente HTTP e usuários prontos (admin, maria, joao)."""
import os
import sys
import tempfile
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Tem que vir ANTES de importar main/database, pro app usar um banco isolado.
# Pasta de dados própria (banco central + painéis) e nenhum banco antigo pra converter.
_dados = os.path.join(tempfile.gettempdir(), f"kyndo_test_{uuid.uuid4().hex}")
os.environ["KYNDO_DADOS"] = _dados
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_dados, 'nao-existe.db')}"
os.environ["SECRET_KEY"] = "t" * 64
# Sem isso o load_dotenv do main.py puxaria a senha real do backend/.env.
os.environ["SUPERADMIN_PASSWORD"] = "admin"
# Idem pro SMTP: os testes nunca mandam e-mail de verdade (test_emails.py
# liga o envio com uma caixa falsa), e o resumo diário não roda em segundo plano.
os.environ["SMTP_USER"] = ""
os.environ["SMTP_PASSWORD"] = ""
os.environ["KYNDO_URL"] = ""
os.environ["KYNDO_AGENDADOR"] = "0"
# Nem o GitHub App nem o token do .env real: test_github.py liga o que precisa.
os.environ["GITHUB_TOKEN"] = ""
os.environ["GITHUB_APP_ID"] = ""
os.environ["UPLOAD_DIR"] = os.path.join(tempfile.gettempdir(), f"kyndo_test_uploads_{uuid.uuid4().hex}")
os.environ["KYNDO_BACKUP"] = os.path.join(tempfile.gettempdir(), f"kyndo_test_backups_{uuid.uuid4().hex}")

import pytest
from fastapi.testclient import TestClient

import github_cliente
import security
from main import app


# Zera o limite de tentativas de login antes de cada teste, e o cache curto
# e as pausas por limite de uso do GitHub (a mesma PR falsa, acme/kyndo#42,
# responde diferente em cada teste).
@pytest.fixture(autouse=True)
def _reset_rate_limit():
    security._login_attempts.clear()
    security._falhas_conta.clear()
    security._falhas_total.clear()
    security._ips_que_entraram.clear()
    github_cliente.limpar_caches()
    yield


# Painel em que os testes rodam (o que nasce numa instalação nova).
PAINEL = "principal"


# Cliente HTTP da API, um só pra sessão inteira. Toda chamada já vai com o
# painel principal no cabeçalho, como a tela faz, e chega do localhost como
# pelo túnel da Cloudflare (aí o CF-Connecting-IP vale: os testes usam ele
# pra simular IPs diferentes).
@pytest.fixture(scope="session")
def client():
    with TestClient(app, headers={"X-Painel": PAINEL}, client=("127.0.0.1", 50000)) as c:
        yield c


# Monta o header Authorization com o token.
def auth(token):
    return {"Authorization": f"Bearer {token}"}


# Faz login e devolve o JSON (nome, role, token...).
def login(client, nome, senha):
    r = client.post("/login", json={"nome": nome, "senha": senha})
    assert r.status_code == 200, r.text
    dados = r.json()
    # Desde a 3.0 o login não sabe o painel: as permissões vêm de /me/permissions
    # (no painel do cabeçalho), como a tela faz logo depois de entrar.
    if any(p["id"] == PAINEL for p in dados.get("paineis", [])):
        p = client.get("/me/permissions", headers=auth(dados["token"]))
        if p.status_code == 200:
            dados["permissions"] = p.json()["permissions"]
    return dados


# Token do superadmin padrão.
@pytest.fixture(scope="session")
def admin_token(client):
    return login(client, "admin", "admin")["token"]


# id do cargo base "Usuário" — criar usuário exige pelo menos um cargo
def cargo_base(client, admin_token):
    roles = client.get("/roles", headers=auth(admin_token)).json()
    return [next(r["id"] for r in roles if r["nome"] == "Usuário")]


# Cria um usuário pelo admin e já devolve o login dele. Como na vida real, a
# senha nasce temporária e a API só libera depois da troca — então troca
# (pela mesma senha) e entra de novo.
def create_user(client, admin_token, nome, senha="senha123", role="usuario"):
    r = client.post("/users", json={"nome": nome, "senha": senha, "role": role, "role_ids": cargo_base(client, admin_token)},
                    headers=auth(admin_token))
    assert r.status_code == 200, r.text
    return primeiro_login(client, nome, senha)


# Primeiro login de quem acabou de ser criado: troca a senha temporária
# (pela mesma) e devolve o login já liberado.
def primeiro_login(client, nome, senha="senha123"):
    primeiro = login(client, nome, senha)
    r = client.put(f"/users/{primeiro['id']}/password", json={"nova_senha": senha}, headers=auth(primeiro["token"]))
    assert r.status_code == 200, r.text
    return login(client, nome, senha)


# Usuária comum compartilhada entre os testes.
@pytest.fixture(scope="session")
def maria(client, admin_token):
    return create_user(client, admin_token, "maria")


# Outro usuário comum compartilhado.
@pytest.fixture(scope="session")
def joao(client, admin_token):
    return create_user(client, admin_token, "joao")
