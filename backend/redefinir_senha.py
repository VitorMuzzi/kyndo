"""Redefine a senha de qualquer usuário (inclusive o admin) direto no banco.
Pra quando ninguém lembra a senha do superadmin. Só roda no computador do
servidor — não existe pela internet, então não abre brecha nenhuma.

    cd backend
    venv\\Scripts\\python redefinir_senha.py            (pergunta o usuário; padrão: admin)
    venv\\Scripts\\python redefinir_senha.py maria

A senha é digitada sem aparecer na tela, duas vezes. Quem estava logado com
a senha antiga cai, e a trava de tentativas erradas da pessoa é zerada na
próxima subida do servidor (ela fica só na memória)."""
import getpass
import os
import sys

from dotenv import load_dotenv

# mesmo .env do servidor (banco, SECRET_KEY...)
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

from database import SessionCentral as SessionLocal  # noqa: E402  (contas moram no banco central)
from models import PedidoSenhaDB, TokenSenhaDB, UserDB  # noqa: E402
from security import SENHA_MAXIMA_BYTES, SENHA_MINIMA, definir_senha  # noqa: E402


def main():
    nome = sys.argv[1] if len(sys.argv) > 1 else (input("Usuário [admin]: ").strip() or "admin")
    db = SessionLocal()
    try:
        user = db.query(UserDB).filter(UserDB.nome == nome).first()
        if not user:
            print(f'Não existe usuário chamado "{nome}".')
            return 1
        senha = getpass.getpass("Nova senha: ")
        if len(senha) < SENHA_MINIMA or len(senha.encode("utf-8")) > SENHA_MAXIMA_BYTES:
            print(f"A senha precisa ter de {SENHA_MINIMA} a {SENHA_MAXIMA_BYTES} caracteres.")
            return 1
        if getpass.getpass("Repita a nova senha: ") != senha:
            print("As senhas não batem. Nada foi alterado.")
            return 1
        definir_senha(user, senha)  # também derruba as sessões abertas
        user.senha_temporaria = False
        # senha resolvida: pedidos de "esqueci a senha" e links antigos perdem o sentido
        db.query(PedidoSenhaDB).filter(PedidoSenhaDB.user_id == user.id).delete()
        db.query(TokenSenhaDB).filter(TokenSenhaDB.user_id == user.id).delete()
        db.commit()
        print(f'Senha de "{nome}" redefinida. Já dá pra entrar com ela.')
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
