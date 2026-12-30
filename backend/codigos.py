"""Código curto dos cards: prefixo do painel + número (PRI-42).

- O prefixo é do painel (PainelDB.prefixo): de 2 a 6 letras ou números,
  começando por letra, e único entre os painéis. Nasce das 3 primeiras letras
  do nome, e o Superadmin pode mudar em Configurações → Painel.
- O número é do card (CardDB.numero). Vem de um contador do painel
  (ConfigDB "proximo_numero_card"), e card excluído não devolve o número: um
  código nunca passa a apontar para outro card.
- Citar o código no título ou no branch de um pull request liga a PR ao card
  (github_atualizacao.py)."""
import re
import unicodedata

from fastapi import HTTPException
from sqlalchemy import func, text

from membros import painel_da_sessao
from models import CardDB, PainelDB

PREFIXO_RE = re.compile(r"^[A-Z][A-Z0-9]{1,5}$")
# Código no meio de um texto (título de PR, nome de branch). Não pode estar
# colado a letra ou número dos lados: "feature/pri-42-envio" e "PRI-42_ajuste"
# valem; em "XPRI-42" o prefixo é XPRI e "PRI-420" é o card 420.
CODIGO_NO_TEXTO_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]{1,5})-(\d{1,7})(?![0-9])")
CHAVE_CONTADOR = "proximo_numero_card"
PREFIXO_RESERVA = "PNL"  # nome sem letras aproveitáveis ("123", "!!")


def sugerir_prefixo(nome, usados=()):
    """3 primeiras letras do nome, sem acento e em maiúsculas (Principal → PRI).
    Se já for de outro painel, ganha um número no fim (PRI2, PRI3...)."""
    sem_acento = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode()
    letras = re.sub(r"[^A-Za-z0-9]", "", sem_acento).upper().lstrip("0123456789")
    base = letras[:3] if len(letras) >= 2 else PREFIXO_RESERVA
    usados = {u.upper() for u in usados if u}
    if base not in usados:
        return base
    n = 2
    while f"{base}{n}" in usados:
        n += 1
    return f"{base}{n}"


def validar_prefixo(db, prefixo, painel_id):
    """Prefixo pronto pra gravar (maiúsculo), ou 400 explicando o problema."""
    p = (prefixo or "").strip().upper()
    if not PREFIXO_RE.match(p):
        raise HTTPException(status_code=400, detail="O prefixo precisa ter de 2 a 6 letras ou números, "
                                                    "começando por letra (ex.: PRI).")
    if db.query(PainelDB).filter(func.upper(PainelDB.prefixo) == p, PainelDB.id != painel_id).first():
        raise HTTPException(status_code=400, detail=f"O prefixo {p} já é usado por outro painel.")
    return p


def dar_prefixos(central):
    """Painéis sem prefixo (os de antes da 3.2) ganham um, na ordem em que
    foram criados: o principal fica com PRI. Idempotente. Faz commit."""
    paineis = central.query(PainelDB).order_by(PainelDB.criado_em).all()
    usados = {p.prefixo for p in paineis if p.prefixo}
    for p in paineis:
        if not p.prefixo:
            p.prefixo = sugerir_prefixo(p.nome, usados)
            usados.add(p.prefixo)
    central.commit()


def prefixo_do_painel(db):
    """Prefixo do painel desta sessão (None se ainda não tiver)."""
    return db.query(PainelDB.prefixo).filter(PainelDB.id == painel_da_sessao(db)).scalar()


def codigo_do_card(prefixo, numero):
    return f"{prefixo}-{numero}" if prefixo and numero else None


def proximo_numero(db):
    """Reserva o próximo número de card do painel. Não faz commit.

    Tudo em SQL de um comando só, sem ler-somar-gravar no Python: o UPDATE
    pega a trava de escrita do SQLite, então duas requisições ao mesmo tempo
    nunca saem com o mesmo número (a segunda espera a primeira terminar a
    transação). O INSERT OR IGNORE cria o contador num painel que ainda não
    tem, sem dar UNIQUE se duas criarem juntas. O valor fica gravado como
    número (a coluna JSON do SQLite tem afinidade numérica)."""
    db.execute(
        text("INSERT OR IGNORE INTO main.config (chave, valor) "
             "SELECT :chave, COALESCE(MAX(numero), 0) + 1 FROM main.cards"),
        {"chave": CHAVE_CONTADOR},
    )
    numero = db.execute(
        text("UPDATE main.config SET valor = CAST(valor AS INTEGER) + 1 WHERE chave = :chave "
             "RETURNING CAST(valor AS INTEGER) - 1"),
        {"chave": CHAVE_CONTADOR},
    ).scalar()
    return int(numero)


def _dia(data_criacao):
    """DD/MM/AAAA → AAAA-MM-DD, pra ordenar; data estranha vai pro fim."""
    partes = (data_criacao or "").split("/")
    return f"{partes[2]}-{partes[1]}-{partes[0]}" if len(partes) == 3 else "9999"


def numerar_cards(db):
    """Dá número aos cards que ainda não têm (os de antes da 3.2, ou um que
    voltou da lixeira sem número), na ordem em que foram criados. Dentro do
    mesmo dia vale a ordem de inserção no banco. Idempotente; não faz commit.
    Devolve quantos numerou."""
    sem_numero = db.execute(text("SELECT id, data_criacao FROM cards WHERE numero IS NULL ORDER BY rowid")).fetchall()
    if not sem_numero:
        return 0
    cards = {c.id: c for c in db.query(CardDB).filter(CardDB.numero == None).all()}  # noqa: E711
    ordem = sorted(enumerate(sem_numero), key=lambda x: (_dia(x[1][1]), x[0]))
    for _, (card_id, _) in ordem:
        cards[card_id].numero = proximo_numero(db)
    return len(sem_numero)


def codigos_no_texto(*textos):
    """{(PREFIXO, número)} citados nos textos (título, branch...)."""
    achados = set()
    for t in textos:
        for m in CODIGO_NO_TEXTO_RE.finditer(t or ""):
            achados.add((m.group(1).upper(), int(m.group(2))))
    return achados
