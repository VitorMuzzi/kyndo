"""Cards do quadro: listar, criar, editar, reordenar, seguir, excluir, fundir,
clonar/transferir pra outro painel e marcar como visto (card e etapa). Rotas /cards/*.

Cada campo da edição tem sua permissão (ver _revert_unauthorized_fields), e
card em coluna escondida pro cargo responde 404."""
import uuid
from datetime import datetime, timedelta
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import get_db
from models import (CardDB, CardPrDB, CardSeenDB, CardSeguidorDB, ColumnDB, GithubPrDB, ItemSeenDB, SuggestionDB,
                    TimeEntryDB, UserDB)
from schemas import CardMergeRequest, CardReorderItem, CardSchema
from security import get_current_user
from audit import (_mk_log, carimbar_autoria_checklist, log_card_created, log_card_deleted, process_card_update,
                   sanitize_checklist, sanitize_secoes)
from card_merge import CONFIRMACAO, confirmacao_valida, fundir_cards
from codigos import codigo_do_card, prefixo_do_painel, proximo_numero
from lixeira import excluir_card
import notificacoes
import transferencia
from rbac import filter_checklist_for_permission, get_user_permissions, get_visible_column_ids, is_superadmin, require_permission
import github_cliente as gh
from routers.github import validar_github_url

router = APIRouter()


def _assert_card_visible(db, current_user, db_card):
    """Card numa coluna que a pessoa não vê não existe pra ela — 404, não
    403, pra um cargo restrito nem conseguir testar se o card existe."""
    visible = get_visible_column_ids(db, current_user.id)
    if visible is not None and db_card.status not in visible:
        raise HTTPException(status_code=404, detail="Card não encontrado")


# None e "" contam como iguais na comparação
def _norm(v):
    return v or ""


def _merge_comentarios_for_permission(old_comentarios, new_comentarios, can_edit: bool, usuario=None):
    """Sem `editar_card`, comentário só entra — nunca some nem muda. Mantém a
    lista guardada exatamente como está e deixa passar só os ids inéditos.

    Com `editar_card` dá pra remover comentário de qualquer um (isso fica no
    log), mas o texto de um comentário só o autor muda: diff_comentarios não
    registra edição, então reescrever o que outra pessoa disse não deixaria
    rastro. Comentário alheio que veio alterado volta como estava gravado."""
    if can_edit:
        guardados_por_id = {c.get("id"): c for c in (old_comentarios or []) if isinstance(c, dict)}
        resultado = []
        for c in new_comentarios or []:
            antigo = guardados_por_id.get(c.get("id")) if isinstance(c, dict) else None
            if antigo is not None and antigo.get("autor") != usuario:
                resultado.append(antigo)
            else:
                resultado.append(c)
        return resultado
    guardados = [c for c in (old_comentarios or []) if isinstance(c, dict)]
    ids_guardados = {c.get("id") for c in guardados}
    novos = [
        c for c in (new_comentarios or [])
        if isinstance(c, dict) and c.get("id") not in ids_guardados
    ]
    return guardados + novos


def _data_do_comentario(agora=None):
    """Mesmo formato que o front gravava (toLocaleDateString('pt-BR') com hora
    e minuto): "30/12/2026, 14:05"."""
    return (agora or datetime.now()).strftime("%d/%m/%Y, %H:%M")


def _comentarios_recebidos(comentarios):
    """Só comentários de verdade seguem adiante: dict com id em texto (ou sem
    id, como os antigos). Um id lista/dict dava TypeError (500) ao procurar o
    comentário nos já gravados."""
    return [
        c for c in (comentarios or [])
        if isinstance(c, dict) and (c.get("id") is None or isinstance(c.get("id"), str))
    ]


