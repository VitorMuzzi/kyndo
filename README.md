**Kyndo - Sistema de Gerenciamento de Demandas**

criei esse aplicativo com o intuito de gerir e facilitar as solicitações de tarefas pra desenvolvimento na empresa em que trabalho.

A arquitetura é dividida em um frontend construído em React e uma API REST desenvolvida em Python utilizando FastAPI. O sistema inclui suporte a compilação nativa para Android através do Capacitor.

O quadro funciona no estilo kanban, com colunas configuráveis e arrastar-e-soltar, mas a ideia foi crescendo e hoje ele tem bem mais coisa do que só o quadro: cronômetro de trabalho, relatórios diários, notas, mapas mentais, desenhos, dashboard, tela de gestão, avisos por e-mail, log de auditoria e um sistema de cargos com permissões separadas uma a uma.

Desde a 3.0 o Kyndo tem vários painéis, no estilo dos servidores do Discord: cada pessoa tem uma conta só e participa dos painéis que quiser, e cada painel tem os próprios cartões, colunas e cargos.

A interface é escura por padrão, com um menu lateral (recolhível só nos ícones; no celular vira uma gaveta) para trocar de tela. A versão atual é a v3.3.2 (mostrada no canto da tela).

---

## Funcionalidades

**Painéis**

Os painéis ficam numa barra à esquerda, e clicar num deles troca o quadro inteiro: cartões, colunas, cargos, relatórios, gestão e log são de cada painel. Notas, desenhos e o sininho são da pessoa e valem em todos os painéis.

- Qualquer pessoa logada cria um painel e vira a dona dele (com o cargo Superadmin daquele painel).
- Quem administra o painel traz pessoas que já têm conta, procurando pelo nome de usuário exato ou pelo e-mail inteiro. Tirar alguém do painel não apaga a conta.
- Cada pessoa pode sair de um painel por conta própria: clique direito no ícone dele na barra, ou Configurações → Minha conta. A conta e os outros painéis continuam, o cronômetro ligado ali é parado, e quem administra pode trazer a pessoa de volta pelo log por 30 dias. A dona não sai sem antes passar a posse.
- A dona passa a posse para outra pessoa do painel em Configurações → Painel, confirmando com a própria senha. Quem recebe vira dona, ganha o cargo Superadmin e é avisada no sininho; quem passou continua no painel com os cargos que tinha.
- Contas novas só são criadas pela administração do site (a conta `admin`). O nome, a senha e o e-mail de outra pessoa também só são alterados por ela; a exceção é o painel Principal, onde quem tem a permissão ainda altera os de quem participa só dele.
- Cada aba do navegador fica no seu painel: abrir outro painel numa aba não muda o das outras (a aba nova começa no último aberto).
- A administração do site tem uma tela própria, **Administração do site**, no rodapé do menu:
  - **Painéis:** todos os painéis, com dono, quantidade de pessoas e de cards, tamanho e última alteração. Ali ela passa a posse de qualquer painel para qualquer conta (por exemplo, quando o dono sai da empresa); quem recebe entra no painel, se ainda não estava, com o cargo Superadmin.
  - **Contas:** todas as contas, com e-mail, painéis de cada uma e pedidos de nova senha. Ali ela cria contas sem painel (quem administra um painel traz a pessoa depois) e define senhas temporárias.
  - **Backups:** ver a seção Backup.
- Só a dona exclui o painel, em duas etapas e digitando DELETAR. O painel Principal nunca pode ser excluído. O banco e os anexos do painel excluído não somem do disco: vão para `dados/paineis_excluidos` e `uploads/paineis_excluidos`.

**Quadro e cartões**

Colunas configuráveis, com cor, ordem e a opção de arquivar. Podem ser marcadas como públicas (qualquer pessoa cria cartão nelas) ou privadas.

Colunas podem ser configuradas para alterar o status da demanda automaticamente — por exemplo mover pra "concluído" quando o checklist termina, ou pra "em andamento" quando ele começa.

Cartões com prioridade, prazo, responsáveis, descrição, comentários e etapas (ver abaixo).

Cada cartão tem um código curto, como PRI-42: o prefixo do painel e um número que nunca se repete (cartão excluído não devolve o número). O código aparece ao lado do título, com um botão para copiar, e a busca rápida também acha por ele. O prefixo nasce das 3 primeiras letras do nome do painel e o Superadmin troca em Configurações → Painel (de 2 a 6 letras ou números, diferente dos outros painéis).

