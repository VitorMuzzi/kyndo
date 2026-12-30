"""Renomear usuário.

O nome é a identidade gravada em todo canto: autor e responsáveis do card,
quem criou ou concluiu cada etapa, comentários, sugestões, anexos, tempo,
auditoria e lixeira. Trocar só o UserDB.nome faria a pessoa perder a autoria
do que já fez (e as permissões de autor), então a troca vale em tudo — em
TODOS os painéis (o nome é da conta, único no sistema inteiro)."""
import logging
import os

from fastapi import HTTPException

from models import AttachmentDB, AuditLogDB, CardDB, LixeiraDB, PainelDB, SuggestionDB, TimeEntryDB, UserDB

# Chaves, em qualquer nível de um JSON gravado, cujo valor é nome de usuário
# (ou lista de nomes, no caso de responsaveis; responsavel, no singular, é o
# da etapa e da sub-etapa).
CHAVES_DE_NOME = {
    "autor", "criador", "concluidoPor", "usuario", "responsaveis", "responsavel",
    "enviado_por", "decidido_por", "excluido_por", "revertido_por",
}
# limite de caracteres do nome de usuário
TAMANHO_MAXIMO = 40


def _comparavel(nome):
    """Forma do nome usada pra ver se dois nomes são "o mesmo": sem espaços
    nas pontas e sem diferença de maiúsculas ("Admin" = "admin", "João" = "JOÃO")."""
    return (nome or "").strip().casefold()


def _na_lixeira(db, chave, user_id):
    """True se a lixeira desta sessão tem um usuário excluído com esse nome
    (que não seja a própria conta, tirada deste painel e ainda com o nome)."""
    for alvo_id, titulo in db.query(LixeiraDB.alvo_id, LixeiraDB.titulo).filter(LixeiraDB.tipo == "usuario").all():
        if _comparavel(titulo) == chave and (user_id is None or alvo_id != user_id):
            return True
    return False


def validar_nome(db, nome, user_id=None):
    """Nome novo de usuário, já sem espaços nas pontas. Recusa nome em uso por
    outra conta, sem diferenciar maiúsculas ("Admin" não passa se existe
    "admin"), e nome de usuário na lixeira de QUALQUER painel: o nome é a
    identidade gravada como autor, responsável etc., então quem pegasse esse
    nome herdaria a autoria dele (e ele voltaria em conflito ao ser recuperado).

    `db` pode ser a sessão central ou a de um painel (as duas enxergam as
    contas); `user_id` é a conta sendo renomeada (None = conta nova)."""
    from database import caminho_do_painel, sessao_painel
    from membros import painel_da_sessao
    nome = (nome or "").strip()
    if not nome:
        raise HTTPException(status_code=400, detail="O nome não pode ficar vazio.")
    if len(nome) > TAMANHO_MAXIMO:
        raise HTTPException(status_code=400, detail=f"O nome pode ter no máximo {TAMANHO_MAXIMO} caracteres.")
    chave = _comparavel(nome)
    # Comparado em Python: o lower() do SQLite só conhece letras sem acento.
    for outro_id, outro_nome in db.query(UserDB.id, UserDB.nome).all():
        if outro_id != user_id and _comparavel(outro_nome) == chave:
            raise HTTPException(status_code=400, detail=f'Já existe um usuário chamado "{outro_nome}".')
    painel_atual = painel_da_sessao(db)
    for (painel_id,) in db.query(PainelDB.id).all():
        if painel_id == painel_atual:
            achou = _na_lixeira(db, chave, user_id)  # a própria sessão (vê o que ainda não foi gravado)
        elif not os.path.exists(caminho_do_painel(painel_id)):
            continue  # não cria arquivo de banco vazio pra painel sem banco
        else:
            outra = sessao_painel(painel_id)
            try:
                achou = _na_lixeira(outra, chave, user_id)
            finally:
                outra.close()
        if achou:
            raise HTTPException(status_code=400, detail=f'Há um usuário excluído chamado "{nome}" na lixeira de um painel — escolha outro nome.')
    return nome


# troca o nome num valor de CHAVES_DE_NOME (nome solto ou lista de nomes)
def _no_valor(v, antigo, novo):
    if v == antigo:
        return novo
    if isinstance(v, list):
        return [novo if e == antigo else trocar_nome_em(e, antigo, novo) for e in v]
    return trocar_nome_em(v, antigo, novo)


def trocar_nome_em(x, antigo, novo):
    """Cópia de `x` (JSON) com `antigo` trocado por `novo` nas CHAVES_DE_NOME."""
    if isinstance(x, dict):
        return {k: (_no_valor(v, antigo, novo) if k in CHAVES_DE_NOME else trocar_nome_em(v, antigo, novo))
                for k, v in x.items()}
    if isinstance(x, list):
        return [trocar_nome_em(e, antigo, novo) for e in x]
    return x


# troca o nome numa lista simples de nomes
def _na_lista(lista, antigo, novo):
    return [novo if e == antigo else e for e in lista]


def _no_texto_de_lista(texto, antigo, novo):
    """valor_antigo/valor_novo de responsaveis_alterados: nomes separados por vírgula."""
    if not texto:
        return texto
    return ", ".join(_na_lista(texto.split(", "), antigo, novo))


