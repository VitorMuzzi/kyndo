"""Lixeira: nada é apagado na hora.

Excluir guarda uma fotografia completa (a linha e o que depende dela) em
LixeiraDB e só então tira as linhas das tabelas vivas. Arquivos de anexo ficam
no disco até a lixeira expirar — sem a linha em AttachmentDB ninguém consegue
baixá-los, então continuam tão inacessíveis quanto antes.

Depois de PRAZO_DIAS, purgar_lixeira() apaga de vez (linha e arquivos).
Não há processo agendado neste app: a purga roda na subida e nas leituras da
auditoria/lixeira, como _apply_due_recurrences faz com a recorrência."""
import os
import uuid
from datetime import datetime, timedelta

from attachment_storage import caminho_do_anexo
from codigos import proximo_numero
from models import (
    AttachmentDB, CardDB, CardSeenDB, CardSeguidorDB, ColumnDB, DrawingDB, ItemSeenDB, LixeiraDB,
    MembroDB, RoleDB, SuggestionDB, TimeEntryDB, UserDB, UserNoteDB, UserRoleDB,
)
from membros import eh_membro, entrar, sair

# quanto tempo o item fica na lixeira antes de sumir de vez
PRAZO_DIAS = 30


class RecuperacaoImpossivel(Exception):
    """O item não pode voltar sem passar por cima de algo que existe agora."""


# fotografa uma linha do banco num dict (todas as colunas)
def linha_para_dict(row):
    return {c.name: getattr(row, c.name) for c in row.__table__.columns}


# caminho inverso: monta a linha de volta, ignorando chave que não é coluna
def dict_para_linha(model, dados):
    colunas = {c.name for c in model.__table__.columns}
    return model(**{k: v for k, v in (dados or {}).items() if k in colunas})


# quando o item excluído some de vez
def expira_em(excluido_em_iso: str) -> datetime:
    return datetime.fromisoformat(excluido_em_iso) + timedelta(days=PRAZO_DIAS)


# cria o registro na lixeira e devolve o id dele
def _guardar(db, tipo, alvo_id, titulo, dados, usuario, card_id=None, dono_id=None):
    item = LixeiraDB(
        id=f"lix-{uuid.uuid4().hex[:12]}", tipo=tipo, alvo_id=alvo_id, titulo=titulo or "",
        card_id=card_id, dono_id=dono_id, dados=dados, excluido_por=usuario,
        excluido_em=datetime.now().isoformat(),
    )
    db.add(item)
    return item.id


# --------------------------------------------------------------------- card

def excluir_card(db, card, usuario, manter_tempo=False):
    """Manda o card e tudo que só existe por causa dele pra lixeira. Sugestões,
    notas e desenhos vinculados continuam nas tabelas deles apontando pro id
    do card — reaparecem sozinhos quando ele volta. Não faz commit.
    manter_tempo: o tempo registrado fica nas tabelas vivas (transferência
    pra outro painel: as horas continuam contando aqui)."""
    agora = datetime.now().isoformat()
    # Cronômetro rodando aqui para agora: recuperado depois, ele voltaria
    # "rodando" e a pessoa ficaria com dois ligados ao mesmo tempo.
    for e in db.query(TimeEntryDB).filter(TimeEntryDB.card_id == card.id, TimeEntryDB.fim == None).all():  # noqa: E711
        e.fim = agora
    db.flush()

    tempo = [] if manter_tempo else db.query(TimeEntryDB).filter(TimeEntryDB.card_id == card.id).all()
    anexos = db.query(AttachmentDB).filter(AttachmentDB.card_id == card.id).all()
    vistos = db.query(CardSeenDB).filter(CardSeenDB.card_id == card.id).all()
    itens_vistos = db.query(ItemSeenDB).filter(ItemSeenDB.card_id == card.id).all()
    dados = {
        "card": linha_para_dict(card),
        "tempo": [linha_para_dict(r) for r in tempo],
        "anexos": [linha_para_dict(r) for r in anexos],
        "card_seen": [linha_para_dict(r) for r in vistos],
        "item_seen": [linha_para_dict(r) for r in itens_vistos],
    }
    for r in tempo + anexos + vistos + itens_vistos:
        db.delete(r)
    db.delete(card)
    return _guardar(db, "card", card.id, card.titulo, dados, usuario, card_id=card.id)


