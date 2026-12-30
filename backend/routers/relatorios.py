"""Relatórios do dia.

Cada pessoa escreve o próprio relatório de cada dia e, ao lado, vê o que fez
naquele dia — tempo cronometrado por card e etapa, mais o que o log de
auditoria registrou em nome dela (etapas concluídas, cards criados, mudanças
de coluna, comentários, anexos). Cada etapa com tempo no dia traz junto a
observação da própria etapa e as observações escritas no cronômetro. Só a
própria pessoa lê o próprio relatório.

Um cronômetro que atravessa a meia-noite conta só a parte que cai no dia, como
na tela de Gestão.

Modelos são textos que a pessoa guarda para começar o relatório; os campos
como {data} e {resumo} são preenchidos pela tela, que tem os dados do dia.

Enviar (na hora, agendado ou automático) e a conversa com o gestor ficam em
relatorios_envio.py; aqui estão as rotas. O gestor vê os relatórios que
recebeu em /relatorios/recebidos."""
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

import relatorios_envio
from database import get_db
from transferencia import titulos_transferidos
from models import (
    AtividadeDB, AuditLogDB, CardDB, ColumnDB, RelatorioAgendamentoDB, RelatorioAutomaticoDB, RelatorioDB,
    RelatorioEnvioDB, RelatorioMensagemDB, RelatorioModeloDB, TimeEntryDB, UserDB,
)
from routers.gestao import _sobreposicao
from routers.tempo import _etapas_por_id
from equipe import equipe_visivel
from membros import membro, membros_q
from rbac import get_user_permissions, get_visible_column_ids, pode_ver_etapas
from security import get_current_user

router = APIRouter()

MAX_CARACTERES = 20000   # tamanho máximo do relatório e do modelo
MAX_MODELOS = 50         # modelos por pessoa
MAX_NOME_MODELO = 60

# O que do log de auditoria entra como "feito no dia".
ACOES_DO_DIA = {
    "card_criado": "Criou o card",
    "etapa_criada": "Criou a etapa",
    "etapa_concluida": "Concluiu a etapa",
    "subetapa_concluida": "Concluiu a sub-etapa",
    "status_alterado": "Mudou de coluna",
    "comentario_adicionado": "Comentou",
    "anexo_adicionado": "Anexou",
}


# corpos das requisições ↓
class RelatorioUpdate(BaseModel):
    conteudo: str = ""


class EnvioRelatorio(BaseModel):
    para: List[str]  # ids dos gestores


class AgendamentoRelatorio(BaseModel):
    para: List[str]
    enviar_em: str  # AAAA-MM-DDTHH:MM


class EnvioAutomatico(BaseModel):
    ativo: bool
    dias: List[int] = []   # dias da semana, 0 = segunda
    hora: str = "18:00"
    para: List[str] = []
    sem_texto: str = "nada"  # dia sem texto escrito: "nada" (não manda) ou "resumo"


# mensagem na conversa de um relatório (autor + dia + gestor identificam a conversa)
class MensagemRelatorio(BaseModel):
    autor_id: str
    data: str
    gestor_id: str
    texto: str


class ModeloRelatorio(BaseModel):
    nome: str
    conteudo: str = ""


# valida "AAAA-MM-DD" e devolve (data, começo do dia, começo do dia seguinte)
def _dia(data: str):
    try:
        d = date.fromisoformat(data)
    except ValueError:
        raise HTTPException(status_code=400, detail="Data inválida — use AAAA-MM-DD")
    ini = datetime.combine(d, datetime.min.time())
    return d, ini, ini + timedelta(days=1)


# relatório da pessoa naquele dia (ou None)
def _do_dia(db, user_id, data):
    return db.query(RelatorioDB).filter(RelatorioDB.user_id == user_id, RelatorioDB.data == data).first()


def _observacao(e: TimeEntryDB, ini: datetime):
    """Observação de um período pro relatório, com a hora em que ele começou no dia."""
    return {"texto": e.observacao, "hora": max(datetime.fromisoformat(e.inicio), ini).isoformat()}


TITULO_RESTRITO = "Card em coluna restrita"


