"""Fusão de cards: move tudo que pertence a um card de origem para um card de
destino e apaga a origem. Vive fora do router porque toca sete tabelas — o
endpoint em routers/cards.py fica só com a validação de entrada."""
import uuid
from datetime import datetime

from models import (
    AttachmentDB, AuditLogDB, CardDB, CardPrDB, CardSeenDB, CardSeguidorDB, DrawingDB,
    ItemSeenDB, SuggestionDB, TimeEntryDB, UserNoteDB,
)
from audit import _mk_log
from lixeira import linha_para_dict

# Palavra que o admin precisa digitar. Comparada em maiúsculas e sem espaços
# nas pontas — a fricção pretendida é ter que digitar a palavra, não acertar
# o caps lock.
CONFIRMACAO = "CONFIRMO"

# linha que separa o bloco da fusão na descrição do destino
def _remap_secoes(origem_secoes, destino_secoes):
    """Seções da origem vão pro fim das do destino; id repetido ganha um novo
    (as etapas da origem são reapontadas). Devolve (seções, {id_antigo: id_novo})."""
    usados = {s.get("id") for s in destino_secoes or [] if isinstance(s, dict)}
    resultado, remap = [], {}
    for s in origem_secoes or []:
        if not isinstance(s, dict):
            continue
        nova = dict(s)
        while nova.get("id") in usados:
            nova["id"] = f"sec-{uuid.uuid4().hex[:10]}"  # curto: id de seção tem teto (audit._ID_SECAO)
        if nova["id"] != s.get("id"):
            remap[s.get("id")] = nova["id"]
        usados.add(nova["id"])
        resultado.append(nova)
    return resultado, remap


SEPARADOR = "─" * 24

# Campos do destino que a fusão pode mexer — fotografados antes e depois pra
# que desfazer a fusão devolva o destino exatamente como era.
CAMPOS_DESTINO = (
    "descricao", "prazo", "github_url", "checklist", "secoes", "comentarios", "responsaveis",
    "recorrente", "recorrencia_dias", "recorrencia_coluna_reset", "recorrencia_proximo_reset",
)


# fotografia dos CAMPOS_DESTINO do card (usado também pelo desfazer)
def campos_destino(card):
    return {c: getattr(card, c) for c in CAMPOS_DESTINO}


# confere se o admin digitou a palavra de confirmação
def confirmacao_valida(texto: str) -> bool:
    return (texto or "").strip().upper() == CONFIRMACAO


def _remap_checklist(origem_checklist, destino_checklist):
    """Reidentifica as etapas da origem que colidiriam com ids já usados no
    destino. ItemSeenDB tem chave (card_id, item_id), então dois ids iguais no
    mesmo card fundiriam silenciosamente o estado de "lido" de etapas
    diferentes. Devolve (checklist_da_origem, {id_antigo: id_novo})."""
    usados = set()
    for item in destino_checklist or []:
        if isinstance(item, dict):
            usados.add(item.get("id"))
            for s in item.get("subetapas") or []:
                if isinstance(s, dict):
                    usados.add(s.get("id"))

    remap = {}

    # devolve o próprio id se estiver livre; senão gera um novo e anota no remap
    def _unico(old_id):
        if old_id not in usados:
            usados.add(old_id)
            return old_id
        novo = f"{old_id}-m{uuid.uuid4().hex[:6]}"
        while novo in usados:
            novo = f"{old_id}-m{uuid.uuid4().hex[:6]}"
        usados.add(novo)
        remap[old_id] = novo
        return novo

    resultado = []
    for item in origem_checklist or []:
        if not isinstance(item, dict) or "id" not in item:
            continue
        novo_item = dict(item)
        novo_item["id"] = _unico(item["id"])
        novo_item["subetapas"] = [
            {**s, "id": _unico(s["id"])}
            for s in (item.get("subetapas") or [])
            if isinstance(s, dict) and "id" in s
        ]
        resultado.append(novo_item)
    return resultado, remap


