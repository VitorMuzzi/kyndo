"""Tabelas do banco (SQLAlchemy). Uma classe por tabela.

Desde a 3.0 há dois tipos (ver database.py): as do banco CENTRAL (herdam de
BaseConta e têm schema "central": contas, painéis, membros, notas, desenhos,
sininho) e as de cada PAINEL (herdam de Base: o resto).

Datas ficam como texto (ISO, salvo onde está anotado outro formato) e listas
/dicionários em colunas JSON. Cards guardam pessoas pelo NOME (autor,
responsáveis), não pelo id — renomear usuário precisa atualizar os cards."""
from sqlalchemy import Column, String, Boolean, Integer, JSON

from database import SCHEMA_CENTRAL, Base, BaseConta


# ============================================================ banco central

class UserDB(BaseConta):
    """Conta de uma pessoa: vale pra todos os painéis em que ela participa."""
    __tablename__ = "users"
    __table_args__ = SCHEMA_CENTRAL
    id = Column(String, primary_key=True, index=True)
    nome = Column(String, unique=True, index=True)  # também é o login
    senha = Column(String)  # hash bcrypt, nunca a senha pura
    # "superadmin" = administração do site (cria contas, vê a lista de painéis).
    # Outros valores são legado; as permissões de verdade vêm dos cargos de cada painel.
    role = Column(String)
    senha_temporaria = Column(Boolean, default=False)  # obriga trocar a senha no próximo login
    senha_versao = Column(Integer, default=0)  # sobe a cada troca de senha; token com versão diferente é recusado
    sessao_versao = Column(Integer, default=0)  # sobe no "Sair": derruba os tokens já emitidos dessa pessoa
    email = Column(String, nullable=True, index=True)  # minúsculo; único (conferido em routers/emails.py)
    email_prefs = Column(JSON, nullable=True)  # {tipo de aviso: bool}; ausente = ligado — ver notificacoes.py
    # usuário do GitHub, minúsculo e único (Minha conta; índice único sem
    # diferenciar maiúsculas criado em migrations.py): é por ele que o aviso
    # "pediram sua revisão" acha a pessoa (ver github_eventos.py)
    github_login = Column(String, nullable=True, index=True)


class PainelDB(BaseConta):
    """Painel: um quadro separado, com cards, colunas, cargos e membros próprios
    (como um servidor do Discord). Os dados dele ficam em dados/paineis/<id>.db."""
    __tablename__ = "paineis"
    __table_args__ = SCHEMA_CENTRAL
    id = Column(String, primary_key=True)
    nome = Column(String)
    cor = Column(String, default="#10b981")
    dono_id = Column(String, index=True)  # quem criou (ou recebeu a posse); tem o cargo Superadmin do painel
    criado_em = Column(String)
    # Começo do código dos cards (PRI-42): 2 a 6 letras/números, único entre os
    # painéis — é ele que liga a PR do GitHub ao card certo (ver codigos.py).
    prefixo = Column(String, nullable=True)


class MembroPainelDB(BaseConta):
    """Índice central de quem participa de qual painel (pra listar "meus
    painéis" sem abrir cada banco). O detalhe do membro (chefe, permissões)
    fica no banco do painel, em MembroDB — os dois andam juntos (membros.py)."""
    __tablename__ = "membros_painel"
    __table_args__ = SCHEMA_CENTRAL
    painel_id = Column(String, primary_key=True, index=True)
    user_id = Column(String, primary_key=True, index=True)
    entrou_em = Column(String)


# ============================================================ banco de cada painel

class MembroDB(Base):
    """Quem participa deste painel, e o que é só daqui: chefe e permissões pessoais."""
    __tablename__ = "membros"
    user_id = Column(String, primary_key=True, index=True)
    entrou_em = Column(String)
    # Hierarquia (equipe.py): chefe direto; os subordinados são quem aponta pra cá, em cascata.
    chefe_id = Column(String, nullable=True, index=True)
    ve_so_subordinados = Column(Boolean, default=False)  # gestor limitado à própria equipe (Gestão, relatórios, tempo)
    # Permissões só desta pessoa, por cima dos cargos: {permissão: True (liberada) | False (bloqueada)}.
    # Ausente = vale o que os cargos dizem. Ver rbac.get_user_permissions.
    permissoes_pessoais = Column(JSON, nullable=True)