def _checklist_recebido(checklist):
    """Etapas e sub-etapas sem id em texto caem fora antes de qualquer
    comparação por id (um id lista/dict dava TypeError, 500). A limpeza
    completa (sanitize_checklist) já descartava essas etapas mesmo; aqui só
    acontece antes, pra cobrir também o caminho de quem só conclui etapas."""
    limpo = []
    for item in checklist if isinstance(checklist, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        subs = item.get("subetapas")
        subs = [s for s in subs if isinstance(s, dict) and isinstance(s.get("id"), str)] if isinstance(subs, list) else []
        limpo.append({**item, "subetapas": subs})
    return limpo


def _carimbar_comentarios(old_comentarios, new_comentarios, usuario, agora=None):
    """Autor e data de um comentário nunca vêm do cliente: comentário novo é
    de quem está logado e tem a data de agora; os que já existiam mantêm o
    autor e a data gravados — senão dava pra comentar "como" outra pessoa,
    reescrever quem disse o quê ou pôr qualquer data na conversa."""
    gravados = {c.get("id"): c for c in (old_comentarios or []) if isinstance(c, dict)}
    data_nova = _data_do_comentario(agora)
    resultado = []
    for c in _comentarios_recebidos(new_comentarios):
        antigo = gravados.get(c.get("id"))
        if antigo is None:
            resultado.append({**c, "autor": usuario, "data": data_nova})
            continue
        c = {**c, "autor": antigo.get("autor")}
        if "data" in antigo:
            c["data"] = antigo["data"]
        else:
            c.pop("data", None)  # comentário antigo sem data continua sem
        resultado.append(c)
    return resultado


def _revert_unauthorized_fields(db, db_card, card, current_user):
    """Mexe no `card` (o payload que chegou) no lugar: todo campo que a pessoa
    não pode mudar volta pro valor que está no banco. Reverte calado (sem 403)
    pra que uma edição desatualizada/concorrente de outra pessoa nunca bloqueie
    os campos que ela pode mudar de verdade — um 403 tudo-ou-nada seria falso
    positivo (ver notas do plano de RBAC)."""
    perms = get_user_permissions(db, current_user.id)
    visible = get_visible_column_ids(db, current_user.id)
    col = db.query(ColumnDB).filter(ColumnDB.id == db_card.status).first()
    is_author = db_card.autor == current_user.nome

    # título/descrição: editar_card, ou o autor se o card está em coluna pública
    if _norm(db_card.titulo) != _norm(card.titulo) or _norm(db_card.descricao) != _norm(card.descricao):
        allowed = "editar_card" in perms or (is_author and col is not None and col.publica)
        if not allowed:
            card.titulo = db_card.titulo
            card.descricao = db_card.descricao

    if _norm(db_card.prioridade) != _norm(card.prioridade) and "editar_prioridade" not in perms:
        card.prioridade = db_card.prioridade

    if _norm(db_card.prazo) != _norm(card.prazo) and "editar_prazo" not in perms:
        card.prazo = db_card.prazo

    # mudar de coluna: reordenar_cards e só pra coluna que a pessoa vê
    moving_into_hidden_column = visible is not None and card.status not in visible
    if _norm(db_card.status) != _norm(card.status) and ("reordenar_cards" not in perms or moving_into_hidden_column):
        card.status = db_card.status

    # `ordem` tem endpoint próprio protegido por reordenar_cards; deixá-la
    # passar por aqui daria de graça exatamente o que aquele endpoint cobra.
    if db_card.ordem != card.ordem and "reordenar_cards" not in perms:
        card.ordem = db_card.ordem

    if sorted(db_card.responsaveis or []) != sorted(card.responsaveis or []) and "gerenciar_responsaveis" not in perms:
        card.responsaveis = db_card.responsaveis

    # O link do GitHub vira botão no quadro e é consultado com o token do
    # servidor: mexer nele é edição do card, não algo que qualquer um faz.
    if _norm(db_card.github_url) != _norm(card.github_url) and "editar_card" not in perms:
        card.github_url = db_card.github_url

    # Comentários são append-only pra quem não pode editar o card: um modal
    # desatualizado (ou um payload forjado com lista vazia) apagava a conversa
    # inteira, e diff_comentarios só registra adições — sumia sem log nenhum.
    card.comentarios = _carimbar_comentarios(
        db_card.comentarios,
        _merge_comentarios_for_permission(db_card.comentarios, _comentarios_recebidos(card.comentarios),
                                          can_edit="editar_card" in perms, usuario=current_user.nome),
        current_user.nome,
    )

    # etapas: gerenciar_etapas cria/edita/apaga, concluir_etapas só marca feito
    card.checklist = filter_checklist_for_permission(
        db_card.checklist, _checklist_recebido(card.checklist),
        can_manage="gerenciar_etapas" in perms, can_complete="concluir_etapas" in perms,
    )

    # seções das etapas: só quem gerencia etapas (None = ficam as gravadas)
    if "gerenciar_etapas" not in perms:
        card.secoes = None

    # recorrência também é coisa de gerenciar_etapas
    if (bool(db_card.recorrente) != card.recorrente or db_card.recorrencia_dias != card.recorrencia_dias) and "gerenciar_etapas" not in perms:
        card.recorrente = bool(db_card.recorrente)
        card.recorrencia_dias = db_card.recorrencia_dias


def _nos_do_checklist(checklist):
    """Etapas e sub-etapas, na ordem de leitura."""
    for item in checklist or []:
        yield item
        yield from item.get("subetapas") or []


# marca em cada etapa/sub-etapa se a descrição mudou desde que a pessoa viu
def _annotate_checklist(checklist, item_seen_map):
    def anotar(no):
        no = dict(no)
        versao = no.get("notas_versao", 0) or 0
        iid = no.get("id")
        visto = item_seen_map.get(iid, 0) if isinstance(iid, str) else 0
        no["notas_nao_vista"] = bool(str(no.get("notas") or "").strip()) and versao > visto
        return no

    # O que não for etapa de verdade (gravado antes da limpeza na criação)
    # fica de fora: um card estragado não pode derrubar o quadro de todos.
    annotated = []
    for item in checklist if isinstance(checklist, list) else []:
        if not isinstance(item, dict):
            continue
        item = anotar(item)
        subs = item.get("subetapas")
        item["subetapas"] = [anotar(s) for s in subs if isinstance(s, dict)] if isinstance(subs, list) else []
        annotated.append(item)
    return annotated


from rbac import pode_ver_etapas  # noqa: E402,F401  (a regra mora em rbac.py; usada aqui e na transferência)


# JSON do card pra pessoa logada (com contagem de alterações não vistas).
# Sem `ve_etapas`, etapas e seções saem vazias: a permissão não é só de tela.
def _serialize_card(c: CardDB, visto_versao, item_seen_map, sugestoes_pendentes=0, ve_etapas=True):
    alteracoes_nao_vistas = max(0, (c.alteracoes or 0) - (visto_versao or 0))
    return {
        "id": c.id, "titulo": c.titulo, "descricao": c.descricao, "status": c.status,
        "prioridade": c.prioridade, "autor": c.autor, "prazo": c.prazo,
        "data_criacao": c.data_criacao,
        "checklist": _annotate_checklist(c.checklist, item_seen_map) if ve_etapas else [],
        "secoes": (c.secoes or []) if ve_etapas else [],
        "comentarios": c.comentarios,
        "responsaveis": c.responsaveis, "github_url": c.github_url, "ordem": c.ordem, "numero": c.numero,
        "updated_em": c.updated_em,
        "alteracoes_nao_vistas": alteracoes_nao_vistas,
        "nao_visto": alteracoes_nao_vistas > 0,
        # Aviso separado do de "não visto": este não é por pessoa e não some
        # quando alguém lê — sugestão é pedido de decisão, então fica aceso
        # até aceitarem ou recusarem. Vem 0 pra quem não pode decidir.
        "sugestoes_pendentes": sugestoes_pendentes,
        "recorrente": bool(c.recorrente), "recorrencia_dias": c.recorrencia_dias,
        "recorrencia_coluna_reset": c.recorrencia_coluna_reset, "recorrencia_proximo_reset": c.recorrencia_proximo_reset,
    }


# retrato dos campos de recorrência (pro log e pra desfazer)
def recorrencia_de(card):
    return {
        "recorrente": bool(card.recorrente), "recorrencia_dias": card.recorrencia_dias,
        "recorrencia_coluna_reset": card.recorrencia_coluna_reset,
        "recorrencia_proximo_reset": card.recorrencia_proximo_reset,
    }


# desmarca todas as etapas e sub-etapas (recomeço da tarefa recorrente)
def _reset_checklist_progress(checklist):
    reiniciado = []
    for item in checklist or []:
        item = dict(item)
        item["concluido"] = False
        item["concluidoPor"] = None
        item["subetapas"] = [{**s, "concluido": False, "concluidoPor": None} for s in (item.get("subetapas") or [])]
        reiniciado.append(item)
    return reiniciado


def _apply_due_recurrences(db):
    """Reabre os cards recorrentes cujo período venceu. É conferido a cada
    leitura, não por um agendador em segundo plano (o app não tem cron).
    Se o servidor ficou parado mais de um período, avança o proximo_reset em
    loop até alcançar o presente, então o card reinicia no máximo uma vez
    por chamada, não importa quanto tempo passou."""
    now = datetime.now()
    now_iso = now.isoformat()
    due = db.query(CardDB).filter(
        CardDB.recorrente == True, CardDB.recorrencia_proximo_reset != None,  # noqa: E711,E712
        CardDB.recorrencia_proximo_reset <= now_iso,
    ).all()
    if not due:
        return
    for card in due:
        antes = {"checklist": card.checklist, "status": card.status}
        card.checklist = _reset_checklist_progress(card.checklist)
        dias = max(1, card.recorrencia_dias or 1)  # linha antiga com valor inválido não pode travar o loop abaixo
        # volta pra coluna configurada, se ela ainda existir
        if card.recorrencia_coluna_reset and db.query(ColumnDB).filter(ColumnDB.id == card.recorrencia_coluna_reset).first():
            card.status = card.recorrencia_coluna_reset
        proximo = datetime.fromisoformat(card.recorrencia_proximo_reset)
        while proximo <= now:
            proximo += timedelta(days=dias)
        card.recorrencia_proximo_reset = proximo.isoformat()
        card.alteracoes = (card.alteracoes or 0) + 1
        card.updated_em = now_iso
        _mk_log(db, card.id, card.titulo, "sistema", "tarefa_recorrente_reiniciada", detalhe=f"checklist reiniciado (recorrência de {dias} dia{'s' if dias != 1 else ''})",
                reversao={"antes": antes, "depois": {"checklist": card.checklist, "status": card.status}})
    db.commit()


# lista os cards das colunas que a pessoa vê — qualquer logado
@router.get("/cards")
def get_cards(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    _apply_due_recurrences(db)
    all_cards = db.query(CardDB).all()
    visible = get_visible_column_ids(db, current_user.id)
    if visible is not None:
        all_cards = [c for c in all_cards if c.status in visible]
    # até que versão a pessoa já viu cada card e cada etapa
    seen_map = {s.card_id: s.visto_versao for s in db.query(CardSeenDB).filter(CardSeenDB.user_id == current_user.id).all()}
    item_seen_map = {}
    for r in db.query(ItemSeenDB).filter(ItemSeenDB.user_id == current_user.id).all():
        item_seen_map.setdefault(r.card_id, {})[r.item_id] = r.visto_versao

    # Contagem numa consulta agregada só — por card seria N+1 num board inteiro.
    # Quem não decide sugestão não recebe o aviso: não teria o que fazer com ele.
    perms = get_user_permissions(db, current_user.id)
    ve_etapas = pode_ver_etapas(perms)
    pendentes = {}
    if "decidir_sugestoes" in perms:
        pendentes = dict(
            db.query(SuggestionDB.card_id, func.count(SuggestionDB.id))
            .filter(SuggestionDB.status == "pendente")
            .group_by(SuggestionDB.card_id)
            .all()
        )

    sigo = {s.card_id for s in db.query(CardSeguidorDB).filter(CardSeguidorDB.user_id == current_user.id).all()}
    # Só se tem alguém com o cronômetro ligado no card, não quem — pro filtro do quadro.
    rodando = {card_id for (card_id,) in db.query(TimeEntryDB.card_id).filter(TimeEntryDB.fim == None).all()}  # noqa: E711
    # Sinal das PRs do card (a do link e as ligadas pelo código), do cache que
    # a atualização em segundo plano mantém: o quadro nunca chama o GitHub.
    prs = {g.chave: g.resumo for g in db.query(GithubPrDB).all()}
    pelo_codigo = {}
    for card_id, chave in db.query(CardPrDB.card_id, CardPrDB.chave).filter(CardPrDB.desligado_por == None).all():  # noqa: E711
        pelo_codigo.setdefault(card_id, []).append(chave)
    prefixo = prefixo_do_painel(db)

    def sinal_github(c):
        pr = gh.pr_do_link(c.github_url)
        chaves = [gh.chave_da_pr(*pr)] if pr else []
        chaves += [k for k in pelo_codigo.get(c.id, []) if k not in chaves]
        return gh.sinal_dos_prs([prs.get(k) for k in chaves])

    return [
        {**_serialize_card(c, seen_map.get(c.id), item_seen_map.get(c.id, {}), pendentes.get(c.id, 0), ve_etapas),
         "codigo": codigo_do_card(prefixo, c.numero),
         "seguindo": c.id in sigo, "trabalhando_agora": c.id in rodando, "github": sinal_github(c)}
        for c in all_cards
    ]


# cria card — qualquer logado em coluna pública; privada pede criar_card_coluna_privada
@router.post("/cards")
def create_card(card: CardSchema, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    visible = get_visible_column_ids(db, current_user.id)
    if visible is not None and card.status not in visible:
        raise HTTPException(status_code=404, detail="Coluna não encontrada")

    col = db.query(ColumnDB).filter(ColumnDB.id == card.status).first()
    perms = get_user_permissions(db, current_user.id)
    if not (col is not None and col.publica) and "criar_card_coluna_privada" not in perms:
        raise HTTPException(status_code=403, detail="Sem permissão para criar card nesta coluna")

    now = datetime.now()
    data_atual = now.strftime("%d/%m/%Y")
    now_iso = now.isoformat()
    max_ordem = db.query(CardDB).filter(CardDB.status == card.status).count()  # entra no fim da coluna
    # Mesmas regras da edição: recorrência exige gerenciar_etapas e escolher
    # responsáveis exige gerenciar_responsaveis — criar não pode ser a porta
    # dos fundos do que editar cobra.
    recorrente = bool(card.recorrente and card.recorrencia_dias) and "gerenciar_etapas" in perms
    responsaveis = card.responsaveis if (card.responsaveis and "gerenciar_responsaveis" in perms) else [current_user.nome]
    # Idem pra prioridade, prazo, etapas e link do GitHub: sem a permissão, o
    # card nasce com o padrão em vez do que veio no payload.
    prioridade = card.prioridade if "editar_prioridade" in perms else "Normal"
    prazo = card.prazo if "editar_prazo" in perms else ""
    secoes = sanitize_secoes(card.secoes) if "gerenciar_etapas" in perms else []
    # Mesma limpeza da edição: só campos conhecidos, textos com teto, sub-etapas
    # em lista e etapa apontando pra seção que não veio junto fica sem seção.
    # Sem isso, um card criado com sub-etapas malformadas derrubava o quadro
    # inteiro (GET /cards) de todo mundo que vê a coluna.
    checklist = sanitize_checklist(card.checklist, None, {s["id"] for s in secoes}) if "gerenciar_etapas" in perms else []
    github_url = validar_github_url(card.github_url) if "editar_card" in perms else ""
    novo = CardDB(
        id=f"card-{uuid.uuid4().hex[:8]}",
        titulo=card.titulo,
        descricao=card.descricao,
        status=card.status,
        prioridade=prioridade,
        # Autoria é sempre de quem está logado, nunca do payload.
        autor=current_user.nome,
        prazo=prazo,
        data_criacao=data_atual,
        checklist=carimbar_autoria_checklist(checklist, None, current_user.nome),
        secoes=secoes,
        comentarios=_carimbar_comentarios(None, card.comentarios, current_user.nome),
        responsaveis=responsaveis,
        github_url=github_url or None,
        numero=proximo_numero(db),
        ordem=max_ordem,
        updated_em=now_iso,
        recorrente=recorrente,
        recorrencia_dias=card.recorrencia_dias if recorrente else None,
        recorrencia_coluna_reset=card.status if recorrente else None,
        recorrencia_proximo_reset=(now + timedelta(days=card.recorrencia_dias)).isoformat() if recorrente else None,
    )
    db.add(novo)
    log_card_created(db, novo, current_user.nome)
    # O badge conta EDIÇÕES não vistas (alteracoes - visto_versao); card novo tem
    # zero edições, então ninguém ganha badge ainda. A linha de "visto" do
    # criador ancora a base dele em 0.
    db.add(CardSeenDB(card_id=novo.id, user_id=current_user.id, visto_em=now_iso, visto_versao=0))
    # As notas das etapas são de quem criou: nascem vistas para ela (sem isso,
    # o próprio autor via o aviso de nota nova na etapa que acabou de escrever).
    for item in _nos_do_checklist(novo.checklist or []):
        if "notas_versao" in item:
            db.add(ItemSeenDB(card_id=novo.id, item_id=item["id"], user_id=current_user.id,
                              visto_versao=item.get("notas_versao", 0) or 0))
    db.commit()
    db.refresh(novo)
    notificacoes.card_criado(db, novo, current_user)
    db.refresh(novo)  # o aviso faz commit e "esvazia" o objeto; recarrega antes de devolver
    return novo


# salva a nova ordem dos cards (arrastar no quadro) — precisa reordenar_cards
@router.put("/cards/reorder")
def reorder_cards(reorders: List[CardReorderItem], db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("reordenar_cards"))):
    visible = get_visible_column_ids(db, current_user.id)
    for r in reorders:
        card = db.query(CardDB).filter(CardDB.id == r.id).first()
        # card de coluna que a pessoa não vê é ignorado, como se não existisse
        if card and (visible is None or card.status in visible):
            card.ordem = r.ordem
    db.commit()
    return {"ok": True}


# salva o card (modal) — qualquer logado que veja; cada campo checa a própria permissão
@router.put("/cards/{card_id}")
def update_card(card_id: str, card: CardSchema, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if db_card is None:  # card de outro painel (aba desatualizada) ou apagado: não fingir que salvou
        raise HTTPException(status_code=404, detail="Card não encontrado")
    if db_card:
        _assert_card_visible(db, current_user, db_card)
        # Pros avisos por e-mail depois do commit: o que mudou neste salvamento.
        foto_antes = notificacoes.foto_card(db_card)
        # Reverte o que a pessoa não pode mudar ANTES do diff/log, pra que uma
        # mudança não autorizada (ou só desatualizada, de edição concorrente)
        # nunca seja logada nem salva — sem 403 aqui, ver notas do plano de RBAC.
        _revert_unauthorized_fields(db, db_card, card, current_user)
        if _norm(card.github_url) != _norm(db_card.github_url):
            card.github_url = validar_github_url(card.github_url)
        # Compara com o db_card ainda intocado, loga cada mudança atômica e diz
        # se ela é "relevante" (só apagar etapa/sub-etapa é logado mas não conta
        # pro badge da tela inicial).
        sanitized_checklist, meaningful = process_card_update(db, db_card, card, current_user.nome)
        db_card.titulo = card.titulo
        db_card.descricao = card.descricao
        db_card.status = card.status
        db_card.prioridade = card.prioridade
        db_card.prazo = card.prazo
        db_card.checklist = sanitized_checklist
        db_card.secoes = card.secoes  # já limpas por process_card_update
        db_card.comentarios = card.comentarios
        # O fallback usa o autor GUARDADO, não o do payload: com `responsaveis`
        # vazio, confiar no `autor` do cliente deixava qualquer um se colocar
        # como responsável sem passar por gerenciar_responsaveis e sem log.
        db_card.responsaveis = card.responsaveis if card.responsaveis else [db_card.autor]
        db_card.github_url = card.github_url or None
        db_card.ordem = card.ordem
        now_iso = datetime.now().isoformat()

        # recorrência: ligou ou mudou o período -> rearma o próximo reinício a
        # partir de hoje, na coluna atual; desligou -> limpa
        recorrente_novo = bool(card.recorrente and card.recorrencia_dias)
        rearmar = recorrente_novo and (not db_card.recorrente or db_card.recorrencia_dias != card.recorrencia_dias)
        rec_antes = recorrencia_de(db_card)
        if rearmar:
            db_card.recorrencia_coluna_reset = db_card.status
            db_card.recorrencia_proximo_reset = (datetime.now() + timedelta(days=card.recorrencia_dias)).isoformat()
        elif not recorrente_novo and db_card.recorrente:
            db_card.recorrencia_coluna_reset = None
            db_card.recorrencia_proximo_reset = None
        db_card.recorrente = recorrente_novo
        db_card.recorrencia_dias = card.recorrencia_dias if recorrente_novo else None
        if rearmar:
            _mk_log(db, card_id, db_card.titulo, current_user.nome, "recorrencia_configurada", detalhe=f"a cada {card.recorrencia_dias} dia(s), volta para {db_card.status}",
                    reversao={"antes": rec_antes, "depois": recorrencia_de(db_card)})
        elif rec_antes["recorrente"] and not recorrente_novo:
            _mk_log(db, card_id, db_card.titulo, current_user.nome, "recorrencia_desativada",
                    reversao={"antes": rec_antes, "depois": recorrencia_de(db_card)})

        db_card.updated_em = now_iso
        if meaningful:
            db_card.alteracoes = (db_card.alteracoes or 0) + 1
        # Quem editou fez a mudança — não deve aparecer como "não visto" pra ela.
        seen_row = db.query(CardSeenDB).filter(CardSeenDB.card_id == card_id, CardSeenDB.user_id == current_user.id).first()
        if seen_row:
            seen_row.visto_em = now_iso
            seen_row.visto_versao = db_card.alteracoes
        else:
            db.add(CardSeenDB(card_id=card_id, user_id=current_user.id, visto_em=now_iso, visto_versao=db_card.alteracoes))
        # Quem editou acabou de ver as notas de todas as etapas no modal — ancora
        # a base por etapa pra ela não ver badge da própria edição. Quem não vê
        # etapas não viu nada delas: fica de fora.
        ve_etapas = pode_ver_etapas(get_user_permissions(db, current_user.id))
        for item in _nos_do_checklist(sanitized_checklist if ve_etapas else []):
            if "notas_versao" not in item:
                continue  # sub-etapa que nunca teve descrição
            versao = item.get("notas_versao", 0) or 0
            item_row = db.query(ItemSeenDB).filter(
                ItemSeenDB.card_id == card_id, ItemSeenDB.item_id == item["id"], ItemSeenDB.user_id == current_user.id
            ).first()
            if item_row:
                item_row.visto_versao = versao
            else:
                db.add(ItemSeenDB(card_id=card_id, item_id=item["id"], user_id=current_user.id, visto_versao=versao))
        db.commit()
        notificacoes.card_salvo(db, db_card, current_user, foto_antes)
    return {"msg": "atualizado"}


@router.put("/cards/{card_id}/seguir")
def seguir_card(card_id: str, body: dict, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    """{"seguir": true|false} — seguir faz o card entrar no alcance "Meus e
    os que sigo" dos avisos por e-mail. Qualquer logado que veja o card."""
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)
    atual = db.query(CardSeguidorDB).filter(CardSeguidorDB.card_id == card_id, CardSeguidorDB.user_id == current_user.id).first()
    if body.get("seguir") and not atual:
        db.add(CardSeguidorDB(card_id=card_id, user_id=current_user.id))
    elif not body.get("seguir") and atual:
        db.delete(atual)
    db.commit()
    return {"seguindo": bool(body.get("seguir"))}


# exclui card (vai pra lixeira) — excluir_card, ou o autor enquanto está na col-1
@router.delete("/cards/{card_id}")
def delete_card(card_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if db_card is None:  # card de outro painel (aba desatualizada) ou apagado: não fingir que salvou
        raise HTTPException(status_code=404, detail="Card não encontrado")
    if db_card:
        _assert_card_visible(db, current_user, db_card)
        perms = get_user_permissions(db, current_user.id)
        is_author = db_card.autor == current_user.nome
        if "excluir_card" not in perms and not (is_author and db_card.status == "col-1"):
            raise HTTPException(status_code=403, detail="Sem permissão para excluir este card")
        # Vai pra lixeira com tempo, anexos e "lidos" — recuperável por 30 dias
        # pelo log de auditoria. As linhas de anexo saem junto (sem elas o
        # download não acha o arquivo), mas o arquivo fica no disco até expirar.
        lixeira_id = excluir_card(db, db_card, current_user.nome)
        log_card_deleted(db, db_card, current_user.nome, lixeira_id)
        db.commit()
    return {"msg": "deletado"}


# ------------------------------------------------------------ outros painéis

class EnvioDeCard(BaseModel):
    painel_id: str = Field(..., max_length=40)
    coluna_id: str = Field(..., max_length=100)
    modo: str = Field(..., max_length=20)  # "clonar" ou "transferir"


def _card_que_vejo(db, current_user, card_id):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)
    return db_card


# pra onde dá pra mandar o card: painéis e colunas — precisa enviar_cards_paineis
@router.get("/cards/{card_id}/destinos")
def destinos_do_card(card_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    _card_que_vejo(db, current_user, card_id)
    pode = transferencia.pode_enviar(db, current_user)
    if not pode["clonar"]:
        raise HTTPException(status_code=403, detail="Sem permissão: Clonar e transferir cards para outros painéis")
    return {"pode": pode, "paineis": transferencia.destinos(db, current_user)}


# clona ou transfere o card pra coluna de outro painel (regras em transferencia.py)
@router.post("/cards/{card_id}/enviar")
def enviar_card(card_id: str, body: EnvioDeCard, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = _card_que_vejo(db, current_user, card_id)
    return transferencia.enviar_card(db, current_user, db_card, body.painel_id, body.coluna_id, body.modo)


@router.post("/cards/{card_id}/merge")
def merge_card(card_id: str, req: CardMergeRequest, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    """Funde `card_id` (a origem, que desaparece) no card `destino_id`.
    Restrito ao Superadmin do painel e protegido por confirmação digitada — a
    validação da palavra é feita aqui, não só na UI, porque a UI é só o
    primeiro portão. O `role` da conta (administração do site ou papel
    legado) não conta: ele não manda em painel nenhum por si só."""
    if not is_superadmin(db, current_user):
        raise HTTPException(status_code=403, detail="Acesso restrito ao Superadmin do painel")
    if not confirmacao_valida(req.confirmacao):
        raise HTTPException(status_code=400, detail=f'Digite "{CONFIRMACAO}" para confirmar a fusão')
    if card_id == req.destino_id:
        raise HTTPException(status_code=400, detail="Não dá para fundir um card nele mesmo")

    # Card em coluna que a pessoa não vê não existe pra ela (404), nas duas pontas.
    visible = get_visible_column_ids(db, current_user.id)
    origem = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not origem or (visible is not None and origem.status not in visible):
        raise HTTPException(status_code=404, detail="Card de origem não encontrado")
    destino = db.query(CardDB).filter(CardDB.id == req.destino_id).first()
    if not destino or (visible is not None and destino.status not in visible):
        raise HTTPException(status_code=404, detail="Card de destino não encontrado")

    titulo_origem = origem.titulo
    resumo = fundir_cards(db, origem, destino, current_user.nome)

    # Quem fundiu acabou de ver o resultado — não deve pegar o próprio badge.
    now_iso = datetime.now().isoformat()
    seen_row = db.query(CardSeenDB).filter(
        CardSeenDB.card_id == destino.id, CardSeenDB.user_id == current_user.id
    ).first()
    if seen_row:
        seen_row.visto_em = now_iso
        seen_row.visto_versao = destino.alteracoes
    else:
        db.add(CardSeenDB(card_id=destino.id, user_id=current_user.id, visto_em=now_iso, visto_versao=destino.alteracoes))

    db.commit()
    return {"ok": True, "destino_id": destino.id, "titulo_origem": titulo_origem, "resumo": resumo}


# marca o card como visto (zera o badge) — qualquer logado que veja
@router.post("/cards/{card_id}/seen")
def mark_card_seen(card_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)
    now_iso = datetime.now().isoformat()
    row = db.query(CardSeenDB).filter(CardSeenDB.card_id == card_id, CardSeenDB.user_id == current_user.id).first()
    if row:
        row.visto_em = now_iso
        row.visto_versao = db_card.alteracoes
    else:
        db.add(CardSeenDB(card_id=card_id, user_id=current_user.id, visto_em=now_iso, visto_versao=db_card.alteracoes))
    db.commit()
    return {"ok": True}


# marca a descrição de uma etapa como vista — qualquer logado que veja o card
@router.post("/cards/{card_id}/items/{item_id}/seen")
def mark_item_seen(card_id: str, item_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)
    item = next((i for i in _nos_do_checklist(db_card.checklist) if i.get("id") == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Etapa não encontrada")
    versao = item.get("notas_versao", 0) or 0
    row = db.query(ItemSeenDB).filter(
        ItemSeenDB.card_id == card_id, ItemSeenDB.item_id == item_id, ItemSeenDB.user_id == current_user.id
    ).first()
    if row:
        row.visto_versao = versao
    else:
        db.add(ItemSeenDB(card_id=card_id, item_id=item_id, user_id=current_user.id, visto_versao=versao))
    db.commit()
    return {"ok": True}
