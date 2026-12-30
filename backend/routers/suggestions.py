"""Sugestões nos cards: qualquer um que vê o card sugere; quem tem
decidir_sugestoes aceita (aplica o valor no card), recusa ou apaga.
Rotas /cards/{id}/suggestions."""
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from audit import SIMPLE_CARD_FIELDS_MAP, TETO_TEXTO_ETAPA, _mk_log
from database import get_db
from lixeira import excluir_linha
import notificacoes
from models import CardDB, CardSeenDB, SuggestionDB, UserDB
from rbac import get_visible_column_ids, require_permission
from schemas import CardSchema, SuggestionCreate, SuggestionDecision
from security import get_current_user

router = APIRouter()

# Lista fechada dos campos que uma sugestão pode mirar — deixa "status" de
# fora de propósito (mover o card de coluna pularia a lógica de status
# automático do frontend ligada às etapas concluídas), mesmo ele existindo no
# SIMPLE_CARD_FIELDS_MAP (que é só um mapa campo->ação, não lista de permissão).
ALLOWED_SUGGESTION_FIELDS = ("titulo", "descricao", "prioridade", "prazo", "github_url")
PRIORIDADES_VALIDAS = ("Baixa", "Normal", "Alta", "Urgente")


def _teto_no_card(campo):
    """Teto de tamanho do campo no CardSchema (o mesmo que salvar o card
    cobra), lido do próprio schema pra nunca ficar diferente dele."""
    campo_do_schema = CardSchema.model_fields.get(campo)
    for regra in (campo_do_schema.metadata if campo_do_schema else []):
        if getattr(regra, "max_length", None) is not None:
            return regra.max_length
    return None


def _teto_do_campo_alvo(campo_alvo):
    """Até quantos caracteres o valor proposto pode ter: aceitar a sugestão
    grava esse valor no card, que nunca pode passar do próprio teto."""
    if campo_alvo.startswith("etapa:"):
        return TETO_TEXTO_ETAPA
    return _teto_no_card(campo_alvo)


def _exigir_dentro_do_teto(campo_alvo, valor_proposto):
    teto = _teto_do_campo_alvo(campo_alvo)
    if teto is not None and len(valor_proposto or "") > teto:
        raise HTTPException(status_code=400, detail=f"valor_proposto passa do limite do campo ({teto} caracteres)")


# valida o campo alvo da sugestão: um da lista, ou "etapa:<id>"; sem alvo = sugestão só de texto
def _validate_campo_alvo(campo_alvo, valor_proposto):
    if campo_alvo is None:
        return
    if not valor_proposto:
        raise HTTPException(status_code=400, detail="valor_proposto é obrigatório quando campo_alvo é informado")
    if campo_alvo.startswith("etapa:"):
        _exigir_dentro_do_teto(campo_alvo, valor_proposto)
        return
    if campo_alvo not in ALLOWED_SUGGESTION_FIELDS:
        raise HTTPException(status_code=400, detail=f"campo_alvo inválido: {campo_alvo}")
    _exigir_dentro_do_teto(campo_alvo, valor_proposto)
    if campo_alvo == "prioridade" and valor_proposto not in PRIORIDADES_VALIDAS:
        raise HTTPException(status_code=400, detail="valor_proposto inválido para prioridade")
    if campo_alvo == "github_url":
        from routers.github import validar_github_url  # mesmo formato que o card aceita
        validar_github_url(valor_proposto)


def _assert_card_visible(db, current_user, db_card):
    """Mesma trava do routers/cards.py: card numa coluna que a pessoa não vê
    não existe pra ela (responde 404)."""
    visible = get_visible_column_ids(db, current_user.id)
    if visible is not None and db_card.status not in visible:
        raise HTTPException(status_code=404, detail="Card não encontrado")


# JSON da sugestão
def _serialize(s: SuggestionDB):
    return {
        "id": s.id, "card_id": s.card_id, "autor": s.autor, "texto": s.texto,
        "campo_alvo": s.campo_alvo, "valor_proposto": s.valor_proposto, "status": s.status,
        "data": s.data, "decidido_por": s.decidido_por, "decidido_em": s.decidido_em,
        "prazo_entrega": s.prazo_entrega, "motivo_recusa": s.motivo_recusa,
        "identificacao": s.identificacao,
    }


