"""Autenticação: hash de senha (bcrypt), token JWT de login, limite de
tentativas no /login e as dependências que descobrem quem está chamando."""
import logging
import os
import re
import secrets
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from database import get_db, get_db_central
from models import MembroDB, UserDB

log = logging.getLogger("kyndo.seguranca")

_CHAVE_DE_EXEMPLO = "coloque_sua_chave_secreta_aqui"
_ARQUIVO_CHAVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".secret_key")


def _carregar_secret_key():
    """SECRET_KEY do .env; se faltar (ou for a de exemplo / curta demais),
    usa uma chave aleatória guardada em backend/.secret_key (fora do git).
    Nunca cai num valor fixo do código: com ele, qualquer um que lesse o
    repositório forjava token de admin."""
    chave = os.getenv("SECRET_KEY") or ""
    if len(chave) >= 32 and chave != _CHAVE_DE_EXEMPLO:
        return chave
    try:
        with open(_ARQUIVO_CHAVE, encoding="utf-8") as f:
            salva = f.read().strip()
        if len(salva) >= 32:
            return salva
    except FileNotFoundError:
        pass
    nova = secrets.token_urlsafe(48)
    with open(_ARQUIVO_CHAVE, "w", encoding="utf-8") as f:
        f.write(nova)
    log.warning("SECRET_KEY ausente ou fraca no .env: usando uma chave gerada em %s", _ARQUIVO_CHAVE)
    return nova


SECRET_KEY = _carregar_secret_key()
ALGORITHM = "HS256"
VALIDADE_TOKEN = timedelta(hours=12)  # login vale 12h; depois entra de novo

security = HTTPBearer()  # lê o "Authorization: Bearer <token>"

# ------------------------------------------------------------ senha

SENHA_MINIMA = 8
SENHA_MAXIMA_BYTES = 72  # limite do bcrypt: acima disso ele dá erro em vez de cortar


def validar_senha_nova(senha: str):
    """Regra de toda senha nova (criar usuário, trocar, redefinir). 400 se não serve."""
    senha = senha or ""
    if len(senha) < SENHA_MINIMA:
        raise HTTPException(status_code=400, detail=f"A senha deve ter pelo menos {SENHA_MINIMA} caracteres.")
    if len(senha.encode("utf-8")) > SENHA_MAXIMA_BYTES:
        raise HTTPException(status_code=400, detail="A senha é longa demais (máximo de 72 caracteres).")