def recuperar_card(db, dados):
    """Devolve o card. Se a coluna dele foi arquivada ou não existe mais, ele
    volta pra primeira coluna ativa — e o aviso diz isso. Retorna (card, aviso)."""
    base = dados["card"]
    if db.query(CardDB).filter(CardDB.id == base["id"]).first():
        raise RecuperacaoImpossivel("Já existe um card com este id — ele provavelmente já foi recuperado.")
    card = dict_para_linha(CardDB, base)
    aviso = None
    coluna = db.query(ColumnDB).filter(ColumnDB.id == card.status, ColumnDB.arquivado == False).first()  # noqa: E712
    if coluna is None:
        primeira = db.query(ColumnDB).filter(ColumnDB.arquivado == False).order_by(ColumnDB.ordem).first()  # noqa: E712
        if primeira is None:
            raise RecuperacaoImpossivel("Não há nenhuma coluna ativa para receber o card.")
        aviso = f'A coluna original não existe mais — o card voltou para "{primeira.titulo}".'
        card.status = primeira.id
    if card.numero is None:  # excluído antes de os cards terem código
        card.numero = proximo_numero(db)
    db.add(card)
    # devolve as dependências, pulando o que já existir de novo
    for r in dados.get("tempo") or []:
        if not db.query(TimeEntryDB).filter(TimeEntryDB.id == r["id"]).first():
            db.add(dict_para_linha(TimeEntryDB, r))
    for r in dados.get("anexos") or []:
        if not db.query(AttachmentDB).filter(AttachmentDB.id == r["id"]).first():
            db.add(dict_para_linha(AttachmentDB, r))
    for r in dados.get("card_seen") or []:
        if not db.query(CardSeenDB).filter(CardSeenDB.card_id == r["card_id"], CardSeenDB.user_id == r["user_id"]).first():
            db.add(dict_para_linha(CardSeenDB, r))
    for r in dados.get("item_seen") or []:
        if not db.query(ItemSeenDB).filter(ItemSeenDB.card_id == r["card_id"], ItemSeenDB.item_id == r["item_id"],
                                           ItemSeenDB.user_id == r["user_id"]).first():
            db.add(dict_para_linha(ItemSeenDB, r))
    return card, aviso


# ------------------------------------------------------- itens de uma linha

# tipo -> (modelo, como achar o título, card_id da linha, dono da linha)
TIPOS_SIMPLES = {
    "anexo": (AttachmentDB, lambda r: r.nome_original, lambda r: r.card_id, lambda r: None),
    "sugestao": (SuggestionDB, lambda r: (r.texto or "")[:80], lambda r: r.card_id, lambda r: None),
    "tempo": (TimeEntryDB, lambda r: r.usuario, lambda r: r.card_id, lambda r: None),
    "nota": (UserNoteDB, lambda r: r.titulo, lambda r: r.card_id, lambda r: r.user_id),
    "desenho": (DrawingDB, lambda r: r.titulo, lambda r: r.card_id, lambda r: r.user_id),
}


# manda um item simples (anexo, sugestão, tempo, nota, desenho) pra lixeira. Não faz commit.
def excluir_linha(db, tipo, row, usuario):
    model, titulo, card_de, dono_de = TIPOS_SIMPLES[tipo]
    dados = {"linha": linha_para_dict(row)}
    lixeira_id = _guardar(db, tipo, row.id, titulo(row), dados, usuario, card_id=card_de(row), dono_id=dono_de(row))
    db.delete(row)
    return lixeira_id


# devolve um item simples da lixeira; recusa se o card dele não existir mais
def recuperar_linha(db, tipo, dados):
    model = TIPOS_SIMPLES[tipo][0]
    base = dados["linha"]
    if db.query(model).filter(model.id == base["id"]).first():
        raise RecuperacaoImpossivel("Este item já existe — provavelmente já foi recuperado.")
    card_id = base.get("card_id")
    # Nota/desenho podem ficar sem card; anexo, sugestão e tempo não existem sem ele.
    if tipo in ("anexo", "sugestao", "tempo") and not db.query(CardDB).filter(CardDB.id == card_id).first():
        raise RecuperacaoImpossivel("O card deste item está na lixeira — recupere o card primeiro.")
    linha = dict_para_linha(model, base)
    if tipo in ("nota", "desenho") and card_id and not db.query(CardDB).filter(CardDB.id == card_id).first():
        linha.card_id = None
    db.add(linha)
    return linha


# ------------------------------------------------------------- usuário/cargo

# manda o usuário pra lixeira junto com a lista de cargos dele
def excluir_usuario(db, user, usuario):
    """Tira a pessoa DESTE painel (a conta continua existindo, ela pode estar
    em outros). Guarda a participação (chefe, permissões pessoais) e os cargos."""
    vinculos = db.query(UserRoleDB).filter(UserRoleDB.user_id == user.id).all()
    membro = db.query(MembroDB).filter(MembroDB.user_id == user.id).first()
    dados = {"usuario": {"id": user.id, "nome": user.nome}, "membro": linha_para_dict(membro) if membro else None,
             "cargos": [v.role_id for v in vinculos]}
    sair(db, user.id)
    return _guardar(db, "usuario", user.id, user.nome, dados, usuario)