# troca o nome numa coluna JSON da linha, só regravando se mudou algo
def _atualizar_json(linha, attr, antigo, novo, funcao=trocar_nome_em):
    atual = getattr(linha, attr)
    if atual is None:
        return
    trocado = funcao(atual, antigo, novo)
    if trocado != atual:
        # Objeto novo: o SQLAlchemy não percebe mutação dentro de coluna JSON.
        setattr(linha, attr, trocado)


# registros da auditoria em que valor_antigo/valor_novo (e antes/depois do desfazer) são um nome
ACOES_RESPONSAVEL_DA_ETAPA = ("etapa_responsavel_alterado", "subetapa_responsavel_alterado")


# troca o nome no `reversao` de um registro da auditoria
def _reversao_de_log(reversao, antigo, novo, acao):
    trocado = trocar_nome_em(reversao, antigo, novo)
    if acao == "responsaveis_alterados":
        # Aqui antes/depois são listas de nomes sem chave que diga isso.
        for lado in ("antes", "depois"):
            if isinstance(trocado.get(lado), list):
                trocado[lado] = _na_lista(trocado[lado], antigo, novo)
    elif acao in ACOES_RESPONSAVEL_DA_ETAPA:
        # Responsável da etapa: antes/depois são um nome solto. Sem trocar, o
        # desfazer acharia que o responsável mudou de novo depois (conflito).
        for lado in ("antes", "depois"):
            if trocado.get(lado) == antigo:
                trocado[lado] = novo
    return trocado


log = logging.getLogger("kyndo.renomear")


def renomear_usuario(db, user, novo):
    """Troca o nome da conta e, neste painel, em todo lugar. Não faz commit.
    Os outros painéis ficam pra propagar_renomeacao, depois do commit."""
    antigo = user.nome
    user.nome = novo
    renomear_no_painel(db, user.id, antigo, novo)
    return antigo


def propagar_renomeacao(painel_atual, user_id, antigo, novo):
    """Leva a troca de nome pros outros painéis (cada um no seu banco, com
    commit próprio). Passa por todos: o nome antigo pode estar no histórico
    de um painel de onde a pessoa já saiu."""
    from database import sessao_painel
    from paineis import ids_dos_paineis
    for painel_id in ids_dos_paineis():
        if painel_id == painel_atual:
            continue
        db = sessao_painel(painel_id)
        try:
            renomear_no_painel(db, user_id, antigo, novo)
            db.commit()
        except Exception:  # noqa: BLE001 — um painel com problema não trava os outros
            db.rollback()
            log.exception("Falha ao renomear %s no painel %s", antigo, painel_id)
        finally:
            db.close()


def renomear_no_painel(db, user_id, antigo, novo):
    """Troca `antigo` por `novo` em tudo que é do painel desta sessão. Não faz commit."""
    # cards: autor, responsáveis e o JSON de etapas/comentários
    for card in db.query(CardDB).all():
        if card.autor == antigo:
            card.autor = novo
        if antigo in (card.responsaveis or []):
            card.responsaveis = _na_lista(card.responsaveis, antigo, novo)
        _atualizar_json(card, "checklist", antigo, novo)
        _atualizar_json(card, "comentarios", antigo, novo)

    db.query(SuggestionDB).filter(SuggestionDB.autor == antigo).update({"autor": novo})
    db.query(SuggestionDB).filter(SuggestionDB.decidido_por == antigo).update({"decidido_por": novo})
    db.query(AttachmentDB).filter(AttachmentDB.enviado_por == antigo).update({"enviado_por": novo})
    db.query(TimeEntryDB).filter(TimeEntryDB.user_id == user_id).update({"usuario": novo})

    # auditoria: quem fez, quem desfez, o título dos registros sobre a conta e os dados de desfazer
    db.query(AuditLogDB).filter(AuditLogDB.usuario == antigo).update({"usuario": novo})
    db.query(AuditLogDB).filter(AuditLogDB.revertido_por == antigo).update({"revertido_por": novo})
    db.query(AuditLogDB).filter(AuditLogDB.alvo_tipo == "usuario", AuditLogDB.alvo_id == user_id).update({"card_titulo": novo})
    for log in db.query(AuditLogDB).filter(AuditLogDB.reversao != None).all():  # noqa: E711
        _atualizar_json(log, "reversao", antigo, novo, lambda r, a, n: _reversao_de_log(r, a, n, log.acao))
    for log in db.query(AuditLogDB).filter(AuditLogDB.acao == "responsaveis_alterados").all():
        log.valor_antigo = _no_texto_de_lista(log.valor_antigo, antigo, novo)
        log.valor_novo = _no_texto_de_lista(log.valor_novo, antigo, novo)
    for campo in ("valor_antigo", "valor_novo"):
        db.query(AuditLogDB).filter(AuditLogDB.acao.in_(ACOES_RESPONSAVEL_DA_ETAPA),
                                    getattr(AuditLogDB, campo) == antigo).update({campo: novo})

    # lixeira: quem excluiu e as fotografias guardadas
    db.query(LixeiraDB).filter(LixeiraDB.excluido_por == antigo).update({"excluido_por": novo})
    for item in db.query(LixeiraDB).all():
        _atualizar_json(item, "dados", antigo, novo)
