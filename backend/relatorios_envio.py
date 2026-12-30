"""Envio de relatórios a gestores: na hora, agendado ou automático, e a
conversa entre quem escreveu e cada gestor.

O relatório enviado fica guardado no Kyndo (RelatorioEnvioDB, com o texto
como estava na hora) — o gestor lê e responde na tela de Relatórios. O e-mail
é um aviso a mais: sai para quem tem e-mail e não desligou o aviso
"relatorio_recebido"; sem e-mail, o gestor recebe só no Kyndo.

Cada conversa é de um relatório (pessoa + dia) com um gestor: dois gestores
que recebem o mesmo relatório conversam em separado com quem escreveu."""
import logging
import uuid
from datetime import date, datetime, timedelta

import email_envio
import notificacoes
from models import (
    RelatorioAgendamentoDB, RelatorioAutomaticoDB, RelatorioDB, RelatorioEnvioDB, RelatorioMensagemDB, UserDB,
)
from equipe import equipe_visivel, ve_pessoa
from membros import membro, membros_q
from rbac import get_user_permissions

log = logging.getLogger("kyndo.relatorios")

DIAS_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def gestores(db, exceto_id=None):
    """Quem pode receber relatório de `exceto_id` (o autor): todo mundo com
    acessar_gestao, menos ele mesmo — e gestor limitado à própria equipe só
    se o autor for da equipe dele."""
    return [u for u in membros_q(db).order_by(UserDB.nome).all()
            if u.id != exceto_id and "acessar_gestao" in get_user_permissions(db, u.id)
            and (exceto_id is None or ve_pessoa(db, u, exceto_id))]


def gestor_alcanca(db, gestor, autor_id):
    """O gestor ainda alcança quem escreveu? Mesma regra da lista de recebidos:
    gestor limitado à própria equipe só vê relatório de quem é da equipe dele
    (mesmo os que recebeu antes da limitação)."""
    return ve_pessoa(db, gestor, autor_id)


def data_br(data):
    """AAAA-MM-DD → DD/MM/AAAA."""
    return date.fromisoformat(data).strftime("%d/%m/%Y")


def assunto_relatorio(nome, data):
    """Assunto do e-mail: "Relatório de Fulano — 05/11/2026 (quinta)"."""
    d = date.fromisoformat(data)
    return f"Relatório de {nome} — {d.strftime('%d/%m/%Y')} ({DIAS_SEMANA[d.weekday()]})"


def _no_painel(db):
    painel = db.info.get("painel_id") if db is not None else None
    return f"&painel={painel}" if painel else ""


def link_recebido(autor_id, data, db=None):
    """Link pro gestor abrir o relatório que recebeu (no painel dele)."""
    return email_envio.link(f"/?relatorio_de={autor_id}&dia={data}{_no_painel(db)}")


def link_meu(data, db=None):
    """Link pra quem escreveu abrir o próprio relatório do dia (no painel dele)."""
    return email_envio.link(f"/?meu_relatorio={data}{_no_painel(db)}")


def _horas(segundos):
    """Segundos → "3h05"."""
    return f"{segundos // 3600}h{segundos % 3600 // 60:02d}"


MAX_NOTAS_NO_RESUMO = 300  # a observação da etapa pode ser longa; no resumo vai o começo


def _linhas_de_observacao(recuo, etapa_ou_atividade):
    """Observação da etapa (se tiver) e as do cronômetro, com a hora, uma por linha."""
    linhas = []
    notas = " ".join((etapa_ou_atividade.get("notas") or "").split())
    if notas:
        if len(notas) > MAX_NOTAS_NO_RESUMO:
            notas = notas[:MAX_NOTAS_NO_RESUMO].rstrip() + "…"
        linhas.append(f"{recuo}Obs. da etapa: {notas}")
    for o in etapa_ou_atividade.get("observacoes") or []:
        linhas.append(f"{recuo}Obs. ({o['hora'][11:16]}): {o['texto']}")
    return linhas


