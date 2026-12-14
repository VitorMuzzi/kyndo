"""Atualização das pull requests em segundo plano.

De `intervalo` em `intervalo` segundos (5 min por padrão), passa por cada
painel, busca no GitHub as PRs abertas ligadas a algum card e guarda o resumo
em github_prs. O quadro só lê esse cache (ele se atualiza sozinho a cada 10 s
pela lista de cards), então o sinal de PR/CI aparece sem ninguém abrir o card.

- PR fechada ou mergeada não é buscada de novo: o retrato final já ficou guardado.
- PR que nenhum card aponta mais sai do cache.
- A mesma PR ligada em dois painéis é buscada uma vez só por rodada.
Sem App nem GITHUB_TOKEN no .env a rodada não faz nada."""
import logging
import os
import threading
import time
from datetime import datetime

import httpx

import github_cliente as gh
from database import sessao_painel
from models import CardDB, GithubPrDB

log = logging.getLogger("kyndo.github")


def buscar(client, dono, repo, numero):
    """(resumo, erro) de uma PR, sem levantar exceção."""
    try:
        resumo = gh.resumo_da_pr(client, dono, repo, numero)
    except gh.SemAcessoGithub as e:
        return None, str(e)
    except httpx.HTTPError:
        return None, "Não foi possível conectar ao GitHub"
    if "erro" in resumo:
        return None, resumo["erro"]
    return resumo, None


def guardar(db, chave, resumo, erro):
    """Grava a tentativa no cache. Com erro, o último resumo bom continua lá
    (o quadro segue mostrando o que sabia). Não faz commit."""
    linha = db.query(GithubPrDB).filter(GithubPrDB.chave == chave).first()
    if linha is None:
        linha = GithubPrDB(chave=chave)
        db.add(linha)
    if resumo is not None:
        linha.resumo = {k: v for k, v in resumo.items() if k != "commits"}
    linha.erro = erro
    linha.atualizado_em = datetime.now().isoformat()


def prs_ligadas(db):
    """{chave: (dono, repo, número)} das PRs apontadas por algum card do painel."""
    ligadas = {}
    for (url,) in db.query(CardDB.github_url).filter(CardDB.github_url != None, CardDB.github_url != "").all():  # noqa: E711
        pr = gh.pr_do_link(url)
        if pr:
            ligadas[gh.chave_da_pr(*pr)] = pr
    return ligadas


def atualizar_painel(db, client, buscadas):
    """Uma rodada num painel. `buscadas` guarda o que esta rodada já buscou
    (vale entre painéis). Devolve quantas PRs foram atualizadas."""
    ligadas = prs_ligadas(db)
    guardadas = {g.chave: g for g in db.query(GithubPrDB).all()}
    for chave, linha in guardadas.items():
        if chave not in ligadas:
            db.delete(linha)
    atualizadas = 0
    for chave, (dono, repo, numero) in ligadas.items():
        linha = guardadas.get(chave)
        if linha is not None and linha.resumo and linha.resumo.get("estado") != "aberta":
            continue  # fechada/mergeada não muda mais
        if chave not in buscadas:
            buscadas[chave] = buscar(client, dono, repo, numero)
        guardar(db, chave, *buscadas[chave])
        atualizadas += 1
    db.commit()
    return atualizadas


def atualizar_prs_abertas():
    """Uma rodada em todos os painéis."""
    if not gh.modo():
        return 0
    from paineis import ids_dos_paineis  # import tardio: paineis puxa muita coisa
    buscadas = {}
    total = 0
    with gh.novo_cliente() as client:
        for painel_id in ids_dos_paineis():
            db = sessao_painel(painel_id)
            try:
                total += atualizar_painel(db, client, buscadas)
            except Exception:  # noqa: BLE001 — um painel com problema não pode parar os outros
                db.rollback()
                log.exception("Falha ao atualizar as PRs do painel %s", painel_id)
            finally:
                db.close()
    return total


def iniciar_atualizacao_github():
    """Thread daemon que roda uma rodada logo ao subir e depois a cada
    KYNDO_GITHUB_INTERVALO segundos (padrão 300, mínimo 60)."""
    try:
        intervalo = max(60, int(os.getenv("KYNDO_GITHUB_INTERVALO", "300")))
    except ValueError:
        intervalo = 300

    def laco():
        while True:
            try:
                atualizar_prs_abertas()
            except Exception:  # noqa: BLE001
                log.exception("Falha na atualização das PRs do GitHub")
            time.sleep(intervalo)
    threading.Thread(target=laco, name="kyndo-github", daemon=True).start()
