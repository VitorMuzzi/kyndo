"""Clonar e transferir cards para outro painel.

Quem pode: quem tem enviar_cards_paineis no painel de origem e enxerga o
card; transferir também pede excluir_card na origem (o card sai de lá). No
destino a pessoa precisa participar do painel e poder criar card na coluna
escolhida (mesma regra do POST /cards: coluna visível, não arquivada, e
pública ou com criar_card_coluna_privada).

O que vai:
- clonar: título, descrição, prioridade, prazo, link do GitHub, etapas e uma
  cópia dos anexos. Comentários e responsáveis não vão (a pessoa que clona
  vira autora e responsável da cópia, como num card novo).
- transferir: tudo isso mais comentários e responsáveis (só quem participa
  do destino). O original vai para a lixeira da origem, mas o TEMPO
  registrado fica na origem — CardTransferidoDB dá nome a ele na Gestão.
Recorrência não vai em nenhum dos dois (as colunas do destino são outras).

No destino valem as permissões que a pessoa tem LÁ, como no POST /cards:
sem editar_prioridade o card chega Normal, sem editar_prazo sem prazo, sem
gerenciar_etapas sem etapas, sem editar_card sem link do GitHub e sem PRs
ligadas, sem gerenciar_responsaveis com ela como responsável. Senão bastava
criar o card num painel próprio (onde ela é Superadmin) e transferir."""
import copy
import os
import shutil
import uuid
from datetime import datetime

from fastapi import HTTPException

from attachment_storage import caminho_do_anexo, pasta_de_anexos
from audit import _mk_log
from codigos import proximo_numero
from database import sessao_painel
from lixeira import excluir_card
from membros import eh_membro, membros_q, painel_da_sessao
from models import AttachmentDB, CardDB, CardPrDB, CardTransferidoDB, ColumnDB, PainelDB, TimeEntryDB
from rbac import get_user_permissions, get_visible_column_ids, pode_ver_etapas

MODOS = ("clonar", "transferir")


def _link_do_github(url):
    """O link só vai se ainda passar na validação de hoje (link antigo,
    gravado antes dela, fica para trás em vez de travar o envio)."""
    from routers.github import validar_github_url
    try:
        return validar_github_url(url)
    except HTTPException:
        return ""


def pode_enviar(db, user) -> dict:
    """O que a pessoa pode fazer com cards deste painel: {"clonar", "transferir"}."""
    perms = get_user_permissions(db, user.id)
    envia = "enviar_cards_paineis" in perms
    return {"clonar": envia, "transferir": envia and "excluir_card" in perms}


def colunas_onde_cria(db, user):
    """Colunas do painel (sessão `db`) em que a pessoa pode criar card."""
    perms = get_user_permissions(db, user.id)
    visiveis = get_visible_column_ids(db, user.id)
    return [c for c in db.query(ColumnDB).filter(ColumnDB.arquivado == False).order_by(ColumnDB.ordem).all()  # noqa: E712
            if (visiveis is None or c.id in visiveis) and (c.publica or "criar_card_coluna_privada" in perms)]


def destinos(db, user):
    """Outros painéis da pessoa e as colunas onde ela pode criar card em cada um
    (painel sem coluna possível fica de fora)."""
    from membros import paineis_da_conta
    aqui = painel_da_sessao(db)
    nomes = {p.id: p for p in db.query(PainelDB).all()}
    resultado = []
    for painel_id in paineis_da_conta(db, user.id):
        p = nomes.get(painel_id)
        if painel_id == aqui or p is None:
            continue
        outro = sessao_painel(painel_id)
        try:
            if not eh_membro(outro, user.id):
                continue
            colunas = [{"id": c.id, "titulo": c.titulo, "cor": c.cor} for c in colunas_onde_cria(outro, user)]
        finally:
            outro.close()
        if colunas:
            resultado.append({"id": p.id, "nome": p.nome, "cor": p.cor, "colunas": colunas})
    return resultado