class ColumnDB(Base):
    """Coluna (lista) do quadro."""
    __tablename__ = "columns"
    id = Column(String, primary_key=True, index=True)
    titulo = Column(String)
    cor = Column(String)
    ordem = Column(Integer)
    publica = Column(Boolean, default=False)  # qualquer um cria card aqui (e o autor edita o próprio)
    auto_andamento = Column(Boolean, default=False)  # card vem pra cá quando alguma etapa é concluída
    auto_concluido = Column(Boolean, default=False)  # card vem pra cá com todas as etapas feitas; conta como "concluído"
    arquivado = Column(Boolean, default=False)  # lista arquivada: sai do quadro e fica fora dos resumos de prazo


class CardDB(Base):
    """Card (tarefa) do quadro. Etapas e comentários moram dentro dele, em JSON."""
    __tablename__ = "cards"
    id = Column(String, primary_key=True, index=True)
    titulo = Column(String)
    descricao = Column(String)
    status = Column(String)  # id da coluna em que o card está
    prioridade = Column(String)
    autor = Column(String)  # nome de quem criou
    prazo = Column(String, nullable=True)  # AAAA-MM-DD ou vazio
    data_criacao = Column(String)  # DD/MM/AAAA
    checklist = Column(JSON)  # etapas: [{id, texto, concluido, notas, secao, subetapas: [...]}]
    secoes = Column(JSON)  # títulos que agrupam as etapas na tela: [{id, titulo}] (ver audit.sanitize_secoes)
    comentarios = Column(JSON)  # [{id, texto, ...}]
    responsaveis = Column(JSON)  # lista de nomes
    github_url = Column(String, nullable=True)
    numero = Column(Integer, nullable=True, index=True)  # número do código (PRI-42); nunca reaproveitado (codigos.py)
    ordem = Column(Integer, default=0)  # posição dentro da coluna
    updated_em = Column(String, default="")
    alteracoes = Column(Integer, default=0)  # contador de edições; comparado com card_seen pra badge de "novidade"
    recorrente = Column(Boolean, default=False)
    recorrencia_dias = Column(Integer, nullable=True)  # de quantos em quantos dias o card reinicia
    recorrencia_coluna_reset = Column(String, nullable=True)  # coluna pra onde o card volta ao reiniciar
    recorrencia_proximo_reset = Column(String, nullable=True)  # quando reinicia da próxima vez (ISO)


class GithubPrDB(Base):
    """Último retrato de cada pull request ligada a um card do painel (ver
    github_atualizacao.py). O quadro lê daqui o sinal do card (PR, revisão,
    CI) sem chamar o GitHub; a seção do modal busca na hora e atualiza."""
    __tablename__ = "github_prs"
    chave = Column(String, primary_key=True)  # "dono/repo#123", minúsculo
    resumo = Column(JSON, nullable=True)  # resumo_da_pr sem os commits; None se nunca deu certo
    erro = Column(String, nullable=True)  # erro da última tentativa (o resumo anterior fica)
    atualizado_em = Column(String)  # ISO da última tentativa


class CardPrDB(Base):
    """Pull request ligada a um card sozinha, por citar o código dele (PRI-42)
    no título ou no branch (ver github_atualizacao.py). O link escrito à mão
    continua em CardDB.github_url; aqui fica só o que veio pelo código."""
    __tablename__ = "card_prs"
    card_id = Column(String, primary_key=True, index=True)
    chave = Column(String, primary_key=True, index=True)  # "dono/repo#123", minúsculo (como em github_prs)
    url = Column(String)
    ligado_em = Column(String)  # ISO
    # Alguém tirou a PR do card (o código foi citado por engano): a linha fica
    # pra varredura não ligar de novo.
    desligado_por = Column(String, nullable=True)
    desligado_em = Column(String, nullable=True)