Filtros de visualização (minhas demandas, por prioridade), ordenação e busca.

**Etapas e seções**

Cada cartão tem uma lista de etapas, cada etapa pode ter sub-etapas, e as etapas podem ser agrupadas em seções com título (por exemplo "Instalação", "Câmeras", "Entrega").

- Cada etapa e sub-etapa tem descrição, responsável e prazo próprios, no painel que abre ao clicar nela.
- A seção mostra quantas etapas dela estão concluídas e pode ser minimizada. Ela é só um título: não se conclui e não conta na porcentagem do cartão. Excluir uma seção apaga só o título, e as etapas dela passam para a seção de cima.
- Tudo se organiza direto na lista: arrastar pela alça muda seções, etapas e sub-etapas de lugar (inclusive de uma seção para outra), e Tab/Shift+Tab no título transforma etapa em sub-etapa e vice-versa.
- Dá para buscar nas etapas, filtrar (minhas, atrasadas, com descrição) e ocultar as concluídas.

**Fundir cartões**

Quando duas pessoas abrem a mesma demanda em dois cartões, dá pra fundir um no outro. Tudo do cartão de origem vai pro destino — etapas, comentários, responsáveis, anexos, sugestões, anotações, mapas mentais, desenhos, pull requests ligados, quem segue o cartão e o histórico de auditoria — e a origem é apagada.

A descrição da origem é anexada no fim da descrição do destino, junto de qualquer valor que tenha se perdido por conflito (prioridade, prazo, GitHub), pra nada sumir sem deixar registro.

É restrito ao Superadmin do painel e exige digitar CONFIRMO. Dá para desfazer pelo log de auditoria, desde que o cartão de destino não tenha sido alterado depois da fusão.

**Clonar e transferir para outro painel**

No menu "..." do cartão. Pede a permissão "Clonar e transferir cards para outros painéis" (o Superadmin já tem); transferir pede também "Excluir qualquer card", e no painel de destino a pessoa precisa participar e poder criar cartão na coluna escolhida.

- Clonar cria uma cópia com título, descrição, prioridade, prazo, etapas e anexos — sem comentários nem responsáveis.
- Transferir leva tudo (com os responsáveis que participam do destino); o original vai pra lixeira da origem, mas o tempo registrado continua contando na Gestão da origem, com o nome do cartão e para onde ele foi.
- No destino valem as permissões que a pessoa tem lá, como num cartão criado ali: sem a permissão de prioridade, prazo, etapas, editar o cartão (link do GitHub) ou responsáveis, o cartão chega sem isso.

**Tarefas recorrentes**

Um cartão pode ser marcado como recorrente a cada N dias. Quando o prazo vira, o checklist é reiniciado e o cartão volta pra coluna configurada. Se o servidor ficou desligado por vários períodos, ele acerta o próximo vencimento sem disparar várias vezes.

**Sugestões**

Quem não tem permissão pra editar um cartão pode mandar uma sugestão, inclusive propondo um valor novo pra um campo específico. Quem decide aceita ou recusa: ao aceitar é obrigatório informar um prazo de entrega, ao recusar é obrigatório informar o motivo.

Aceitar aplica a mudança no cartão. Se a decisão for revogada depois, o valor anterior volta — mas só se ninguém tiver editado aquele campo à mão no meio do caminho, senão a edição da pessoa é preservada e fica registrado que não deu pra reverter.

Como várias pessoas usam a mesma conta em alguns setores, quem escreve a sugestão precisa se identificar pelo nome.

**Notificações do que mudou**

Cada cartão marca o que você ainda não viu. O contador é de alterações, não de acessos: cartão novo não gera aviso, e quem fez a alteração não recebe aviso da própria mudança. As observações de cada etapa têm o aviso separado, por etapa.

**Sininho e novidades das versões**

O sininho do topo junta os avisos da pessoa (de todos os painéis dela) e a aba Novidades, com um resumo de cada versão do Kyndo. Quando sai uma versão nova, um aviso pequeno aparece no canto inferior esquerdo da tela, uma vez por versão. Tanto o aviso quanto os resumos do sininho abrem uma tela inteira com tudo o que mudou em cada versão, separado por assunto. Os textos ficam em `frontend/src/novidades.js`.

