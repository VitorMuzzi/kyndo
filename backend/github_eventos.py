"""O que aconteceu numa pull request entre duas consultas, e quem fica sabendo.

Sem webhook, o Kyndo descobre os acontecimentos comparando o resumo guardado
(github_prs) com o que acabou de vir do GitHub, seja na rodada de 5 em 5
minutos (github_atualizacao.py) ou ao abrir o card (routers/github.py). Cada
acontecimento:
- entra no histórico de cada card ligado à PR (log de auditoria, usuário
  "GitHub"; a seção GitHub do card mostra a lista);
- vira aviso no sininho/e-mail quando é dos que pedem atenção.

Avisos:
- "github" (CI falhou, aprovado, alteração pedida, mergeado): pelo alcance que
  a pessoa escolheu, por padrão os responsáveis e quem segue o card. Quem fez
  a ação no GitHub (mesmo usuário do GitHub da conta) não recebe o próprio.
- "github_revisao" (pediram sua revisão): só pra pessoa chamada, achada pelo
  usuário do GitHub que ela pôs em Minha conta.

A primeira consulta de uma PR não gera nada: só há o que comparar a partir
da segunda."""
import logging
from dataclasses import dataclass
from typing import Optional

import github_cliente as gh
import notificacoes
from audit import _mk_log
from membros import membros_q
from models import CardDB, CardPrDB, UserDB

log = logging.getLogger("kyndo.github")

USUARIO_NO_HISTORICO = "GitHub"


@dataclass
class Evento:
    acao: str  # vai pro log de auditoria (github_ci_falhou, github_pr_aprovado...)
    texto: str  # uma frase, já pronta pro histórico e pro aviso
    pr: str  # "repo#123"
    aviso: Optional[str] = None  # tipo de aviso (notificacoes.TIPOS); None = só histórico
    ator: Optional[str] = None  # login de quem fez no GitHub (não recebe o próprio aviso)
    revisor: Optional[str] = None  # login chamado a revisar (aviso só pra ele)


def _revisao(resumo):
    return resumo.get("revisao") or {}


def _ci(resumo):
    return (resumo.get("ci") or {}).get("situacao")


def comparar(antes, depois):
    """Eventos entre dois resumos da mesma PR (o guardado e o novo)."""
    if not antes or not depois or "estado" not in antes or "estado" not in depois:
        return []
    nome = f"{depois.get('repo')}#{depois.get('numero')}"
    eventos = []

    if antes["estado"] == "aberta" and depois["estado"] == "mergeada":
        eventos.append(Evento("github_pr_mergeado", pr=nome, texto=f"{nome} foi mergeado", aviso="github"))
    elif antes["estado"] == "aberta" and depois["estado"] == "fechada":
        eventos.append(Evento("github_pr_fechado", pr=nome, texto=f"{nome} foi fechado sem merge"))
    elif antes["estado"] != "aberta" and depois["estado"] == "aberta":
        eventos.append(Evento("github_pr_reaberto", pr=nome, texto=f"{nome} foi reaberto"))

    if depois["estado"] == "aberta":
        ci_antes, ci_depois = _ci(antes), _ci(depois)
        # falha de novo num commit novo também avisa (o primeiro aviso não diz nada sobre ele)
        commit_novo = antes.get("sha") and depois.get("sha") and antes["sha"] != depois["sha"]
        if ci_depois == "falha" and (ci_antes != "falha" or commit_novo):
            jobs = [j["nome"] for j in (depois.get("ci") or {}).get("jobs") or [] if j.get("situacao") == "falha"]
            eventos.append(Evento("github_ci_falhou", pr=nome, texto=f"CI falhou no {nome}" + (f": {', '.join(jobs)}" if jobs else ""),
                                  aviso="github"))
        elif ci_antes == "falha" and ci_depois == "sucesso":
            eventos.append(Evento("github_ci_passou", pr=nome, texto=f"CI voltou a passar no {nome}"))

    rev_antes, rev_depois = _revisao(antes), _revisao(depois)
    for login in rev_depois.get("aprovaram") or []:
        if login not in (rev_antes.get("aprovaram") or []):
            eventos.append(Evento("github_pr_aprovado", pr=nome, texto=f"{login} aprovou o {nome}", aviso="github", ator=login))
    for login in rev_depois.get("pediram_alteracao") or []:
        if login not in (rev_antes.get("pediram_alteracao") or []):
            eventos.append(Evento("github_alteracao_pedida", pr=nome, texto=f"{login} pediu alteração no {nome}", aviso="github",
                                  ator=login))
    for login in rev_depois.get("pedidos") or []:
        if login not in (rev_antes.get("pedidos") or []):
            eventos.append(Evento("github_revisao_pedida", pr=nome, texto=f"Revisão do {nome} pedida a {login}",
                                  aviso="github_revisao", revisor=login))
    return eventos


def cards_da_pr(db, chave):
    """Cards do painel ligados à PR: pelo link escrito ou pelo código."""
    cards = {}
    for c in db.query(CardDB).filter(CardDB.github_url != None, CardDB.github_url != "").all():  # noqa: E711
        pr = gh.pr_do_link(c.github_url)
        if pr and gh.chave_da_pr(*pr) == chave:
            cards[c.id] = c
    for c in (db.query(CardDB).join(CardPrDB, CardPrDB.card_id == CardDB.id)
              .filter(CardPrDB.chave == chave, CardPrDB.desligado_por == None).all()):  # noqa: E711
        cards.setdefault(c.id, c)
    return list(cards.values())


def _conta_do_github(db, login):
    """Membro do painel com esse usuário do GitHub (None se ninguém informou)."""
    if not login:
        return None
    return membros_q(db).filter(UserDB.github_login == login.lower()).first()


def registrar_eventos(db, chave, eventos, titulo_da_pr=None):
    """Histórico e avisos dos eventos de uma PR, em cada card ligado a ela.
    Chamar depois do commit do cache: aviso que falha não desfaz o resto."""
    if not eventos:
        return
    cards = cards_da_pr(db, chave)
    if not cards:
        return
    for card in cards:
        for ev in eventos:
            _mk_log(db, card.id, card.titulo, USUARIO_NO_HISTORICO, ev.acao, detalhe=ev.texto)
    db.commit()

    membros = membros_q(db).all()
    for card in cards:
        for ev in eventos:
            try:
                if ev.aviso == "github":
                    ator = _conta_do_github(db, ev.ator)
                    candidatos = [u for u in membros if not ator or u.id != ator.id]
                    notificacoes.avisar_card(db, card, None, [("github", ev.texto)], candidatos=candidatos,
                                             assunto_curto="GitHub")
                elif ev.aviso == "github_revisao":
                    revisor = _conta_do_github(db, ev.revisor)
                    if revisor:
                        notificacoes.avisar_pessoa(
                            db, revisor, "github_revisao", card, None,
                            f"Pediram sua revisão no pull request {ev.pr}"
                            + (f": “{titulo_da_pr}”" if titulo_da_pr else "") + ".",
                            f'Revisão pedida em "{card.titulo}"')
            except Exception:  # noqa: BLE001 — um aviso que falha não pode calar os outros
                db.rollback()
                log.exception("Falha ao avisar o evento %s do card %s", ev.acao, card.id)