class CardTransferidoDB(Base):
    """Card que saiu deste painel por transferência. O original vai pra
    lixeira, mas o tempo registrado nele fica aqui (de propósito: as horas
    da Gestão deste painel não mudam) — esta linha dá nome a esse tempo."""
    __tablename__ = "cards_transferidos"
    card_id = Column(String, primary_key=True, index=True)  # id que o card tinha aqui
    titulo = Column(String)
    painel_destino_id = Column(String)
    painel_destino_nome = Column(String)
    card_destino_id = Column(String)
    transferido_por = Column(String)
    transferido_em = Column(String)  # ISO


class CardSeenDB(Base):
    """Até que versão do card cada pessoa já viu (badge de card alterado)."""
    __tablename__ = "card_seen"
    card_id = Column(String, primary_key=True, index=True)
    user_id = Column(String, primary_key=True, index=True)
    visto_em = Column(String, default="")
    visto_versao = Column(Integer, default=0)  # valor de cards.alteracoes na última vez que abriu


class ItemSeenDB(Base):
    """Igual card_seen, mas por etapa: observação nova numa etapa (notas_versao)."""
    __tablename__ = "item_seen"
    card_id = Column(String, primary_key=True, index=True)
    item_id = Column(String, primary_key=True, index=True)
    user_id = Column(String, primary_key=True, index=True)
    visto_versao = Column(Integer, default=0)


class AuditLogDB(Base):
    """Log de auditoria: quem mudou o quê e quando (e como desfazer)."""
    __tablename__ = "audit_log"
    id = Column(String, primary_key=True, index=True)
    card_id = Column(String, index=True, nullable=True)
    card_titulo = Column(String, default="")  # guardado pra exibir mesmo depois do card sumir
    usuario = Column(String)  # nome de quem fez; "sistema" = ação automática
    acao = Column(String)  # tipo da ação (ex.: status_alterado)
    campo = Column(String, nullable=True)
    valor_antigo = Column(String, nullable=True)
    valor_novo = Column(String, nullable=True)
    detalhe = Column(String, nullable=True)
    data = Column(String)
    # O que o registro alterou fora de card (nota, usuário, cargo...); nulo = card.
    alvo_tipo = Column(String, nullable=True)
    alvo_id = Column(String, nullable=True, index=True)
    # Dados pra desfazer a alteração — ver reversao.py. Nulo em registros
    # antigos e nos que são só informativos.
    reversao = Column(JSON, nullable=True)
    lixeira_id = Column(String, nullable=True, index=True)
    revertido_em = Column(String, nullable=True)  # preenchido quando alguém desfez esta alteração
    revertido_por = Column(String, nullable=True)


class LixeiraDB(Base):
    """Tudo que é excluído vem pra cá com uma fotografia completa (linha
    principal e o que depende dela) e fica recuperável por PRAZO_DIAS — ver
    lixeira.py. Recuperar apaga a linha daqui; expirar também, de vez."""
    __tablename__ = "lixeira"
    id = Column(String, primary_key=True, index=True)
    tipo = Column(String, index=True)  # card, anexo, sugestao, nota, desenho, usuario, cargo, tempo
    alvo_id = Column(String, index=True)
    titulo = Column(String, default="")
    card_id = Column(String, nullable=True, index=True)  # card a que o item pertencia, quando pertence
    dono_id = Column(String, nullable=True, index=True)  # dono de nota/desenho — recupera pela própria lixeira
    dados = Column(JSON)  # a "fotografia" das linhas excluídas, pra recriar tudo
    excluido_por = Column(String)
    excluido_em = Column(String, index=True)


class RoleDB(Base):
    """Cargo: conjunto de permissões (ver rbac.py) e, opcionalmente, quais colunas vê."""
    __tablename__ = "roles"
    id = Column(String, primary_key=True, index=True)
    nome = Column(String, unique=True)
    cor = Column(String, default="#94a3b8")
    protegido = Column(Boolean, default=False)  # Superadmin: não dá pra editar/excluir pela tela
    permissoes = Column(JSON, default=dict)  # {permissão: bool}; chave ausente = sem permissão
    ordem = Column(Integer, default=0)
    colunas_visiveis = Column(JSON, nullable=True, default=None)  # None = sem restrição (vê tudo)


