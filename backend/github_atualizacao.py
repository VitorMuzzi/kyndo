"""Atualização das pull requests em segundo plano.

De `intervalo` em `intervalo` segundos (5 min por padrão):
1. (só com o GitHub App) lista as PRs mexidas por último em cada repositório
   que o App enxerga, e liga ao card a PR que cita o código dele (PRI-42) no
   título ou no branch (card_prs);
2. passa por cada painel, busca no GitHub as PRs abertas ligadas a algum card
   (pelo link ou pelo código) e guarda o resumo em github_prs.
O quadro só lê esse cache (ele se atualiza sozinho a cada 10 s pela lista de
cards), então o sinal de PR/CI aparece sem ninguém abrir o card.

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
import github_eventos
from audit import _mk_log
from codigos import codigo_do_card, codigos_no_texto, prefixo_do_painel
from database import sessao_painel
from models import CardDB, CardPrDB, GithubPrDB

log = logging.getLogger("kyndo.github")


def buscar(client, dono, repo, numero):
    """(resumo, erro) de uma PR, sem levantar exceção. Sempre do GitHub, nunca
    do cache curto da seção do card (gh.cache_ao_vivo): é com este resumo que
    os eventos são decididos. Com a cota da API estourada não chama (erro, e
    o último resumo bom continua guardado)."""
    try:
        resumo = gh.resumo_da_pr(client, dono, repo, numero)
    except gh.SemAcessoGithub as e:
        return None, str(e)
    except httpx.HTTPError:
        return None, "Não foi possível conectar ao GitHub"
    except Exception:  # noqa: BLE001 — resposta fora do esperado (corpo que não é JSON, campo faltando)
        # Uma PR estranha não pode levar junto a rodada do painel inteiro.
        log.exception("Resposta inesperada do GitHub para %s/%s#%s", dono, repo, numero)
        return None, "Resposta inesperada do GitHub"
    if "erro" in resumo:
        return None, resumo["erro"]
    # o card aberto depois desta busca mostra o que acabou de vir, não o guardado antes
    gh.cache_ao_vivo.descartar(gh.chave_da_pr(dono, repo, numero))
    return resumo, None


def guardar(db, chave, resumo, erro):
    """Grava a tentativa no cache. Com erro, o último resumo bom continua lá
    (o quadro segue mostrando o que sabia). Não faz commit. Devolve o que
    aconteceu na PR desde o resumo anterior (github_eventos.comparar) —
    quem chama registra com github_eventos.registrar_eventos depois do commit."""
    linha = db.query(GithubPrDB).filter(GithubPrDB.chave == chave).first()
    if linha is None:
        linha = GithubPrDB(chave=chave)
        db.add(linha)
    antes = linha.resumo
    if resumo is not None:
        linha.resumo = {k: v for k, v in resumo.items() if k != "commits"}
    linha.erro = erro
    linha.atualizado_em = datetime.now().isoformat()
    return github_eventos.comparar(antes, resumo) if resumo is not None else []


def prs_ligadas(db):
    """{chave: (dono, repo, número)} das PRs de algum card do painel: o link
    escrito no card e as que se ligaram pelo código (de card que não está na
    lixeira e que ninguém desligou)."""
    urls = [u for (u,) in db.query(CardDB.github_url).filter(CardDB.github_url != None, CardDB.github_url != "").all()]  # noqa: E711
    urls += [u for (u,) in db.query(CardPrDB.url).join(CardDB, CardDB.id == CardPrDB.card_id)
             .filter(CardPrDB.desligado_por == None).all()]  # noqa: E711
    ligadas = {}
    for url in urls:
        pr = gh.pr_do_link(url)
        if pr:
            ligadas[gh.chave_da_pr(*pr)] = pr
    return ligadas


def varrer_repositorios(client):
    """PRs mexidas por último em todos os repositórios do App. Só no modo
    App: o token pessoal não diz quais repositórios olhar. Um repositório com
    problema não para os outros."""
    if gh.modo() != "app":
        return []
    # Exception larga de propósito: uma resposta estranha do GitHub aqui não
    # pode impedir a atualização das PRs que já estão ligadas.
    try:
        repos = gh.repositorios_do_app(client)
    except Exception:  # noqa: BLE001
        log.exception("Não deu pra listar os repositórios do GitHub App")
        return []
    encontradas = []
    for dono, repo in repos:
        try:
            encontradas += gh.prs_recentes(client, dono, repo)
        except Exception:  # noqa: BLE001
            log.exception("Não deu pra listar as PRs de %s/%s", dono, repo)
    return encontradas


def ligar_pelo_codigo(db, prefixo, encontradas):
    """Liga a cada card as PRs que citam o código dele no título ou no branch.
    Não liga de novo a que alguém desligou, nem repete a do link do card.
    Cada ligação entra no histórico do card. Não faz commit; devolve quantas."""
    if not prefixo or not encontradas:
        return 0
    citadas = {}  # número do card -> PRs que citam
    for pr in encontradas:
        for pre, numero in codigos_no_texto(pr["titulo"], pr["branch"]):
            if pre == prefixo.upper():
                citadas.setdefault(numero, []).append(pr)
    if not citadas:
        return 0
    cards = db.query(CardDB).filter(CardDB.numero.in_(list(citadas))).all()
    ja_ligadas = {(c, k) for c, k in db.query(CardPrDB.card_id, CardPrDB.chave)
                  .filter(CardPrDB.card_id.in_([c.id for c in cards])).all()}
    agora = datetime.now().isoformat()
    novas = 0
    for card in cards:
        manual = gh.pr_do_link(card.github_url)
        chave_manual = gh.chave_da_pr(*manual) if manual else None
        for pr in citadas[card.numero]:
            if (card.id, pr["chave"]) in ja_ligadas or pr["chave"] == chave_manual:
                continue
            db.add(CardPrDB(card_id=card.id, chave=pr["chave"], url=pr["url"], ligado_em=agora))
            ja_ligadas.add((card.id, pr["chave"]))
            _mk_log(db, card.id, card.titulo, "sistema", "github_pr_ligado", valor_novo=pr["url"],
                    detalhe=f'{codigo_do_card(prefixo, card.numero)} citado em "{pr["titulo"]}" ({pr["branch"]})')
            novas += 1
    db.flush()  # a sessão não faz autoflush: a atualização logo abaixo precisa enxergar as novas
    return novas


def atualizar_painel(db, client, buscadas):
    """Uma rodada num painel. `buscadas` guarda o que esta rodada já buscou
    (vale entre painéis). Devolve quantas PRs foram atualizadas."""
    ligadas = prs_ligadas(db)
    guardadas = {g.chave: g for g in db.query(GithubPrDB).all()}
    for chave, linha in guardadas.items():
        if chave not in ligadas:
            db.delete(linha)
    atualizadas = 0
    acontecimentos = []  # (chave, eventos, título da PR)
    for chave, (dono, repo, numero) in ligadas.items():
        linha = guardadas.get(chave)
        if linha is not None and linha.resumo and linha.resumo.get("estado") != "aberta":
            continue  # fechada/mergeada não muda mais
        if chave not in buscadas:
            buscadas[chave] = buscar(client, dono, repo, numero)
        resumo, erro = buscadas[chave]
        eventos = guardar(db, chave, resumo, erro)
        if eventos:
            acontecimentos.append((chave, eventos, resumo.get("titulo")))
        atualizadas += 1
    db.commit()
    for chave, eventos, titulo in acontecimentos:
        github_eventos.registrar_eventos(db, chave, eventos, titulo)
    return atualizadas


def atualizar_prs_abertas():
    """Uma rodada em todos os painéis."""
    if not gh.modo():
        return 0
    from paineis import ids_dos_paineis  # import tardio: paineis puxa muita coisa
    buscadas = {}
    total = 0
    with gh.novo_cliente() as client:
        encontradas = varrer_repositorios(client)  # uma vez só, vale pra todos os painéis
        for painel_id in ids_dos_paineis():
            db = sessao_painel(painel_id)
            try:
                ligar_pelo_codigo(db, prefixo_do_painel(db), encontradas)
                db.commit()  # as PRs ligadas ficam, mesmo se a atualização abaixo falhar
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
