"""Integração com o GitHub: mostra no card a PR (situação, revisões, CI e
commits) ou os commits do repositório ligado, e as PRs que se ligaram pelo
código do card. Rotas GET /cards/{id}/github e POST /cards/{id}/github/desligar.

A conversa com a API (App ou token, resumo da PR) fica em github_cliente.py;
aqui é a rota e a validação do link gravado no card. Cada consulta de PR
também atualiza o cache do quadro (github_prs)."""
import logging
from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import github_cliente as gh
import github_eventos
from audit import _mk_log
from codigos import codigo_do_card, prefixo_do_painel
from database import get_db
from github_atualizacao import guardar
from github_cliente import PR_URL_RE, REPO_URL_RE  # noqa: F401 — outros módulos importam daqui
from models import AuditLogDB, CardDB, CardPrDB, UserDB
from rbac import get_user_permissions, get_visible_column_ids
from security import get_current_user

router = APIRouter()
log = logging.getLogger("kyndo.github")

COMMITS_NO_REPO = 20  # o suficiente pra ver o movimento recente sem virar scroll infinito


def validar_github_url(url):
    """Link de GitHub que pode ser gravado num card: vazio, repositório ou PR
    em https://github.com. Qualquer outra coisa é 400 — o link vira botão no
    quadro e a URL é usada com a credencial do servidor."""
    url = (url or "").strip()
    if not url:
        return ""
    if url.lower().startswith("http://"):
        url = "https://" + url[len("http://"):]  # mesmo endereço, sempre por https
    m = PR_URL_RE.match(url) or REPO_URL_RE.match(url)
    if not m or m.group(2) in (".", ".."):
        raise HTTPException(status_code=400, detail="Link do GitHub inválido. Use https://github.com/dono/repositorio "
                                                    "ou o link de um pull request.")
    return url


# card em coluna que a pessoa não vê -> 404 (mesma trava do cards.py)
def _assert_card_visible(db, current_user, db_card):
    visible = get_visible_column_ids(db, current_user.id)
    if visible is not None and db_card.status not in visible:
        raise HTTPException(status_code=404, detail="Card não encontrado")


AVISO_DE_LIMITE = ("Dados de alguns minutos atrás: o GitHub atingiu o limite de uso da API e "
                   "a atualização volta sozinha em alguns minutos.")


def _no_limite(chave, sem_cache):
    """Cota da API estourada: o último resultado guardado (com o aviso de que
    é antigo) ou, sem ele, `sem_cache` (o erro amigável). Não chama o GitHub
    nem mexe no cache do quadro."""
    ultimo = gh.cache_ao_vivo.ultimo(chave)
    if ultimo is not None:
        return {**ultimo, "aviso_limite": AVISO_DE_LIMITE}
    return {k: v for k, v in sem_cache.items() if k != "limite_de_uso"}


def _repo_ao_vivo(client, owner, repo):
    """_info_do_repo com o cache curto e a pausa por limite de uso."""
    chave = f"repo:{owner}/{repo}".lower()
    guardado = gh.cache_ao_vivo.fresco(chave)
    if guardado is not None:
        return guardado  # aberto há pouco: não chama o GitHub de novo
    if gh.pausado(owner):
        return _no_limite(chave, {"tipo": "repo", "erro": gh.msg_limite()})
    info = _info_do_repo(client, owner, repo)
    if info.get("limite_de_uso"):
        return _no_limite(chave, info)
    if "erro" not in info:
        gh.cache_ao_vivo.guardar(chave, info)
    return info