CAMPOS_DECISAO = ("status", "decidido_por", "decidido_em", "prazo_entrega", "motivo_recusa", "valor_anterior")


# retrato da decisão (pro log e pra desfazer)
def decisao_de(s: SuggestionDB):
    return {c: getattr(s, c) for c in CAMPOS_DECISAO}


def apagar_sugestao(db, sugestao, db_card, usuario):
    """Apagar uma sugestão aceita desfaz o que ela aplicou (se ninguém mexeu
    no campo depois). Vai pra lixeira; devolve (lixeira_id, reverteu_campo).
    Não faz commit."""
    reverteu = False
    if sugestao.status == "aceita" and sugestao.campo_alvo and sugestao.valor_anterior is not None:
        reverteu = _revert_suggestion(db, db_card, sugestao.campo_alvo, sugestao.valor_anterior, usuario, sugestao.autor, sugestao.valor_proposto)
    texto = sugestao.texto[:200]
    lixeira_id = excluir_linha(db, "sugestao", sugestao, usuario)
    _mk_log(db, db_card.id, db_card.titulo, usuario, "sugestao_apagada", detalhe=texto,
            lixeira_id=lixeira_id, reversao={"lixeira_id": lixeira_id, "reverteu": reverteu})
    return lixeira_id, reverteu


# conta uma alteração no card (acende o badge dos outros), mas marca como visto pra quem fez
def _bump_card(db, db_card, card_id, current_user, now_iso):
    db_card.alteracoes = (db_card.alteracoes or 0) + 1
    db_card.updated_em = now_iso
    seen_row = db.query(CardSeenDB).filter(CardSeenDB.card_id == card_id, CardSeenDB.user_id == current_user.id).first()
    if seen_row:
        seen_row.visto_em = now_iso
        seen_row.visto_versao = db_card.alteracoes
    else:
        db.add(CardSeenDB(card_id=card_id, user_id=current_user.id, visto_em=now_iso, visto_versao=db_card.alteracoes))


# lista as sugestões do card — qualquer logado que veja o card
@router.get("/cards/{card_id}/suggestions")
def list_suggestions(card_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)
    rows = db.query(SuggestionDB).filter(SuggestionDB.card_id == card_id).order_by(SuggestionDB.data.asc()).all()
    return [_serialize(s) for s in rows]


# cria sugestão (fica pendente) — qualquer logado que veja o card
@router.post("/cards/{card_id}/suggestions")
def create_suggestion(card_id: str, body: SuggestionCreate, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)
    _validate_campo_alvo(body.campo_alvo, body.valor_proposto)
    if not body.identificacao.strip():
        raise HTTPException(status_code=400, detail="identificacao é obrigatória — informe quem está escrevendo")

    now_iso = datetime.now().isoformat()
    nova = SuggestionDB(
        id=f"sug-{uuid.uuid4().hex[:10]}", card_id=card_id, autor=current_user.nome,
        identificacao=body.identificacao.strip(),
        texto=body.texto, campo_alvo=body.campo_alvo, valor_proposto=body.valor_proposto,
        status="pendente", data=now_iso,
    )
    db.add(nova)
    _bump_card(db, db_card, card_id, current_user, now_iso)
    _mk_log(db, card_id, db_card.titulo, current_user.nome, "sugestao_criada", detalhe=f"{body.identificacao.strip()}: {body.texto[:180]}",
            reversao={"sug_id": nova.id})
    db.commit()
    db.refresh(nova)
    notificacoes.sugestao_nova(db, db_card, current_user, nova)
    return _serialize(nova)


