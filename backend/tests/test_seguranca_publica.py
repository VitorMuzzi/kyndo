"""Proteções pra deixar o Kyndo exposto na internet: senha temporária,
sair de verdade, trava por usuário, senha mínima, sem cargo = sem acesso,
link do GitHub, anexos, desenhos e cabeçalhos."""
import io

from tests.conftest import auth, cargo_base, create_user, login


# Senha temporária só deixa trocar a senha; depois da troca, libera tudo.
def test_temporary_password_only_allows_changing_it(client, admin_token):
    assert client.post("/users", json={"nome": "so_temporaria", "senha": "senha123", "role_ids": cargo_base(client, admin_token)},
                       headers=auth(admin_token)).status_code == 200
    pessoa = login(client, "so_temporaria", "senha123")
    assert pessoa["senha_temporaria"] is True
    assert client.get("/cards", headers=auth(pessoa["token"])).status_code == 403
    assert client.get("/me/permissions", headers=auth(pessoa["token"])).status_code == 200
    r = client.put(f"/users/{pessoa['id']}/password", json={"nova_senha": "minha-senha"}, headers=auth(pessoa["token"]))
    assert r.status_code == 200, r.text
    assert client.get("/cards", headers=auth(r.json()["token"])).status_code == 200


# Sair derruba o token no servidor (e os de outras abas).
def test_logout_kills_the_token(client, admin_token):
    pessoa = create_user(client, admin_token, "sai_de_verdade")
    outra_aba = login(client, "sai_de_verdade", "senha123")["token"]
    assert client.post("/logout", headers=auth(pessoa["token"])).status_code == 200
    assert client.get("/cards", headers=auth(pessoa["token"])).status_code == 401
    assert client.get("/cards", headers=auth(outra_aba)).status_code == 401
    assert client.get("/cards", headers=auth(login(client, "sai_de_verdade", "senha123")["token"])).status_code == 200


# 10 senhas erradas do mesmo IP travam esse IP pra essa conta; o dono, de
# outro lugar, continua entrando (errar de propósito não tranca ninguém).
def test_account_locks_for_the_ip_that_keeps_failing(client, admin_token, monkeypatch):
    import security
    monkeypatch.setattr(security, "_RATE_MAX", 1000)  # aqui só interessa a trava da conta
    create_user(client, admin_token, "alvo_forca_bruta")
    atacante = {"CF-Connecting-IP": "203.0.113.9"}
    for _ in range(10):
        r = client.post("/login", json={"nome": "alvo_forca_bruta", "senha": "errada"}, headers=atacante)
        assert r.status_code == 401
    r = client.post("/login", json={"nome": "alvo_forca_bruta", "senha": "senha123"}, headers=atacante)
    assert r.status_code == 429 and "senhas erradas" in r.json()["detail"]
    r = client.post("/login", json={"nome": "alvo_forca_bruta", "senha": "senha123"}, headers={"CF-Connecting-IP": "198.51.100.7"})
    assert r.status_code == 200
    # outro usuário continua entrando normalmente
    assert client.post("/login", json={"nome": "admin", "senha": "admin"}).status_code == 200


# Força bruta espalhada por muitos IPs: com 30 erros a conta trava pra IP
# desconhecido, mas quem já entrou de um IP continua entrando dele.
def test_account_locks_after_many_wrong_passwords_from_many_ips(client, admin_token):
    create_user(client, admin_token, "alvo_espalhado")
    casa = {"CF-Connecting-IP": "198.51.100.20"}
    assert client.post("/login", json={"nome": "alvo_espalhado", "senha": "senha123"}, headers=casa).status_code == 200
    for i in range(30):
        r = client.post("/login", json={"nome": "alvo_espalhado", "senha": "errada"},
                        headers={"CF-Connecting-IP": f"203.0.113.{i}"})
        assert r.status_code == 401
    r = client.post("/login", json={"nome": "alvo_espalhado", "senha": "senha123"}, headers={"CF-Connecting-IP": "198.51.100.99"})
    assert r.status_code == 429
    assert client.post("/login", json={"nome": "alvo_espalhado", "senha": "senha123"}, headers=casa).status_code == 200


# CF-Connecting-IP só vale vindo do túnel (localhost): chamando direto pela
# rede, trocar o cabeçalho a cada tentativa não dribla o limite por IP.
def test_cf_connecting_ip_from_the_network_is_ignored():
    from fastapi.testclient import TestClient
    from main import app
    with TestClient(app, client=("10.1.1.99", 50000)) as de_fora:
        codigos = [de_fora.post("/login", json={"nome": "ninguem_aqui", "senha": "errada"},
                                headers={"CF-Connecting-IP": f"203.0.113.{i}"}).status_code for i in range(11)]
    assert codigos[:10] == [401] * 10
    assert codigos[10] == 429


# Senha nova: mínimo 8 e máximo 72 bytes; senha enorme no login não vira erro 500.
def test_password_rules(client, admin_token):
    base = cargo_base(client, admin_token)
    assert client.post("/users", json={"nome": "senha_curta", "senha": "1234567", "role_ids": base}, headers=auth(admin_token)).status_code == 400
    assert client.post("/users", json={"nome": "senha_longa", "senha": "x" * 73, "role_ids": base}, headers=auth(admin_token)).status_code == 400
    assert client.post("/login", json={"nome": "admin", "senha": "y" * 150}).status_code == 401


# admin/admin só vale quando o .env diz que essa é a senha (teste/demonstração).
def test_default_admin_password_refused_without_env(client, monkeypatch):
    monkeypatch.delenv("SUPERADMIN_PASSWORD", raising=False)
    assert client.post("/login", json={"nome": "admin", "senha": "admin"}).status_code == 403