class UserRoleDB(Base):
    """Liga pessoa ↔ cargo (uma pessoa pode ter vários; as permissões somam)."""
    __tablename__ = "user_roles"
    user_id = Column(String, primary_key=True, index=True)
    role_id = Column(String, primary_key=True, index=True)


class SuggestionDB(Base):
    """Sugestão de mudança num card, que alguém com decidir_sugestoes aceita ou recusa."""
    __tablename__ = "suggestions"
    id = Column(String, primary_key=True, index=True)
    card_id = Column(String, index=True)
    autor = Column(String)  # nome da conta que enviou
    identificacao = Column(String, nullable=True)  # nome de quem escreveu, digitado à mão — várias pessoas usam a mesma conta
    texto = Column(String)
    campo_alvo = Column(String, nullable=True)  # campo do card que a sugestão quer mudar (opcional)
    valor_proposto = Column(String, nullable=True)
    status = Column(String, default="pendente")  # pendente | aceita | rejeitada
    data = Column(String)
    decidido_por = Column(String, nullable=True)
    decidido_em = Column(String, nullable=True)
    prazo_entrega = Column(String, nullable=True)
    motivo_recusa = Column(String, nullable=True)
    valor_anterior = Column(String, nullable=True)  # valor do campo antes de aceitar a sugestão


class AttachmentDB(Base):
    """Arquivo anexado a um card (o arquivo em si fica em disco, ver attachment_storage.py)."""
    __tablename__ = "attachments"
    id = Column(String, primary_key=True, index=True)
    card_id = Column(String, index=True)
    nome_original = Column(String)
    nome_arquivo = Column(String)  # nome único no disco — nunca o nome enviado pelo usuário
    content_type = Column(String, nullable=True)
    tamanho = Column(Integer)  # em bytes
    enviado_por = Column(String)
    enviado_em = Column(String)


class TimeEntryDB(Base):
    """Um intervalo de trabalho cronometrado num card — ou numa atividade fora
    de card (atividade_id preenchido, card_id nulo). fim nulo = cronômetro
    rodando; cada pessoa tem no máximo um rodando por vez."""
    __tablename__ = "time_entries"
    id = Column(String, primary_key=True, index=True)
    card_id = Column(String, index=True)
    atividade_id = Column(String, nullable=True, index=True)
    item_id = Column(String, nullable=True)  # etapa/sub-etapa do checklist, opcional
    user_id = Column(String, index=True)
    usuario = Column(String)  # nome na hora do registro, pra exibir sem join
    inicio = Column(String)  # ISO
    fim = Column(String, nullable=True)  # ISO; nulo = ainda rodando
    # Última vez que a pessoa respondeu "continuo trabalhando" (nulo = nunca;
    # conta do início). 4h depois disso o Kyndo pergunta de novo — ver routers/tempo.py.
    confirmado_em = Column(String, nullable=True)
    # O que a pessoa fez nesse período, em poucas palavras (até 200
    # caracteres, ver routers/tempo.py). Aparece no relatório do dia.
    observacao = Column(String, nullable=True)


class NoteDB(BaseConta):
    """Legado: uma nota única por pessoa, de antes das várias notas (user_notes). Nada mais usa."""
    __tablename__ = "notes"
    __table_args__ = SCHEMA_CENTRAL
    user_id = Column(String, primary_key=True, index=True)
    conteudo = Column(String, default="")


class UserNoteDB(BaseConta):
    """Nota pessoal (texto ou canvas), opcionalmente ligada a um card e compartilhada.
    É da pessoa, não do painel: aparece em qualquer painel."""
    __tablename__ = "user_notes"
    __table_args__ = SCHEMA_CENTRAL
    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, index=True)  # dono
    titulo = Column(String, default="Nova Nota")
    conteudo = Column(String, default="")
    tipo = Column(String, default="texto")
    canvas_data = Column(JSON, default=None)
    criado_em = Column(String, default="")
    card_id = Column(String, nullable=True, default=None)
    publico = Column(Boolean, default=False)  # todo mundo vê
    compartilhado_com = Column(JSON, default=list)  # [{user_id, nivel: 'ver' | 'editar'}]