def resumo_em_texto(data, atividade):
    """O mesmo resumo do botão "Inserir no relatório" da tela — para o envio
    automático de quem não escreveu nada no dia."""
    linhas = [f"Resumo de {data_br(data)} — {_horas(atividade['total_segundos'])} cronometradas (gerado pelo Kyndo)"]
    for c in atividade["cards"]:
        linhas.append(f"• {c['titulo'] or 'Card excluído'}" + (f" — {_horas(c['segundos'])}" if c["segundos"] else ""))
        for e in c["etapas"]:
            if e["texto"]:
                linhas.append(f"   - {e['texto']}: {_horas(e['segundos'])}")
                linhas += _linhas_de_observacao("       ", e)
            else:  # tempo no card inteiro: as observações ficam direto sob o card
                linhas += _linhas_de_observacao("   ", e)
        for a in c["acoes"]:
            if a["acao"] in ("etapa_concluida", "subetapa_concluida"):
                # card em coluna restrita vem sem detalhe: só o rótulo
                linhas.append(f"   - {a['rotulo']}" + (f": {a['detalhe']}" if a["detalhe"] else ""))
    for a in atividade.get("atividades", []):
        linhas.append(f"• {a['titulo']} (atividade) — {_horas(a['segundos'])}")
        linhas += _linhas_de_observacao("   ", a)
    # Só o cabeçalho = não houve nada no dia → texto vazio (não envia).
    return "\n".join(linhas) if len(linhas) > 1 else ""


def enviar(db, autor, data, para_ids, conteudo, origem="manual", pular_repetidos=False):
    """Registra o envio para cada gestor e manda o e-mail de aviso. Gestor que
    perdeu o acesso à Gestão é ignorado. `pular_repetidos` não reenvia a quem
    já recebeu exatamente este texto (envios agendados e automáticos)."""
    validos = {g.id: g for g in gestores(db, autor.id)}
    agora = datetime.now().isoformat()
    modos = notificacoes.modos(db)
    enviados = []
    for uid in dict.fromkeys(para_ids):  # tira repetidos mantendo a ordem
        g = validos.get(uid)
        if not g:
            continue
        if pular_repetidos:
            ultimo = (db.query(RelatorioEnvioDB)
                      .filter(RelatorioEnvioDB.de_user_id == autor.id, RelatorioEnvioDB.data == data,
                              RelatorioEnvioDB.para_user_id == g.id)
                      .order_by(RelatorioEnvioDB.enviado_em.desc()).first())
            if ultimo and ultimo.conteudo == conteudo:
                continue
        db.add(RelatorioEnvioDB(id=f"env-{uuid.uuid4().hex[:10]}", data=data, de_user_id=autor.id, de_nome=autor.nome,
                                para_user_id=g.id, para_nome=g.nome, conteudo=conteudo, enviado_em=agora, origem=origem))
        enviados.append(g)
        if notificacoes.alcance(db, g, "relatorio_recebido", modos) != "nenhum":
            notificacoes.registrar(db, g, "relatorio_recebido", f"{autor.nome} enviou o relatório de {data_br(data)}",
                                   [conteudo[:300]], destino="relatorios", ator=autor)
        if g.email and notificacoes.alcance(db, g, "relatorio_recebido", modos) != "nenhum":
            email_envio.enviar(
                g.email, assunto_relatorio(autor.nome, data), [conteudo],
                botao=("Abrir e responder no Kyndo", link_recebido(autor.id, data, db)),
                rodape=(f"Relatório escrito por {autor.nome} no Kyndo. Responda pelo botão acima"
                        + (" ou respondendo este e-mail." if autor.email else ".")),
                responder_para=autor.email or None,
            )
    db.commit()
    return enviados


# ---------------------------------------------------------------- conversa

def participantes(db, autor_id, data, gestor_id):
    """A conversa existe se o relatório foi enviado a esse gestor."""
    return db.query(RelatorioEnvioDB).filter(
        RelatorioEnvioDB.de_user_id == autor_id, RelatorioEnvioDB.data == data,
        RelatorioEnvioDB.para_user_id == gestor_id).first() is not None