# Quem não administra usuários não vê quem está com senha temporária.
def test_users_list_hides_temporary_flag_from_regular_users(client, maria, admin_token):
    assert all("senha_temporaria" not in u for u in client.get("/users", headers=auth(maria["token"])).json())
    assert all("senha_temporaria" in u for u in client.get("/users", headers=auth(admin_token)).json())


# Sem cargo nenhum = não vê coluna nenhuma (tirar os cargos bloqueia).
def test_user_without_any_role_sees_nothing(client, admin_token):
    pessoa = create_user(client, admin_token, "sem_cargo_nenhum")
    assert client.put(f"/users/{pessoa['id']}/roles", json={"role_ids": []}, headers=auth(admin_token)).status_code == 200
    assert client.get("/cards", headers=auth(pessoa["token"])).json() == []
    assert client.get("/columns", headers=auth(pessoa["token"])).json() == []


# Cargo inexistente não é gravado.
def test_assigning_unknown_role_is_rejected(client, admin_token, maria):
    r = client.put(f"/users/{maria['id']}/roles", json={"role_ids": ["cargo-que-nao-existe"]}, headers=auth(admin_token))
    assert r.status_code == 400


# Link do GitHub: só quem edita o card muda, e só em formato válido.
def test_github_link_needs_edit_permission_and_valid_format(client, admin_token, maria):
    card = client.post("/cards", json={"titulo": "Card do link", "status": "col-1", "autor": "x",
                                       "github_url": "https://github.com/dono/repo"}, headers=auth(maria["token"])).json()
    assert not card.get("github_url")  # maria não tem editar_card: nasce sem link
    payload = {k: card[k] for k in ("titulo", "status", "autor", "comentarios", "responsaveis")}
    client.put(f"/cards/{card['id']}", json={**payload, "github_url": "https://evil.example/login"}, headers=auth(maria["token"]))
    salvo = next(c for c in client.get("/cards", headers=auth(admin_token)).json() if c["id"] == card["id"])
    assert not salvo.get("github_url")
    r = client.put(f"/cards/{card['id']}", json={**payload, "github_url": "javascript:alert(1)"}, headers=auth(admin_token))
    assert r.status_code == 400
    r = client.put(f"/cards/{card['id']}", json={**payload, "github_url": "http://github.com/dono/repo"}, headers=auth(admin_token))
    assert r.status_code == 200
    salvo = next(c for c in client.get("/cards", headers=auth(admin_token)).json() if c["id"] == card["id"])
    assert salvo["github_url"] == "https://github.com/dono/repo"


# Anexo sempre baixa como arquivo genérico, nunca com o tipo que o cliente disse.
def test_attachment_is_always_served_as_download(client, admin_token):
    card = client.post("/cards", json={"titulo": "Card anexo html", "status": "col-1", "autor": "admin"},
                       headers=auth(admin_token)).json()
    arquivo = {"file": ("pagina.html", io.BytesIO(b"<script>alert(1)</script>"), "text/html")}
    anexo = client.post(f"/cards/{card['id']}/attachments", files=arquivo, headers=auth(admin_token)).json()
    r = client.get(f"/attachments/{anexo['id']}/download", headers=auth(admin_token))
    assert r.headers["content-type"].startswith("application/octet-stream")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in r.headers["content-disposition"]


# Desenho só aceita imagem embutida; compartilhamento só 'ver' ou 'editar'.
def test_drawing_data_and_share_level_are_validated(client, maria):
    r = client.post("/drawings", json={"titulo": "D", "data": "https://evil.example/pixel.png"}, headers=auth(maria["token"]))
    assert r.status_code == 422
    r = client.post("/drawings", json={"titulo": "D", "data": "", "compartilhado_com": [{"user_id": "x", "nivel": "owner"}]},
                    headers=auth(maria["token"]))
    assert r.status_code == 422


# Documentação da API desligada e cabeçalhos de segurança em toda resposta.
def test_docs_hidden_and_security_headers(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    r = client.post("/login", json={"nome": "ninguem", "senha": "x"})
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"


# Corpo grande demais é recusado antes de ser lido.
def test_huge_request_body_is_rejected(client, admin_token):
    r = client.post("/cards", content=b"{}", headers={**auth(admin_token), "Content-Type": "application/json",
                                                      "Content-Length": str(50 * 1024 * 1024)})
    assert r.status_code == 413


# Título de card com quebra de linha não derruba o envio de aviso por e-mail.
def test_subject_with_newline_does_not_break_email():
    import email_envio
    msg = email_envio.montar("a@b.teste", "Card\r\nBcc: alguem@x.teste", ["oi"])
    assert "\n" not in msg["Subject"] and msg["Bcc"] is None


# Script de recuperação troca a senha (e derruba as sessões abertas).
def test_password_recovery_script(client, admin_token, monkeypatch):
    import redefinir_senha
    pessoa = create_user(client, admin_token, "esqueceu_tudo")
    respostas = iter(["recuperada-123", "recuperada-123"])
    monkeypatch.setattr(redefinir_senha.getpass, "getpass", lambda prompt="": next(respostas))
    monkeypatch.setattr(redefinir_senha.sys, "argv", ["redefinir_senha.py", "esqueceu_tudo"])
    assert redefinir_senha.main() == 0
    assert client.get("/cards", headers=auth(pessoa["token"])).status_code == 401
    assert login(client, "esqueceu_tudo", "recuperada-123")["senha_temporaria"] is False