def _info_do_repo(client, owner, repo):
    """Card apontando pro repositório: commits recentes do branch padrão."""
    cab = gh.cabecalhos(client, owner)
    r = client.get(f"{gh.GITHUB_API}/repos/{owner}/{repo}", headers=cab)
    if r.status_code == 404:
        return {"tipo": "repo", "erro": gh.msg_nao_encontrado("Repositório não encontrado")}
    if gh.limite_estourado(r, owner):
        return {"tipo": "repo", "erro": gh.msg_limite(r.status_code), "limite_de_uso": True}
    if r.status_code != 200:
        return {"tipo": "repo", "erro": f"GitHub retornou {r.status_code}"}
    info = r.json()
    branch = info.get("default_branch") or "main"
    dados = {
        "tipo": "repo", "owner": owner, "repo": repo,
        "nome_completo": info.get("full_name") or f"{owner}/{repo}",
        "privado": bool(info.get("private")), "branch": branch,
        "url": info.get("html_url") or f"https://github.com/{owner}/{repo}",
        "commits": [],
    }
    r_commits = client.get(f"{gh.GITHUB_API}/repos/{owner}/{repo}/commits", headers=cab,
                           params={"sha": branch, "per_page": COMMITS_NO_REPO})
    # Ler commits do repo exige a permissão "Contents"; ler commits de uma PR
    # não. Engolir o 403 numa lista vazia faria parecer que o repositório não
    # tem commit nenhum. 403 de limite de uso não é falta de permissão.
    if gh.limite_estourado(r_commits, owner):
        return {**dados, "erro": gh.msg_limite(r_commits.status_code), "limite_de_uso": True}
    if r_commits.status_code == 403:
        return {**dados, "erro": "Falta a permissão de leitura de Conteúdo (Contents) neste repositório, "
                                 "que é o que a API exige pra listar commits. Alternativa: aponte o card "
                                 "para uma pull request (github.com/dono/repo/pull/123)."}
    if r_commits.status_code != 200:
        return {**dados, "erro": f"GitHub retornou {r_commits.status_code} ao listar os commits"}
    return {**dados, "commits": gh.serializa_commits(r_commits.json())}  # já vem do mais novo pro mais velho


NAO_RECONHECIDO = "Link do GitHub não reconhecido. Use github.com/dono/repo ou github.com/dono/repo/pull/123"


def _pr_ao_vivo(db, client, dono, repo, numero, acontecimentos):
    """Resumo de uma PR buscado agora (com commits), que também atualiza o
    cache do quadro. Erro vira {"erro"} sem derrubar as outras PRs do card.
    O que mudou desde o resumo guardado entra em `acontecimentos`.

    PR aberta há pouco (cache curto, gh.cache_ao_vivo) não chama o GitHub de
    novo, e aí também não compara nem grava nada: quem compara é a busca que
    veio do GitHub (aqui ou na atualização em segundo plano). Com a cota da
    API estourada, mostra o último resultado guardado ou um erro amigável."""
    chave = gh.chave_da_pr(dono, repo, numero)
    guardado = gh.cache_ao_vivo.fresco(chave)
    if guardado is not None:
        return {"tipo": "pr", **guardado}
    try:
        resumo = gh.resumo_da_pr(client, dono, repo, numero, com_commits=True)
    except gh.SemAcessoGithub as e:
        return {"tipo": "pr", "erro": str(e)}
    except httpx.HTTPError:
        return {"tipo": "pr", "erro": "Não foi possível conectar ao GitHub"}
    except Exception:  # noqa: BLE001 — resposta fora do esperado: erro só desta PR, não 500 no card
        log.exception("Resposta inesperada do GitHub para %s/%s#%s", dono, repo, numero)
        return {"tipo": "pr", "erro": "Resposta inesperada do GitHub"}
    if resumo.get("limite_de_uso"):
        return _no_limite(chave, {"tipo": "pr", **resumo})
    # PR cuja lista de commits falhou não fica 90 s no cache aparecendo sem commits.
    if "erro" not in resumo and not resumo.pop("commits_incompletos", False):
        gh.cache_ao_vivo.guardar(chave, resumo)
    eventos = guardar(db, chave, None if "erro" in resumo else resumo, resumo.get("erro"))
    if eventos:
        acontecimentos.append((chave, eventos, resumo.get("titulo")))
    return {"tipo": "pr", **resumo}


def _ligadas_pelo_codigo(db, card_id, chave_manual):
    """PRs ligadas ao card pelo código, sem repetir a do link."""
    return [p for p in db.query(CardPrDB).filter(CardPrDB.card_id == card_id, CardPrDB.desligado_por == None)  # noqa: E711
            .order_by(CardPrDB.ligado_em).all() if p.chave != chave_manual]


EVENTOS_NO_CARD = 30


