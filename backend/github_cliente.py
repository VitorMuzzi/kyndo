"""Conversa com a API do GitHub: autenticação e o resumo de uma pull request.

Quem usa: routers/github.py (seção GitHub do card, buscada na hora) e
github_atualizacao.py (de 5 em 5 minutos procura PRs que citam o código de
um card e guarda o resumo das PRs abertas em github_prs, pro quadro mostrar o
sinal do card sem chamar o GitHub).

Autenticação, nesta ordem:
1. GitHub App (GITHUB_APP_ID + a chave privada .pem): o servidor assina um JWT
   com a chave e troca por um token da instalação na organização, que vale 1h
   e é renovado sozinho. Só o App lê o CI (a Checks API, onde o GitHub
   Actions reporta, não aceita token pessoal).
2. GITHUB_TOKEN (token pessoal fine-grained, só leitura): tudo menos o CI.
Sem nenhum dos dois a integração fica desligada.

Limite de uso: com a cota da API estourada, as chamadas daquela cota param
até o GitHub liberar (pausado/limite_estourado), e a seção do card usa um
cache curto em memória (CacheCurto) em vez de chamar a cada abertura."""
import copy
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from datetime import datetime

import httpx
import jwt

log = logging.getLogger("kyndo.github")

_AQUI = os.path.dirname(os.path.abspath(__file__))
GITHUB_API = "https://api.github.com"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
GITHUB_APP_ID = os.getenv("GITHUB_APP_ID", "")
# Caminho do .pem baixado na criação do App (relativo = dentro de backend/).
GITHUB_APP_CHAVE = os.getenv("GITHUB_APP_CHAVE", "") or "github-app.pem"
TIMEOUT = 10

# Dois formatos de link aceitos, e a ordem importa: PR primeiro, senão a de
# repo poderia engolir o começo de uma URL de pull request.
# Dono e repositório só com os caracteres que o GitHub aceita: `[^/]+`
# deixaria passar "..", "?" e "#", que mudariam o caminho chamado na API.
PR_URL_RE = re.compile(r"^https?://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)/pull/(\d+)/?$", re.I)
REPO_URL_RE = re.compile(r"^https?://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$", re.I)

_CABECALHOS_BASE = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


class SemAcessoGithub(Exception):
    """O App não está instalado na organização do link, ou a chave/ID não valem."""


# ------------------------------------------------------------ configuração

def _caminho_da_chave():
    return GITHUB_APP_CHAVE if os.path.isabs(GITHUB_APP_CHAVE) else os.path.join(_AQUI, GITHUB_APP_CHAVE)


def modo():
    """'app', 'token' ou '' (integração desligada)."""
    if GITHUB_APP_ID and os.path.isfile(_caminho_da_chave()):
        return "app"
    return "token" if GITHUB_TOKEN else ""


_chaves_ja_avisadas = set()  # caminhos do .pem que já foram pro log (uma vez por caminho)


def aviso_de_configuracao():
    """Explica por que a integração está desligada, quando dá pra saber. Vai
    pra qualquer pessoa que abre um card com link: o caminho da chave no
    servidor fica só no log."""
    if GITHUB_APP_ID and not os.path.isfile(_caminho_da_chave()):
        caminho = _caminho_da_chave()
        if caminho not in _chaves_ja_avisadas:
            _chaves_ja_avisadas.add(caminho)
            log.warning("GITHUB_APP_ID está no .env, mas a chave do GitHub App não foi encontrada em %s", caminho)
        return "GITHUB_APP_ID está no .env, mas a chave do App não foi encontrada no servidor."
    return "Integração com GitHub não configurada no servidor (falta o GitHub App ou o GITHUB_TOKEN)."


def pr_do_link(url):
    """(dono, repo, número) se o link é de uma PR, senão None."""
    m = PR_URL_RE.match((url or "").strip())
    return (m.group(1), m.group(2), int(m.group(3))) if m else None