def _apply_suggestion(db, db_card, campo_alvo, valor_proposto, usuario, autor_sugestao):
    """Aplica no card o valor proposto da sugestão aceita. Devolve
    (mudou, valor_antigo) — o valor_antigo fica guardado pra restaurar se a
    decisão for revertida depois; o `mudou` decide o badge da tela inicial."""
    detalhe = f"aceitou sugestão de {autor_sugestao}"

    if campo_alvo in SIMPLE_CARD_FIELDS_MAP:
        old = getattr(db_card, campo_alvo) or ""
        novo = valor_proposto or ""
        if old == novo:
            return False, old
        setattr(db_card, campo_alvo, valor_proposto)
        _mk_log(db, db_card.id, db_card.titulo, usuario, SIMPLE_CARD_FIELDS_MAP[campo_alvo], valor_antigo=old, valor_novo=novo, detalhe=detalhe)
        return True, old

    if campo_alvo.startswith("etapa:"):
        item_id = campo_alvo.split(":", 1)[1]
        checklist = db_card.checklist or []
        alvo = next((i for i in checklist if i.get("id") == item_id), None)
        if alvo is None:
            # A etapa foi apagada entre a sugestão e a decisão — loga que nada
            # foi aplicado em vez de fingir que foi.
            _mk_log(db, db_card.id, db_card.titulo, usuario, "sugestao_aceita_sem_aplicar", detalhe=f"etapa não encontrada — {detalhe}")
            return False, None
        old = alvo.get("texto") or ""
        if old == (valor_proposto or ""):
            return False, old
        nova_checklist = []
        for item in checklist:
            item = dict(item)
            if item.get("id") == item_id:
                _mk_log(db, db_card.id, db_card.titulo, usuario, "etapa_editada", detalhe=item.get("texto"), valor_antigo=item.get("texto"), valor_novo=valor_proposto,
                        reversao={"item_id": item_id, "antes": item.get("texto"), "depois": valor_proposto})
                item["texto"] = valor_proposto
            nova_checklist.append(item)
        db_card.checklist = nova_checklist  # troca a lista inteira — coluna JSON não detecta mudança por dentro
        return True, old

    return False, None


def _revert_suggestion(db, db_card, campo_alvo, valor_anterior, usuario, autor_sugestao, valor_proposto=None):
    """Desfaz uma sugestão já aplicada — usada quando uma decisão 'aceita' muda
    pra outra coisa (ou a sugestão aceita é apagada). Espelho do
    _apply_suggestion, mas restaura o valor_anterior em vez de aplicar o proposto.

    Só reverte se o campo ainda tiver o valor que a sugestão aplicou: se
    alguém editou aquilo à mão depois da aceitação, restaurar cegamente o
    valor_anterior apagaria a edição de terceiro sem aviso."""
    detalhe = f"revogou sugestão de {autor_sugestao}"

    if campo_alvo in SIMPLE_CARD_FIELDS_MAP:
        atual = getattr(db_card, campo_alvo) or ""
        anterior = valor_anterior or ""
        if atual == anterior:
            return False
        if valor_proposto is not None and atual != (valor_proposto or ""):
            _mk_log(db, db_card.id, db_card.titulo, usuario, "sugestao_revogada_sem_reverter",
                    detalhe=f"{campo_alvo} mudou depois da aceitação — valor atual mantido ({detalhe})")
            return False
        setattr(db_card, campo_alvo, valor_anterior)
        _mk_log(db, db_card.id, db_card.titulo, usuario, SIMPLE_CARD_FIELDS_MAP[campo_alvo], valor_antigo=atual, valor_novo=anterior, detalhe=detalhe)
        return True

    if campo_alvo.startswith("etapa:"):
        item_id = campo_alvo.split(":", 1)[1]
        checklist = db_card.checklist or []
        alvo = next((i for i in checklist if i.get("id") == item_id), None)
        if alvo is None:
            return False
        if (alvo.get("texto") or "") == (valor_anterior or ""):
            return False
        if valor_proposto is not None and (alvo.get("texto") or "") != (valor_proposto or ""):
            _mk_log(db, db_card.id, db_card.titulo, usuario, "sugestao_revogada_sem_reverter",
                    detalhe=f"etapa editada depois da aceitação — texto atual mantido ({detalhe})")
            return False
        nova_checklist = []
        for item in checklist:
            item = dict(item)
            if item.get("id") == item_id:
                _mk_log(db, db_card.id, db_card.titulo, usuario, "etapa_editada", detalhe=item.get("texto"), valor_antigo=item.get("texto"), valor_novo=valor_anterior,
                        reversao={"item_id": item_id, "antes": item.get("texto"), "depois": valor_anterior})
                item["texto"] = valor_anterior
            nova_checklist.append(item)
        db_card.checklist = nova_checklist
        return True

    return False


