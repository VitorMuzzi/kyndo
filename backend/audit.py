"""Auditoria dos cards: compara o card gravado com o que chegou e grava um
registro por mudança (já com o necessário pra desfazer). Também limpa e
carimba a autoria do checklist antes de salvar."""
import re
import uuid
from datetime import datetime

from models import AuditLogDB

# campos aceitos do cliente em etapa / sub-etapa (o resto é descartado).
# `secao` (id da seção do card onde a etapa está) só existe na etapa: a
# sub-etapa fica sempre na seção da etapa dela.
CHECKLIST_ITEM_FIELDS = ("id", "texto", "concluido", "criador", "concluidoPor", "notas", "responsavel", "prazo", "secao")
SUBETAPA_FIELDS = ("id", "texto", "concluido", "criador", "concluidoPor", "notas", "responsavel", "prazo")

# Campos de etapa/sub-etapa com o mesmo tratamento no histórico e no desfazer:
# sufixo da ação (etapa_<sufixo> / subetapa_<sufixo>) -> campo no checklist.
CAMPOS_DA_ETAPA = {
    "observacao_editada": "notas",
    "responsavel_alterado": "responsavel",
    "prazo_alterado": "prazo",
}

# teto do texto de etapa/sub-etapa (a sugestão que muda uma etapa segue o mesmo)
TETO_TEXTO_ETAPA = 500