class DrawingDB(BaseConta):
    """Desenho livre (quadro de rabiscos) de uma pessoa; mesmo esquema de compartilhar das notas."""
    __tablename__ = "drawings"
    __table_args__ = SCHEMA_CENTRAL
    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, index=True)  # dono
    titulo = Column(String, default="Novo Desenho")
    data = Column(String, default="")  # conteúdo do desenho serializado (não é data/hora)
    criado_em = Column(String, default="")
    card_id = Column(String, nullable=True, default=None)
    publico = Column(Boolean, default=False)
    compartilhado_com = Column(JSON, default=list)


class PedidoSenhaDB(BaseConta):
    """Pedido de "esqueci a senha". Não há e-mail no sistema, então o pedido fica
    esperando alguém com trocar_senha_outros definir uma senha temporária.
    Sai daqui quando a senha muda (por qualquer um) ou a pessoa entra.
    (Com SMTP configurado e e-mail na conta, o caminho é o link — TokenSenhaDB.)"""
    __tablename__ = "pedidos_senha"
    __table_args__ = SCHEMA_CENTRAL
    id = Column(String, primary_key=True, index=True)
    user_id = Column(String, index=True)
    criado_em = Column(String)


class TokenSenhaDB(BaseConta):
    """Link de "esqueci a senha" enviado por e-mail. Guarda só o hash do
    token (quem lê o banco não consegue usar o link); vale 1 hora e uma vez."""
    __tablename__ = "tokens_senha"
    __table_args__ = SCHEMA_CENTRAL
    id = Column(String, primary_key=True, index=True)  # sha256 do token
    user_id = Column(String, index=True)
    criado_em = Column(String)
    expira_em = Column(String)


class ConfigDB(Base):
    """Configurações gerais do sistema que se mudam pela tela (chave → JSON)."""
    __tablename__ = "config"
    chave = Column(String, primary_key=True)
    valor = Column(JSON)


class CardSeguidorDB(Base):
    """Quem segue um card (botão "Seguir") — recebe os avisos dele no alcance "seguidos"."""
    __tablename__ = "card_seguidores"
    card_id = Column(String, primary_key=True, index=True)
    user_id = Column(String, primary_key=True, index=True)


class NotificacaoDB(BaseConta):
    """Aviso que aparece no sininho do topo, um por pessoa por acontecimento.
    Mesmo aviso do e-mail (mesmas preferências), mas não depende de e-mail."""
    __tablename__ = "notificacoes"
    __table_args__ = SCHEMA_CENTRAL
    id = Column(String, primary_key=True)
    user_id = Column(String, index=True)
    painel_id = Column(String, nullable=True, index=True)  # de qual painel veio (o sininho junta todos)
    tipo = Column(String)  # chave de notificacoes.TIPOS ("card" quando junta vários)
    titulo = Column(String)
    texto = Column(String, default="")  # linhas separadas por \n
    card_id = Column(String, nullable=True)  # clicar abre o card
    destino = Column(String, nullable=True)  # ou abre uma tela ("relatorios")
    ator = Column(String, nullable=True)  # quem fez (nome)
    criado_em = Column(String, index=True)
    vista = Column(Boolean, default=False)  # já apareceu com o sino aberto (some do número)
    lida = Column(Boolean, default=False)  # clicou, abriu o card ou "marcar todas" (some o destaque)


class FilaAvisoDB(Base):
    """Avisos de quem escolheu receber tudo num resumo diário — saem às 18h."""
    __tablename__ = "fila_avisos"
    id = Column(String, primary_key=True)
    user_id = Column(String, index=True)
    card_id = Column(String, nullable=True)
    card_titulo = Column(String, default="")
    texto = Column(String)  # uma linha do aviso, já pronta pra ir no e-mail
    criado_em = Column(String)