# aceita (com prazo) ou recusa (com motivo), inclusive mudar decisão já tomada — precisa decidir_sugestoes
@router.patch("/cards/{card_id}/suggestions/{suggestion_id}")
def decide_suggestion(card_id: str, suggestion_id: str, body: SuggestionDecision, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("decidir_sugestoes"))):
    if body.status not in ("aceita", "rejeitada"):
        raise HTTPException(status_code=400, detail="status inválido")
    if body.status == "aceita" and not (body.prazo_entrega or "").strip():
        raise HTTPException(status_code=400, detail="prazo_entrega é obrigatório ao aceitar uma sugestão")
    if body.status == "rejeitada" and not (body.motivo_recusa or "").strip():
        raise HTTPException(status_code=400, detail="motivo_recusa é obrigatório ao recusar uma sugestão")
    sugestao = db.query(SuggestionDB).filter(SuggestionDB.id == suggestion_id, SuggestionDB.card_id == card_id).first()
    if not sugestao:
        raise HTTPException(status_code=404, detail="Sugestão não encontrada")
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)
    # Sugestão gravada antes do teto (ou por fora da API) não pode levar o
    # card acima do limite dele: aceitar é recusado antes de mexer em nada.
    if body.status == "aceita" and sugestao.status != "aceita" and sugestao.campo_alvo:
        _exigir_dentro_do_teto(sugestao.campo_alvo, sugestao.valor_proposto)

    status_anterior = sugestao.status
    decisao_antes = decisao_de(sugestao)
    now_iso = datetime.now().isoformat()
    meaningful = False
    aplicou = reverteu = False

    # Saindo de 'aceita' pra outra coisa: desfaz a mudança que tinha sido aplicada.
    if status_anterior == "aceita" and body.status != "aceita" and sugestao.campo_alvo and sugestao.valor_anterior is not None:
        if _revert_suggestion(db, db_card, sugestao.campo_alvo, sugestao.valor_anterior, current_user.nome, sugestao.autor, sugestao.valor_proposto):
            meaningful = reverteu = True
        sugestao.valor_anterior = None

    # Entrando em 'aceita' vindo de outra coisa: aplica o valor proposto.
    if body.status == "aceita" and status_anterior != "aceita" and sugestao.campo_alvo:
        changed, old_val = _apply_suggestion(db, db_card, sugestao.campo_alvo, sugestao.valor_proposto, current_user.nome, sugestao.autor)
        if changed:
            meaningful = aplicou = True
            sugestao.valor_anterior = old_val

    if meaningful:
        _bump_card(db, db_card, card_id, current_user, now_iso)

    sugestao.status = body.status
    sugestao.decidido_por = current_user.nome
    sugestao.decidido_em = now_iso
    if body.status == "aceita":
        sugestao.prazo_entrega = body.prazo_entrega.strip()
        sugestao.motivo_recusa = None
    else:
        sugestao.motivo_recusa = body.motivo_recusa.strip()
        sugestao.prazo_entrega = None
    detalhe = sugestao.texto[:200] if status_anterior == "pendente" else f"decisão alterada de {status_anterior} para {body.status} — {sugestao.texto[:180]}"
    _mk_log(db, card_id, db_card.titulo, current_user.nome, f"sugestao_{body.status}", detalhe=detalhe,
            reversao={"sug_id": sugestao.id, "antes": decisao_antes, "depois": decisao_de(sugestao),
                      "aplicou": aplicou, "reverteu": reverteu,
                      "valor_anterior": decisao_antes["valor_anterior"] if reverteu else sugestao.valor_anterior})
    db.commit()
    notificacoes.sugestao_decidida(db, db_card, current_user, sugestao)
    return {"ok": True}


# apaga sugestão (vai pra lixeira; se aceita, desfaz o que aplicou) — precisa decidir_sugestoes
@router.delete("/cards/{card_id}/suggestions/{suggestion_id}")
def delete_suggestion(card_id: str, suggestion_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(require_permission("decidir_sugestoes"))):
    sugestao = db.query(SuggestionDB).filter(SuggestionDB.id == suggestion_id, SuggestionDB.card_id == card_id).first()
    if not sugestao:
        raise HTTPException(status_code=404, detail="Sugestão não encontrada")
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)

    _, reverteu = apagar_sugestao(db, sugestao, db_card, current_user.nome)
    if reverteu:
        _bump_card(db, db_card, card_id, current_user, datetime.now().isoformat())
    db.commit()
    return {"ok": True}