def mensagens(db, autor_id, data, gestor_id, eu_id, nomes):
    """Mensagens da conversa em ordem, já no formato da tela (`eu` = foi quem pediu)."""
    msgs = (db.query(RelatorioMensagemDB)
            .filter(RelatorioMensagemDB.autor_id == autor_id, RelatorioMensagemDB.data == data,
                    RelatorioMensagemDB.gestor_id == gestor_id)
            .order_by(RelatorioMensagemDB.criado_em).all())
    return [{"id": m.id, "eu": m.de_user_id == eu_id, "nome": nomes.get(m.de_user_id, "?"),
             "texto": m.texto, "criado_em": m.criado_em} for m in msgs]


def marcar_lidas(db, autor_id, data, gestor_id, leitor_id):
    """Quem abre a conversa leu as mensagens do outro lado."""
    agora = datetime.now().isoformat()
    (db.query(RelatorioMensagemDB)
     .filter(RelatorioMensagemDB.autor_id == autor_id, RelatorioMensagemDB.data == data,
             RelatorioMensagemDB.gestor_id == gestor_id, RelatorioMensagemDB.de_user_id != leitor_id,
             RelatorioMensagemDB.lida_em == None)  # noqa: E711
     .update({"lida_em": agora}, synchronize_session=False))


def responder(db, autor, data, gestor, quem, texto):
    """Grava a mensagem na conversa e avisa o outro lado por e-mail (se ele quiser)."""
    db.add(RelatorioMensagemDB(id=f"msg-{uuid.uuid4().hex[:10]}", autor_id=autor.id, data=data, gestor_id=gestor.id,
                               de_user_id=quem.id, texto=texto, criado_em=datetime.now().isoformat()))
    db.commit()
    outro = gestor if quem.id == autor.id else autor
    if outro.id == gestor.id and not gestor_alcanca(db, gestor, autor.id):
        return  # o gestor não abre mais esse relatório: não adianta avisar (nem mostrar o texto)
    sobre = "o seu relatório" if outro.id == autor.id else f"o relatório de {autor.nome}"
    if notificacoes.alcance(db, outro, "relatorio_resposta") != "nenhum":
        notificacoes.registrar(db, outro, "relatorio_resposta", f"{quem.nome} respondeu sobre {sobre} de {data_br(data)}",
                               [texto[:300]], destino="relatorios", ator=quem)
        db.commit()
    if outro.email and email_envio.configurado() and notificacoes.alcance(db, outro, "relatorio_resposta") != "nenhum":
        email_envio.enviar(
            outro.email, f"Kyndo: {quem.nome} respondeu sobre {sobre} de {data_br(data)}",
            [f"Olá, {outro.nome}.", f"{quem.nome} escreveu sobre {sobre} de {data_br(data)}:", texto],
            botao=("Ver a conversa no Kyndo", link_meu(data, db) if outro.id == autor.id else link_recebido(autor.id, data, db)),
            rodape=notificacoes.RODAPE_AVISO,
        )


def nao_lidos(db, user):
    """Para o pontinho no menu: relatórios recebidos ainda não abertos +
    mensagens do outro lado ainda não lidas, nas conversas da pessoa. Como
    gestor, só conta o que ela ainda alcança (a mesma regra da lista de
    recebidos): o que ela não consegue abrir não pode ficar pendente pra sempre."""
    equipe = equipe_visivel(db, user)
    recebidos = {(e.de_user_id, e.data) for e in db.query(RelatorioEnvioDB).filter(
        RelatorioEnvioDB.para_user_id == user.id, RelatorioEnvioDB.lido_em == None).all()  # noqa: E711
        if equipe is None or e.de_user_id in equipe}
    msgs = db.query(RelatorioMensagemDB).filter(
        RelatorioMensagemDB.de_user_id != user.id, RelatorioMensagemDB.lida_em == None,  # noqa: E711
        (RelatorioMensagemDB.autor_id == user.id) | (RelatorioMensagemDB.gestor_id == user.id)).all()
    return len(recebidos) + sum(1 for m in msgs if m.autor_id == user.id or equipe is None or m.autor_id in equipe)


# ------------------------------------------------------- agendados/automático

def _texto_do_dia(db, user_id, data):
    """Texto que a pessoa escreveu no relatório do dia ("" se nada)."""
    rel = db.query(RelatorioDB).filter(RelatorioDB.user_id == user_id, RelatorioDB.data == data).first()
    return (rel.conteudo or "") if rel else ""