def _remap_comentarios(origem_comentarios, destino_comentarios):
    """Mesmo cuidado do checklist: diff_comentarios identifica comentário novo
    por id, então id repetido faria um comentário da origem nunca aparecer
    como novo no log."""
    usados = {c.get("id") for c in (destino_comentarios or []) if isinstance(c, dict)}
    resultado = []
    for c in origem_comentarios or []:
        if not isinstance(c, dict):
            continue
        novo = dict(c)
        if novo.get("id") in usados:
            novo["id"] = f"{novo.get('id')}-m{uuid.uuid4().hex[:6]}"
        usados.add(novo.get("id"))
        resultado.append(novo)
    return resultado


def _bloco_fusao(origem, destino, usuario, agora, herdados):
    """Bloco anexado ao fim da descrição do destino. Recebe `herdados` (campos
    que a origem preencheu por estarem vazios no destino) para não listar como
    descartado algo que na verdade foi aproveitado."""
    linhas = [
        SEPARADOR,
        f'Fundido de "{origem.titulo}" ({origem.id})',
        f'por {usuario} em {agora.strftime("%d/%m/%Y %H:%M")}',
    ]

    desc_origem = (origem.descricao or "").strip()
    if desc_origem:
        linhas += ["", desc_origem]

    descartados = []
    if "prazo" not in herdados and (origem.prazo or "").strip() and (origem.prazo or "") != (destino.prazo or ""):
        descartados.append(f"Prazo na origem: {origem.prazo}")
    if "github_url" not in herdados and (origem.github_url or "").strip() and (origem.github_url or "") != (destino.github_url or ""):
        descartados.append(f"GitHub na origem: {origem.github_url}")
    # Prioridade nunca fica vazia (o default é "Normal"), então não entra na
    # regra de "preencher vazios" — o destino manda e a divergência fica aqui.
    if (origem.prioridade or "Normal") != (destino.prioridade or "Normal"):
        descartados.append(f"Prioridade na origem: {origem.prioridade}")
    if "recorrencia" not in herdados and origem.recorrente:
        descartados.append(
            f"A origem era recorrente a cada {origem.recorrencia_dias} dia(s) — recorrência não foi transferida"
        )
    if (origem.autor or "") and origem.autor != destino.autor:
        descartados.append(f"Autor da origem: {origem.autor}")

    if descartados:
        linhas += [""] + descartados
    return "\n".join(linhas)


