"""Integração com o GitHub: mostra no card a PR (situação, revisões, CI e
commits) ou os commits do repositório ligado. Rota GET /cards/{id}/github.

A conversa com a API (App ou token, resumo da PR) fica em github_cliente.py;
aqui é a rota e a validação do link gravado no card. Cada consulta de PR
também atualiza o cache do quadro (github_prs)."""
import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import github_cliente as gh
from database import get_db
from github_atualizacao import guardar
from github_cliente import PR_URL_RE, REPO_URL_RE  # noqa: F401 — outros módulos importam daqui
from models import CardDB, UserDB
from rbac import get_visible_column_ids
from security import get_current_user

router = APIRouter()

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


def _info_do_repo(client, owner, repo):
    """Card apontando pro repositório: commits recentes do branch padrão."""
    cab = gh.cabecalhos(client, owner)
    r = client.get(f"{gh.GITHUB_API}/repos/{owner}/{repo}", headers=cab)
    if r.status_code == 404:
        return {"tipo": "repo", "erro": gh.msg_nao_encontrado("Repositório não encontrado")}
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
    # tem commit nenhum.
    if r_commits.status_code == 403:
        return {**dados, "erro": "Falta a permissão de leitura de Conteúdo (Contents) neste repositório, "
                                 "que é o que a API exige pra listar commits. Alternativa: aponte o card "
                                 "para uma pull request (github.com/dono/repo/pull/123)."}
    if r_commits.status_code != 200:
        return {**dados, "erro": f"GitHub retornou {r_commits.status_code} ao listar os commits"}
    return {**dados, "commits": gh.serializa_commits(r_commits.json())}  # já vem do mais novo pro mais velho


# dados do GitHub do link do card (PR ou repo) — qualquer logado que veja o card
@router.get("/cards/{card_id}/github")
def get_github_info(card_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)

    url = (db_card.github_url or "").strip()
    if not url:
        return {"linked": False}

    pr = gh.pr_do_link(url)
    match_repo = None if pr else REPO_URL_RE.match(url)
    modo = gh.modo()
    if not pr and not match_repo:
        # Link gravado antes da validação: avisa em vez de sumir com a seção.
        return {"linked": True, "configurado": bool(modo),
                "erro": "Link do GitHub não reconhecido. Use github.com/dono/repo ou github.com/dono/repo/pull/123"}
    if not modo:  # servidor sem App nem token: a tela avisa que falta configurar
        return {"linked": True, "configurado": False, "aviso": gh.aviso_de_configuracao()}

    base = {"linked": True, "configurado": True, "ci_disponivel": modo == "app"}
    try:
        with gh.novo_cliente() as client:
            if match_repo:
                return {**base, **_info_do_repo(client, match_repo.group(1), match_repo.group(2))}
            resumo = gh.resumo_da_pr(client, *pr, com_commits=True)
    except gh.SemAcessoGithub as e:
        return {**base, "tipo": "repo" if match_repo else "pr", "erro": str(e)}
    except httpx.HTTPError:
        return {**base, "erro": "Não foi possível conectar ao GitHub"}

    # o que acabou de vir do GitHub também vale pro sinal do quadro
    guardar(db, gh.chave_da_pr(*pr), None if "erro" in resumo else resumo, resumo.get("erro"))
    db.commit()
    return {**base, "tipo": "pr", **resumo}