**Anexos**

Upload de arquivos por cartão, até 20MB cada. O nome em disco nunca é o nome enviado pelo usuário, só a extensão é aproveitada. Apagar o cartão apaga os anexos e os arquivos junto.

**Notas, mapas mentais e desenhos**

Aba de notas com editor de texto e editor de canvas pra mapas mentais (blocos ligados por setas). Aba de desenho com canvas livre.

Qualquer nota ou desenho pode ser vinculada a um cartão, deixada pública ou compartilhada com pessoas específicas, com nível de ver ou editar.

**Cronômetro e tempo**

Cada pessoa liga o cronômetro num cartão (ou numa etapa dele) e o tempo corre no servidor — fechar a aba não perde nada, e só um cronômetro roda por vez. No cartão, o tempo aparece somado por tarefa, com o histórico de cada período (início e fim) e a opção de mover um registro para outra etapa depois. Com o cronômetro ligado dá para escrever uma observação curta (até 200 caracteres) sobre o que se está fazendo, no card ou pela pílula do cronômetro no canto da tela, que também serve para atividades. Cada período guarda a sua observação, que aparece no histórico e pode ser trocada depois pelo dono. A cada 4 horas seguidas sem confirmação, a tela pergunta "Ainda está aí?" com uma contagem de 60 segundos; sem resposta, o servidor desliga o cronômetro no fim do prazo (mesmo com a aba fechada) e avisa a pessoa no sininho e por e-mail.

**Cronograma e atividades fora de cartão**

Cronograma mostra os cartões na linha do tempo pelos prazos, uma linha por responsável.

Também registra atividades que não são de nenhum cartão — saída de campo, reunião, treinamento: dá pra começar o cronômetro nela, lançar depois um período já feito ou agendar para o futuro. Elas aparecem numa faixa roxa na linha da pessoa (tracejada enquanto só agendada) e o tempo soma na Gestão e nos Relatórios. Só quem criou mexe na atividade.

**Relatórios**

Cada pessoa escreve o relatório de cada dia (salva sozinho; se o salvamento falhar, aparece o aviso "Não salvou", o texto fica guardado na aba do navegador e o envio só sai depois de salvar) com, ao lado, o que fez naquele dia: tempo por cartão, etapa e atividade, mais as ações registradas (etapas concluídas, cartões criados, mudanças de coluna, comentários). Cada etapa trabalhada no dia traz a observação da própria etapa e as observações escritas no cronômetro, com a hora. Um botão cola esse resumo no texto, com as observações junto (a da etapa vai cortada em 300 caracteres). Cartão que está numa coluna que a pessoa não vê aparece como "Card em coluna restrita", só com o tempo.

Modelos de relatório guardam um texto pronto com campos que se preenchem sozinhos (`{data}`, `{dia_da_semana}`, `{nome}`, `{tempo_total}`, `{resumo}`).

O relatório vai para um ou mais gestores (quem acessa a Gestão): na hora, agendado para uma data e hora, ou automaticamente nos dias e horário escolhidos (com a opção de mandar o resumo gerado quando nada foi escrito; cada gestor recebe o seu, sem o título dos cartões que ele não vê). Ligar o envio automático, ou mudar a hora, depois do horário daquele dia faz o primeiro envio sair no dia seguinte, e trocar a hora depois de já ter enviado não manda de novo no mesmo dia. O gestor recebe na aba Recebidos e, se tiver e-mail, também por e-mail; cada relatório tem uma conversa entre quem escreveu e o gestor, com aviso de lido e de resposta nova.

Na aba Recebidos, o gestor pode filtrar os relatórios por pessoa, por período (hoje, últimos 7 ou 30 dias, este mês ou duas datas escolhidas), por texto (no conteúdo e no nome de quem escreveu) e por situação (não lidos ou com resposta nova). A lista mostra os 200 relatórios mais recentes que batem com os filtros.

**Gestão**

Para quem tem a permissão: horas da equipe no período, quem está trabalhando agora, andamento dos cartões e a ficha de cada pessoa (horas por dia, por cartão e atividade, registros e cartões sob responsabilidade).

Dashboard traz total de cartões, distribuição por coluna e por prioridade, atrasados, carga por responsável, tempo médio de conclusão e um resumo das sugestões por status e por quem decidiu.

**Integração com GitHub**