def fundir_cards(db, origem: CardDB, destino: CardDB, usuario: str):
    """Move todo o conteúdo da origem para o destino e apaga a origem.
    Não faz commit — quem chama decide a fronteira da transação."""
    agora = datetime.now()
    agora_iso = agora.isoformat()

    # Fotografia pra desfazer: a origem inteira, o destino antes, e quais
    # linhas de outras tabelas a fusão vai mover.
    # ids das linhas de `model` que pertencem à origem
    def _ids(model):
        return [r.id for r in db.query(model).filter(model.card_id == origem.id).all()]

    reversao = {
        "origem": linha_para_dict(origem),
        "destino_id": destino.id,
        "destino_antes": campos_destino(destino),
        "movidos": {
            "anexos": _ids(AttachmentDB), "sugestoes": _ids(SuggestionDB),
            "notas": _ids(UserNoteDB), "desenhos": _ids(DrawingDB), "logs": _ids(AuditLogDB),
            "tempo": [{"id": r.id, "item_id": r.item_id}
                      for r in db.query(TimeEntryDB).filter(TimeEntryDB.card_id == origem.id).all()],
        },
        "card_seen": [linha_para_dict(r) for r in db.query(CardSeenDB).filter(CardSeenDB.card_id == origem.id).all()],
        "item_seen": [linha_para_dict(r) for r in db.query(ItemSeenDB).filter(ItemSeenDB.card_id == origem.id).all()],
        # PRs ligadas pelo código e seguidores: cada linha da origem com a
        # marca de se foi movida pro destino ou descartada (o destino já tinha
        # a mesma PR / o mesmo seguidor). Desfazer usa isso pra devolver.
        "prs": [], "seguidores": [],
        # sugestões "etapa:<id>" cujo id de etapa foi remapeado: {sug_id: campo_alvo antigo}
        "sugestoes_campo": {},
    }

    # --- campos de vaga única: destino manda, origem preenche o que está vazio
    herdados = []
    if not (destino.prazo or "").strip() and (origem.prazo or "").strip():
        destino.prazo = origem.prazo
        herdados.append("prazo")
    if not (destino.github_url or "").strip() and (origem.github_url or "").strip():
        destino.github_url = origem.github_url
        herdados.append("github_url")
    if not destino.recorrente and origem.recorrente:
        destino.recorrente = True
        destino.recorrencia_dias = origem.recorrencia_dias
        destino.recorrencia_coluna_reset = destino.status
        destino.recorrencia_proximo_reset = origem.recorrencia_proximo_reset
        herdados.append("recorrencia")

    bloco = _bloco_fusao(origem, destino, usuario, agora, herdados)
    desc_destino = (destino.descricao or "").rstrip()
    destino.descricao = f"{desc_destino}\n\n{bloco}" if desc_destino else bloco

    # --- coleções JSON do próprio card
    checklist_origem, remap = _remap_checklist(origem.checklist, destino.checklist)
    secoes_origem, remap_secoes = _remap_secoes(origem.secoes, destino.secoes)
    for item in checklist_origem:
        if item.get("secao"):
            item["secao"] = remap_secoes.get(item["secao"], item["secao"])
    destino.checklist = list(destino.checklist or []) + checklist_origem
    destino.secoes = list(destino.secoes or []) + secoes_origem

    comentarios_origem = _remap_comentarios(origem.comentarios, destino.comentarios)
    destino.comentarios = list(destino.comentarios or []) + comentarios_origem

    # responsáveis: junta os dois sem repetir
    responsaveis = list(destino.responsaveis or [])
    for nome in origem.responsaveis or []:
        if nome not in responsaveis:
            responsaveis.append(nome)
    destino.responsaveis = responsaveis

    # --- sugestão que aponta pra etapa ("etapa:<id>") cujo id mudou acompanha
    # o id novo — senão, aceitá-la mudaria o texto da etapa do destino.
    for sug_id, campo_alvo in db.query(SuggestionDB.id, SuggestionDB.campo_alvo).filter(
            SuggestionDB.card_id == origem.id, SuggestionDB.campo_alvo.like("etapa:%")).all():
        etapa_id = campo_alvo.split(":", 1)[1]
        if etapa_id in remap:
            db.query(SuggestionDB).filter(SuggestionDB.id == sug_id).update(
                {SuggestionDB.campo_alvo: f"etapa:{remap[etapa_id]}"}, synchronize_session=False)
            reversao["sugestoes_campo"][sug_id] = campo_alvo

    # --- PRs ligadas pelo código e seguidores (chave composta com card_id):
    # vão pro destino, sem repetir o que ele já tem.
    for model, chave, campo in ((CardPrDB, "prs", "chave"), (CardSeguidorDB, "seguidores", "user_id")):
        ja_no_destino = {getattr(r, campo) for r in db.query(model).filter(model.card_id == destino.id).all()}
        for row in db.query(model).filter(model.card_id == origem.id).all():
            movida = getattr(row, campo) not in ja_no_destino
            reversao[chave].append({"linha": linha_para_dict(row), "movida": movida})
            if movida:
                db.query(model).filter(model.card_id == origem.id, getattr(model, campo) == getattr(row, campo)).update(
                    {model.card_id: destino.id}, synchronize_session=False)
            else:
                db.query(model).filter(model.card_id == origem.id, getattr(model, campo) == getattr(row, campo)).delete(
                    synchronize_session=False)

    # --- tabelas que referenciam card_id
    n_anexos = db.query(AttachmentDB).filter(AttachmentDB.card_id == origem.id).update(
        {AttachmentDB.card_id: destino.id}, synchronize_session=False)
    n_sugestoes = db.query(SuggestionDB).filter(SuggestionDB.card_id == origem.id).update(
        {SuggestionDB.card_id: destino.id}, synchronize_session=False)
    n_notas = db.query(UserNoteDB).filter(UserNoteDB.card_id == origem.id).update(
        {UserNoteDB.card_id: destino.id}, synchronize_session=False)
    n_desenhos = db.query(DrawingDB).filter(DrawingDB.card_id == origem.id).update(
        {DrawingDB.card_id: destino.id}, synchronize_session=False)
    # card_titulo fica como estava de propósito: é o nome que o card tinha na
    # hora do evento, e reescrever isso falsificaria o histórico.
    # alvo_id guarda de qual card o registro veio: reversao.py não deixa
    # desfazê-lo no destino (aplicaria o histórico da origem em outro card).
    # Registro que já veio de uma fusão anterior (alvo_id preenchido) guarda
    # a origem verdadeira: sobrescrever com a origem desta fusão fazia o
    # histórico de um card escondido aparecer numa cadeia A->B->C. O valor de
    # antes fica na reversão, pro desfazer devolver em vez de zerar.
    reversao["logs_alvo_antes"] = {
        i: a for i, a in db.query(AuditLogDB.id, AuditLogDB.alvo_id).filter(
            AuditLogDB.card_id == origem.id, AuditLogDB.alvo_id != None).all()}  # noqa: E711
    db.query(AuditLogDB).filter(AuditLogDB.card_id == origem.id, AuditLogDB.alvo_id == None).update(  # noqa: E711
        {AuditLogDB.alvo_id: origem.id}, synchronize_session=False)
    n_log = db.query(AuditLogDB).filter(AuditLogDB.card_id == origem.id).update(
        {AuditLogDB.card_id: destino.id}, synchronize_session=False)

    # --- estado de "lido" por etapa acompanha a etapa (com o id já remapeado)
    for row in db.query(ItemSeenDB).filter(ItemSeenDB.card_id == origem.id).all():
        novo_item_id = remap.get(row.item_id, row.item_id)
        ja_existe = db.query(ItemSeenDB).filter(
            ItemSeenDB.card_id == destino.id,
            ItemSeenDB.item_id == novo_item_id,
            ItemSeenDB.user_id == row.user_id,
        ).first()
        if ja_existe is None:
            db.add(ItemSeenDB(card_id=destino.id, item_id=novo_item_id,
                              user_id=row.user_id, visto_versao=row.visto_versao))
        db.delete(row)

    # --- tempo trabalhado vai junto, apontando pra etapa com o id remapeado
    n_tempo = 0
    for row in db.query(TimeEntryDB).filter(TimeEntryDB.card_id == origem.id).all():
        row.card_id = destino.id
        if row.item_id:
            row.item_id = remap.get(row.item_id, row.item_id)
        n_tempo += 1

    # O "lido" do card em si não migra: a fusão é uma mudança que todo mundo
    # precisa enxergar como não vista no destino.
    db.query(CardSeenDB).filter(CardSeenDB.card_id == origem.id).delete(synchronize_session=False)

    # contagem do que foi movido — volta pro endpoint e vai pro log
    resumo = {
        "etapas": len(checklist_origem),
        "comentarios": len(comentarios_origem),
        "anexos": n_anexos,
        "sugestoes": n_sugestoes,
        "notas": n_notas,
        "desenhos": n_desenhos,
        "eventos_log": n_log,
        "registros_tempo": n_tempo,
    }

    detalhe = (
        f"{resumo['etapas']} etapa(s), {resumo['comentarios']} comentário(s), "
        f"{resumo['anexos']} anexo(s), {resumo['sugestoes']} sugestão(ões), "
        f"{resumo['notas']} anotação(ões), {resumo['desenhos']} desenho(s)"
    )
    reversao["destino_depois"] = campos_destino(destino)
    _mk_log(db, destino.id, destino.titulo, usuario, "card_fundido",
            valor_antigo=origem.titulo, valor_novo=destino.titulo, detalhe=detalhe, reversao=reversao)

    # A fusão conta como alteração para todo mundo, menos para quem a fez.
    destino.alteracoes = (destino.alteracoes or 0) + 1
    destino.updated_em = agora_iso

    db.delete(origem)
    return resumo