# prazo de etapa só vale no formato AAAA-MM-DD
_DATA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Seções do card: títulos que agrupam as etapas na tela (não são tarefas, não
# contam no progresso). Ficam em `cards.secoes` = [{id, titulo}], na ordem em
# que aparecem; cada etapa aponta pra sua com `secao`. Etapa sem `secao` (ou
# com uma que não existe mais) aparece antes da primeira seção.
_ID_SECAO = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
MAX_SECOES = 50

# campo simples do card -> nome da ação no log
SIMPLE_CARD_FIELDS = [
    ("titulo", "titulo_alterado"),
    ("descricao", "descricao_alterada"),
    ("status", "status_alterado"),
    ("prioridade", "prioridade_alterada"),
    ("prazo", "prazo_alterado"),
    ("github_url", "github_url_alterado"),
]

# Versão dicionário de SIMPLE_CARD_FIELDS pra quem só precisa de `campo -> acao`
# (ex.: aplicar sugestão aceita) sem remontar o mapa.
SIMPLE_CARD_FIELDS_MAP = dict(SIMPLE_CARD_FIELDS)


def _mk_log(db, card_id, card_titulo, usuario, acao, valor_antigo=None, valor_novo=None, detalhe=None,
            reversao=None, alvo_tipo=None, alvo_id=None, lixeira_id=None):
    """Grava um registro na auditoria (não faz commit).
    `reversao` guarda o necessário pra desfazer (ver reversao.py); para
    alvos fora de card, card_titulo carrega o nome do alvo (nota, usuário...)."""
    db.add(AuditLogDB(
        id=f"log-{uuid.uuid4().hex[:10]}",
        card_id=card_id,
        card_titulo=card_titulo or "",
        usuario=usuario,
        acao=acao,
        valor_antigo=valor_antigo,
        valor_novo=valor_novo,
        detalhe=detalhe,
        data=datetime.now().isoformat(),
        alvo_tipo=alvo_tipo,
        alvo_id=alvo_id,
        reversao=reversao,
        lixeira_id=lixeira_id,
    ))


def posicao_em(lista, item_id):
    """(índice, id do anterior) de um item numa lista de dicts com id — é o
    que reversao.py usa pra devolver um item excluído ao mesmo lugar."""
    for i, x in enumerate(lista or []):
        if isinstance(x, dict) and x.get("id") == item_id:
            anterior = lista[i - 1].get("id") if i > 0 and isinstance(lista[i - 1], dict) else None
            return i, anterior
    return None, None


# só o estado de conclusão — é o que o desfazer de concluir/reabrir compara
def _estado_conclusao(no):
    return {"concluido": bool(no.get("concluido")), "concluidoPor": no.get("concluidoPor")}


# sub-etapas da etapa `pai_id`
def _filhas(checklist, pai_id):
    for item in checklist or []:
        if isinstance(item, dict) and item.get("id") == pai_id:
            return item.get("subetapas") or []
    return []


# lista onde o item mora: a raiz (pai None) ou as sub-etapas do pai
def _lista_do_pai(checklist, pai_id):
    if pai_id is None:
        return checklist or []
    return _filhas(checklist, pai_id)


def _limpar_atribuicao(no):
    """responsavel e prazo vêm do cliente: nome curto ou nada, data AAAA-MM-DD
    ou nada. Vazio sai do dicionário em vez de virar None em toda etapa."""
    resp = no.pop("responsavel", None)
    if isinstance(resp, str) and resp.strip():
        no["responsavel"] = resp.strip()[:100]
    prazo = no.pop("prazo", None)
    if isinstance(prazo, str) and _DATA_ISO.match(prazo):
        no["prazo"] = prazo
    # Texto e descrição também chegam do cliente: sempre texto, com teto.
    for campo, teto in (("texto", TETO_TEXTO_ETAPA), ("notas", 20_000)):
        if campo in no:
            no[campo] = str(no[campo] or "")[:teto]


def _versionar_notas(no, antigo, sempre):
    """notas_versao é recalculada aqui, nunca confiada do cliente. Etapa sempre
    tem; sub-etapa só a partir da primeira descrição, pra não mudar o formato
    das sub-etapas que nunca tiveram."""
    old_notas = (antigo or {}).get("notas") or ""
    new_notas = no.get("notas") or ""
    base_versao = (antigo or {}).get("notas_versao", 0) or 0
    if sempre or new_notas or base_versao:
        no["notas_versao"] = base_versao + 1 if new_notas != old_notas else base_versao


# limpa as sub-etapas de uma etapa
def _sanitize_subetapas(raw_subetapas, antigos):
    out = []
    if not isinstance(raw_subetapas, list):
        return out
    for s in raw_subetapas:
        if isinstance(s, dict) and isinstance(s.get("id"), str):
            sub = {k: s.get(k) for k in SUBETAPA_FIELDS if k in s}
            _limpar_atribuicao(sub)
            _versionar_notas(sub, antigos.get(s["id"]), sempre=False)
            out.append(sub)
    return out


# limpa uma etapa (e as sub-etapas dela)
def _sanitize_item(raw_item, antigos, secoes_validas):
    item = {k: raw_item.get(k) for k in CHECKLIST_ITEM_FIELDS if k in raw_item}
    # seção que não existe no card não é guardada (a etapa fica "sem seção");
    # id de seção que não é texto (lista, dict) também cai fora — testar ele
    # contra o conjunto dava TypeError (500).
    if not isinstance(item.get("secao"), str) or item["secao"] not in secoes_validas:
        item.pop("secao", None)
    _limpar_atribuicao(item)
    item["subetapas"] = _sanitize_subetapas(raw_item.get("subetapas"), antigos)
    _versionar_notas(item, antigos.get(raw_item["id"]), sempre=True)
    return item


def sanitize_checklist(raw_checklist, old_checklist, secoes_validas=frozenset()):
    """Remonta cada etapa só com os campos conhecidos — joga fora chaves
    calculadas no cliente (ex.: notas_nao_vista) e sempre recalcula
    notas_versao no servidor, nunca confia no valor que o cliente devolveu. O antigo é
    procurado nos dois níveis: etapa que vira sub-etapa leva a versão junto.
    `secoes_validas`: ids das seções do card; `secao` fora delas é descartada."""
    antigos = {iid: no for iid, (_, no, _) in _flatten_niveis(old_checklist).items()}
    result = []
    if not isinstance(raw_checklist, list):
        return result
    for raw in raw_checklist:
        if isinstance(raw, dict) and isinstance(raw.get("id"), str):
            result.append(_sanitize_item(raw, antigos, secoes_validas))
    return result


def sanitize_secoes(raw_secoes):
    """Seções vindas do cliente: só {id, titulo}, id seguro e sem repetir,
    título com texto (até 200 caracteres), no máximo MAX_SECOES."""
    resultado, vistos = [], set()
    for s in raw_secoes or []:
        if not isinstance(s, dict):
            continue
        sid = s.get("id")
        titulo = str(s.get("titulo") or "").strip()[:200]
        if not isinstance(sid, str) or not _ID_SECAO.match(sid) or sid in vistos or not titulo:
            continue
        vistos.add(sid)
        resultado.append({"id": sid, "titulo": titulo})
    return resultado[:MAX_SECOES]


# {id da etapa: id da seção dela (ou None)} — só etapas; sub-etapa segue a mãe
def mapa_de_secoes(checklist):
    return {i["id"]: i.get("secao") for i in checklist or [] if isinstance(i, dict) and "id" in i}


def diff_secoes(db, card_id, titulo, old_secoes, new_secoes, old_checklist, new_checklist, usuario):
    """Um registro só ("secoes_alteradas") por salvamento que criou, renomeou,
    removeu ou reordenou seções, ou trocou etapas de seção. Guarda as seções e
    a seção de cada etapa antes e depois, pro desfazer. Não conta pro aviso de
    "não visto": é organização, como reordenar etapas."""
    old_secoes, new_secoes = old_secoes or [], new_secoes or []
    old_by = {s["id"]: s for s in old_secoes}
    new_by = {s["id"]: s for s in new_secoes}
    partes = [f'criou a seção "{s["titulo"]}"' for s in new_secoes if s["id"] not in old_by]
    partes += [f'removeu a seção "{s["titulo"]}"' for s in old_secoes if s["id"] not in new_by]
    partes += [f'renomeou a seção "{old_by[s["id"]]["titulo"]}" para "{s["titulo"]}"'
               for s in new_secoes if s["id"] in old_by and old_by[s["id"]]["titulo"] != s["titulo"]]
    if [s["id"] for s in old_secoes if s["id"] in new_by] != [s["id"] for s in new_secoes if s["id"] in old_by]:
        partes.append("reordenou as seções")
    antes, depois = mapa_de_secoes(old_checklist), mapa_de_secoes(new_checklist)
    comuns = [iid for iid in depois if iid in antes]
    # Etapa que ficou sem seção porque a dela foi removida não "mudou de
    # seção" — a remoção já está no texto (o mapa guarda as duas pro desfazer).
    trocaram = sum(1 for iid in comuns if (antes[iid] or None) != (depois[iid] or None)
                   and not (depois[iid] is None and antes[iid] not in new_by))
    if trocaram:
        partes.append("1 etapa mudou de seção" if trocaram == 1 else f"{trocaram} etapas mudaram de seção")
    if not partes:
        return
    _mk_log(db, card_id, titulo, usuario, "secoes_alteradas", detalhe="; ".join(partes),
            reversao={"antes": {"secoes": old_secoes, "mapa": {iid: antes[iid] for iid in comuns}},
                      "depois": {"secoes": new_secoes, "mapa": {iid: depois[iid] for iid in comuns}}})



# define criador/concluidoPor de uma etapa pelo que já estava gravado (ver abaixo)
def _carimbar_no(no, antigo, usuario):
    no["criador"] = antigo.get("criador") if antigo else usuario
    if no.get("concluido"):
        ja_estava = antigo is not None and antigo.get("concluido")
        no["concluidoPor"] = antigo.get("concluidoPor") if ja_estava else usuario
    else:
        no["concluidoPor"] = None
    return no


def carimbar_autoria_checklist(checklist, old_checklist, usuario):
    """criador e concluidoPor nunca vêm do cliente: etapa nova é de quem está
    logado, etapa que acabou de ser concluída foi concluída por quem está
    logado, e o resto mantém o que já estava gravado. Sem isso dava pra criar
    ou concluir etapa "como" outra pessoa só editando o payload. Procura o
    antigo por id em qualquer nível, porque etapa vira sub-etapa e vice-versa."""
    antigos = {}
    for item in old_checklist or []:
        if isinstance(item, dict) and "id" in item:
            antigos[item["id"]] = item
            for s in item.get("subetapas") or []:
                if isinstance(s, dict) and "id" in s:
                    antigos[s["id"]] = s

    result = []
    for item in checklist or []:
        if isinstance(item, dict):
            item = _carimbar_no(dict(item), antigos.get(item.get("id")), usuario)
            item["subetapas"] = [
                _carimbar_no(dict(s), antigos.get(s.get("id")), usuario) if isinstance(s, dict) else s
                for s in (item.get("subetapas") or [])
            ]
        result.append(item)
    return result


def _flatten_niveis(checklist):
    """{id: (nivel, item, id_do_pai)} cobrindo os dois níveis. Serve pra
    distinguir uma etapa que foi INDENTADA (mudou de nível) de uma que foi
    realmente excluída — sem isso, reorganizar o checklist enche a auditoria
    de "etapa excluída" + "sub-etapa criada" pra algo que só mudou de lugar."""
    mapa = {}
    for item in checklist or []:
        if isinstance(item, dict) and "id" in item:
            mapa[item["id"]] = (0, item, None)
            for s in item.get("subetapas") or []:
                if isinstance(s, dict) and "id" in s:
                    mapa[s["id"]] = (1, s, item["id"])
    return mapa


def _sequencia_ids(checklist):
    """Ordem de leitura do checklist achatada — compara posição sem se
    importar com nível."""
    seq = []
    for item in checklist or []:
        if isinstance(item, dict) and "id" in item:
            seq.append(item["id"])
            for s in item.get("subetapas") or []:
                if isinstance(s, dict) and "id" in s:
                    seq.append(s["id"])
    return seq


def _diff_estrutura(db, card_id, titulo, old_flat, new_flat, old_checklist, new_checklist, usuario):
    """Registra mudanças de organização (indentar, desindentar, trocar de pai,
    reordenar) e devolve o conjunto de ids que só se MOVERAM — esses não devem
    ser logados como criados nem excluídos pelos diffs de nível.

    Nada disso conta como `meaningful`: reorganizar não é mudança de conteúdo,
    então não acende o aviso de "não visto", igual já acontece com exclusão."""
    movidos = set()
    for iid, (novo_nivel, novo_item, novo_pai) in new_flat.items():
        antigo = old_flat.get(iid)
        if antigo is None:
            continue
        antigo_nivel, antigo_item, antigo_pai = antigo
        texto = novo_item.get("texto") or antigo_item.get("texto") or ""
        indice_antigo, _ = posicao_em(_lista_do_pai(old_checklist, antigo_pai), iid)
        mov = {"item_id": iid, "antes": {"pai_id": antigo_pai, "indice": indice_antigo}, "depois": {"pai_id": novo_pai}}
        if antigo_nivel != novo_nivel:
            movidos.add(iid)
            if novo_nivel == 1:
                pai = (new_flat.get(novo_pai, (None, {}, None))[1] or {}).get("texto") or ""
                _mk_log(db, card_id, titulo, usuario, "etapa_indentada",
                        detalhe=f"{texto} virou sub-etapa de {pai}", reversao=mov)
            else:
                _mk_log(db, card_id, titulo, usuario, "etapa_desindentada",
                        detalhe=f"{texto} deixou de ser sub-etapa e virou etapa", reversao=mov)
        elif novo_nivel == 1 and antigo_pai != novo_pai:
            movidos.add(iid)
            pai_antigo = (old_flat.get(antigo_pai, (None, {}, None))[1] or {}).get("texto") or ""
            pai_novo = (new_flat.get(novo_pai, (None, {}, None))[1] or {}).get("texto") or ""
            _mk_log(db, card_id, titulo, usuario, "subetapa_movida",
                    detalhe=f"{texto}: de {pai_antigo} para {pai_novo}", reversao=mov)

    # Reordenação pura só é registrada quando nada mudou de nível nem de pai —
    # se mudou, os logs acima já explicam o rearranjo.
    if not movidos:
        old_seq, new_seq = _sequencia_ids(old_checklist), _sequencia_ids(new_checklist)
        if set(old_seq) == set(new_seq) and old_seq != new_seq:
            _mk_log(db, card_id, titulo, usuario, "etapas_reordenadas",
                    detalhe=f"{len(new_seq)} item(ns) reorganizado(s)",
                    reversao={"antes": old_seq, "depois": new_seq})
    return movidos


def _diff_campos_da_etapa(db, card_id, titulo, usuario, nivel, detalhe, old, novo):
    """Descrição, responsável e prazo — um registro por campo que mudou.
    Devolve True se algo mudou."""
    meaningful = False
    for sufixo, campo in CAMPOS_DA_ETAPA.items():
        antes, depois = old.get(campo), novo.get(campo)
        if (antes or "") != (depois or ""):
            _mk_log(db, card_id, titulo, usuario, f"{nivel}_{sufixo}", detalhe=detalhe, valor_antigo=antes, valor_novo=depois,
                    reversao={"item_id": novo["id"], "antes": antes, "depois": depois})
            meaningful = True
    return meaningful


# loga o que mudou nas sub-etapas de uma etapa; devolve True se teve mudança que conta pro "não visto"
def _diff_subetapas(db, card_id, titulo, item_texto, old_subs, new_subs, usuario, movidos=frozenset(), pai_id=None):
    old_by_id = {s["id"]: s for s in (old_subs or []) if isinstance(s, dict) and "id" in s}
    new_by_id = {s["id"]: s for s in (new_subs or []) if isinstance(s, dict) and "id" in s}
    meaningful = False
    for sid, s in new_by_id.items():
        old = old_by_id.get(sid)
        if old is None:
            if sid in movidos:
                continue  # não é nova: veio de outro nível/pai, já logado em _diff_estrutura
            _mk_log(db, card_id, titulo, usuario, "subetapa_criada", detalhe=f"{item_texto} > {s.get('texto')}",
                    reversao={"pai_id": pai_id, "item": s})
            meaningful = True
            continue
        if (old.get("texto") or "") != (s.get("texto") or ""):
            _mk_log(db, card_id, titulo, usuario, "subetapa_editada", detalhe=item_texto, valor_antigo=old.get("texto"), valor_novo=s.get("texto"),
                    reversao={"item_id": sid, "antes": old.get("texto"), "depois": s.get("texto")})
            meaningful = True
        if bool(old.get("concluido")) != bool(s.get("concluido")):
            acao = "subetapa_concluida" if s.get("concluido") else "subetapa_reaberta"
            _mk_log(db, card_id, titulo, usuario, acao, detalhe=f"{item_texto} > {s.get('texto')}",
                    reversao={"item_id": sid, "antes": _estado_conclusao(old), "depois": _estado_conclusao(s)})
            meaningful = True
        if _diff_campos_da_etapa(db, card_id, titulo, usuario, "subetapa", f"{item_texto} > {s.get('texto')}", old, s):
            meaningful = True
    for sid, old in old_by_id.items():
        if sid not in new_by_id:
            if sid in movidos:
                continue  # não foi excluída: mudou de nível/pai, já logado em _diff_estrutura
            # Excluir sub-etapa não conta pro aviso de "não visto" da tela inicial — só vai pro log.
            indice, anterior = posicao_em(old_subs, sid)
            _mk_log(db, card_id, titulo, usuario, "subetapa_excluida", detalhe=f"{item_texto} > {old.get('texto')}",
                    reversao={"pai_id": pai_id, "item": old, "indice": indice, "anterior_id": anterior})
    return meaningful


# loga tudo que mudou nas etapas do card; devolve True se teve mudança que conta pro "não visto"
def diff_checklist(db, card_id, titulo, old_checklist, new_checklist, usuario):
    old_by_id = {i["id"]: i for i in (old_checklist or []) if isinstance(i, dict) and "id" in i}
    new_ids = {i["id"] for i in new_checklist}
    old_flat = _flatten_niveis(old_checklist)
    new_flat = _flatten_niveis(new_checklist)
    # Precisa vir ANTES dos diffs por nível: é o que identifica quem só mudou
    # de lugar, pra esses não serem contados como criados nem excluídos.
    movidos = _diff_estrutura(db, card_id, titulo, old_flat, new_flat, old_checklist, new_checklist, usuario)
    meaningful = False
    for item in new_checklist:
        old = old_by_id.get(item["id"])
        if old is None:
            if item["id"] not in movidos:
                _mk_log(db, card_id, titulo, usuario, "etapa_criada", detalhe=item.get("texto"), reversao={"item": item})
                meaningful = True
                continue
            # Desindentada: já veio de uma sub-etapa. Segue pro diff de campos
            # abaixo comparando com o registro antigo dela no outro nível.
            old = old_flat[item["id"]][1]
        if (old.get("texto") or "") != (item.get("texto") or ""):
            _mk_log(db, card_id, titulo, usuario, "etapa_editada", detalhe=item.get("texto"), valor_antigo=old.get("texto"), valor_novo=item.get("texto"),
                    reversao={"item_id": item["id"], "antes": old.get("texto"), "depois": item.get("texto")})
            meaningful = True
        if bool(old.get("concluido")) != bool(item.get("concluido")):
            acao = "etapa_concluida" if item.get("concluido") else "etapa_reaberta"
            _mk_log(db, card_id, titulo, usuario, acao, detalhe=item.get("texto"),
                    reversao={"item_id": item["id"], "antes": _estado_conclusao(old), "depois": _estado_conclusao(item)})
            meaningful = True
        if _diff_campos_da_etapa(db, card_id, titulo, usuario, "etapa", item.get("texto"), old, item):
            meaningful = True
        if _diff_subetapas(db, card_id, titulo, item.get("texto"), old.get("subetapas"), item.get("subetapas"), usuario, movidos, pai_id=item["id"]):
            meaningful = True
    for iid, old in old_by_id.items():
        if iid not in new_ids:
            if iid in movidos:
                continue  # indentada, não excluída — já logado em _diff_estrutura
            # Excluir etapa não conta pro aviso de "não visto" da tela inicial — só vai pro log.
            n_subs = len(old.get("subetapas") or [])
            detalhe = old.get("texto") or ""
            if n_subs:
                detalhe += f" (incluía {n_subs} sub-etapa{'s' if n_subs != 1 else ''})"
            indice, anterior = posicao_em(old_checklist, iid)
            _mk_log(db, card_id, titulo, usuario, "etapa_excluida", detalhe=detalhe,
                    reversao={"item": old, "indice": indice, "anterior_id": anterior})
    return meaningful


# loga comentários novos e removidos; só comentário novo conta pro "não visto"
def diff_comentarios(db, card_id, titulo, old_comentarios, new_comentarios, usuario):
    old_by_id = {c["id"]: c for c in (old_comentarios or []) if isinstance(c, dict) and "id" in c}
    new_ids = {c["id"] for c in (new_comentarios or []) if isinstance(c, dict) and "id" in c}
    meaningful = False
    for c in new_comentarios or []:
        if isinstance(c, dict) and c.get("id") not in old_by_id:
            _mk_log(db, card_id, titulo, usuario, "comentario_adicionado", detalhe=c.get("texto"), reversao={"comentario": c})
            meaningful = True
    # Só quem tem editar_card chega aqui com comentário faltando (o router
    # reverte os demais), mas mesmo essa pessoa não pode apagar conversa sem
    # deixar rastro. Como na exclusão de etapa, é logado sem contar pro badge.
    for cid, old in old_by_id.items():
        if cid not in new_ids:
            autor = old.get("autor") or "?"
            indice, anterior = posicao_em(old_comentarios, cid)
            _mk_log(db, card_id, titulo, usuario, "comentario_removido",
                    detalhe=f"de {autor}: {old.get('texto')}",
                    reversao={"comentario": old, "indice": indice, "anterior_id": anterior})
    return meaningful


# loga mudanças nos campos simples do card e nos responsáveis
def diff_card_fields(db, db_card, new, usuario, titulo_ref):
    meaningful = False
    for field, acao in SIMPLE_CARD_FIELDS:
        old_v = getattr(db_card, field) or ""
        new_v = getattr(new, field) or ""
        if old_v != new_v:
            _mk_log(db, db_card.id, titulo_ref, usuario, acao, valor_antigo=old_v or None, valor_novo=new_v or None,
                    reversao={"campo": field, "antes": getattr(db_card, field), "depois": getattr(new, field)})
            meaningful = True
    old_resp = sorted(db_card.responsaveis or [])
    # lista vazia/ausente no payload = não mexeu nos responsáveis
    new_resp = sorted(new.responsaveis or []) if new.responsaveis else old_resp
    if old_resp != new_resp:
        _mk_log(db, db_card.id, titulo_ref, usuario, "responsaveis_alterados", valor_antigo=", ".join(old_resp) or None, valor_novo=", ".join(new_resp) or None,
                reversao={"antes": list(db_card.responsaveis or []), "depois": list(new.responsaveis or [])})
        meaningful = True
    return meaningful


def process_card_update(db, db_card, new, usuario):
    """Compara o payload com o card gravado e loga cada mudança em AuditLogDB.
    Devolve (checklist_limpo, meaningful); `meaningful` é False quando as únicas
    mudanças no checklist foram exclusões — essas vão pro log mas não acendem
    o aviso de "não visto" da tela inicial. As seções limpas ficam em
    `new.secoes` (payload sem `secoes` = não mexeu, valem as gravadas)."""
    titulo_ref = new.titulo or db_card.titulo
    secoes = sanitize_secoes(db_card.secoes if new.secoes is None else new.secoes)
    new.secoes = secoes
    sanitized_checklist = carimbar_autoria_checklist(
        sanitize_checklist(new.checklist, db_card.checklist, {s["id"] for s in secoes}), db_card.checklist, usuario
    )
    meaningful = diff_card_fields(db, db_card, new, usuario, titulo_ref)
    if diff_checklist(db, db_card.id, titulo_ref, db_card.checklist, sanitized_checklist, usuario):
        meaningful = True
    diff_secoes(db, db_card.id, titulo_ref, db_card.secoes, secoes, db_card.checklist, sanitized_checklist, usuario)
    if diff_comentarios(db, db_card.id, titulo_ref, db_card.comentarios, new.comentarios, usuario):
        meaningful = True
    return sanitized_checklist, meaningful


# registra a criação do card
def log_card_created(db, card, usuario):
    _mk_log(db, card.id, card.titulo, usuario, "card_criado")


# registra a exclusão; com lixeira_id dá pra desfazer (recupera da lixeira)
def log_card_deleted(db, card, usuario, lixeira_id=None):
    _mk_log(db, card.id, card.titulo, usuario, "card_excluido", lixeira_id=lixeira_id,
            reversao={"lixeira_id": lixeira_id} if lixeira_id else None)