def _ids_novos_nas_etapas(checklist):
    """Etapas com ids novos (os ids de etapa são só do card, mas o "visto" e o
    tempo de etapa usam o id — card novo começa limpo)."""
    novo = []
    for item in copy.deepcopy(checklist or []):
        if not isinstance(item, dict):
            continue
        item["id"] = f"item-{uuid.uuid4().hex[:10]}"
        item["subetapas"] = [{**s, "id": f"item-{uuid.uuid4().hex[:10]}"}
                             for s in (item.get("subetapas") or []) if isinstance(s, dict)]
        novo.append(item)
    return novo


def _responsaveis_das_etapas(checklist, ficam):
    """Tira o responsável da etapa que não está em `ficam` (None = tira todos)."""
    for item in checklist:
        for no in [item] + list(item.get("subetapas") or []):
            if no.get("responsavel") and (ficam is None or no["responsavel"] not in ficam):
                no["responsavel"] = ""
    return checklist


def _copiar_anexos(origem_db, destino_db, card_origem_id, card_destino_id, usuario):
    """Copia os arquivos e as linhas de anexo pro painel de destino (sem commit).
    Devolve os caminhos criados (pra apagar se algo der errado)."""
    pasta = pasta_de_anexos(painel_da_sessao(destino_db))
    os.makedirs(pasta, exist_ok=True)
    criados = []
    for a in origem_db.query(AttachmentDB).filter(AttachmentDB.card_id == card_origem_id).all():
        de = caminho_do_anexo(a.nome_arquivo, painel_da_sessao(origem_db))
        if not os.path.isfile(de):
            continue  # arquivo sumiu do disco: a linha não teria o que baixar
        nome = f"{uuid.uuid4().hex}{os.path.splitext(a.nome_arquivo)[1]}"
        para = os.path.join(pasta, nome)
        shutil.copyfile(de, para)
        criados.append(para)
        destino_db.add(AttachmentDB(
            id=f"anexo-{uuid.uuid4().hex[:10]}", card_id=card_destino_id, nome_original=a.nome_original,
            nome_arquivo=nome, content_type=a.content_type, tamanho=a.tamanho,
            enviado_por=a.enviado_por, enviado_em=a.enviado_em,
        ))
    return criados