def _colunas_em_comum(db, pessoas):
    """Colunas que todas essas pessoas enxergam (None = nenhuma delas tem restrição)."""
    comum = None
    for p in pessoas:
        visiveis = get_visible_column_ids(db, p.id)
        if visiveis is not None:
            comum = set(visiveis) if comum is None else comum & visiveis
    return comum


def atividade_do_dia(db, user: UserDB, ini: datetime, fim: datetime, leitores=()):
    """Tempo e ações da pessoa no dia, agrupados por card — o mais trabalhado
    primeiro. Cada etapa traz as observações que a pessoa escreveu no
    cronômetro naquele dia e a observação da própria etapa (o campo `notas`).

    Card que está numa coluna que a pessoa (ou algum dos `leitores`, ex.: o
    gestor que vai receber o resumo) não enxerga continua somando o tempo, mas
    aparece como TITULO_RESTRITO, sem etapas nem detalhes das ações e com
    `existe` False — como card escondido responde 404 no resto do sistema."""
    agora = datetime.now()
    visiveis = _colunas_em_comum(db, [user, *leitores])
    # Leitor (gestor do resumo) sem nenhuma permissão de etapas não recebe o
    # texto nem a nota das etapas: o tempo soma na linha do card inteiro.
    etapas_legiveis = all(pode_ver_etapas(get_user_permissions(db, l.id)) for l in leitores)
    por_card = {}

    # pega/cria o grupo do card no resultado
    def card_de(card_id, titulo):
        if card_id not in por_card:
            por_card[card_id] = {"card_id": card_id, "titulo": titulo, "existe": False, "segundos": 0,
                                 "etapas": {}, "acoes": [], "_primeiro": None}
        return por_card[card_id]

    # pega/cria a linha da etapa dentro do card; None = card inteiro (sem etapa)
    def etapa_de(item, item_id, etapa):
        # Etapas apagadas somam numa linha só, como sempre foi.
        chave = item_id if (item_id is None or etapa) else "__removida"
        if chave not in item["etapas"]:
            item["etapas"][chave] = {
                "texto": etapa.get("texto") if etapa else ("Etapa removida" if item_id else None),
                "segundos": 0, "observacoes": [],
                "notas": (etapa.get("notas") or "").strip() if etapa else "",
            }
        return item["etapas"][chave]

    cards = {}
    transferidos = titulos_transferidos(db)  # card que foi pra outro painel: o tempo continua com nome

    # busca o card uma vez só (cache); None se já foi excluído
    def card_atual(card_id):
        if card_id not in cards:
            cards[card_id] = db.query(CardDB).filter(CardDB.id == card_id).first()
        return cards[card_id]

    # o card existe, mas está numa coluna que alguém que vai ler não enxerga
    def restrito(card):
        return card is not None and visiveis is not None and card.status not in visiveis

    # título que pode aparecer: o atual, o genérico (coluna restrita) ou o de quando saiu do painel/foi excluído
    def titulo_de(card, reserva):
        if restrito(card):
            return TITULO_RESTRITO
        return card.titulo if card else reserva

    # 1) tempo cronometrado no dia, por card/etapa e por atividade
    em_andamento = False
    por_atividade = defaultdict(int)
    obs_atividade = defaultdict(list)
    entradas = (db.query(TimeEntryDB).filter(TimeEntryDB.user_id == user.id, TimeEntryDB.inicio < fim.isoformat())
                .order_by(TimeEntryDB.inicio).all())
    for e in entradas:
        seg = _sobreposicao(e, ini, fim, agora)
        if seg <= 0:
            continue
        em_andamento = em_andamento or e.fim is None
        if e.atividade_id:
            por_atividade[e.atividade_id] += seg
            if e.observacao:
                obs_atividade[e.atividade_id].append(_observacao(e, ini))
            continue
        card = card_atual(e.card_id)
        oculto = restrito(card)
        item = card_de(e.card_id, titulo_de(card,transferidos.get(e.card_id, "")))
        item["segundos"] += seg
        if oculto or not etapas_legiveis:
            # Nem o nome da etapa sai: o tempo soma na linha do card inteiro.
            linha = etapa_de(item, None, None)
        else:
            etapa = _etapas_por_id(card.checklist if card else None).get(e.item_id) if e.item_id else None
            linha = etapa_de(item, e.item_id, etapa)
        linha["segundos"] += seg
        # Observação de card escondido só vai para a própria pessoa: no resumo
        # de um gestor ela poderia contar o assunto do card que ele não vê.
        if e.observacao and not (oculto and leitores):
            linha["observacoes"].append(_observacao(e, ini))
        inicio = max(datetime.fromisoformat(e.inicio), ini).isoformat()
        if item["_primeiro"] is None or inicio < item["_primeiro"]:
            item["_primeiro"] = inicio

    # 2) ações do log feitas por ela no dia (desfeitas ficam de fora)
    colunas = {c.id: c.titulo for c in db.query(ColumnDB).all()}
    logs = (db.query(AuditLogDB)
            .filter(AuditLogDB.usuario == user.nome, AuditLogDB.card_id != None,  # noqa: E711
                    AuditLogDB.acao.in_(list(ACOES_DO_DIA)), AuditLogDB.revertido_em == None,  # noqa: E711
                    AuditLogDB.data >= ini.isoformat(), AuditLogDB.data < fim.isoformat())
            .order_by(AuditLogDB.data).all())
    for log in logs:
        card = card_atual(log.card_id)
        item = card_de(log.card_id, titulo_de(card,log.card_titulo))
        if restrito(card):
            detalhe = None  # o detalhe (etapa, comentário, colunas) é do card escondido
        elif not etapas_legiveis and log.acao.startswith(("etapa", "subetapa")):
            detalhe = None  # o detalhe é o texto da etapa
        elif log.acao == "status_alterado":
            detalhe = f"{colunas.get(log.valor_antigo, log.valor_antigo or '?')} → {colunas.get(log.valor_novo, log.valor_novo or '?')}"
        else:
            detalhe = log.detalhe
        item["acoes"].append({"acao": log.acao, "rotulo": ACOES_DO_DIA[log.acao], "detalhe": detalhe, "hora": log.data})
        if item["_primeiro"] is None or log.data < item["_primeiro"]:
            item["_primeiro"] = log.data

    # 3) monta a lista final: mais tempo primeiro, empate pelo que começou antes
    lista = []
    for card_id, item in por_card.items():
        card = card_atual(card_id)
        item["restrito"] = restrito(card)
        item["existe"] = card is not None and not item["restrito"]
        # "Card inteiro" (tempo sem etapa) vai por último.
        item["etapas"] = sorted(item.pop("etapas").values(), key=lambda e: (e["texto"] is None, -e["segundos"]))
        lista.append(item)
    lista.sort(key=lambda i: (-i["segundos"], i["_primeiro"] or ""))
    for item in lista:
        del item["_primeiro"]
    titulos = {a.id: a.titulo for a in db.query(AtividadeDB).filter(AtividadeDB.id.in_(list(por_atividade))).all()}
    atividades = sorted(({"atividade_id": aid, "titulo": titulos.get(aid, "Atividade"), "segundos": s,
                          "observacoes": obs_atividade.get(aid, [])}
                         for aid, s in por_atividade.items()), key=lambda a: -a["segundos"])
    return {"total_segundos": sum(i["segundos"] for i in lista) + sum(por_atividade.values()),
            "em_andamento": em_andamento, "cards": lista, "atividades": atividades}