def get_password_hash(password: str) -> str:
    """Gera o hash bcrypt (com salt) pra guardar no banco."""
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
    return hashed.decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Confere a senha digitada contra o hash guardado. Senha longa demais
    nunca bate (o bcrypt daria erro 500)."""
    senha = (plain_password or "").encode('utf-8')
    if len(senha) > SENHA_MAXIMA_BYTES:
        return False
    return bcrypt.checkpw(senha, hashed_password.encode('utf-8'))


# Hash de mentira: o login de um nome que não existe gasta o mesmo tempo de
# bcrypt, senão a demora entregava quais nomes existem.
_HASH_FALSO = get_password_hash(secrets.token_urlsafe(16))


def senha_confere(user, senha: str) -> bool:
    """verify_password que gasta o mesmo tempo com ou sem usuário."""
    if user is None:
        verify_password(senha, _HASH_FALSO)
        return False
    return verify_password(senha, user.senha)


def definir_senha(user: UserDB, nova_senha: str):
    """Troca a senha e invalida todo token emitido antes — senão quem já
    estava logado com a senha antiga (ou um token vazado) continua dentro
    até o token vencer."""
    user.senha = get_password_hash(nova_senha)
    user.senha_versao = (user.senha_versao or 0) + 1


# ------------------------------------------------------------ limite de tentativas

_login_attempts: dict = defaultdict(list)  # ip → horários das tentativas (em memória)
_RATE_WINDOW = 60  # segundos
_RATE_MAX = 10  # tentativas por janela, por IP

_falhas_conta: dict = defaultdict(list)  # nome → horários das senhas erradas
_JANELA_CONTA = 15 * 60  # olha os últimos 15 min...
_MAX_FALHAS_CONTA = 10  # ...e com 10 erros nesse tempo a conta trava até esfriar


def ip_do_cliente(request: Request) -> str:
    """IP de quem chamou. Pelo Cloudflare Tunnel toda conexão chega de
    127.0.0.1; o IP real vem no CF-Connecting-IP, que a Cloudflare sobrescreve
    (o visitante não consegue forjar por fora)."""
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")


def check_rate_limit(ip: str):
    """Barra o IP com 429 se passou de _RATE_MAX tentativas no último minuto."""
    now = time.time()
    # Faxina: IP que não tenta há mais de um minuto sai do dicionário.
    for chave in [k for k, v in _login_attempts.items() if not v or now - v[-1] >= _RATE_WINDOW]:
        del _login_attempts[chave]
    tentativas = [t for t in _login_attempts.get(ip, []) if now - t < _RATE_WINDOW]
    if len(tentativas) >= _RATE_MAX:
        _login_attempts[ip] = tentativas
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde 1 minuto.")
    _login_attempts[ip] = tentativas + [now]


def checar_conta_travada(nome: str):
    """429 se esse usuário errou a senha demais nos últimos 15 min — trava a
    força bruta mesmo vindo de muitos IPs diferentes."""
    now = time.time()
    falhas = [t for t in _falhas_conta.get(nome, []) if now - t < _JANELA_CONTA]
    if falhas:
        _falhas_conta[nome] = falhas
    else:
        _falhas_conta.pop(nome, None)
    if len(falhas) >= _MAX_FALHAS_CONTA:
        minutos = max(1, int((_JANELA_CONTA - (now - falhas[0])) // 60) + 1)
        raise HTTPException(status_code=429, detail=f"Muitas senhas erradas para este usuário. Tente de novo em {minutos} min.")


def registrar_falha_conta(nome: str):
    _falhas_conta[nome].append(time.time())


def limpar_falhas_conta(nome: str):
    _falhas_conta.pop(nome, None)


# ------------------------------------------------------------ token

def create_access_token(user: UserDB) -> str:
    """Token de login, vale 12h. "sv" = versão da senha, "ss" = versão da
    sessão (sobe no Sair) — qualquer uma diferente da do banco derruba o token."""
    expire = datetime.now(timezone.utc) + VALIDADE_TOKEN
    to_encode = {"sub": user.id, "exp": expire, "sv": user.senha_versao or 0, "ss": user.sessao_versao or 0}
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


# Com senha temporária a pessoa só pode trocar a senha (e o básico da tela
# de troca). Antes isso era só a tela que obrigava; a API deixava tudo.
# (casam pelo fim do caminho, pra continuar valendo se a API ganhar um prefixo /api)
_LIVRE_COM_SENHA_TEMPORARIA = (re.compile(r"/users/[^/]+/password$"), re.compile(r"/me/permissions$"), re.compile(r"/logout$"), re.compile(r"/conta/senha$"))


def _conta_do_token(request: Request, credentials: HTTPAuthorizationCredentials, db: Session):
    """Valida o token e devolve a conta (401 se não der). Funciona em sessão
    central ou de painel (as duas enxergam as contas)."""
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Token inválido")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expirado")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Credenciais inválidas")
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=401, detail="Usuário não encontrado")
    # Token sem "sv"/"ss" (emitido antes da checagem existir) conta como versão 0.
    if (payload.get("sv") or 0) != (user.senha_versao or 0):
        raise HTTPException(status_code=401, detail="Sessão expirada — a senha foi alterada")
    if (payload.get("ss") or 0) != (user.sessao_versao or 0):
        raise HTTPException(status_code=401, detail="Sessão encerrada — entre de novo")
    if user.senha_temporaria and not any(p.search(request.url.path) for p in _LIVRE_COM_SENHA_TEMPORARIA):
        raise HTTPException(status_code=403, detail="Troque a senha temporária antes de continuar.")
    return user


def get_current_user(request: Request, credentials: HTTPAuthorizationCredentials = Depends(security), db: Session = Depends(get_db)):
    """Dependência de quase todo endpoint: quem está chamando, dentro do painel
    aberto (cabeçalho X-Painel). Conta que não participa do painel leva 403."""
    user = _conta_do_token(request, credentials, db)
    if not db.query(MembroDB.user_id).filter(MembroDB.user_id == user.id).first():
        raise HTTPException(status_code=403, detail="Você não participa deste painel.")
    return user


def get_conta(request: Request, credentials: HTTPAuthorizationCredentials = Depends(security), db: Session = Depends(get_db_central)):
    """Igual ao get_current_user, mas fora de painel (lista de painéis, criar painel...)."""
    return _conta_do_token(request, credentials, db)


def eh_admin_do_site(user) -> bool:
    """Administração do site: cria contas e vê todos os painéis (papel "superadmin" da conta)."""
    return user is not None and user.role == "superadmin"


def require_admin(current_user: UserDB = Depends(get_current_user)):
    """Só admin/superadmin pelo papel LEGADO (users.role), não pelos cargos."""
    if current_user.role not in ('admin', 'superadmin'):
        raise HTTPException(status_code=403, detail="Acesso restrito a administradores")
    return current_user


def require_superadmin(current_user: UserDB = Depends(get_current_user)):
    """Só o superadmin pelo papel legado (users.role)."""
    if current_user.role != 'superadmin':
        raise HTTPException(status_code=403, detail="Acesso restrito ao superadmin")
    return current_user
