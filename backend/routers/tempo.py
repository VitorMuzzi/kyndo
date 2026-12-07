"""Cronômetro de trabalho por card.

Cada pessoa liga o cronômetro num card (opcionalmente numa etapa dele) e o
tempo corre no servidor — fechar a aba ou trocar de máquina não perde nada.
Só um cronômetro por pessoa: ligar outro encerra o anterior.

Ligar e desligar não entra no log de auditoria nem acende o aviso de "não
visto" do card: é registro de quem trabalha, não alteração da demanda.

"Ainda está aí?": a cada HORAS_ATE_PERGUNTAR horas seguidas sem confirmar, a
tela pergunta se a pessoa continua trabalhando e dá SEGUNDOS_PARA_RESPONDER
segundos. Sem resposta, o cronômetro é desligado no fim desse prazo e a
pessoa recebe aviso (sininho + e-mail). Quem desliga é o servidor — na hora
em que alguém consulta o cronômetro ou na passada do agendador (a cada
minuto) —, então vale mesmo com a aba fechada.

Observação: cada período pode ter uma observação curta (até MAX_OBSERVACAO
caracteres) de quem trabalhou — escrita com o cronômetro rodando ou depois,
no histórico. Ela vai pro relatório do dia (routers/relatorios.py).

Rotas: /tempo/atual, /tempo/continuar, /tempo/parar, /tempo/{id},
/tempo/{id}/observacao e /cards/{id}/tempo(/iniciar). Os helpers daqui também são usados por
atividades, gestão, relatórios e pelo agendador (notificacoes.py)."""
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from audit import _mk_log
from database import get_db
from lixeira import excluir_linha
from models import AtividadeDB, CardDB, TimeEntryDB, UserDB
from equipe import nomes_visiveis
from rbac import get_user_permissions, get_visible_column_ids
from security import get_current_user

router = APIRouter()


# corpo do iniciar e do trocar etapa: a etapa (ou nada = card inteiro)
class IniciarTempo(BaseModel):
    # Não precisa existir no card salvo: a etapa pode ter acabado de ser criada
    # na tela e só chegar ao servidor no "Salvar Tudo". Se nunca chegar, o
    # tempo aparece como "Etapa removida" e pode ser movido.
    item_id: Optional[str] = Field(None, max_length=100)


MAX_OBSERVACAO = 200  # observação de um período: coisa curta, cabe no relatório do dia


# corpo da observação de um período (vazio = apaga)
class ObservacaoTempo(BaseModel):
    observacao: str = ""


def _limpar_observacao(texto: str) -> Optional[str]:
    """Uma linha só, sem espaços sobrando; vazio vira None. Passou do limite = 400."""
    limpa = " ".join((texto or "").split())
    if len(limpa) > MAX_OBSERVACAO:
        raise HTTPException(status_code=400, detail=f"A observação tem no máximo {MAX_OBSERVACAO} caracteres.")
    return limpa or None


def _assert_card_visible(db, current_user, db_card):
    """Mesma trava do routers/cards.py: card numa coluna que a pessoa não vê
    não existe pra ela (responde 404)."""
    visible = get_visible_column_ids(db, current_user.id)
    if visible is not None and db_card.status not in visible:
        raise HTTPException(status_code=404, detail="Card não encontrado")


def _etapas_por_id(checklist):
    """Etapas e sub-etapas num mapa só — o cronômetro aceita qualquer nível."""
    mapa = {}
    for item in checklist or []:
        if isinstance(item, dict) and "id" in item:
            mapa[item["id"]] = item
            for s in item.get("subetapas") or []:
                if isinstance(s, dict) and "id" in s:
                    mapa[s["id"]] = s
    return mapa


# duração do registro em segundos; se ainda está rodando, conta até agora
def _segundos(entry: TimeEntryDB, agora: datetime) -> int:
    fim = datetime.fromisoformat(entry.fim) if entry.fim else agora
    return max(0, int((fim - datetime.fromisoformat(entry.inicio)).total_seconds()))