def _automatico_devido(cfg, agora):
    """Hora do envio automático? Ligado, tem destino, dia certo, passou da hora e não enviou hoje."""
    if not cfg.ativo or not cfg.para or agora.weekday() not in (cfg.dias or []):
        return False
    try:
        h, m = (int(x) for x in (cfg.hora or "").split(":"))
    except ValueError:
        return False
    return (agora.hour, agora.minute) >= (h, m) and cfg.ultimo_envio != agora.date().isoformat()


def processar_agendados(db, agora=None):
    """Chamado pelo agendador a cada minuto: envios marcados que já venceram
    e o envio automático de quem configurou para hoje e já passou da hora."""
    agora = agora or datetime.now()
    # Envios marcados pra uma data/hora que já chegou. Cada um no seu try: um
    # que falha (ex.: a pessoa remarcou no meio) não segura os outros nem o
    # automático do painel.
    for ag in db.query(RelatorioAgendamentoDB).filter(RelatorioAgendamentoDB.status == "pendente",
                                                      RelatorioAgendamentoDB.enviar_em <= agora.isoformat()).all():
        ag_id = None
        try:
            ag_id = ag.id  # dentro do try: depois de um rollback o objeto recarrega (e pode ter sumido)
            autor = membro(db, ag.user_id)
            texto = _texto_do_dia(db, ag.user_id, ag.data)
            if not autor or not texto.strip():
                # Fica visível na tela até a pessoa agendar de novo ou dispensar.
                ag.status = "vazio"
                db.commit()
                continue
            enviar(db, autor, ag.data, ag.para or [], texto, origem="agendado", pular_repetidos=True)
            # Apaga pelo id: se a linha já sumiu (cancelou/remarcou), não dá erro.
            db.query(RelatorioAgendamentoDB).filter(RelatorioAgendamentoDB.id == ag_id).delete(synchronize_session=False)
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
            log.exception("Falha no envio agendado de relatório %s", ag_id)

    # Envio automático do dia, pra cada pessoa que configurou.
    hoje = agora.date().isoformat()
    for cfg in db.query(RelatorioAutomaticoDB).all():
        dono = None
        try:
            dono = cfg.user_id
            _envio_automatico(db, cfg, agora, hoje)
        except Exception:  # noqa: BLE001
            db.rollback()
            log.exception("Falha no envio automático de relatório de %s", dono)


def _envio_automatico(db, cfg, agora, hoje):
    """Envio automático de uma pessoa, se for a hora."""
    from routers.relatorios import atividade_do_dia  # import tardio: o router importa este módulo

    if not _automatico_devido(cfg, agora):
        return
    cfg.ultimo_envio = hoje  # marca antes: melhor faltar um envio do que mandar dois
    db.commit()
    autor = membro(db, cfg.user_id)
    if not autor:
        return
    texto = _texto_do_dia(db, autor.id, hoje)
    if texto.strip():
        enviar(db, autor, hoje, cfg.para, texto, origem="automatico", pular_repetidos=True)
        return
    if cfg.sem_texto != "resumo":
        return
    # Não escreveu nada e pediu o resumo gerado do cronômetro: um por gestor,
    # porque card em coluna que o gestor não enxerga sai sem o título.
    ini = datetime.combine(agora.date(), datetime.min.time())
    for gid in dict.fromkeys(cfg.para or []):
        gestor = membro(db, gid)
        if not gestor:
            continue
        try:  # um gestor que falha não deixa os seguintes sem o resumo
            resumo = resumo_em_texto(hoje, atividade_do_dia(db, autor, ini, ini + timedelta(days=1), leitores=[gestor]))
            if resumo.strip():
                enviar(db, autor, hoje, [gid], resumo, origem="automatico", pular_repetidos=True)
        except Exception:  # noqa: BLE001
            db.rollback()
            log.exception("Falha no resumo automático de %s para %s", autor.id, gid)


def processar_com_log(fabrica_sessao):
    """O que o agendador chama: abre sessão própria e só loga se der erro."""
    db = fabrica_sessao()
    try:
        processar_agendados(db)
    except Exception:  # noqa: BLE001
        log.exception("Falha nos envios agendados de relatório")
    finally:
        db.close()