# id -> nome de todos os usuários
def _nomes(db):
    return {u.id: u.nome for u in membros_q(db).all()}


# confere os destinatários: pelo menos um, e só gestores (quem tem acesso à Gestão)
def _validar_para(db, user, para):
    validos = {g.id for g in relatorios_envio.gestores(db, user.id)}
    escolhidos = list(dict.fromkeys(para))
    if not escolhidos:
        raise HTTPException(status_code=400, detail="Escolha pelo menos um gestor.")
    if any(uid not in validos for uid in escolhidos):
        raise HTTPException(status_code=400, detail="Só dá para enviar a quem tem acesso à Gestão.")
    return escolhidos


# relatório do dia pra quem escreveu: texto, envios, conversas com gestores e agendamento
def _serializar(db, user_id, rel, data, marcar_lidas=False):
    nomes = _nomes(db)
    conteudo = rel.conteudo if rel else ""
    envios = (db.query(RelatorioEnvioDB).filter(RelatorioEnvioDB.de_user_id == user_id, RelatorioEnvioDB.data == data)
              .order_by(RelatorioEnvioDB.enviado_em).all())
    # Uma conversa por gestor que recebeu; "lido" é a última vez que ele abriu.
    conversas = {}
    for e in envios:
        c = conversas.setdefault(e.para_user_id, {"gestor_id": e.para_user_id,
                                                  "gestor_nome": nomes.get(e.para_user_id, e.para_nome), "lido_em": None})
        c["lido_em"] = max(filter(None, [c["lido_em"], e.lido_em]), default=None)
    for gid, c in conversas.items():
        c["mensagens"] = relatorios_envio.mensagens(db, user_id, data, gid, user_id, nomes)
        # Conta antes de marcar: a tela destaca o que chegou desde a última visita.
        c["nao_lidas"] = db.query(RelatorioMensagemDB).filter(
            RelatorioMensagemDB.autor_id == user_id, RelatorioMensagemDB.data == data, RelatorioMensagemDB.gestor_id == gid,
            RelatorioMensagemDB.de_user_id != user_id, RelatorioMensagemDB.lida_em == None).count()  # noqa: E711
        if marcar_lidas and c["nao_lidas"]:
            relatorios_envio.marcar_lidas(db, user_id, data, gid, user_id)
    if marcar_lidas:
        db.commit()
    ag = (db.query(RelatorioAgendamentoDB)
          .filter(RelatorioAgendamentoDB.user_id == user_id, RelatorioAgendamentoDB.data == data).first())
    return {
        "data": data,
        "conteudo": conteudo,
        "atualizado_em": rel.atualizado_em if rel else None,
        "envios": [{"id": e.id, "para_id": e.para_user_id, "para_nome": nomes.get(e.para_user_id, e.para_nome),
                    "enviado_em": e.enviado_em, "origem": e.origem or "manual", "lido_em": e.lido_em,
                    "igual_ao_atual": e.conteudo == conteudo} for e in envios],
        "conversas": list(conversas.values()),
        "agendamento": {"enviar_em": ag.enviar_em, "status": ag.status,
                        "para": [{"id": uid, "nome": nomes.get(uid, "?")} for uid in (ag.para or [])]} if ag else None,
    }