class RelatorioDB(Base):
    """Relatório do dia que a pessoa escreve na tela de Relatórios — um por dia."""
    __tablename__ = "relatorios"
    id = Column(String, primary_key=True)
    user_id = Column(String, index=True)
    data = Column(String, index=True)  # AAAA-MM-DD
    conteudo = Column(String, default="")
    criado_em = Column(String)
    atualizado_em = Column(String)


class RelatorioEnvioDB(Base):
    """Um relatório mandado a um gestor. Guarda o texto como foi enviado:
    editar o relatório depois não muda o que o gestor recebeu."""
    __tablename__ = "relatorio_envios"
    id = Column(String, primary_key=True)
    data = Column(String, index=True)  # dia do relatório, AAAA-MM-DD
    de_user_id = Column(String, index=True)
    de_nome = Column(String)
    para_user_id = Column(String, index=True)
    para_nome = Column(String)
    conteudo = Column(String)
    enviado_em = Column(String)
    origem = Column(String, default="manual")  # manual | agendado | automatico
    lido_em = Column(String, nullable=True)    # quando o gestor abriu no Kyndo


class RelatorioModeloDB(Base):
    """Modelo de relatório salvo por uma pessoa, para começar o texto do dia."""
    __tablename__ = "relatorio_modelos"
    id = Column(String, primary_key=True)
    user_id = Column(String, index=True)
    nome = Column(String)
    conteudo = Column(String, default="")
    criado_em = Column(String)
    atualizado_em = Column(String)


class AtividadeDB(Base):
    """Atividade fora de card (saída de campo, reunião...). Pode estar agendada
    (agendada_inicio/fim, aparece no Cronograma antes de acontecer) e ter
    tempo registrado em TimeEntryDB.atividade_id."""
    __tablename__ = "atividades"
    id = Column(String, primary_key=True)
    user_id = Column(String, index=True)
    titulo = Column(String)
    agendada_inicio = Column(String, nullable=True)
    agendada_fim = Column(String, nullable=True)
    criado_em = Column(String)


class RelatorioMensagemDB(Base):
    """Mensagem da conversa sobre um relatório (pessoa + dia) com um gestor."""
    __tablename__ = "relatorio_mensagens"
    id = Column(String, primary_key=True)
    autor_id = Column(String, index=True)   # quem escreveu o relatório
    data = Column(String, index=True)
    gestor_id = Column(String, index=True)
    de_user_id = Column(String)             # quem escreveu esta mensagem
    texto = Column(String)
    criado_em = Column(String)
    lida_em = Column(String, nullable=True)  # quando o outro lado leu; nulo = não lida


class RelatorioAgendamentoDB(Base):
    """Envio de um relatório marcado para uma data e hora. status "vazio" =
    chegou a hora e não havia texto: fica na tela até a pessoa resolver."""
    __tablename__ = "relatorio_agendamentos"
    id = Column(String, primary_key=True)
    user_id = Column(String, index=True)
    data = Column(String)  # dia do relatório, AAAA-MM-DD
    para = Column(JSON, default=list)  # ids dos gestores
    enviar_em = Column(String, index=True)  # ISO
    status = Column(String, default="pendente")  # pendente | vazio (enviado sai da tabela)
    criado_em = Column(String)


class RelatorioAutomaticoDB(Base):
    """Envio automático do relatório do dia, nos dias da semana e hora escolhidos."""
    __tablename__ = "relatorio_automatico"
    user_id = Column(String, primary_key=True)
    ativo = Column(Boolean, default=False)
    dias = Column(JSON, default=list)       # 0 = segunda ... 6 = domingo
    hora = Column(String, default="18:00")  # HH:MM
    para = Column(JSON, default=list)  # ids dos gestores
    sem_texto = Column(String, default="nada")  # nada | resumo — o que fazer se não escreveu nada no dia
    ultimo_envio = Column(String, nullable=True)  # AAAA-MM-DD do último envio (evita mandar 2x no dia)