# o cronômetro ligado da pessoa (registro sem fim), ou None
def _em_andamento(db, user_id):
    return db.query(TimeEntryDB).filter(TimeEntryDB.user_id == user_id, TimeEntryDB.fim == None).first()  # noqa: E711


# fecha o registro agora (não faz commit)
def _parar(entry: TimeEntryDB, agora: datetime):
    entry.fim = agora.isoformat()


# ------------------------------------------------------------ "ainda está aí?"

HORAS_ATE_PERGUNTAR = 4
SEGUNDOS_PARA_RESPONDER = 60


def momento_da_pergunta(entry: TimeEntryDB) -> datetime:
    """Quando a tela pergunta "ainda está aí?": 4h depois da última confirmação (ou do início)."""
    base = datetime.fromisoformat(entry.confirmado_em or entry.inicio)
    return base + timedelta(hours=HORAS_ATE_PERGUNTAR)


def prazo_da_resposta(entry: TimeEntryDB) -> datetime:
    """Até quando dá pra responder; passou disso, o cronômetro é desligado."""
    return momento_da_pergunta(entry) + timedelta(seconds=SEGUNDOS_PARA_RESPONDER)


def desligar_se_sem_resposta(db, entry, agora: datetime) -> bool:
    """Se o prazo de responder já passou, fecha o registro no fim do prazo
    (o tempo depois disso não conta) e avisa o dono. Devolve True se desligou.
    Faz commit quando desliga."""
    if entry is None or entry.fim is not None:
        return False
    prazo = prazo_da_resposta(entry)
    if agora < prazo:
        return False
    _parar(entry, prazo)
    db.commit()
    import notificacoes  # import tardio: notificacoes usa este módulo no agendador
    notificacoes.avisar_cronometro_desligado(db, entry)
    return True


def parar_ou_desligar(db, entry, agora: datetime):
    """Para o cronômetro de quem liga outro ou aperta "parar": se ele já tinha
    passado do prazo de responder, fecha no prazo (e avisa), não agora."""
    if not desligar_se_sem_resposta(db, entry, agora):
        _parar(entry, agora)


# o cronômetro ligado da pessoa, já desligando se ninguém respondeu a tempo
def _em_andamento_conferido(db, user_id, agora: datetime):
    entry = _em_andamento(db, user_id)
    return None if desligar_se_sem_resposta(db, entry, agora) else entry


# JSON do cronômetro ligado (de card ou de atividade) pra tela
def _serializar_atual(db, entry: TimeEntryDB, agora: datetime):
    if entry is None:
        return None
    # Tudo relativo a "agora" do servidor: o cliente conta a partir daqui em
    # vez de usar o próprio relógio, que pode estar desacertado.
    tempos = {
        "inicio": entry.inicio,
        "observacao": entry.observacao or "",
        "decorrido_segundos": _segundos(entry, agora),
        # quando abrir o "ainda está aí?" (0 = já) e até quando dá pra responder
        "pergunta_em_segundos": max(0, int((momento_da_pergunta(entry) - agora).total_seconds())),
        "responder_ate_segundos": max(0, int((prazo_da_resposta(entry) - agora).total_seconds())),
    }
    if entry.atividade_id:  # cronômetro numa atividade fora de card
        atv = db.query(AtividadeDB).filter(AtividadeDB.id == entry.atividade_id).first()
        return {
            "id": entry.id, "card_id": None, "card_titulo": "", "item_id": None, "etapa_texto": None,
            "atividade_id": entry.atividade_id, "atividade_titulo": atv.titulo if atv else "Atividade", **tempos,
        }
    card = db.query(CardDB).filter(CardDB.id == entry.card_id).first()
    etapa = _etapas_por_id(card.checklist if card else None).get(entry.item_id) if entry.item_id else None
    return {
        "id": entry.id, "card_id": entry.card_id, "card_titulo": card.titulo if card else "",
        "item_id": entry.item_id, "etapa_texto": etapa.get("texto") if etapa else None, **tempos,
    }