Cada cartão pode apontar para um repositório ou para um pull request (no menu "..." ao lado do campo GitHub, dentro do cartão). Além disso, o pull request que cita o código do cartão no título ou no nome do branch (por exemplo `feature/PRI-42-envio`) se liga ao cartão sozinho, em até 5 minutos, e um cartão pode ter vários assim. Se o código foi citado por engano, o X ao lado do pull request, dentro do cartão, tira ele dali, e ele não volta a se ligar sozinho.

- **Pull request:** o cartão mostra a situação (aberto, rascunho, com conflito, mergeado ou fechado), quem abriu e de qual branch para qual, a revisão (quem aprovou, quem pediu alteração e quem ainda não respondeu), o CI do último commit job a job (o que falhou aparece primeiro, com link para o log) e os commits.
- **No quadro**, o ícone do GitHub no cartão ganha a cor da situação do pull request: vermelho quando alguém precisa agir (CI falhou, alteração pedida ou conflito), amarelo quando está esperando (rascunho, CI rodando ou revisão pedida e não respondida), verde quando não há pendência, roxo quando foi mergeado e cinza quando foi fechado sem merge. Passando o mouse aparece o motivo. Com vários pull requests, o ícone fica com a cor do que mais precisa de atenção, mostra quantos são e a dica traz uma linha para cada um. Os filtros do quadro ganharam "CI falhando" e "PR esperando revisão".
- **Repositório:** os últimos 20 commits do branch padrão.
- **Atividade:** a seção GitHub do cartão lista o que aconteceu nos pull requests dele (ligado pelo código, CI que falhou ou voltou a passar, aprovação, pedido de alteração ou de revisão, merge), mais novo primeiro.
- **Avisos:** CI falhou, aprovado, alteração pedida e mergeado viram aviso no sininho (e no e-mail, para quem tem) de quem é responsável ou segue o cartão; cada pessoa muda isso em Minha conta, no grupo GitHub. "Pediram sua revisão" vai só para a pessoa chamada, achada pelo usuário do GitHub que ela informa em Minha conta (com ele, ela também não recebe aviso do que ela mesma fez no GitHub). Cada usuário do GitHub só pode estar em uma conta do Kyndo. Os avisos chegam em até 5 minutos.

O servidor atualiza sozinho os pull requests abertos a cada 5 minutos (e procura os que citam algum código), e abrir o cartão busca na hora (abrir de novo em menos de 90 segundos mostra o que já foi buscado). Mergeado ou fechado, o pull request não é mais consultado. Se o GitHub atingir o limite de uso da API, o Kyndo espera antes de consultar de novo e o cartão mostra o último resultado, com um aviso.

Precisa do GitHub App do Kyndo instalado na organização (ver "Integração com GitHub" na configuração do backend). Ainda funciona com um `GITHUB_TOKEN` no lugar do App, mas sem o CI e sem a ligação pelo código: a Checks API do GitHub, onde o Actions reporta, só é lida por GitHub App, e só o App sabe quais repositórios procurar.

**E-mail**

Com uma conta de e-mail configurada no `.env` (Gmail/Google Workspace ou qualquer SMTP), o Kyndo manda:

- o link de "Esqueci a senha" (vale 1 hora, uma vez só) — sem e-mail cadastrado, o pedido vai pro administrador;
- avisos de segurança: senha ou e-mail da conta alterados (sempre enviados);
- avisos de cartão: virou responsável, comentário, prioridade, prazo, coluna, cartão concluído, etapa concluída, anexo e cartão novo;
- avisos de sugestão (esperando decisão, aceita ou recusada), de relatório (recebido, resposta na conversa) e de cronômetro esquecido;
- resumos: prazos vencendo (8h), cartões parados há 3 dias sem nenhuma alteração (8h) e resumo semanal da equipe (segunda, 8h, para quem acessa a Gestão).

Para cada aviso a pessoa escolhe o alcance — não receber, só os cartões dela, os dela e os que segue (botão Seguir no cartão) ou todos que enxerga — e se recebe na hora ou num resumo do dia às 18h. Quem tem a permissão de configurar e-mails define cada aviso como opcional, obrigatório (garante no mínimo os cartões da pessoa) ou desligado, na aba E-mails, que também tem um botão de e-mail de teste.

**Log de auditoria**

