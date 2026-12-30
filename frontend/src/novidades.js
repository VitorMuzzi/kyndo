// Novidades de cada versão. Aparecem em três lugares (ver components/Novidades.jsx):
// o pop-up de versão nova no canto inferior esquerdo e a aba "Novidades" do
// sininho mostram só o título e o `resumo`; a tela cheia mostra tudo.
// A versão mais nova vem PRIMEIRO na lista. Quando uma versão nova entra aqui,
// o sininho ganha um pontinho e o pop-up aparece pra quem ainda não viu.
//
// Formato de cada versão:
//   {
//     versao: 'v3.0.0-alpha.5',
//     data: '2026-12-07',                 // AAAA-MM-DD
//     titulo: 'Aviso de versão nova',     // uma frase curta
//     resumo: 'Uma frase com o principal da versão.',
//     secoes: [                           // o que mudou, separado por assunto
//       { titulo: 'Pop-up de novidade', itens: ['O que mudou, em uma frase cada', '...'] },
//     ],
//   }
// Versões antigas usam `itens` (uma lista só) no lugar de `secoes`: a tela
// cheia mostra como um assunto só, "Novo nesta versão". Sem `resumo`, o
// primeiro item faz as vezes dele. Versão com "-" no número (alpha, beta)
// ganha o selo "Versão de teste". Opcionais: `marcos` (o que a versão inteira
// trouxe, cada um { icone, titulo, texto }, ícones em MARCO_ICONES) e
// `destaque: true` nas versões grandes (a bolinha do sininho pisca quando ela
// é a mais nova).
export const NOVIDADES = [
  {
    versao: 'v3.3.2',
    data: '2026-12-30',
    titulo: 'Mais correções de segurança',
    resumo: 'A senha atual ganhou a mesma trava do login, o Kyndo poupa a cota do GitHub, Sair limpa a tela e o servidor passou a conferir datas e tamanhos que antes vinham do navegador.',
    secoes: [
      {
        titulo: 'Contas',
        itens: [
          'Errar a senha atual ao trocar a senha, trocar o e-mail ou passar a posse de um painel conta como tentativa de login: depois de 10 erros, aquele lugar fica 15 minutos sem tentar.',
          'O usuário do GitHub em Minha conta não pode ser repetido entre contas, e o aviso de usuário já cadastrado não diz mais de quem ele é.',
          'Sair limpa a tela na hora e recarrega a página: quem usa o computador depois não vê os cartões de quem saiu.',
        ],
      },
      {
        titulo: 'Cartões',
        itens: [
          'A data dos comentários é marcada pelo servidor.',
          'Sugestões não passam mais dos tamanhos máximos do cartão (título, descrição, etapas).',
          'Colunas com identificador repetido, colunas inexistentes e dados malformados dão um aviso, em vez de erro no servidor.',
        ],
      },
      {
        titulo: 'GitHub',
        itens: [
          'Abrir o mesmo cartão várias vezes seguidas não consulta o GitHub de novo por 90 segundos, para não gastar a cota de uso.',
          'Se o GitHub atingir o limite de uso, o Kyndo espera antes de consultar de novo e mostra o último resultado, com um aviso.',
          'O aviso de chave do App não encontrada não mostra mais a pasta do servidor.',
        ],
      },
    ],
  },
  {
    versao: 'v3.3.1',
    data: '2026-12-30',
    titulo: 'Correções de segurança',
    resumo: 'Ajustes de segurança em contas, login, cartões, relatórios e na integração com o GitHub, e cada aba do navegador agora fica no seu painel.',
    secoes: [
      {
        titulo: 'Contas e login',
        itens: [
          'Senha, nome e e-mail de outra pessoa agora só são alterados pela administração do site. No painel Principal, quem tem a permissão continua podendo, para quem participa só dele.',
          'Senhas erradas travam só o lugar de onde vieram: quem erra de propósito não impede mais o dono de entrar, e quem está na rede da empresa não é travado por tentativas vindas de fora.',
          'Quem entra com senha temporária só consegue trocar a própria senha até definir uma nova.',
          'Nomes de conta não podem mais repetir com outras maiúsculas (ninguém vira "Admin" se já existe "admin"), nem pegar o nome de alguém que está na lixeira de qualquer painel.',
          'Renomear uma pessoa agora troca também o responsável das etapas e sub-etapas.',
          'Cargo com nome repetido ou vazio dá um aviso, em vez de erro.',
          'Envios grandes demais são recusados mesmo quando chegam sem informar o tamanho.',
        ],
      },
      {
        titulo: 'Painéis e cartões',
        itens: [
          'Cada aba do navegador fica no seu painel. Antes, abrir outro painel numa aba fazia a outra aba salvar no painel errado.',
          'Ao clonar ou transferir um cartão, valem as permissões que você tem no painel de destino, como num cartão criado lá.',
          'Salvar um cartão que não existe mais (apagado ou de outro painel) agora avisa, em vez de parecer que salvou.',
          'Um cartão com etapas malformadas não impede mais o quadro de abrir.',
          'Fundir cartões fica só com o Superadmin do painel, e a fusão agora leva junto os pull requests ligados e quem segue o cartão (o desfazer devolve tudo).',
          'Sem nenhuma permissão de etapas (ver, concluir ou gerenciar), as etapas não aparecem nem pela API, e salvar o cartão não mexe nelas. A permissão "Ver etapas" não volta mais sozinha nos cargos a cada reinício.',
          'Só o autor muda o texto do próprio comentário.',
          'Dois cartões criados ao mesmo tempo não recebem mais o mesmo código.',
          'Desfazer o reinício de uma tarefa recorrente não leva mais o cartão para uma coluna que você não vê.',
          'Notas e desenhos saem do log de auditoria do painel: eles são pessoais e ficam só na sua lixeira.',
        ],
      },
      {
        titulo: 'Relatórios',
        itens: [
          'Um gestor limitado à própria equipe não lê nem responde mais a conversa de quem está fora dela.',
          'Cartão numa coluna que você (ou o gestor que recebe) não vê aparece como "Card em coluna restrita" no relatório do dia e no resumo automático, sem título nem etapas.',
          'Quando o salvamento automático do relatório falha, aparece o aviso "Não salvou", o texto fica guardado na aba e "Enviar" só envia depois de salvar.',
          'Envio automático: ligar ou mudar a hora depois do horário do dia não envia na hora, e trocar a hora depois de já ter enviado não manda de novo no mesmo dia.',
          'Os envios agendados, os resumos e o desligamento do cronômetro não param mais de funcionar depois de uma falha.',
        ],
      },
      {
        titulo: 'GitHub',
        itens: [
          'Uma falha momentânea do GitHub não faz mais os avisos de aprovado e de CI falhou chegarem de novo.',
          'Um pull request com resposta estranha do GitHub não atrapalha mais a atualização dos outros.',
          'Sem a permissão de Checks no App, o pull request fica sem CI em vez de mostrar erro.',
        ],
      },
    ],
  },
  {
    versao: 'v3.3.0',
    data: '2026-12-30',
    titulo: 'Avisos do GitHub no sininho e filtros nos relatórios',
    resumo: 'O Kyndo avisa quando o CI falha, quando o pull request é aprovado, recebe pedido de alteração ou é mergeado, e quando pedem a sua revisão. E o gestor ganhou filtros nos relatórios recebidos.',
    secoes: [
      {
        titulo: 'Avisos',
        itens: [
          'Avisos novos para os pull requests ligados ao cartão: CI falhou, aprovado, alteração pedida e mergeado. Por padrão chegam para quem é responsável e para quem segue o cartão; dá para mudar em Configurações → Minha conta, no grupo GitHub.',
          'Pediram a sua revisão num pull request ligado a um cartão? O aviso chega só para você.',
          'Em Minha conta, informe o seu usuário do GitHub: é por ele que o aviso de revisão acha você, e você não recebe aviso do que você mesmo fez lá.',
          'Os avisos chegam em até 5 minutos depois que acontecem no GitHub.',
        ],
      },
      {
        titulo: 'Atividade no cartão',
        itens: [
          'A seção GitHub do cartão ganhou a lista de atividade: pull request ligado, CI que falhou ou voltou a passar, aprovações, pedidos de alteração e de revisão, merge.',
        ],
      },
      {
        titulo: 'Relatórios recebidos',
        itens: [
          'Filtro por pessoa: a lista mostra só quem mandou relatório para você.',
          'Filtro por período: hoje, últimos 7 dias, últimos 30 dias, este mês ou duas datas escolhidas.',
          'Busca por texto, no conteúdo do relatório e no nome de quem escreveu.',
          'Situação: todos, só os não lidos ou só os que têm resposta nova na conversa.',
          'Com algum filtro ligado, o topo mostra quantos relatórios apareceram e um botão para limpar os filtros.',
        ],
      },
    ],
  },
  {
    versao: 'v3.2.0',
    data: '2026-12-30',
    titulo: 'Código do cartão e pull requests que se ligam sozinhos',
    resumo: 'Cada cartão ganhou um código (PRI-42). Citando o código no título ou no branch de um pull request, o PR aparece no cartão sozinho.',
    secoes: [
      {
        titulo: 'Código do cartão',
        itens: [
          'Todo cartão tem um código curto, como PRI-42: o prefixo do painel e um número. Ele aparece ao lado do título, com um botão para copiar.',
          'A busca (Ctrl K) também acha pelo código.',
          'O prefixo nasce das 3 primeiras letras do nome do painel e o Superadmin pode trocar em Configurações → Painel.',
        ],
      },
      {
        titulo: 'Pull requests ligados pelo código',
        itens: [
          'Um pull request que cita o código no título ou no nome do branch (por exemplo feature/PRI-42-envio) se liga ao cartão sozinho, em até 5 minutos.',
          'Um cartão pode ter vários pull requests. No quadro, o ícone do GitHub fica com a cor do que mais precisa de atenção e mostra quantos são.',
          'Dentro do cartão, cada pull request ligado pelo código abre com a revisão, o CI e os commits. Se o código foi citado por engano, o X tira o PR do cartão.',
          'O link escrito à mão continua funcionando como antes.',
        ],
      },
    ],
  },
  {
    versao: 'v3.1.0',
    data: '2026-12-14',
    titulo: 'Pull requests e CI do GitHub no cartão',
    resumo: 'Cartão ligado a um pull request mostra a revisão e o CI, e o ícone do GitHub no quadro muda de cor quando algo precisa de atenção.',
    secoes: [
      {
        titulo: 'No quadro',
        itens: [
          'O ícone do GitHub no cartão fica vermelho quando alguém precisa agir (CI falhou, alteração pedida ou conflito), amarelo quando está esperando (rascunho, CI rodando ou revisão pedida), verde sem pendência e roxo depois do merge.',
          'Passando o mouse no ícone aparece o motivo.',
          'Filtros novos: "CI falhando" e "PR esperando revisão".',
        ],
      },
      {
        titulo: 'Dentro do cartão',
        itens: [
          'A seção GitHub mostra quem abriu o pull request, de qual branch para qual, se é rascunho e se tem conflito.',
          'Revisão: quem aprovou, quem pediu alteração e quem ainda não respondeu.',
          'CI: cada job com o resultado e a duração. O que falhou aparece primeiro e abre direto o log no GitHub.',
        ],
      },
    ],
  },
  {
    versao: 'v3.0.0',
    data: '2026-12-14',
    destaque: true,
    titulo: 'Kyndo 3.0 chegou!',
    resumo: 'Depois de 8 versões alpha e a beta, a 3.0 é oficial. Obrigado a todo mundo que testou pelo caminho.',
    marcos: [
      { icone: 'paineis', titulo: 'Vários painéis', texto: 'Uma conta só, vários quadros separados, cada um com cards, colunas e cargos próprios.' },
      { icone: 'etapas', titulo: 'Seções nas etapas', texto: 'Etapas separadas por título e organizadas direto na lista.' },
      { icone: 'sino', titulo: 'Novidades e avisos', texto: 'Aviso de versão nova e o sininho juntando todos os painéis.' },
      { icone: 'backup', titulo: 'Backup diário', texto: 'Uma cópia de todos os painéis e contas, todo dia, sem precisar fazer nada.' },
      { icone: 'seguranca', titulo: 'Administração do site', texto: 'Uma tela para cuidar de todas as contas, todos os painéis e dos backups.' },
    ],
  },
  {
    versao: 'v3.0.0-beta.1',
    data: '2026-12-09',
    destaque: true,
    titulo: 'Kyndo 3.0 entra em beta',
    resumo: 'Tudo o que a 3.0 vai ter já está aqui. Agora é usar no dia a dia e avisar o que precisar de ajuste.',
    marcos: [
      { icone: 'paineis', titulo: 'Vários painéis', texto: 'Uma conta só, vários quadros separados, cada um com cards, colunas e cargos próprios.' },
      { icone: 'etapas', titulo: 'Seções nas etapas', texto: 'Etapas separadas por título e organizadas direto na lista.' },
      { icone: 'sino', titulo: 'Novidades e avisos', texto: 'Aviso de versão nova e o sininho juntando todos os painéis.' },
      { icone: 'backup', titulo: 'Backup diário', texto: 'Uma cópia de todos os painéis e contas, todo dia, sem precisar fazer nada.' },
      { icone: 'seguranca', titulo: 'Administração do site', texto: 'Uma tela para cuidar de todas as contas, todos os painéis e dos backups.' },
    ],
    secoes: [
      {
        titulo: 'Administração do site',
        itens: [
          'A conta da administração do site ganhou uma tela própria, "Administração do site", no rodapé do menu.',
          'Painéis: lista de todos, com dono, pessoas, cards, tamanho e última alteração.',
          'Dá para passar a posse de qualquer painel para qualquer conta (por exemplo, quando o dono sai da empresa). Quem recebe entra no painel, se ainda não estava, como Superadmin.',
          'Contas: lista de todas, com e-mail e os painéis de cada uma. Ali dá para criar conta sem painel e definir senha temporária.',
          'A aba Backups saiu de Configurações e veio para esta tela.',
        ],
      },
      {
        titulo: 'Correções',
        itens: [
          'Os textos de sair do painel e de passar a posse apontavam para "Administração", mas no menu a tela se chama Configurações. Agora estão certos.',
        ],
      },
    ],
  },
  {
    versao: 'v3.0.0-alpha.8',
    data: '2026-12-09',
    titulo: 'Sair do painel e passar a posse',
    resumo: 'Agora dá para sair de um painel por conta própria, e o dono pode passar o painel para outra pessoa.',
    secoes: [
      {
        titulo: 'Sair do painel',
        itens: [
          'Clique com o botão direito no ícone do painel, na barra da esquerda, e escolha "Sair do painel". Também dá em Configurações → Minha conta.',
          'Sua conta e os outros painéis continuam. Você deixa de ver os cards daquele painel e perde os cargos dele.',
          'Se o cronômetro estiver ligado no painel, ele é parado.',
          'Quem administra o painel pode trazer você de volta pelo log por 30 dias, com os mesmos cargos.',
          'O dono não sai do próprio painel: antes, passa a posse para outra pessoa.',
        ],
      },
      {
        titulo: 'Passar a posse',
        itens: [
          'O dono escolhe uma pessoa do painel em Configurações → Painel e confirma com a própria senha.',
          'Quem recebe vira dono, ganha o cargo Superadmin e é avisado no sininho.',
          'Quem passou continua no painel com os cargos que tinha e pode sair depois, se quiser.',
          'A troca fica registrada no log de auditoria.',
        ],
      },
    ],
  },
  {
    versao: 'v3.0.0-alpha.7',
    data: '2026-12-09',
    titulo: 'Backup diário',
    resumo: 'O servidor guarda sozinho, todo dia, uma cópia de todos os painéis e das contas.',
    secoes: [
      {
        titulo: 'Backup automático',
        itens: [
          'Uma vez por dia (a primeira logo que o servidor sobe) o Kyndo guarda um zip com o banco central e o de cada painel.',
          'A cópia sai inteira mesmo com gente usando o sistema na hora.',
          'Ficam os zips dos últimos 14 dias; os mais antigos são apagados sozinhos.',
          'Os anexos vão para uma pasta à parte, que só ganha arquivos: o que é apagado no Kyndo continua lá.',
        ],
      },
      {
        titulo: 'Aba Backups',
        itens: [
          'A administração do site ganhou a aba Backups em Configurações: lista dos zips, botão de fazer um backup na hora e de baixar cada um.',
          'Para restaurar, o Kyndo é parado e o zip é extraído na pasta dos dados (o passo a passo está na própria aba).',
        ],
      },
    ],
  },
  {
    versao: 'v3.0.0-alpha.6',
    data: '2026-12-09',
    titulo: 'Seções nas etapas do card',
    resumo: 'As etapas do card podem ser separadas em seções com título, e tudo se organiza direto na lista.',
    secoes: [
      {
        titulo: 'Seções',
        itens: [
          'O botão "Nova seção", no fim das etapas, cria um título que agrupa etapas. Exemplo: "Instalação", "Câmeras", "Entrega".',
          'Cada seção mostra quantas etapas dela estão concluídas e pode ser minimizada pela setinha.',
          'Clique no título da seção para renomear. A lixeira apaga só o título: as etapas passam para a seção de cima.',
          'Cada seção tem o próprio "Adicionar etapa". Enter adiciona e o campo continua aberto para a próxima.',
          'Seção não é tarefa: não se conclui e não conta na porcentagem do card.',
        ],
      },
      {
        titulo: 'Organizar sem trocar de modo',
        itens: [
          'Arraste pela alça (aparece ao passar o mouse) para mudar seções, etapas e sub-etapas de lugar, inclusive levar uma etapa para outra seção.',
          'Com o título da etapa aberto, Tab transforma em sub-etapa da etapa de cima e Shift+Tab volta a ser etapa.',
          'O modo "Organizar" e o layout antigo das etapas saíram: tudo isso agora é feito na própria lista.',
        ],
      },
      {
        titulo: 'Lista mais limpa',
        itens: [
          'Cada linha mostra só a etapa e o que ela tem: prazo, responsável e o aviso de descrição nova.',
          'O painel da etapa (clique nela) foi refeito: descrição, responsável, prazo e seção no mesmo lugar, nova sub-etapa, e os botões de mudar o nível e de excluir.',
          'Excluir etapa agora é feito no próprio painel da etapa, com confirmação.',
        ],
      },
    ],
  },
  {
    versao: 'v3.0.0-alpha.5',
    data: '2026-12-07',
    titulo: 'Aviso de versão nova e tela de novidades',
    resumo: 'Quando sai uma versão nova, um aviso aparece no canto da tela, e tudo o que mudou abre numa tela inteira.',
    secoes: [
      {
        titulo: 'Aviso de versão nova',
        itens: [
          'Quando sai uma versão nova do Kyndo, aparece um aviso pequeno no canto inferior esquerdo da tela, com o número da versão e um resumo do que mudou.',
          'O botão "Ver o que mudou" abre a tela de novidades já nessa versão.',
          'O X fecha o aviso. A bolinha do sininho continua lá até você abrir as novidades.',
          'O aviso aparece uma vez por versão, e não volta depois que você abre as novidades pelo sininho.',
        ],
      },
      {
        titulo: 'Novidades no sininho',
        itens: [
          'A aba Novidades do sininho agora mostra só um resumo de cada versão: número, título e uma frase.',
          'A versão que você ainda não tinha visto ganha o selo "NOVA".',
          'Clicar numa versão abre a tela de novidades com tudo o que mudou nela.',
        ],
      },
      {
        titulo: 'Tela de novidades',
        itens: [
          'Tela inteira com todas as versões do Kyndo numa lista ao lado e, ao lado dela, tudo o que mudou na versão escolhida, separado por assunto.',
          'No fim de cada versão dá para ir para a anterior ou para a seguinte.',
          'No celular, a lista de versões vira uma faixa que desliza para os lados no topo.',
          'Fecha pelo X ou com a tecla Esc.',
        ],
      },
    ],
  },
  {
    versao: 'v3.0.0-alpha.4',
    data: '2026-12-07',
    titulo: 'Observação no cronômetro',
    resumo: 'Escreva no cronômetro o que você está fazendo e veja isso junto com as etapas no relatório do dia.',
    secoes: [
      {
        titulo: 'Observação no cronômetro',
        itens: [
          'Com o cronômetro ligado, dá para escrever uma observação curta sobre o que você está fazendo, embaixo do relógio no card.',
          'A observação tem até 200 caracteres e fica numa linha só. Ela salva com Enter ou quando você sai do campo, e Esc desfaz o que não foi salvo.',
          'A pílula do cronômetro no canto da tela ganhou um botão para escrever a observação de qualquer lugar, inclusive em atividades fora de card. Uma bolinha verde mostra que o período já tem observação.',
          'No histórico de períodos do card, cada período mostra a sua observação, e você pode escrever ou trocar a dos seus pelo lápis.',
          'Só quem trabalhou no período escreve ou troca a observação dele.',
        ],
      },
      {
        titulo: 'Relatório do dia',
        itens: [
          'Em "O que você fez", cada etapa trabalhada no dia mostra a observação da própria etapa e as observações que você escreveu no cronômetro, com a hora.',
          'Tempo sem etapa e atividades fora de card também mostram as observações do cronômetro.',
          'O resumo que entra no relatório (botão "Inserir este resumo", campo {resumo} dos modelos e envio automático) também leva as observações.',
          'No texto do relatório, a observação da etapa entra cortada em 300 caracteres. Na tela, ela aparece inteira.',
        ],
      },
    ],
  },
  {
    versao: 'v3.0.0-alpha.3',
    data: '2026-11-23',
    titulo: 'Ainda está aí? e cards entre painéis',
    resumo: 'O cronômetro pergunta se você ainda está trabalhando, e cards podem ser clonados ou transferidos para outro painel.',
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
    resumo: 'Só o dono exclui um painel, e contas novas passam a ser criadas só pela administração do site.',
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
    resumo: 'Primeira prévia da 3.0: vários painéis, cada um com seus cards e pessoas, com uma conta só para todos.',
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
    resumo: 'Avisos no sininho, esta aba de Novidades e mais segurança no login.',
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
    resumo: 'Arraste o quadro com o mouse para ver as outras colunas.',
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
    resumo: 'Etapas com descrição, responsável e prazo, num layout novo.',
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
    resumo: 'Filtros combinados e novas ordenações no quadro.',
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
    resumo: 'O tempo do card aparece por etapa, com filtros de período e de pessoa.',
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
    resumo: 'O cronômetro já funciona em etapas recém-criadas, antes de salvar o card.',
    itens: [
      'Uma etapa nova já aparece no seletor do cronômetro, antes de salvar o card.',
      'Se o card for fechado sem salvar, o tempo fica como "Etapa removida" e pode ser movido para outra tarefa.',
    ],
  },
  {
    versao: 'v2.0.0-beta.1',
    data: '2026-10-29',
    titulo: 'Kyndo 2.0: e-mails, relatórios e menu novo',
    resumo: 'Primeira prévia da 2.0: menu lateral, e-mails, relatórios do dia e atividades fora de card.',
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