# o que está rodando no meu cronômetro agora — qualquer logado
@router.get("/tempo/atual")
def cronometro_atual(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    agora = datetime.now()
    return _serializar_atual(db, _em_andamento_conferido(db, current_user.id, agora), agora)


# "continuo trabalhando": zera a contagem das 4h — qualquer logado, no próprio cronômetro
@router.post("/tempo/continuar")
def continuar_cronometro(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    agora = datetime.now()
    entry = _em_andamento(db, current_user.id)
    if entry is None:
        raise HTTPException(status_code=409, detail="O cronômetro já estava desligado.")
    if desligar_se_sem_resposta(db, entry, agora):
        raise HTTPException(status_code=409, detail="O tempo para responder acabou e o cronômetro foi desligado.")
    entry.confirmado_em = agora.isoformat()
    db.commit()
    return _serializar_atual(db, entry, agora)


# liga meu cronômetro no card/etapa (para o anterior) — qualquer logado que veja o card
@router.post("/cards/{card_id}/tempo/iniciar")
def iniciar_cronometro(card_id: str, body: IniciarTempo, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)

    agora = datetime.now()
    anterior = _em_andamento(db, current_user.id)
    if anterior:  # só um cronômetro por pessoa
        parar_ou_desligar(db, anterior, agora)

    novo = TimeEntryDB(
        id=f"tempo-{uuid.uuid4().hex[:10]}", card_id=card_id, item_id=body.item_id or None,
        user_id=current_user.id, usuario=current_user.nome, inicio=agora.isoformat(),
    )
    db.add(novo)
    db.commit()
    return _serializar_atual(db, novo, agora)


# desliga meu cronômetro (se tiver um ligado) — qualquer logado
@router.post("/tempo/parar")
def parar_cronometro(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    entry = _em_andamento(db, current_user.id)
    if entry:
        parar_ou_desligar(db, entry, datetime.now())
        db.commit()
    return {"ok": True}


@router.get("/cards/{card_id}/tempo")
def tempo_do_card(card_id: str, desde: Optional[str] = None, ate: Optional[str] = None, usuario: Optional[str] = None,
                  db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    """`desde`/`ate` (AAAA-MM-DD, inclusive) e `usuario` filtram tudo — totais
    e registros. O período conta no dia em que começou. Sem ver_tempo_equipe,
    só dá pra filtrar pela própria pessoa. Qualquer logado que veja o card."""
    db_card = db.query(CardDB).filter(CardDB.id == card_id).first()
    if not db_card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, db_card)

    agora = datetime.now()
    ver_equipe = "ver_tempo_equipe" in get_user_permissions(db, current_user.id)
    # gestor limitado à equipe: pessoas de fora não aparecem (nem no filtro, nem nos horários)
    da_equipe = nomes_visiveis(db, current_user)
    visivel = lambda nome: nome == current_user.nome or da_equipe is None or nome in da_equipe  # noqa: E731
    if usuario and usuario != current_user.nome and (not ver_equipe or not visivel(usuario)):
        raise HTTPException(status_code=403, detail="Sem permissão para ver o tempo de outra pessoa")
    todas = db.query(TimeEntryDB).filter(TimeEntryDB.card_id == card_id).order_by(TimeEntryDB.inicio.desc()).all()
    # filtro por período (pelo dia de início) e por pessoa (pelo nome)
    entries = [e for e in todas
               if (not desde or e.inicio[:10] >= desde) and (not ate or e.inicio[:10] <= ate)
               and (not usuario or e.usuario == usuario)]

    total = 0
    meu_total = 0
    por_etapa = defaultdict(int)
    por_pessoa = defaultdict(int)
    registros = []
    for e in entries:
        seg = _segundos(e, agora)
        total += seg
        if visivel(e.usuario):
            por_pessoa[e.usuario] += seg
        if e.item_id:
            por_etapa[e.item_id] += seg
        meu = e.user_id == current_user.id
        if meu:
            meu_total += seg
        # Total e quanto cada pessoa trabalhou são de todos que veem o card;
        # os registros com horário (quando cada um trabalhou) só com
        # ver_tempo_equipe — cada um sempre vê os próprios.
        if meu or (ver_equipe and visivel(e.usuario)):
            registros.append({
                "id": e.id, "usuario": e.usuario, "item_id": e.item_id,
                "inicio": e.inicio, "fim": e.fim, "segundos": seg, "meu": meu,
                "observacao": e.observacao or "",
            })

    return {
        "total_segundos": total,
        "meu_total_segundos": meu_total,
        "por_etapa": dict(por_etapa),
        "por_pessoa": sorted(({"usuario": k, "segundos": v} for k, v in por_pessoa.items()), key=lambda p: -p["segundos"]),
        "registros": registros,
        "pode_ver_equipe": ver_equipe,
        # Quem já registrou tempo no card, sem filtro — pra montar o filtro de pessoa.
        "pessoas": sorted({e.usuario for e in todas if visivel(e.usuario)}),
    }


@router.put("/tempo/{entry_id}")
def vincular_etapa(entry_id: str, body: IniciarTempo, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    """Troca a etapa de um registro já feito (ou do que está rodando) — pra
    quem esqueceu de escolher a etapa ao ligar, ou escolheu a errada. Só o
    próprio registro, como apagar. item_id nulo = card inteiro."""
    entry = db.query(TimeEntryDB).filter(TimeEntryDB.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Registro não encontrado")
    if entry.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Só dá pra alterar o próprio registro de tempo")
    if entry.atividade_id:  # atividade fora de card não tem etapa
        raise HTTPException(status_code=400, detail="Registro de atividade não tem etapa")
    card = db.query(CardDB).filter(CardDB.id == entry.card_id).first()
    if not card:
        raise HTTPException(status_code=404, detail="Card não encontrado")
    _assert_card_visible(db, current_user, card)
    entry.item_id = body.item_id or None
    db.commit()
    return {"ok": True, "item_id": entry.item_id}


@router.put("/tempo/{entry_id}/observacao")
def anotar_periodo(entry_id: str, body: ObservacaoTempo, db: Session = Depends(get_db),
                   current_user: UserDB = Depends(get_current_user)):
    """Escreve (ou troca, ou apaga) a observação de um período — o que está
    rodando ou um já fechado, de card ou de atividade. Só o próprio registro.
    Como ligar e desligar, não entra no log nem acende o "não visto" do card."""
    entry = db.query(TimeEntryDB).filter(TimeEntryDB.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Registro não encontrado")
    if entry.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Só dá pra anotar o próprio registro de tempo")
    observacao = _limpar_observacao(body.observacao)
    if entry.card_id:
        card = db.query(CardDB).filter(CardDB.id == entry.card_id).first()
        if card:  # card que já saiu do painel: o tempo fica, e a anotação também pode
            _assert_card_visible(db, current_user, card)
    entry.observacao = observacao
    db.commit()
    return {"ok": True, "observacao": entry.observacao or ""}


@router.delete("/tempo/{entry_id}")
def apagar_registro(entry_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    """Pra corrigir engano (ligou no card errado, esqueceu ligado). Só o
    próprio registro — o tempo dos outros não é de quem está olhando."""
    entry = db.query(TimeEntryDB).filter(TimeEntryDB.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Registro não encontrado")
    if entry.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Só dá pra apagar o próprio registro de tempo")
    if entry.atividade_id:
        # Tempo de atividade não é histórico de card: some sem log nem lixeira,
        # como a própria atividade.
        db.delete(entry)
        db.commit()
        return {"ok": True}
    # tempo de card vai pra lixeira e fica no log (dá pra desfazer)
    card = db.query(CardDB).filter(CardDB.id == entry.card_id).first()
    duracao = _segundos(entry, datetime.now())
    lixeira_id = excluir_linha(db, "tempo", entry, current_user.nome)
    _mk_log(db, entry.card_id, card.titulo if card else "", current_user.nome, "tempo_apagado",
            detalhe=f"{duracao // 3600}h {duracao % 3600 // 60:02d}min de {entry.usuario}",
            lixeira_id=lixeira_id, reversao={"lixeira_id": lixeira_id})
    db.commit()
    return {"ok": True}