Toda alteração vira uma entrada: campo alterado, valor antigo, valor novo, quem fez e quando. Etapas, sub-etapas, seções, comentários, anexos, sugestões, fusões e reinícios de tarefa recorrente entram no log.

Quem tem a permissão de recuperar itens desfaz uma alteração pelo próprio log. O desfazer só acontece se ninguém mexeu na mesma coisa depois; se mexeu, nada é tocado e o Kyndo diz quem foi e quando. O próprio desfazer também entra no log e pode ser desfeito.

O que é excluído (cartão, anexo, nota, desenho, usuário, cargo...) fica 30 dias na lixeira antes de sumir de vez. Notas e desenhos são pessoais: não aparecem no log do painel, e quem apagou recupera pela própria lixeira.

O log respeita a restrição de colunas do cargo — quem só enxerga certas colunas não lê o histórico das outras.

**Backup**

Uma vez por dia (a primeira logo que o servidor sobe) o Kyndo guarda em `backend/backups/kyndo-AAAA-MM-DD.zip` uma cópia do banco central e do banco de cada painel. A cópia sai inteira mesmo com gente usando o sistema na hora. Ficam os zips dos últimos 14 dias; os mais antigos são apagados sozinhos.

Os anexos não entram no zip, para não copiar arquivo grande todo dia: vão para `backend/backups/anexos/`, uma pasta que só ganha arquivos (o que é apagado no Kyndo continua lá).

A tela Administração do site tem a aba Backups, com a lista dos zips, o botão de fazer um backup na hora e o de baixar cada zip (vale guardar um de vez em quando fora do computador do servidor).

Para restaurar: pare o Kyndo (`parar.bat`), extraia o zip dentro de `backend/dados/` substituindo os arquivos (e copie `backups/anexos/` para `uploads/`, se perdeu anexos) e suba de novo.

---

## Cargos e permissões

Autenticação e autorização via tokens JWT, com senhas hasheadas via Bcrypt.

O controle de acesso é por cargo, e os cargos são de cada painel: a mesma pessoa pode ser Admin num painel e Usuário em outro. Cada cargo liga ou desliga 22 permissões separadas — gerenciar usuários, gerenciar cargos, ver log de auditoria, gerenciar colunas, reordenar cartões, editar cartão, excluir cartão, clonar e transferir para outros painéis, editar prioridade, editar prazo, gerenciar etapas, concluir etapas, ver etapas (sem nenhuma das três permissões de etapas, as etapas do cartão não aparecem), gerenciar responsáveis, decidir sugestões, ver o tempo da equipe, acessar a Gestão, recuperar itens e desfazer alterações, configurar e-mails, entre outras.

Uma pessoa pode ter mais de um cargo, e as permissões somam.

Além dos cargos, cada pessoa pode ter permissões pessoais, com três posições no estilo do Discord: bloquear só para ela (mesmo que o cargo libere), seguir o cargo (o padrão) ou liberar só para ela (mesmo que o cargo não libere).

Cada pessoa também pode ter um chefe no painel. Quem tem subordinados vê a opção "Só minha equipe" na Gestão, e um gestor pode ser limitado a ver só os próprios subordinados (Gestão, relatórios e tempo).

Um cargo também pode ser restrito a colunas específicas. Nesse caso os cartões das outras colunas simplesmente não existem pra ela — a API responde 404 em vez de 403, pra não dar nem pra descobrir que existem.

Todo painel novo já vem com três cargos: **Superadmin** (protegido, tem tudo; é o cargo da dona do painel), **Admin** e **Usuário** (não tem nenhuma permissão marcada por padrão).

Tela de administração integrada para gestão dos membros do painel e geração de senhas temporárias (pela administração do site, ou no painel Principal para quem só participa dele) — quem entra com senha temporária é obrigado a trocar antes de usar o sistema.

---

## Stack

**Frontend:** React, Tailwind CSS, @hello-pangea/dnd, lucide-react, Vite, Capacitor.

**Backend:** Python, FastAPI, SQLAlchemy, SQLite, Bcrypt, PyJWT, httpx.

---

## Como executar localmente

É necessário ter Node.js e Python 3 instalados no ambiente.

### Configuração do Backend (API)

Clone o repositório e acesse o diretório backend.

Crie e ative o ambiente virtual:

```bash
python -m venv venv
venv\Scripts\activate
```