def chave_da_pr(dono, repo, numero):
    """Identificador da PR no cache (github_prs): "dono/repo#123", minúsculo."""
    return f"{dono}/{repo}#{numero}".lower()


# ------------------------------------------------------------ autenticação

_instalacoes = {}  # dono (minúsculo) -> id da instalação do App nele
_tokens = {}  # id da instalação -> (token, quando expira em epoch)
_trava = threading.Lock()  # o agendador e as requisições pedem token ao mesmo tempo


def _jwt_do_app():
    """JWT de 9 minutos assinado com a chave do App (o GitHub aceita até 10)."""
    try:
        with open(_caminho_da_chave(), "rb") as f:
            chave = f.read()
        agora = int(time.time())
        # iat 60s no passado: tolera o relógio do servidor um pouco adiantado
        return jwt.encode({"iat": agora - 60, "exp": agora + 9 * 60, "iss": str(GITHUB_APP_ID)}, chave, algorithm="RS256")
    except (OSError, ValueError, TypeError, jwt.PyJWTError) as e:  # PyJWTError: arquivo que não é chave privada
        raise SemAcessoGithub("A chave do GitHub App não pôde ser lida (confira o arquivo .pem).") from e


def _epoch(iso):
    try:
        return datetime.fromisoformat((iso or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


def _token_da_instalacao(client, dono):
    """Token da instalação do App na organização (ou conta) `dono`, guardado
    até faltar 5 minutos pra expirar."""
    with _trava:
        dono_min = dono.lower()
        instalacao = _instalacoes.get(dono_min)
        token, expira = _tokens.get(instalacao, (None, 0))
        if token and expira - time.time() > 300:
            return token
        cab = {**_CABECALHOS_BASE, "Authorization": f"Bearer {_jwt_do_app()}"}
        if instalacao is None:
            r = client.get(f"{GITHUB_API}/orgs/{dono}/installation", headers=cab)
            if r.status_code == 404:  # não é organização: tenta como conta pessoal
                r = client.get(f"{GITHUB_API}/users/{dono}/installation", headers=cab)
            if r.status_code == 401:
                raise SemAcessoGithub("O GitHub recusou o App (confira o GITHUB_APP_ID e a chave .pem).")
            if r.status_code != 200:
                raise SemAcessoGithub(f"O GitHub App do Kyndo não está instalado em “{dono}”.")
            instalacao = r.json()["id"]
            _instalacoes[dono_min] = instalacao
        r = client.post(f"{GITHUB_API}/app/installations/{instalacao}/access_tokens", headers=cab)
        if r.status_code != 201:
            _instalacoes.pop(dono_min, None)  # instalação removida: descobre de novo na próxima
            raise SemAcessoGithub(f"O GitHub App do Kyndo não está instalado em “{dono}”.")
        dados = r.json()
        _tokens[instalacao] = (dados["token"], _epoch(dados.get("expires_at")) or time.time() + 3000)
        return dados["token"]


def cabecalhos(client, dono):
    """Cabeçalhos da API com a autenticação do modo atual."""
    cab = dict(_CABECALHOS_BASE)
    m = modo()
    if m == "app":
        cab["Authorization"] = f"Bearer {_token_da_instalacao(client, dono)}"
    elif m == "token":
        cab["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return cab


def novo_cliente():
    return httpx.Client(timeout=TIMEOUT, follow_redirects=True)


def msg_nao_encontrado(o_que):
    """404 do GitHub: no repo privado é também o que volta sem permissão."""
    if modo() == "app":
        return f"{o_que} (confira o link e se o GitHub App do Kyndo tem acesso a esse repositório)"
    return f"{o_que} (verifique o link ou as permissões do token)"


# ------------------------------------------------------------ resumo da PR

def serializa_commits(commits_raw, mais_recente_primeiro=True):
    """Commits da API reduzidos ao que a tela mostra, sempre do mais novo pro mais velho."""
    itens = list(commits_raw) if isinstance(commits_raw, list) else []
    if mais_recente_primeiro is False:
        itens = list(reversed(itens))
    return [
        {
            "sha": c["sha"][:7],
            "titulo": (c.get("commit", {}).get("message") or "").split("\n")[0],
            "autor": (c.get("author") or {}).get("login") or c.get("commit", {}).get("author", {}).get("name") or "?",
            "data": c.get("commit", {}).get("author", {}).get("date"),
            "url": c.get("html_url"),
        }
        for c in itens
    ]


def _resumo_das_revisoes(pr, revisoes_raw):
    """Última decisão de cada revisor. Comentário solto não muda a decisão, e
    quem foi chamado de novo pra revisar volta a contar como pendente."""
    decisao = {}
    for rev in revisoes_raw if isinstance(revisoes_raw, list) else []:
        login = (rev.get("user") or {}).get("login")
        if login and rev.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            decisao[login] = rev["state"]
    pedidos = [u.get("login") for u in pr.get("requested_reviewers") or [] if u.get("login")]
    pedidos += [t.get("name") for t in pr.get("requested_teams") or [] if t.get("name")]
    aprovaram = [u for u, s in decisao.items() if s == "APPROVED" and u not in pedidos]
    pediram_alteracao = [u for u, s in decisao.items() if s == "CHANGES_REQUESTED" and u not in pedidos]
    if pediram_alteracao:
        situacao = "alteracoes"
    elif pedidos:
        situacao = "pendente"
    elif aprovaram:
        situacao = "aprovada"
    else:
        situacao = "sem"  # ninguém foi chamado a revisar
    return {"situacao": situacao, "pedidos": pedidos, "aprovaram": aprovaram, "pediram_alteracao": pediram_alteracao}


_FALHAS = ("failure", "timed_out", "startup_failure", "action_required")
_CONCLUSAO = {"success": "sucesso", "cancelled": "cancelado", "skipped": "pulado", "neutral": "neutro", "stale": "neutro"}


def _resumo_do_ci(check_runs_raw):
    """Jobs do último commit da PR e a situação geral: falha > rodando > sucesso."""
    jobs = []
    runs = check_runs_raw.get("check_runs") if isinstance(check_runs_raw, dict) else None
    for run in runs or []:
        if run.get("status") != "completed":
            situacao = "rodando"
        elif run.get("conclusion") in _FALHAS:
            situacao = "falha"
        else:
            situacao = _CONCLUSAO.get(run.get("conclusion"), "neutro")
        inicio, fim = _epoch(run.get("started_at")), _epoch(run.get("completed_at"))
        jobs.append({
            "nome": run.get("name") or "?", "situacao": situacao, "url": run.get("html_url"),
            "duracao": int(fim - inicio) if inicio and fim and fim >= inicio else None,
        })
    if not jobs:
        return None  # repositório sem CI
    situacoes = {j["situacao"] for j in jobs}
    geral = next((s for s in ("falha", "rodando", "sucesso") if s in situacoes), "neutro")
    ordem = {"falha": 0, "rodando": 1, "cancelado": 2, "sucesso": 3, "neutro": 4, "pulado": 5}
    jobs.sort(key=lambda j: (ordem.get(j["situacao"], 9), j["nome"].lower()))  # o que precisa de atenção primeiro
    return {"situacao": geral, "jobs": jobs}


def calcular_sinal(resumo):
    """Cor do ícone no quadro e os motivos (que viram a dica ao passar o mouse).
    vermelho: precisa de alguém agir; amarelo: esperando; verde: nada pendente."""
    if resumo["estado"] == "mergeada":
        return {"cor": "roxo", "motivos": ["Mergeada"]}
    if resumo["estado"] == "fechada":
        return {"cor": "cinza", "motivos": ["Fechada sem merge"]}
    ci = (resumo.get("ci") or {}).get("situacao")
    revisao = resumo.get("revisao") or {}
    problemas = []
    if ci == "falha":
        problemas.append("CI falhou")
    if revisao.get("situacao") == "alteracoes":
        problemas.append("Alteração pedida por " + ", ".join(revisao["pediram_alteracao"]))
    if resumo.get("conflito"):
        problemas.append("Conflito com o branch de destino")
    espera = []
    if resumo.get("rascunho"):
        espera.append("Rascunho")
    if ci == "rodando":
        espera.append("CI rodando")
    if revisao.get("situacao") == "pendente":
        espera.append("Esperando revisão de " + ", ".join(revisao["pedidos"]))
    if problemas:  # a cor é a do pior, mas a dica conta tudo
        return {"cor": "vermelho", "motivos": problemas + espera}
    if espera:
        return {"cor": "amarelo", "motivos": espera}
    if revisao.get("situacao") == "aprovada":
        return {"cor": "verde", "motivos": ["Aprovada por " + ", ".join(revisao["aprovaram"])]}
    return {"cor": "verde", "motivos": ["Aberta, sem pendências"]}


def _limite_de_uso(resposta):
    """403 do GitHub por limite de uso estourado (e não por falta de permissão)."""
    if (getattr(resposta, "headers", None) or {}).get("x-ratelimit-remaining") == "0":
        return True
    try:
        corpo = resposta.json()
    except Exception:  # noqa: BLE001
        return False
    return isinstance(corpo, dict) and "rate limit" in str(corpo.get("message") or "").lower()


# ------------------------------------------------------------ limite de uso da API
#
# Cada instalação do App (e o token pessoal) tem uma cota por hora. Quando o
# GitHub responde que ela acabou, as chamadas dessa cota param até o horário
# que ele informa (no máximo 1h): repetir a cada abertura de card só gastaria
# a cota que volta e atrasaria a volta pra todo mundo.

PAUSA_PADRAO = 60  # segundos, quando o GitHub não diz até quando
PAUSA_MAXIMA = 3600
_pausas = {}  # cota -> epoch até quando não chamar
_trava_limite = threading.Lock()


def _cota(dono):
    """De quem é o limite: com o App, de cada instalação (dono); com o token pessoal, um só."""
    return (dono or "").lower() if modo() == "app" else "*token*"


def _segundos_de_pausa(resposta):
    cab = getattr(resposta, "headers", None) or {}
    try:
        if cab.get("retry-after"):  # limite secundário (muitas chamadas seguidas)
            espera = float(cab["retry-after"])
        elif cab.get("x-ratelimit-reset") and cab.get("x-ratelimit-remaining") == "0":
            # cota da hora esgotada: epoch em que ela volta. Limite secundário
            # sem retry-after também traz esse cabeçalho, mas da cota que ainda
            # sobra: aí vale a pausa padrão, não esperar a hora inteira.
            espera = float(cab["x-ratelimit-reset"]) - time.time()
        else:
            espera = PAUSA_PADRAO
    except (TypeError, ValueError):
        espera = PAUSA_PADRAO
    return min(max(espera, 10), PAUSA_MAXIMA)


def limite_estourado(resposta, dono):
    """True se a resposta é de limite de uso estourado (403 de limite ou
    429); aí as chamadas dessa cota ficam pausadas (ver pausado)."""
    if resposta.status_code != 429 and not (resposta.status_code == 403 and _limite_de_uso(resposta)):
        return False
    espera = _segundos_de_pausa(resposta)
    with _trava_limite:
        cota = _cota(dono)
        _pausas[cota] = max(_pausas.get(cota, 0), time.time() + espera)
    log.warning("Limite de uso da API do GitHub atingido (%s, cota de %s): pausa de %d s",
                resposta.status_code, dono, espera)
    return True


def pausado(dono):
    """Segundos que faltam da pausa por limite de uso da cota de `dono` (0 = pode chamar)."""
    with _trava_limite:
        resta = _pausas.get(_cota(dono), 0) - time.time()
    return resta if resta > 0 else 0


def msg_limite(status=None):
    """Erro de quando a cota acabou (com o código, se veio de uma resposta)."""
    origem = f" (GitHub retornou {status})" if status else ""
    return f"Limite de uso da API do GitHub atingido{origem}; os dados voltam em alguns minutos."


def _erro_de_limite(status=None):
    return {"erro": msg_limite(status), "limite_de_uso": True}


# ------------------------------------------------------------ cache curto (seção do card)

class CacheCurto:
    """Respostas recentes do GitHub em memória, pra seção GitHub do card não
    chamar a API (4 chamadas por PR) a cada abertura. Até `validade`
    segundos a resposta é usada no lugar da chamada; depois disso só serve
    como "último resultado" enquanto a cota está estourada (até `velho`
    segundos). No máximo `maximo` itens: sai o mais antigo. Só a rota do
    card usa: a atualização em segundo plano sempre busca de novo, porque é
    ela que compara com o resumo anterior e gera os avisos."""

    def __init__(self, validade=90, velho=3600, maximo=300):
        self.validade, self.velho, self.maximo = validade, velho, maximo
        self._itens = OrderedDict()  # chave -> (quando guardou, valor)
        self._trava = threading.Lock()

    def _pegar(self, chave, idade_maxima):
        with self._trava:
            item = self._itens.get(chave)
            if item is None:
                return None
            if time.time() - item[0] >= self.velho:
                del self._itens[chave]
                return None
            if time.time() - item[0] >= idade_maxima:
                return None
            # cópia: quem recebe pode mexer sem estragar o guardado
            return copy.deepcopy(item[1])

    def fresco(self, chave):
        """O valor guardado há menos de `validade` segundos, ou None."""
        return self._pegar(chave, self.validade)

    def ultimo(self, chave):
        """O último valor guardado (mesmo vencido, até `velho` segundos), ou None."""
        return self._pegar(chave, self.velho)

    def guardar(self, chave, valor):
        agora = time.time()
        with self._trava:
            self._itens.pop(chave, None)
            self._itens[chave] = (agora, copy.deepcopy(valor))
            for velha in [k for k, (quando, _) in self._itens.items() if agora - quando >= self.velho]:
                del self._itens[velha]
            while len(self._itens) > self.maximo:
                self._itens.popitem(last=False)  # o mais antigo

    def descartar(self, chave):
        with self._trava:
            self._itens.pop(chave, None)

    def limpar(self):
        with self._trava:
            self._itens.clear()


cache_ao_vivo = CacheCurto()


def limpar_caches():
    """Esquece as respostas guardadas e as pausas por limite de uso (testes)."""
    cache_ao_vivo.limpar()
    with _trava_limite:
        _pausas.clear()


# ------------------------------------------------------------ resumo da PR (busca)

def resumo_da_pr(client, dono, repo, numero, com_commits=False):
    """Busca a PR, as revisões e (com o App, PR aberta) o CI. Devolve o
    resumo, ou {"erro": ...} se o GitHub não entregou a PR (com
    "limite_de_uso": True quando a cota da API acabou: aí nem chama, até a
    pausa passar). Pode levantar SemAcessoGithub e httpx.HTTPError — quem
    chama decide o que mostrar. Sempre busca no GitHub (sem o cache curto)."""
    if pausado(dono):
        return _erro_de_limite()
    cab = cabecalhos(client, dono)
    base = f"{GITHUB_API}/repos/{dono}/{repo}"
    r = client.get(f"{base}/pulls/{numero}", headers=cab)
    if r.status_code == 404:
        return {"erro": msg_nao_encontrado("Pull request não encontrada")}
    if limite_estourado(r, dono):
        return _erro_de_limite(r.status_code)
    if r.status_code != 200:
        return {"erro": f"GitHub retornou {r.status_code}"}
    pr = r.json()
    estado = "mergeada" if pr.get("merged") else ("fechada" if pr.get("state") == "closed" else "aberta")

    # Revisões ou CI que não vieram (limite da API, GitHub instável) são erro
    # da rodada inteira: um resumo "sem revisão"/"sem CI" gravado como se
    # fosse verdade mostrava o sinal errado no quadro e, na rodada seguinte,
    # repetia os avisos de aprovado e de CI falhou como se fossem novos.
    r_rev = client.get(f"{base}/pulls/{numero}/reviews", headers=cab, params={"per_page": 100})
    if limite_estourado(r_rev, dono):
        return _erro_de_limite(r_rev.status_code)
    if r_rev.status_code != 200:
        return {"erro": f"GitHub retornou {r_rev.status_code} nas revisões"}
    revisao = _resumo_das_revisoes(pr, r_rev.json())

    # CI só enquanto a PR está aberta (depois do merge não decide mais nada)
    ci = None
    sha = (pr.get("head") or {}).get("sha")
    if modo() == "app" and estado == "aberta" and sha:
        r_ci = client.get(f"{base}/commits/{sha}/check-runs", headers=cab, params={"per_page": 100})
        # 403: o App foi instalado antes de ganhar a permissão Checks (a
        # organização ainda não aprovou). Fica sem CI, como era antes, em vez
        # de toda PR aberta virar erro em toda rodada. 403 de limite de uso
        # estourado continua erro (o último resumo bom fica guardado).
        if limite_estourado(r_ci, dono):
            return _erro_de_limite(r_ci.status_code)
        if r_ci.status_code == 403:
            ci = None
        elif r_ci.status_code != 200:
            return {"erro": f"GitHub retornou {r_ci.status_code} no CI"}
        else:
            ci = _resumo_do_ci(r_ci.json())

    resumo = {
        "tipo": "pr", "owner": dono, "repo": repo, "numero": numero,
        "titulo": pr.get("title"), "estado": estado, "url": pr.get("html_url"),
        "rascunho": bool(pr.get("draft")),
        # o GitHub calcula "mergeable" com atraso (vem null no começo): só False é conflito
        "conflito": estado == "aberta" and pr.get("mergeable") is False,
        "autor": (pr.get("user") or {}).get("login"),
        "branch_origem": (pr.get("head") or {}).get("ref"), "branch_destino": (pr.get("base") or {}).get("ref"),
        "sha": sha,  # último commit: CI que falha de novo num commit novo é outro aviso (github_eventos.py)
        "criado_em": pr.get("created_at"), "atualizado_em": pr.get("updated_at"),
        "revisao": revisao, "ci": ci,
    }
    resumo["sinal"] = calcular_sinal(resumo)
    if com_commits:
        r_commits = client.get(f"{base}/pulls/{numero}/commits", headers=cab, params={"per_page": 100})
        limite_estourado(r_commits, dono)  # só pausa as próximas: a PR já veio, fica sem a lista de commits
        # Nesse endpoint o GitHub devolve do mais antigo pro mais novo.
        resumo["commits"] = serializa_commits(r_commits.json() if r_commits.status_code == 200 else [],
                                              mais_recente_primeiro=False)
        if r_commits.status_code != 200:
            resumo["commits_incompletos"] = True  # não vai pro cache curto (ver routers/github.py)
    return resumo


def sinal_do_quadro(resumo):
    """O pedaço do resumo guardado de uma PR que o quadro usa (ícone e
    filtros "CI falhando"/"esperando revisão")."""
    if not resumo or "sinal" not in resumo:
        return None
    return {
        "estado": resumo.get("estado"), "cor": resumo["sinal"]["cor"], "motivos": resumo["sinal"]["motivos"],
        "ci": (resumo.get("ci") or {}).get("situacao"), "revisao": (resumo.get("revisao") or {}).get("situacao"),
        "url": resumo.get("url"), "nome": f"{resumo.get('repo')}#{resumo.get('numero')}",
    }


# do que mais pede atenção pro que menos: a cor do ícone é a da pior PR
GRAVIDADE_DA_COR = ["vermelho", "amarelo", "verde", "roxo", "cinza"]


def sinal_dos_prs(resumos):
    """Sinal do card no quadro juntando todas as PRs dele (link e código):
    cor da pior, uma linha de motivo por PR quando há mais de uma, e o link
    da mais urgente. None se nenhuma tem resumo guardado ainda."""
    prs = [s for s in (sinal_do_quadro(r) for r in resumos) if s]
    if not prs:
        return None
    prs.sort(key=lambda p: GRAVIDADE_DA_COR.index(p["cor"]) if p["cor"] in GRAVIDADE_DA_COR else 9)
    if len(prs) == 1:
        motivos = prs[0]["motivos"]
    else:
        motivos = [f"{p['nome']}: {', '.join(p['motivos'])}" for p in prs]
    return {"cor": prs[0]["cor"], "motivos": motivos, "url": prs[0]["url"], "prs": prs}


# ------------------------------------------------------------ varredura (código no PR)

def repositorios_do_app(client):
    """[(dono, repo)] de todos os repositórios que o App enxerga, em todas
    as instalações. Só no modo App (o token pessoal não tem essa lista)."""
    cab = {**_CABECALHOS_BASE, "Authorization": f"Bearer {_jwt_do_app()}"}
    r = client.get(f"{GITHUB_API}/app/installations", headers=cab, params={"per_page": 100})
    if r.status_code == 401:
        raise SemAcessoGithub("O GitHub recusou o App (confira o GITHUB_APP_ID e a chave .pem).")
    if r.status_code != 200:
        raise SemAcessoGithub(f"GitHub retornou {r.status_code} ao listar as instalações do App")
    repos = []
    for inst in r.json() or []:
        dono = (inst.get("account") or {}).get("login")
        if not dono:
            continue
        with _trava:
            _instalacoes[dono.lower()] = inst["id"]  # poupa a busca da instalação no token
        r_repos = client.get(f"{GITHUB_API}/installation/repositories", headers=cabecalhos(client, dono),
                             params={"per_page": 100})
        if r_repos.status_code != 200:
            log.warning("GitHub retornou %s ao listar os repositórios de %s", r_repos.status_code, dono)
            continue
        for repo in (r_repos.json() or {}).get("repositories") or []:
            dono_repo = (repo.get("owner") or {}).get("login") or dono
            if repo.get("name"):
                repos.append((dono_repo, repo["name"]))
    return repos


PRS_POR_VARREDURA = 50  # as mais recém-mexidas de cada repositório


def prs_recentes(client, dono, repo):
    """As PRs mexidas por último no repositório (abertas ou não), com o que
    pode citar o código do card: título e branch. Quem acabou de abrir ou
    renomear uma PR está sempre no topo dessa lista."""
    if pausado(dono):  # cota estourada: este repositório espera a próxima rodada
        return []
    r = client.get(f"{GITHUB_API}/repos/{dono}/{repo}/pulls", headers=cabecalhos(client, dono),
                   params={"state": "all", "sort": "updated", "direction": "desc", "per_page": PRS_POR_VARREDURA})
    if limite_estourado(r, dono):
        return []
    if r.status_code != 200:
        log.warning("GitHub retornou %s ao listar as PRs de %s/%s", r.status_code, dono, repo)
        return []
    return [
        # o link é montado aqui (vira botão na tela), não copiado da resposta
        {"chave": chave_da_pr(dono, repo, p["number"]), "url": f"https://github.com/{dono}/{repo}/pull/{p['number']}",
         "titulo": p.get("title") or "", "branch": (p.get("head") or {}).get("ref") or ""}
        for p in r.json() or [] if p.get("number")
    ]