@router.get("/relatorios")
def meus_relatorios(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    """Os dias em que a pessoa escreveu algo, do mais recente para trás.
    Qualquer logado, só os próprios (últimos 120)."""
    rels = (db.query(RelatorioDB).filter(RelatorioDB.user_id == current_user.id)
            .order_by(RelatorioDB.data.desc()).limit(120).all())
    return [{"data": r.data, "resumo": " ".join((r.conteudo or "").split())[:120], "atualizado_em": r.atualizado_em}
            for r in rels]


# abre o próprio relatório do dia + o que fez no dia (marca mensagens como lidas)
@router.get("/relatorios/dia/{data}")
def relatorio_do_dia(data: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    _, ini, fim = _dia(data)
    return {**_serializar(db, current_user.id, _do_dia(db, current_user.id, data), data, marcar_lidas=True),
            "atividade": atividade_do_dia(db, current_user, ini, fim)}


# salva o próprio relatório do dia (texto vazio apaga)
@router.put("/relatorios/dia/{data}")
def salvar_relatorio(data: str, corpo: RelatorioUpdate, db: Session = Depends(get_db),
                     current_user: UserDB = Depends(get_current_user)):
    _dia(data)
    if len(corpo.conteudo) > MAX_CARACTERES:
        raise HTTPException(status_code=400, detail=f"O relatório passou de {MAX_CARACTERES} caracteres")
    rel = _do_dia(db, current_user.id, data)
    agora = datetime.now().isoformat()
    if not corpo.conteudo.strip():
        # Apagou tudo: o dia sai da lista de relatórios.
        if rel:
            db.delete(rel)
            db.commit()
        return _serializar(db, current_user.id, None, data)
    if rel is None:
        rel = RelatorioDB(id=f"rel-{uuid.uuid4().hex[:10]}", user_id=current_user.id, data=data, criado_em=agora)
        db.add(rel)
    rel.conteudo = corpo.conteudo
    rel.atualizado_em = agora
    db.commit()
    return _serializar(db, current_user.id, rel, data)


@router.get("/relatorios/destinatarios")
def destinatarios(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    """Gestores para quem dá para mandar o relatório; sem e-mail recebem só no Kyndo."""
    return [{"id": u.id, "nome": u.nome, "tem_email": bool(u.email)} for u in relatorios_envio.gestores(db, current_user.id)]


# envia agora o próprio relatório pros gestores escolhidos
@router.post("/relatorios/dia/{data}/enviar")
def enviar_relatorio(data: str, corpo: EnvioRelatorio, db: Session = Depends(get_db),
                     current_user: UserDB = Depends(get_current_user)):
    _dia(data)
    rel = _do_dia(db, current_user.id, data)
    if not rel or not (rel.conteudo or "").strip():
        raise HTTPException(status_code=400, detail="Escreva o relatório antes de enviar.")
    para = _validar_para(db, current_user, corpo.para)
    relatorios_envio.enviar(db, current_user, data, para, rel.conteudo)
    return _serializar(db, current_user.id, rel, data)


# ------------------------------------------------------------- agendamento

@router.put("/relatorios/dia/{data}/agendamento")
def agendar_envio(data: str, corpo: AgendamentoRelatorio, db: Session = Depends(get_db),
                  current_user: UserDB = Depends(get_current_user)):
    """Marca (ou remarca) o envio do relatório deste dia. Sai o texto como
    estiver na hora marcada. Um agendamento por dia: o novo substitui o antigo."""
    _dia(data)
    para = _validar_para(db, current_user, corpo.para)
    try:
        quando = datetime.fromisoformat(corpo.enviar_em).replace(second=0, microsecond=0, tzinfo=None)
    except ValueError:
        raise HTTPException(status_code=400, detail="Informe a data e a hora do envio.")
    agora = datetime.now()
    if quando <= agora:
        raise HTTPException(status_code=400, detail="Escolha um horário que ainda não passou.")
    if quando - agora > timedelta(days=31):
        raise HTTPException(status_code=400, detail="Dá para agendar até 31 dias à frente.")
    db.query(RelatorioAgendamentoDB).filter(RelatorioAgendamentoDB.user_id == current_user.id,
                                            RelatorioAgendamentoDB.data == data).delete()
    db.add(RelatorioAgendamentoDB(id=f"ag-{uuid.uuid4().hex[:10]}", user_id=current_user.id, data=data, para=para,
                                  enviar_em=quando.isoformat(), status="pendente", criado_em=agora.isoformat()))
    db.commit()
    return _serializar(db, current_user.id, _do_dia(db, current_user.id, data), data)


# cancela o envio agendado do próprio relatório do dia
@router.delete("/relatorios/dia/{data}/agendamento")
def cancelar_agendamento(data: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    _dia(data)
    db.query(RelatorioAgendamentoDB).filter(RelatorioAgendamentoDB.user_id == current_user.id,
                                            RelatorioAgendamentoDB.data == data).delete()
    db.commit()
    return _serializar(db, current_user.id, _do_dia(db, current_user.id, data), data)


# config do envio automático pra tela; sem config, devolve o padrão (seg–sex 18h, desligado)
def _serializar_automatico(db, cfg):
    nomes = _nomes(db)
    if not cfg:
        return {"ativo": False, "dias": [0, 1, 2, 3, 4], "hora": "18:00", "para": [], "sem_texto": "nada", "para_nomes": []}
    return {"ativo": bool(cfg.ativo), "dias": cfg.dias or [], "hora": cfg.hora, "para": cfg.para or [],
            "sem_texto": cfg.sem_texto, "para_nomes": [nomes.get(uid, "?") for uid in (cfg.para or [])]}


# mostra a própria config de envio automático
@router.get("/relatorios/automatico")
def ver_automatico(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    return _serializar_automatico(db, db.query(RelatorioAutomaticoDB).filter(RelatorioAutomaticoDB.user_id == current_user.id).first())


# liga/desliga e configura o próprio envio automático (dias, hora, gestores)
@router.put("/relatorios/automatico")
def configurar_automatico(corpo: EnvioAutomatico, db: Session = Depends(get_db),
                          current_user: UserDB = Depends(get_current_user)):
    cfg = db.query(RelatorioAutomaticoDB).filter(RelatorioAutomaticoDB.user_id == current_user.id).first()
    if corpo.ativo:  # só valida o resto quando está ligando
        dias = sorted({d for d in corpo.dias if 0 <= d <= 6})
        if not dias:
            raise HTTPException(status_code=400, detail="Escolha pelo menos um dia da semana.")
        try:
            h, m = (int(x) for x in corpo.hora.split(":"))
            assert 0 <= h <= 23 and 0 <= m <= 59
        except (ValueError, AssertionError):
            raise HTTPException(status_code=400, detail="Hora inválida.")
        para = _validar_para(db, current_user, corpo.para)
        if corpo.sem_texto not in ("nada", "resumo"):
            raise HTTPException(status_code=400, detail="Opção inválida.")
    if cfg is None:
        cfg = RelatorioAutomaticoDB(user_id=current_user.id)
        db.add(cfg)
    estava_ativo = bool(cfg.ativo)
    cfg.ativo = corpo.ativo
    if corpo.ativo:
        novo_horario = cfg.hora != f"{h:02d}:{m:02d}"
        cfg.dias, cfg.hora, cfg.para, cfg.sem_texto = dias, f"{h:02d}:{m:02d}", para, corpo.sem_texto
        agora = datetime.now()
        hoje = agora.date().isoformat()
        if not estava_ativo or novo_horario:
            if (agora.hour, agora.minute) >= (h, m):
                # Ligou agora (ou mudou a hora) e a hora de hoje já passou:
                # conta hoje como feito e começa no próximo dia, em vez de
                # disparar na hora.
                cfg.ultimo_envio = hoje
            elif cfg.ultimo_envio == hoje and not db.query(RelatorioEnvioDB).filter(
                    RelatorioEnvioDB.de_user_id == current_user.id, RelatorioEnvioDB.data == hoje,
                    RelatorioEnvioDB.origem == "automatico").first():
                # Hoje só estava marcado como "pular" (ligou depois da hora) e
                # nada saiu: com a hora nova ainda por vir, hoje vale de novo.
                # Se já saiu um envio automático hoje, continua enviado.
                cfg.ultimo_envio = None
    db.commit()
    return _serializar_automatico(db, cfg)


# ------------------------------------------------------- recebidos/conversa

SITUACOES = ("nao_lidos", "resposta_nova")
RECEBIDOS_NA_LISTA = 200


def _envios_recebidos(db, user, autor_id=None, de=None, ate=None):
    """Envios feitos à pessoa (mais antigo primeiro), já sem quem a equipe
    dela não alcança (gestor limitado à própria equipe)."""
    q = db.query(RelatorioEnvioDB).filter(RelatorioEnvioDB.para_user_id == user.id)
    if autor_id:
        q = q.filter(RelatorioEnvioDB.de_user_id == autor_id)
    if de:
        q = q.filter(RelatorioEnvioDB.data >= de)  # AAAA-MM-DD: comparar texto funciona
    if ate:
        q = q.filter(RelatorioEnvioDB.data <= ate)
    equipe = equipe_visivel(db, user)
    return [e for e in q.order_by(RelatorioEnvioDB.enviado_em).all() if equipe is None or e.de_user_id in equipe]


@router.get("/relatorios/recebidos")
def recebidos(autor_id: Optional[str] = None, de: Optional[str] = None, ate: Optional[str] = None,
              busca: Optional[str] = None, situacao: Optional[str] = None,
              db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    """Relatórios enviados à pessoa, um por (quem escreveu, dia), mais recente
    primeiro, no máximo RECEBIDOS_NA_LISTA. Filtros (todos opcionais, valem
    antes do limite, então acham relatório antigo também):
    autor_id (quem escreveu), de/ate (dia do relatório, AAAA-MM-DD), busca
    (no texto e no nome de quem escreveu) e situacao (nao_lidos | resposta_nova).
    Qualquer logado — na prática só gestor recebe."""
    if de:
        _dia(de)
    if ate:
        _dia(ate)
    if situacao and situacao not in SITUACOES:
        raise HTTPException(status_code=400, detail="Situação inválida.")
    nomes = _nomes(db)
    grupos = {}
    for e in _envios_recebidos(db, current_user, autor_id, de, ate):
        g = grupos.setdefault((e.de_user_id, e.data), {"autor_id": e.de_user_id, "autor_nome": nomes.get(e.de_user_id, e.de_nome),
                                                     "data": e.data, "lido": True})
        g["enviado_em"] = e.enviado_em
        g["origem"] = e.origem or "manual"
        g["conteudo"] = e.conteudo or ""  # o último envio vale (só pra busca; sai antes de responder)
        g["lido"] = g["lido"] and e.lido_em is not None
    termo = (busca or "").strip().lower()
    itens = []
    for (autor, data), g in grupos.items():
        conteudo = g.pop("conteudo")
        if termo and termo not in conteudo.lower() and termo not in (g["autor_nome"] or "").lower():
            continue
        g["resumo"] = " ".join(conteudo.split())[:120]
        g["mensagens_nao_lidas"] = db.query(RelatorioMensagemDB).filter(
            RelatorioMensagemDB.autor_id == autor, RelatorioMensagemDB.data == data,
            RelatorioMensagemDB.gestor_id == current_user.id, RelatorioMensagemDB.de_user_id != current_user.id,
            RelatorioMensagemDB.lida_em == None).count()  # noqa: E711
        if situacao == "nao_lidos" and g["lido"]:
            continue
        if situacao == "resposta_nova" and not g["mensagens_nao_lidas"]:
            continue
        itens.append(g)
    return sorted(itens, key=lambda g: g["enviado_em"], reverse=True)[:RECEBIDOS_NA_LISTA]


# quem já mandou relatório pra pessoa (opções do filtro "Pessoa"), por nome
@router.get("/relatorios/recebidos/pessoas")
def pessoas_dos_recebidos(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    nomes = _nomes(db)
    pessoas = {e.de_user_id: nomes.get(e.de_user_id, e.de_nome) for e in _envios_recebidos(db, current_user)}
    return sorted(({"id": i, "nome": n} for i, n in pessoas.items()), key=lambda p: (p["nome"] or "").lower())


# abre um relatório recebido (só se foi enviado a quem pede) e marca como lido
@router.get("/relatorios/recebidos/{autor_id}/{data}")
def relatorio_recebido(autor_id: str, data: str, db: Session = Depends(get_db),
                       current_user: UserDB = Depends(get_current_user)):
    _dia(data)
    envios = (db.query(RelatorioEnvioDB)
              .filter(RelatorioEnvioDB.de_user_id == autor_id, RelatorioEnvioDB.data == data,
                      RelatorioEnvioDB.para_user_id == current_user.id)
              .order_by(RelatorioEnvioDB.enviado_em).all())
    if not envios or not relatorios_envio.gestor_alcanca(db, current_user, autor_id):
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    agora = datetime.now().isoformat()
    for e in envios:
        e.lido_em = e.lido_em or agora
    relatorios_envio.marcar_lidas(db, autor_id, data, current_user.id, current_user.id)
    db.commit()
    nomes = _nomes(db)
    ultimo = envios[-1]  # mostra o texto do envio mais recente
    return {
        "autor_id": autor_id, "autor_nome": nomes.get(autor_id, ultimo.de_nome), "data": data,
        "conteudo": ultimo.conteudo, "enviado_em": ultimo.enviado_em, "origem": ultimo.origem or "manual",
        "envios": len(envios),
        "mensagens": relatorios_envio.mensagens(db, autor_id, data, current_user.id, current_user.id, nomes),
    }


# manda mensagem na conversa do relatório — só o autor ou o gestor que recebeu
@router.post("/relatorios/conversa")
def mandar_mensagem(corpo: MensagemRelatorio, db: Session = Depends(get_db),
                    current_user: UserDB = Depends(get_current_user)):
    _dia(corpo.data)
    texto = corpo.texto.strip()
    if not texto:
        raise HTTPException(status_code=400, detail="Escreva a mensagem.")
    if len(texto) > 5000:
        raise HTTPException(status_code=400, detail="Mensagem com no máximo 5000 caracteres.")
    if current_user.id not in (corpo.autor_id, corpo.gestor_id):
        raise HTTPException(status_code=403, detail="Essa conversa não é sua.")
    if not relatorios_envio.participantes(db, corpo.autor_id, corpo.data, corpo.gestor_id):
        raise HTTPException(status_code=404, detail="Esse relatório não foi enviado a esse gestor.")
    # Gestor que não alcança mais quem escreveu (limitado à própria equipe):
    # mesma regra da lista de recebidos e de abrir o relatório — 404.
    if current_user.id == corpo.gestor_id and not relatorios_envio.gestor_alcanca(db, current_user, corpo.autor_id):
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    autor = membro(db, corpo.autor_id)
    gestor = membro(db, corpo.gestor_id)
    if not autor or not gestor:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    relatorios_envio.responder(db, autor, corpo.data, gestor, current_user, texto)
    return {"mensagens": relatorios_envio.mensagens(db, autor.id, corpo.data, gestor.id, current_user.id, _nomes(db))}


# ---------------------------------------------------------------- modelos

# limpa e valida nome/conteúdo do modelo; devolve o nome limpo
def _validar_modelo(corpo: ModeloRelatorio):
    nome = " ".join(corpo.nome.split())
    if not nome:
        raise HTTPException(status_code=400, detail="Dê um nome ao modelo.")
    if len(nome) > MAX_NOME_MODELO:
        raise HTTPException(status_code=400, detail=f"Nome com no máximo {MAX_NOME_MODELO} caracteres.")
    if not corpo.conteudo.strip():
        raise HTTPException(status_code=400, detail="O modelo está vazio.")
    if len(corpo.conteudo) > MAX_CARACTERES:
        raise HTTPException(status_code=400, detail=f"O modelo passou de {MAX_CARACTERES} caracteres.")
    return nome


# busca o modelo só se for da pessoa (senão 404)
def _modelo_meu(db, user_id, modelo_id):
    m = db.query(RelatorioModeloDB).filter(RelatorioModeloDB.id == modelo_id, RelatorioModeloDB.user_id == user_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Modelo não encontrado")
    return m


def _serializar_modelo(m):
    return {"id": m.id, "nome": m.nome, "conteudo": m.conteudo, "atualizado_em": m.atualizado_em}


# CRUD dos próprios modelos de relatório — qualquer logado, cada um só os seus ↓
@router.get("/relatorios/modelos")
def meus_modelos(db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    modelos = (db.query(RelatorioModeloDB).filter(RelatorioModeloDB.user_id == current_user.id)
               .order_by(RelatorioModeloDB.nome).all())
    return [_serializar_modelo(m) for m in modelos]


@router.post("/relatorios/modelos")
def criar_modelo(corpo: ModeloRelatorio, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    nome = _validar_modelo(corpo)
    if db.query(RelatorioModeloDB).filter(RelatorioModeloDB.user_id == current_user.id).count() >= MAX_MODELOS:
        raise HTTPException(status_code=400, detail=f"Limite de {MAX_MODELOS} modelos — apague algum antes.")
    agora = datetime.now().isoformat()
    m = RelatorioModeloDB(id=f"mod-{uuid.uuid4().hex[:10]}", user_id=current_user.id, nome=nome,
                          conteudo=corpo.conteudo, criado_em=agora, atualizado_em=agora)
    db.add(m)
    db.commit()
    return _serializar_modelo(m)


@router.put("/relatorios/modelos/{modelo_id}")
def editar_modelo(modelo_id: str, corpo: ModeloRelatorio, db: Session = Depends(get_db),
                  current_user: UserDB = Depends(get_current_user)):
    m = _modelo_meu(db, current_user.id, modelo_id)
    m.nome = _validar_modelo(corpo)
    m.conteudo = corpo.conteudo
    m.atualizado_em = datetime.now().isoformat()
    db.commit()
    return _serializar_modelo(m)


@router.delete("/relatorios/modelos/{modelo_id}")
def apagar_modelo(modelo_id: str, db: Session = Depends(get_db), current_user: UserDB = Depends(get_current_user)):
    db.delete(_modelo_meu(db, current_user.id, modelo_id))
    db.commit()
    return {"ok": True}