(Em sistemas baseados em Unix: `source venv/bin/activate`)

Instale as dependências:

```bash
pip install -r requirements.txt
```

Crie um arquivo `.env` dentro de `backend/`:

```
SECRET_KEY=uma_chave_longa_e_aleatoria_sua
SUPERADMIN_PASSWORD=a_senha_do_admin
GITHUB_APP_ID=opcional_so_pra_integracao_com_github
```

O `SECRET_KEY` é o que assina os tokens de login (pelo menos 32 caracteres). Se faltar, o servidor gera uma chave aleatória e guarda em `backend/.secret_key` (fora do git). `SUPERADMIN_PASSWORD` é a senha do `admin`.

**Integração com GitHub (opcional).** O Kyndo lê os repositórios por um GitHub App da organização, só com permissão de leitura:

1. Na organização, no GitHub: Settings → Developer settings → GitHub Apps → New GitHub App.
2. Nome (por exemplo "Kyndo"), e em Homepage URL o endereço do Kyndo. Em Webhook, desmarque "Active".
3. Em Repository permissions, só estas quatro como **Read-only**: Checks, Contents, Metadata (o GitHub marca sozinho) e Pull requests. Todas as outras ficam em "No access", assim como Organization permissions e Account permissions, e em "Subscribe to events" não marque nada.
4. Em "Where can this GitHub App be installed?", escolha "Only on this account" e crie o App.
5. Anote o **App ID** que aparece no topo. Em "Private keys", gere uma chave: baixa um arquivo `.pem`. Salve como `backend/github-app.pem` (fica fora do git).
6. Em "Install App", instale na organização e escolha os repositórios que o Kyndo pode ler.
7. No `.env`, ponha `GITHUB_APP_ID=<o App ID>` e reinicie o servidor.

Se o `.pem` ficar em outro lugar, informe com `GITHUB_APP_CHAVE=C:\caminho\da\chave.pem`. `KYNDO_GITHUB_INTERVALO` muda de quantos em quantos segundos as PRs abertas são atualizadas (padrão 300, mínimo 60). Sem o App, um `GITHUB_TOKEN` (token *fine-grained* só de leitura, só nos repositórios necessários) também serve, mas não mostra o CI nem liga os pull requests pelo código do cartão. Com o App configurado, o `GITHUB_TOKEN` não é usado.

A documentação automática da API (`/docs`) fica desligada; pra desenvolver, ponha `KYNDO_DOCS=1` no `.env`.

Pra ligar o envio de e-mail, acrescente no mesmo `.env`:

```
SMTP_USER=kyndo@suaempresa.com.br
SMTP_PASSWORD=senha_de_app_de_16_letras
KYNDO_URL=http://ip-ou-endereco-do-kyndo:5176
# opcionais: SMTP_HOST (padrão smtp.gmail.com), SMTP_PORT (587), SMTP_FROM, SMTP_FROM_NAME (Kyndo)
```

No Gmail/Google Workspace, `SMTP_PASSWORD` é uma **senha de app** (Conta Google → Segurança → Verificação em duas etapas ligada → Senhas de app), não a senha normal da conta. `KYNDO_URL` é o endereço que abre o Kyndo — é pra onde apontam os links dos e-mails. Sem `SMTP_USER`/`SMTP_PASSWORD` nada é enviado e o sistema funciona como antes.

Inicie o servidor:

```bash
python -m uvicorn main:app --host 0.0.0.0 --port 8095
```

Nota: os bancos de dados (SQLite) são criados sozinhos na primeira execução, dentro de `backend/dados/`: o `kyndo.db` é o banco central (contas, painéis, notas, desenhos e sininho) e cada painel tem o seu em `dados/paineis/<id>.db`. Quem vem da 2.0 não precisa fazer nada: na primeira subida, o `demandas.db` antigo vira o painel Principal (e o arquivo antigo fica intacto, como cópia de segurança). As migrations rodam sozinhas na inicialização, então atualizar o código não exige mexer no banco.

O backup diário vai para `backend/backups/`. Para guardar em outro disco ou numa pasta de rede, ponha no `.env` `KYNDO_BACKUP=D:\caminho\da\pasta`; `KYNDO_BACKUP_DIAS=30` muda quantos dias de zip ficam (padrão 14) e `KYNDO_BACKUP_DIARIO=0` desliga o backup automático.