def enviar_card(db, user, card, painel_id, coluna_id, modo):
    """Clona ou transfere `card` (do painel da sessão `db`) para `coluna_id`
    do painel `painel_id`. Faz commit nos dois painéis. Devolve o resumo."""
    if modo not in MODOS:
        raise HTTPException(status_code=400, detail="Escolha clonar ou transferir.")
    pode = pode_enviar(db, user)
    if not pode["clonar"]:
        raise HTTPException(status_code=403, detail="Sem permissão: Clonar e transferir cards para outros painéis")
    if modo == "transferir" and not pode["transferir"]:
        raise HTTPException(status_code=403, detail="Para transferir, você também precisa poder excluir qualquer card neste painel.")
    origem_id = painel_da_sessao(db)
    if painel_id == origem_id:
        raise HTTPException(status_code=400, detail="Escolha outro painel.")
    painel_origem = db.query(PainelDB).filter(PainelDB.id == origem_id).first()
    painel_destino = db.query(PainelDB).filter(PainelDB.id == painel_id).first()
    if painel_destino is None:
        raise HTTPException(status_code=404, detail="Painel não encontrado.")

    agora = datetime.now()
    destino = sessao_painel(painel_id)
    arquivos = []
    try:
        # no destino: participar e poder criar card na coluna
        if not eh_membro(destino, user.id):
            raise HTTPException(status_code=403, detail="Você não participa do painel de destino.")
        if coluna_id not in {c.id for c in colunas_onde_cria(destino, user)}:
            raise HTTPException(status_code=403, detail="Você não pode criar cards nessa coluna do painel de destino.")

        transferir = modo == "transferir"
        perms = get_user_permissions(destino, user.id)  # o que ela pode no DESTINO
        membros_destino = {u.nome for u in membros_q(destino).all()}
        # Etapas só vão se ela pode criá-las no destino E enxergá-las na
        # origem: senão clonar para um painel próprio (onde é Superadmin)
        # revelava etapas que o cargo dela na origem esconde.
        if "gerenciar_etapas" in perms and pode_ver_etapas(get_user_permissions(db, user.id)):
            checklist = _ids_novos_nas_etapas(card.checklist)
            checklist = _responsaveis_das_etapas(checklist, membros_destino if transferir else None)
            secoes = copy.deepcopy(card.secoes or [])  # ids de seção são do card: vão iguais
        else:
            checklist, secoes = [], []
        leva_github = "editar_card" in perms
        novo = CardDB(
            id=f"card-{uuid.uuid4().hex[:8]}",
            titulo=card.titulo, descricao=card.descricao, status=coluna_id,
            prioridade=card.prioridade if "editar_prioridade" in perms else "Normal",
            prazo=card.prazo if "editar_prazo" in perms else "",
            github_url=_link_do_github(card.github_url) if leva_github else "",
            checklist=checklist,
            numero=proximo_numero(destino),  # código do painel de destino (codigos.py)
            secoes=secoes,
            ordem=destino.query(CardDB).filter(CardDB.status == coluna_id).count(),  # fim da coluna
            updated_em=agora.isoformat(), alteracoes=0, recorrente=False,
        )
        if transferir:
            novo.autor = card.autor
            novo.data_criacao = card.data_criacao
            novo.comentarios = copy.deepcopy(card.comentarios or [])
            if "gerenciar_responsaveis" in perms:
                novo.responsaveis = [n for n in (card.responsaveis or []) if n in membros_destino] or [user.nome]
            else:
                novo.responsaveis = [user.nome]
        else:
            novo.autor = user.nome
            novo.data_criacao = agora.strftime("%d/%m/%Y")
            novo.comentarios = []
            novo.responsaveis = [user.nome]
        novo_id = novo.id  # a sessão do destino fecha antes do fim
        destino.add(novo)
        arquivos = _copiar_anexos(db, destino, card.id, novo_id, user.nome)
        # PRs que se ligaram pelo código vão junto (o código muda no destino,
        # então a varredura não as acharia de novo pelo texto da PR)
        prs = db.query(CardPrDB).filter(CardPrDB.card_id == card.id, CardPrDB.desligado_por == None).all() if leva_github else []  # noqa: E711
        for pr in prs:
            destino.add(CardPrDB(card_id=novo_id, chave=pr.chave, url=pr.url, ligado_em=agora.isoformat()))
        de_onde = f'{"Transferido" if transferir else "Clonado"} do painel "{painel_origem.nome}"'
        _mk_log(destino, novo_id, card.titulo, user.nome, "card_recebido", detalhe=de_onde)
        destino.commit()
    except Exception:
        destino.rollback()
        for caminho in arquivos:  # não deixa arquivo órfão no destino
            try:
                os.remove(caminho)
            except OSError:
                pass
        raise
    finally:
        destino.close()

    para_onde = f'painel "{painel_destino.nome}"'
    if transferir:
        # cronômetro ligado no card para (respeitando o prazo do "ainda está aí?")
        from routers.tempo import parar_ou_desligar
        for e in db.query(TimeEntryDB).filter(TimeEntryDB.card_id == card.id, TimeEntryDB.fim == None).all():  # noqa: E711
            parar_ou_desligar(db, e, agora)
        db.merge(CardTransferidoDB(
            card_id=card.id, titulo=card.titulo, painel_destino_id=painel_id, painel_destino_nome=painel_destino.nome,
            card_destino_id=novo_id, transferido_por=user.nome, transferido_em=agora.isoformat(),
        ))
        lixeira_id = excluir_card(db, card, user.nome, manter_tempo=True)
        _mk_log(db, card.id, card.titulo, user.nome, "card_transferido", detalhe=f"Para o {para_onde}",
                lixeira_id=lixeira_id, reversao={"lixeira_id": lixeira_id})
    else:
        _mk_log(db, card.id, card.titulo, user.nome, "card_clonado", detalhe=f"Cópia no {para_onde}")
    db.commit()
    return {"modo": modo, "painel_id": painel_id, "painel_nome": painel_destino.nome, "card_id": novo_id}


def titulos_transferidos(db):
    """card_id -> 'Título (transferido para X)' dos cards que saíram deste
    painel e não voltaram (recuperado da lixeira = é card de novo)."""
    vivos = {cid for (cid,) in db.query(CardDB.id).all()}
    return {t.card_id: f'{t.titulo} (transferido para "{t.painel_destino_nome}")'
            for t in db.query(CardTransferidoDB).all() if t.card_id not in vivos}