def _eventos_do_card(db, card_id):
    """Histórico do GitHub no card (mais novo primeiro): PR ligada/tirada,
    CI, revisões, merge — ver github_eventos.py."""
    logs = (db.query(AuditLogDB).filter(AuditLogDB.card_id == card_id, AuditLogDB.acao.like("github\\_%", escape="\\"),
                                        AuditLogDB.acao != "github_url_alterado")  # esse é edição do card, não do GitHub
            .order_by(AuditLogDB.data.desc()).limit(EVENTOS_NO_CARD).all())
    return [{"data": l.data, "acao": l.acao, "usuario": l.usuario, "texto": l.detalhe or "",
             "url": l.valor_novo or l.valor_antigo} for l in logs]  # url: da PR ligada/tirada


# Dados do GitHub do card, para qualquer logado que veja o card. Os campos
# de cima são os do link escrito no card (PR ou repositório; linked: False
# sem link); "automaticas" traz as PRs que se ligaram pelo código (PRI-42).
@router.get("/cards/{card_id}/github")
def get_github_info(card_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)

    url = (db_card.github_url or "").strip()
    pr = gh.pr_do_link(url)
    match_repo = REPO_URL_RE.match(url) if url and not pr else None
    automaticas = _ligadas_pelo_codigo(db, card_id, gh.chave_da_pr(*pr) if pr else None)
    resp = {
        "linked": bool(url), "automaticas": [], "eventos": _eventos_do_card(db, card_id),
        "codigo": codigo_do_card(prefixo_do_painel(db), db_card.numero),
        # tirar do card uma PR que citou o código por engano: quem edita o card
        "pode_desligar": "editar_card" in get_user_permissions(db, current_user.id),
    }
    if not url and not automaticas:
        return resp
    modo = gh.modo()
    if url and not pr and not match_repo:
        # Link gravado antes da validação: avisa em vez de sumir com a seção.
        resp.update(configurado=bool(modo), erro=NAO_RECONHECIDO)
    if not modo:  # servidor sem App nem token: a tela avisa que falta configurar
        resp.update(configurado=False, aviso=gh.aviso_de_configuracao())
        return resp

    resp.update(configurado=True, ci_disponivel=modo == "app")
    acontecimentos = []
    with gh.novo_cliente() as client:
        if match_repo:
            try:
                resp.update(_repo_ao_vivo(client, match_repo.group(1), match_repo.group(2)))
            except gh.SemAcessoGithub as e:
                resp.update(tipo="repo", erro=str(e))
            except httpx.HTTPError:
                resp.update(erro="Não foi possível conectar ao GitHub")
        elif pr:
            resp.update(_pr_ao_vivo(db, client, *pr, acontecimentos))
        for ligada in automaticas:
            alvo = gh.pr_do_link(ligada.url)
            dados = _pr_ao_vivo(db, client, *alvo, acontecimentos) if alvo else {"tipo": "pr", "erro": NAO_RECONHECIDO}
            resp["automaticas"].append({**dados, "chave": ligada.chave, "url": dados.get("url") or ligada.url,
                                        "ligado_em": ligada.ligado_em})
    db.commit()  # o que acabou de vir do GitHub também vale pro sinal do quadro
    for chave, eventos, titulo in acontecimentos:
        github_eventos.registrar_eventos(db, chave, eventos, titulo)
    resp["eventos"] = _eventos_do_card(db, card_id)
    return resp


class PrDesligada(BaseModel):
    chave: str = Field(..., max_length=300)


# tira do card uma PR que se ligou pelo código (citado por engano). A
# varredura não liga de novo; pra voltar, é só pôr o link dela no card.
# Mesma permissão de mudar o link do GitHub: editar_card.
@router.post("/cards/{card_id}/github/desligar")
def desligar_pr(card_id: str, body: PrDesligada, db: Session = Depends(get_db),
                current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)
    if "editar_card" not in get_user_permissions(db, current_user.id):
        raise HTTPException(status_code=403, detail="Sem permissão para mudar o GitHub deste card")
    ligada = db.query(CardPrDB).filter(CardPrDB.card_id == card_id, CardPrDB.chave == body.chave,
                                       CardPrDB.desligado_por == None).first()  # noqa: E711
    if not ligada:
        raise HTTPException(status_code=404, detail="Esse pull request não está ligado ao card")
    ligada.desligado_por = current_user.nome
    ligada.desligado_em = datetime.now().isoformat()
    _mk_log(db, card_id, db_card.titulo, current_user.nome, "github_pr_desligado", valor_antigo=ligada.url)
    db.commit()
    return {"ok": True}