### Configuração do Frontend

Em um novo terminal, acesse o diretório frontend.

Instale as dependências do projeto:

```bash
npm install
```

Inicie o servidor de desenvolvimento:

```bash
npm run dev
```

O frontend sobe na porta 5176 e descobre o endereço da API sozinho a partir do host que você acessou, então abrir pelo IP da máquina na rede já funciona sem editar nada.

Ao atualizar o código (por exemplo com `git pull`), rode `npm install` de novo nesta pasta antes de reiniciar: o `iniciar.bat` só instala as dependências quando a pasta `node_modules` não existe, e versões novas podem trazer bibliotecas atualizadas (a v3.3.1 atualiza o Vite por causa de uma falha de segurança).

### Atalho pra subir tudo de uma vez

Na raiz do projeto tem o `iniciar.bat`, que sobe backend e frontend em segundo plano (sem janela de terminal) e já abre o navegador. Pode fechar a janela que os servidores continuam rodando. Pra encerrar de verdade, use o `parar.bat`.

### Acesso Inicial

A rotina de inicialização do backend cria a conta `admin` caso o banco esteja vazio, com a senha do `SUPERADMIN_PASSWORD` do `.env`. Ela é a administração do site (a única que cria contas novas) e, numa instalação nova, já começa com o painel Principal. Sem essa variável, o `admin` entra com a senha `admin`, mas marcada como temporária: a tela obriga a trocar no primeiro login.

**Esqueceu a senha do admin (ou de qualquer pessoa)?** No computador do servidor:

```
cd backend
venv\Scripts\python redefinir_senha.py admin
```

O script pede a nova senha duas vezes, sem mostrar na tela. Ele só roda na máquina do servidor, então não abre nenhuma brecha pela internet. Com e-mail configurado, o "Esqueci a senha" da tela de login também funciona para o admin, se ele tiver e-mail cadastrado.

Regras de acesso:
- entra-se com o nome de usuário ou com o e-mail cadastrado;
- senha com pelo menos 8 caracteres;
- o login vale 12 horas, e o "Sair" encerra a sessão no servidor e limpa a tela (a página é recarregada);
- depois de 10 senhas erradas em 15 minutos vindas do mesmo lugar (IP), esse lugar fica 15 minutos sem poder tentar aquele usuário, e o dono continua entrando de outro; com 30 erros vindos de lugares diferentes, o usuário trava para todo lugar de onde ainda não tinha entrado, menos a rede interna da empresa;
- errar a senha atual ao trocar a senha, trocar o e-mail ou passar a posse de um painel conta como senha errada do login, com a mesma trava;
- quem está com senha temporária só consegue trocar a própria senha;
- nomes de usuário não se repetem, nem com outras maiúsculas ("Admin" não passa se existe "admin"), e o nome de alguém que está na lixeira de qualquer painel fica reservado;
- usuário sem nenhum cargo não vê nenhuma coluna.

---

## Testes

O backend tem uma suíte de testes cobrindo autenticação, permissões, visibilidade de colunas, painéis, auditoria e desfazer, sugestões, anexos, recorrência, etapas e seções, fusão e transferência de cartões, tempo, relatórios, e-mails e as regressões dos bugs já corrigidos. Os testes usam uma pasta de dados temporária: nunca tocam nos bancos de verdade nem mandam e-mail.

```bash
cd backend
venv\Scripts\python -m pytest
```

---

## Build para Android

Para gerar o aplicativo e rodar no emulador ou dispositivo físico:

```bash
cd frontend
npm run build
npx cap sync android
npx cap run android
```

Importante: no navegador a API é descoberta sozinha, mas no build nativo não — o app não é servido pelo servidor, então o `window.location.hostname` não aponta pra lugar nenhum útil. Antes de gerar o build, troque a constante `API` no arquivo `frontend/src/api.js` pelo IPv4 da máquina que roda o backend. Apenas usar localhost não funcionará fora do ambiente de desenvolvimento da própria máquina.

---

ps: primeiramente eu tentei utilizar o androidStudio pra rodar o teste do aplicativo atraves do dispositivo virtual que o software disponibiliza
alem de eu nao conseguir fazer rodar por conta do consumo absurdo de RAM que isso requeria do meu pc, eu nao consegui estabelecer a conexão do
banco de dados com o aplicativo de jeito nenhum.
