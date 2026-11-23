// Catálogo das permissões na tela: grupos por assunto, título curto e uma
// explicação de cada uma. Usado nos cargos e nas permissões pessoais.
// (O nome "oficial" de cada chave vem do servidor em GET /permissions.)

// permissões agrupadas por assunto
export const GRUPOS_PERMISSOES = [
  { titulo: 'Usuários', chaves: ['gerenciar_usuarios', 'excluir_usuarios', 'trocar_senha_outros', 'gerenciar_cargos', 'ver_log_auditoria', 'restaurar_alteracoes', 'configurar_emails'] },
  { titulo: 'Quadro', chaves: ['gerenciar_colunas', 'reordenar_cards', 'criar_card_coluna_privada'] },
  { titulo: 'Cards', chaves: ['editar_card', 'excluir_card', 'editar_prioridade', 'editar_prazo', 'ver_etapas', 'gerenciar_etapas', 'concluir_etapas', 'gerenciar_responsaveis', 'enviar_cards_paineis'] },
  { titulo: 'Sugestões', chaves: ['decidir_sugestoes'] },
  { titulo: 'Tempo e gestão', chaves: ['ver_tempo_equipe', 'acessar_gestao'] },
];

// título curto + o que a permissão deixa fazer (chave sem entrada usa o nome do servidor)
export const INFO_PERMISSOES = {
  gerenciar_usuarios: ['Gerenciar usuários', 'Traz para o painel quem já tem conta, renomeia pessoas e define o chefe de cada uma e o que ela vê da equipe. (Conta nova só a administração do site cria.)'],
  excluir_usuarios: ['Excluir usuários', 'Manda a conta de outra pessoa pra lixeira (dá pra recuperar por 30 dias).'],
  trocar_senha_outros: ['Trocar senha e e-mail de outros', 'Define senha temporária e e-mail de outras pessoas e atende os pedidos de "esqueci a senha".'],
  gerenciar_cargos: ['Gerenciar cargos', 'Cria e edita cargos, dá e tira cargos das pessoas e mexe nas permissões pessoais. Só repassa o que ela mesma tem.'],
  ver_log_auditoria: ['Ver log de auditoria', 'Vê o histórico de quem fez o quê no sistema.'],
  restaurar_alteracoes: ['Desfazer e recuperar', 'Recupera itens excluídos e desfaz alterações pelo log de auditoria.'],
  configurar_emails: ['Configurar e-mails', 'Decide quais e-mails automáticos são obrigatórios, opcionais ou desligados.'],
  gerenciar_colunas: ['Gerenciar colunas', 'Cria, edita, arquiva e reordena as colunas. Quem tem isso vê todas as colunas do quadro.'],
  reordenar_cards: ['Mover cards', 'Arrasta cards de uma coluna pra outra e muda a ordem deles no quadro.'],
  criar_card_coluna_privada: ['Criar card em qualquer coluna', 'Cria cards também nas colunas privadas (nas públicas qualquer um cria).'],
  editar_card: ['Editar qualquer card', 'Muda título, descrição e repositório de qualquer card, não só dos que a pessoa criou.'],
  excluir_card: ['Excluir qualquer card', 'Manda qualquer card pra lixeira.'],
  editar_prioridade: ['Editar prioridade', 'Muda a prioridade de qualquer card.'],
  editar_prazo: ['Editar prazo', 'Muda o prazo de qualquer card.'],
  ver_etapas: ['Ver etapas', 'Vê a aba de Etapas dentro do card.'],
  gerenciar_etapas: ['Gerenciar etapas', 'Cria, edita, reordena e exclui etapas e sub-etapas.'],
  concluir_etapas: ['Concluir etapas', 'Marca e desmarca etapas e sub-etapas como concluídas.'],
  gerenciar_responsaveis: ['Gerenciar responsáveis', 'Adiciona e tira responsáveis dos cards.'],
  enviar_cards_paineis: ['Clonar e transferir para outros painéis', 'Copia um card para outro painel em que a pessoa também está. Transferir (tirar daqui) pede também "Excluir qualquer card". No outro painel, ela precisa poder criar card na coluna escolhida.'],
  decidir_sugestoes: ['Decidir sugestões', 'Aceita ou recusa as sugestões de mudança nos cards.'],
  ver_tempo_equipe: ['Ver tempo da equipe', 'Vê os horários registrados por cada pessoa dentro dos cards.'],
  acessar_gestao: ['Acessar a Gestão', 'Abre a tela de Gestão, com as horas e o andamento da equipe.'],
};

// grupos da tela, com "Outras" pra permissão nova que ainda não ganhou grupo
// (sem isso ela existiria mas não teria como ser marcada)
export function gruposComOutras(catalogo) {
  const agrupadas = new Set(GRUPOS_PERMISSOES.flatMap(g => g.chaves));
  const outras = catalogo.map(p => p.key).filter(k => !agrupadas.has(k));
  return outras.length ? [...GRUPOS_PERMISSOES, { titulo: 'Outras', chaves: outras }] : GRUPOS_PERMISSOES;
}