# Põe a pessoa de volta no painel, com os cargos que ainda existem.
# Retorna (user, True se algum cargo não voltou).
def recuperar_usuario(db, dados):
    base = dados["usuario"]
    user = db.query(UserDB).filter(UserDB.id == base["id"]).first()
    if "membro" not in dados:
        # Exclusão de antes da 3.0: lá a conta inteira era apagada. Recria a conta.
        if user is None:
            if db.query(UserDB).filter(UserDB.nome == base["nome"]).first():
                raise RecuperacaoImpossivel(f'Já existe outro usuário chamado "{base["nome"]}" — renomeie ou exclua esse antes.')
            user = dict_para_linha(UserDB, base)
            # Sessões abertas antes da exclusão não voltam a valer junto com a conta.
            user.senha_versao = (user.senha_versao or 0) + 1
            db.add(user)
            db.flush()
        membro = {"user_id": user.id, "chefe_id": base.get("chefe_id"),
                  "ve_so_subordinados": base.get("ve_so_subordinados"), "permissoes_pessoais": base.get("permissoes_pessoais")}
    else:
        if user is None:
            raise RecuperacaoImpossivel("A conta desta pessoa não existe mais.")
        membro = dados.get("membro") or {"user_id": user.id}
    if eh_membro(db, user.id):
        raise RecuperacaoImpossivel(f"{user.nome} já está no painel — provavelmente já foi recuperado.")
    cargos = [rid for rid in dados.get("cargos") or [] if db.query(RoleDB).filter(RoleDB.id == rid).first()]
    entrar(db, user.id, cargos=cargos)
    db.flush()
    linha = db.query(MembroDB).filter(MembroDB.user_id == user.id).first()
    chefe = membro.get("chefe_id")
    linha.chefe_id = chefe if chefe and eh_membro(db, chefe) else None
    linha.ve_so_subordinados = bool(membro.get("ve_so_subordinados"))
    linha.permissoes_pessoais = membro.get("permissoes_pessoais")
    return user, len(cargos) < len(dados.get("cargos") or [])


# manda o cargo pra lixeira guardando quem tinha ele
def excluir_cargo(db, role, usuario):
    vinculos = db.query(UserRoleDB).filter(UserRoleDB.role_id == role.id).all()
    dados = {"cargo": linha_para_dict(role), "usuarios": [v.user_id for v in vinculos]}
    for v in vinculos:
        db.delete(v)
    db.delete(role)
    return _guardar(db, "cargo", role.id, role.nome, dados, usuario)


# devolve o cargo e reatribui a quem ainda existe. Retorna (role, ids dessas pessoas).
def recuperar_cargo(db, dados):
    base = dados["cargo"]
    if db.query(RoleDB).filter(RoleDB.id == base["id"]).first():
        raise RecuperacaoImpossivel("Este cargo já existe — provavelmente já foi recuperado.")
    if db.query(RoleDB).filter(RoleDB.nome == base["nome"]).first():
        raise RecuperacaoImpossivel(f'Já existe outro cargo chamado "{base["nome"]}" — renomeie esse antes.')
    role = dict_para_linha(RoleDB, base)
    db.add(role)
    usuarios = [uid for uid in dados.get("usuarios") or [] if eh_membro(db, uid)]
    for uid in usuarios:
        db.add(UserRoleDB(user_id=uid, role_id=role.id))
    return role, usuarios


# ------------------------------------------------------------------- purga

# nomes dos arquivos no disco que somem junto com este item
def _arquivos(item: LixeiraDB):
    dados = item.dados or {}
    if item.tipo == "anexo":
        return [dados.get("linha", {}).get("nome_arquivo")]
    if item.tipo == "card":
        return [a.get("nome_arquivo") for a in dados.get("anexos") or []]
    return []


def purgar_lixeira(db):
    """Apaga de vez o que passou do prazo. Faz commit."""
    limite = (datetime.now() - timedelta(days=PRAZO_DIAS)).isoformat()
    vencidos = db.query(LixeiraDB).filter(LixeiraDB.excluido_em < limite).all()
    if not vencidos:
        return 0
    for item in vencidos:
        for nome in _arquivos(item):
            if not nome:
                continue
            caminho = caminho_do_anexo(nome, db.info.get("painel_id"))
            if os.path.isfile(caminho):
                try:
                    os.remove(caminho)
                except OSError:
                    pass  # arquivo travado fica pra próxima purga; a linha some de qualquer jeito
        if item.tipo == "card":
            # O card não volta mais: o que ficou apontando pra ele perde o vínculo.
            db.query(SuggestionDB).filter(SuggestionDB.card_id == item.alvo_id).delete(synchronize_session=False)
            db.query(UserNoteDB).filter(UserNoteDB.card_id == item.alvo_id).update({UserNoteDB.card_id: None}, synchronize_session=False)
            db.query(DrawingDB).filter(DrawingDB.card_id == item.alvo_id).update({DrawingDB.card_id: None}, synchronize_session=False)
            db.query(CardSeguidorDB).filter(CardSeguidorDB.card_id == item.alvo_id).delete(synchronize_session=False)
        db.delete(item)
    db.commit()
    return len(vencidos)
