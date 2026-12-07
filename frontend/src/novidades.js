// Novidades de cada versão, mostradas na aba "Novidades" do sininho.
// A versão mais nova vem PRIMEIRO na lista. Quando uma versão nova entra aqui,
// o sininho ganha um pontinho pra quem ainda não viu.
//
// Formato de cada versão:
//   {
//     versao: 'v2.0.0-beta.8',
//     data: '2026-11-06',            // AAAA-MM-DD
//     titulo: 'Sininho de avisos',   // uma frase curta
//     itens: ['O que mudou, em uma linha cada', '...'],
//   }
// Toda versão aparece no mesmo cartão (CartaoVersao, no Sininho.jsx); versão
// com "-" no número (alpha, beta) ganha o selo "Versão de teste". Opcionais:
// `resumo` (uma frase), `marcos` (o que a versão inteira trouxe, cada um
// { icone, titulo, texto }, ícones em MARCO_ICONES) e `destaque: true` nas
// versões grandes (o sininho pisca quando ela é a mais nova).
export const NOVIDADES = [
  {
    versao: 'v3.0.0-alpha.4',
    data: '2026-12-07',
    titulo: 'Observação no cronômetro',
    itens: [
      'Com o cronômetro ligado, dá para escrever uma observação curta (até 200 caracteres) sobre o que você está fazendo, embaixo do relógio no card.',
      'A pílula do cronômetro no canto da tela ganhou um botão para escrever a observação de qualquer lugar, inclusive em atividades fora de card.',
      'No histórico de períodos do card, cada período mostra a sua observação, e você pode escrever ou trocar a dos seus pelo lápis.',
      'No Relatório do dia, cada etapa trabalhada mostra a observação da etapa e as observações que você escreveu no cronômetro, com a hora.',
      'O resumo que entra no relatório (botão, campo {resumo} dos modelos e envio automático) também leva as observações.',
    ],
  },
  {
    versao: 'v3.0.0-alpha.3',
    data: '2026-11-23',
    titulo: 'Ainda está aí? e cards entre painéis',
    itens: [
      'Com o cronômetro ligado há 4 horas seguidas, o Kyndo pergunta "Ainda está aí?" e dá 60 segundos para responder. Sem resposta, o cronômetro é desligado e você recebe um aviso no sininho e por e-mail.',
      'Isso vale mesmo com o Kyndo fechado: o tempo depois do prazo não conta.',
      'Dá para clonar ou transferir um card para outro painel pelo menu "..." do card.',
      'Clonar leva título, descrição, prioridade, prazo, etapas e anexos. Transferir leva também os comentários e os responsáveis que participam do outro painel.',
      'Quem pode fazer isso depende da permissão nova "Clonar e transferir cards para outros painéis". Para transferir, também é preciso poder excluir qualquer card.',
      'O tempo registrado num card transferido continua contando na Gestão do painel de onde ele saiu.',
      'Todas as versões aqui nas Novidades agora usam o mesmo cartão.',
    ],
  },
  {
    versao: 'v3.0.0-alpha.2',
    data: '2026-11-09',
    titulo: 'Excluir painel e contas só pela administração',
    itens: [
      'O dono pode excluir o painel em Configurações → Painel. São duas confirmações, e na última é preciso digitar DELETAR (colar não funciona).',
      'O painel "Principal" não pode ser excluído.',
      'Contas novas agora só são criadas pela administração do site. Quem cuida de um painel adiciona quem já tem conta no Kyndo.',
      'Para adicionar alguém ao painel, procure pelo nome de usuário exato ou pelo e-mail completo.',
      'Em Configurações → Usuários, a lista de pessoas do painel agora começa no topo, ao lado dos formulários.',
    ],
  },
  {
    versao: 'v3.0.0-alpha.1',
    data: '2026-11-06',
    titulo: 'Vários painéis (primeira prévia da 3.0)',
    itens: [
      'Agora dá para ter vários painéis, cada um com seus próprios cards, colunas, cargos e pessoas. Eles ficam na barra fininha à esquerda.',
      'Qualquer pessoa pode criar um painel pelo botão "+" da barra. Quem cria vira o dono.',
      'Tudo o que já existia continua no painel "Principal".',
      'Em Configurações → Usuários dá para adicionar ao painel quem já tem conta no Kyndo, e "Excluir" virou "Tirar do painel" (a conta da pessoa continua).',
      'O dono muda o nome e a cor do painel em Configurações → Painel.',
      'O sininho junta os avisos de todos os seus painéis e mostra de qual painel é cada um. Clicar num aviso de outro painel leva até ele.',
      'Notas e desenhos são seus e aparecem em qualquer painel.',
    ],
  },
  {
    versao: 'v2.0.0',
    data: '2026-11-06',
    destaque: true,
    titulo: 'Kyndo 2.0 chegou!',
    resumo: 'Depois de 8 versões de teste, a 2.0 é oficial. Obrigado a todo mundo que testou e deu ideia pelo caminho.',
    marcos: [
      { icone: 'menu', titulo: 'Menu novo', texto: 'Menu lateral, e no celular ele vira uma gaveta.' },
      { icone: 'sino', titulo: 'Sininho', texto: 'Seus avisos e as novidades do Kyndo num lugar só.' },
      { icone: 'email', titulo: 'E-mails e relatórios', texto: 'Avisos por e-mail, relatório do dia e envio aos gestores.' },
      { icone: 'etapas', titulo: 'Etapas completas', texto: 'Descrição, responsável e prazo em cada etapa.' },
      { icone: 'quadro', titulo: 'Quadro mais fácil', texto: 'Filtros combinados e quadro que desliza com o mouse.' },
      { icone: 'seguranca', titulo: 'Mais seguro', texto: 'Login por e-mail, senha mais forte e bloqueio contra tentativas.' },
    ],
    itens: [
      'Cada pessoa pode ter um chefe direto, formando a hierarquia da equipe (Configurações → Usuários → ... → Equipe).',
      'Na Gestão, quem tem pessoas abaixo de si ganha o botão "Só minha equipe".',
      'A administração pode limitar uma pessoa a ver só a própria equipe na Gestão, nos relatórios, no tempo dos cards e no resumo semanal.',
      'Permissões por pessoa: libere (✓) ou bloqueie (✕) uma permissão só para alguém, sem mexer no cargo. Na barra (/) ela segue o cargo.',
      'O filtro de responsável do quadro não mostra mais a mesma pessoa duas vezes.',
    ],
  },
  {
    versao: 'v2.0.0-beta.7',
    data: '2026-11-05',
    titulo: 'Sininho de avisos e mais segurança',
    itens: [
      'Sininho no topo da tela com os seus avisos: comentários, cards em que você virou responsável, mudanças de prioridade, prazo e coluna, sugestões, relatórios, prazos vencendo e mais.',
      'O número vermelho mostra quantos avisos novos você tem. Ele some quando você abre o sino ou entra no card do aviso.',
      'Botão "Marcar todas como lidas" no topo do sino.',
      'Esta aba de Novidades, com o que mudou em cada versão.',
      'O que chega no sininho segue as suas escolhas em Configurações → Minha conta → Avisos.',
      'Dá para entrar com o e-mail cadastrado no lugar do nome de usuário.',
      'Senhas novas precisam ter pelo menos 8 caracteres.',
      'O login vale por 12 horas, e o botão Sair encerra a sessão de verdade.',
      'Depois de 10 senhas erradas seguidas, o usuário fica bloqueado por 15 minutos.',
      'Quem recebe uma senha temporária precisa trocá-la antes de usar o sistema.',
      'Ao cadastrar uma pessoa, é obrigatório escolher pelo menos um cargo.',
      'Notas e desenhos avisam quando não conseguiram salvar, em vez de mostrar "Salvo".',
    ],
  },
  {
    versao: 'v2.0.0-beta.6',
    data: '2026-11-05',
    titulo: 'Quadro desliza com o mouse',
    itens: [
      'Segure o mouse num espaço vazio do quadro e arraste para os lados para ver as outras colunas.',
      'As setas da esquerda e da direita saíram. A borda escura continua indicando que há mais colunas daquele lado.',
      'Nas etapas do card, uma seta no fim de cada linha mostra que ela abre os detalhes.',
      'O painel da etapa fecha pela seta, pelo botão Fechar, clicando fora ou com Esc.',
    ],
  },
  {
    versao: 'v2.0.0-beta.5',
    data: '2026-11-05',
    titulo: 'Etapas com descrição, responsável e prazo',
    itens: [
      'Layout novo das etapas: a primeira linha da descrição aparece embaixo do nome.',
      'Clique numa etapa para ver e editar a descrição, o responsável e o prazo, e para adicionar sub-etapas.',
      'Sub-etapas também podem ter descrição.',
      'Cada etapa e sub-etapa pode ter responsável e prazo. Prazo vencido fica vermelho, e o de hoje, amarelo.',
      'Menu de exibição: escolha se mostra a descrição e quem criou e concluiu, oculte as concluídas e ajuste o espaçamento.',
      'Busca dentro das etapas, com os filtros Minhas, Atrasadas e Com descrição.',
      'O botão Editar das etapas agora se chama Organizar.',
      'Quem preferir pode voltar ao layout antigo pelo menu de exibição.',
    ],
  },
  {
    versao: 'v2.0.0-beta.4',
    data: '2026-11-05',
    titulo: 'Mais filtros no quadro',
    itens: [
      'Botão Filtros no topo do quadro, mostrando quantos cards estão aparecendo.',
      'Combine filtros: minhas demandas, prioridade, responsável e prazo (vencidos, hoje, próximos 7 dias ou sem prazo).',
      'Outros filtros: cards que eu sigo, alguém trabalhando agora, com novidade não vista, com sugestão pendente, recorrentes e com GitHub.',
      'Novas ordenações: prazo mais próximo, criados mais recentemente ou há mais tempo, e alterados mais recentemente.',
      'Seu filtro e sua ordenação ficam guardados para a próxima vez.',
    ],
  },
  {
    versao: 'v2.0.0-beta.3',
    data: '2026-11-04',
    titulo: 'Tempo do card organizado por etapa',
    itens: [
      'O bloco Tempo do card agrupa o tempo por etapa, com as sub-etapas recuadas embaixo.',
      'Períodos agrupados por dia, com um ícone nas tarefas concluídas.',
      'Filtre o tempo por período (hoje, 7 dias, 30 dias ou datas) e por pessoa.',
      'Mova um período para outra tarefa pelo ícone ao lado dele.',
      'Seletor de tarefa do cronômetro novo, com busca e a opção de mostrar só as não concluídas.',
      'Esconda as tarefas que não interessam mais, no seletor e na lista de tempo.',
    ],
  },
  {
    versao: 'v2.0.0-beta.2',
    data: '2026-10-30',
    titulo: 'Cronômetro em etapa recém-criada',
    itens: [
      'Uma etapa nova já aparece no seletor do cronômetro, antes de salvar o card.',
      'Se o card for fechado sem salvar, o tempo fica como "Etapa removida" e pode ser movido para outra tarefa.',
    ],
  },
  {
    versao: 'v2.0.0-beta.1',
    data: '2026-10-29',
    titulo: 'Kyndo 2.0: e-mails, relatórios e menu novo',
    itens: [
      'Menu lateral no lugar das abas do topo. No celular, ele vira uma gaveta.',
      'Cada pessoa pode cadastrar o próprio e-mail para receber avisos e o link de "Esqueci a senha".',
      'Avisos por e-mail: escolha de quais cards receber e se chegam na hora ou num resumo às 18h.',
      'Botão Seguir no card, para acompanhar cards que não são seus.',
      'Avisos de card parado há 3 dias e de cronômetro ligado por 12 horas seguidas.',
      'Tela de Relatórios: o relatório do dia salva sozinho, com o tempo e o que você fez no dia ao lado.',
      'Modelos de relatório que se preenchem sozinhos, e envio aos gestores na hora, agendado ou automático.',
      'Gestores recebem os relatórios na aba Recebidos e podem conversar sobre cada um.',
      'Atividades fora de card no Cronograma (saída de campo, reunião...), com cronômetro, lançamento manual ou agendamento.',
    ],
  },
];
