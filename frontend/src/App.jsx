// Raiz do app: login/sessão, sincronização com o servidor, histórico do
// navegador, troca de telas (menu lateral) e o Quadro kanban com as colunas
// e cards (arrastar, filtrar, ordenar, abrir o card).

import React, { useState, useEffect, useRef } from 'react';
import { DragDropContext, Droppable, Draggable } from '@hello-pangea/dnd';
import { Plus, MoreHorizontal, Lock, Unlock, Calendar, RefreshCw, Maximize2, Minimize2, MessageSquare, Search, Menu } from 'lucide-react';

import { API, CHAVE_TOKEN, CHAVE_USUARIO, abrirPainel, authFetch, encerrarSessao, escolherPainel, guardarSessao, lerPainel } from './api.js';
import { APP_VERSION, PRIORIDADES_BADGE, PRIORIDADE_CARD_STYLE, formatarData, hasPermission, userColor, GitHubIcon, TELAS, TELA_CONFIG, TELA_SITE, ehLinkGithub, GITHUB_SINAL_COR } from './constants.jsx';

import LoginScreen from './components/LoginScreen.jsx';
import ChangePasswordScreen from './components/ChangePasswordScreen.jsx';
import AdminPanel from './components/AdminPanel.jsx';
import AdminSite from './components/AdminSite.jsx';
import ListActionsMenu from './components/ListActionsMenu.jsx';
import CardPage from './components/CardPage.jsx';
import CronometroFlutuante from './components/CronometroFlutuante.jsx';
import AindaEstaAi from './components/AindaEstaAi.jsx';
import { buscarCronometroAtual, pararCronometro } from './cronometro.js';
import { FILTRO_VAZIO, compararCards, passaNoFiltro, pessoasDoCard } from './filtrosQuadro.js';
import { gravarPreferencia, lerPreferencia, usePreferencia } from './preferencias.js';
import FiltrosQuadro from './components/FiltrosQuadro.jsx';
import Sininho from './components/Sininho.jsx';
import { AvisoNovidade, NovidadesTela } from './components/Novidades.jsx';
import { NOVIDADES } from './novidades.js';
import CronogramaView from './components/CronogramaView.jsx';
import NotasView from './components/NotasView.jsx';
import DesenhoView from './components/DesenhoView.jsx';
import DashboardView from './components/DashboardView.jsx';
import GestaoView from './components/GestaoView.jsx';
import RelatoriosView from './components/RelatoriosView.jsx';
import Sidebar from './components/Sidebar.jsx';
import TrilhoPaineis from './components/TrilhoPaineis.jsx';
import SemPainel from './components/SemPainel.jsx';
import SearchModal from './components/SearchModal.jsx';


export default function App() {
  // ============================================================ estado
  const [user, setUser]           = useState(null);  // quem está logado (com permissões)
  const [allUsers, setAllUsers]   = useState([]);
  const [currentScreen, setCurrentScreen] = useState('login');  // 'login' | 'change_password' | 'board'
  // Filtro e ordenação do quadro ficam no navegador, por pessoa.
  const [filtroSalvo, setFiltro]        = usePreferencia(`kyndo_filtro_quadro:${user?.nome || ''}`, FILTRO_VAZIO);
  const [ordenacao, setOrdenacaoSalva]  = usePreferencia(`kyndo_ordenacao_quadro:${user?.nome || ''}`, 'prioridade_desc');
  const filtro = { ...FILTRO_VAZIO, ...filtroSalvo };
  const [cols, setCols]   = useState([]);  // colunas do quadro
  const [cards, setCards] = useState({});  // cards por id
  const [modal, setModal] = useState(null);  // card aberto: { card, status } (card sem id = novo)
  const [cronometro, setCronometro] = useState(null);  // o cronômetro em andamento de quem está logado
  const [activeMenu, setActiveMenu]     = useState(null);  // coluna com o menu "..." aberto
  const [pedidosSenha, setPedidosSenha] = useState(0);  // "esqueci a senha" esperando quem pode atender
  const [relatoriosNaoLidos, setRelatoriosNaoLidos] = useState(0);  // relatórios recebidos e respostas novas
  const [avisosNovos, setAvisosNovos] = useState(0);  // número vermelho do sininho (avisos ainda não vistos)
  // Novidades das versões: a última que a pessoa já abriu (sininho, pop-up ou
  // tela cheia), a última cujo pop-up ela fechou no X e a versão aberta na
  // tela cheia (null = fechada). Ficam no navegador, por pessoa.
  const [novidadeVista, setNovidadeVista] = usePreferencia(`kyndo_novidades_vistas:${user?.nome || ''}`, '');
  const [avisoNovidadeFechado, setAvisoNovidadeFechado] = usePreferencia(`kyndo_novidades_aviso:${user?.nome || ''}`, '');
  const [novidadesAbertas, setNovidadesAbertas] = useState(null);
  // Painéis (3.0): a lista da pessoa, o aberto (id, nome, cor, se sou Superadmin
  // dele) e quantos avisos não lidos cada um tem (bolinha na barra da esquerda).
  const [paineis, setPaineis] = useState(null);  // null = ainda não carregou
  const [painel, setPainel] = useState(null);
  const [naoLidosPorPainel, setNaoLidosPorPainel] = useState({});
  // Link de relatório vindo de e-mail: ?relatorio_de=<pessoa>&dia=<data> (gestor) ou ?meu_relatorio=<data>.
  const [relatorioDoLink, setRelatorioDoLink] = useState(() => {
    const q = new URLSearchParams(window.location.search);
    if (q.get('relatorio_de') && q.get('dia')) return { tipo: 'recebido', autor_id: q.get('relatorio_de'), data: q.get('dia') };
    if (q.get('meu_relatorio')) return { tipo: 'meu', data: q.get('meu_relatorio') };
    return null;
  });
  const [isSyncing, setIsSyncing]       = useState(false);  // gira o ícone de sync
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [menuRecolhido, setMenuRecolhido] = useState(() => lerPreferencia('kyndo_menu_recolhido', false) === true);  // menu lateral estreito
  const [menuAberto, setMenuAberto] = useState(false);  // gaveta do menu no celular
  const [rolagem, setRolagem] = useState({ esq: false, dir: false });  // há colunas escondidas de cada lado?
  const [activeView, setActiveView] = useState('board');  // tela do menu (TELAS)
  const [colOrder, setColOrder] = useState({});   // ordem manual dos cards por coluna, depois de um arrasto
  // Trocar a ordenação vale pra todas as colunas, inclusive as que tinham
  // ordem manual de um arrasto nesta tela.
  const setOrdenacao = (val) => { setOrdenacaoSalva(val); setColOrder({}); };
  const [showSearch, setShowSearch] = useState(false);  // busca (Ctrl+K)
  const [pendingOpenItem, setPendingOpenItem] = useState(null); // nota/desenho a abrir na outra tela: { type: 'nota'|'desenho', id }
  const boardRef = useRef(null);  // a div que rola o quadro na horizontal
  const colTitleTimers = useRef({});  // debounce do salvar título de coluna
  const isDragging = useRef(false);  // arrastando card: o sync espera
  const syncBlockedUntil = useRef(0);  // pausa o sync logo após mexer, pra não voltar o estado antigo
  const cardsRef = useRef({});  // cópia dos cards pra quem roda fora do render (popstate)

  // ============================================================ efeitos: card visto, histórico, atalhos, rolagem
  // Ao abrir um card, marca como visto (some o selo de "alterado" só pra esta
  // pessoa) e lê os avisos do sininho sobre ele — por qualquer caminho que abriu.
  useEffect(() => {
    const id = modal?.card?.id;
    if (!id) return;
    authFetch(`${API}/cards/${id}/seen`, { method: 'POST' });
    authFetch(`${API}/notificacoes/lidas`, { method: 'POST', body: JSON.stringify({ card_id: id }) })
      .then(r => (r.ok ? r.json() : null)).then(d => { if (d) setAvisosNovos(d.novas); }).catch(() => {});
    setCards(prev => prev[id] ? { ...prev, [id]: { ...prev[id], nao_visto: false, alteracoes_nao_vistas: 0 } } : prev);
  }, [modal?.card?.id]);

  // Faz o voltar/avançar do navegador trocar de tela (Quadro/Cronograma/Notas/
  // Desenho) e abrir/fechar card, em vez de sair do site — por padrão nada disso
  // entra no histórico e o "voltar" sai pra página de antes. isPopStateNav evita
  // que a restauração vinda do popstate gere outro pushState.
  const isPopStateNav = useRef(false);
  // Card com alteração não salva deixa aqui uma função que pergunta antes de
  // sair; estadoHistorico é a entrada do histórico que está na tela agora.
  const guardaSaidaCard = useRef(null);
  const estadoHistorico = useRef(null);
  useEffect(() => {
    if (currentScreen !== 'board') return;
    estadoHistorico.current = { view: activeView, cardId: null };
    history.replaceState(estadoHistorico.current, '');
    const onPopState = (e) => {
      const state = e.state || {};
      const aplicar = () => {
        setActiveView(state.view || 'board');
        const card = state.cardId ? cardsRef.current[state.cardId] : null;
        setModal(card ? { card, status: card.status } : null);
      };
      if (guardaSaidaCard.current) {
        // O navegador já saiu da entrada do card: devolve ela e deixa o card
        // perguntar. Se a pessoa confirmar, a troca entra como navegação nova.
        history.pushState(estadoHistorico.current, '');
        guardaSaidaCard.current(aplicar);
        return;
      }
      isPopStateNav.current = true;
      aplicar();
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, [currentScreen]);

  // Trocou de tela ou abriu/fechou card: nova entrada no histórico.
  const modalNavKey = modal ? (modal.card?.id ?? 'new') : null;
  useEffect(() => {
    if (currentScreen !== 'board') return;
    estadoHistorico.current = { view: activeView, cardId: modal?.card?.id ?? null };
    if (isPopStateNav.current) { isPopStateNav.current = false; return; }
    history.pushState(estadoHistorico.current, '');
  }, [activeView, modalNavKey, currentScreen]);

  // Ctrl+K / Cmd+K abre a busca
  useEffect(() => {
    const handler = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'k') { e.preventDefault(); setShowSearch(s => !s); }
    };
    document.addEventListener('keydown', handler);
    return () => document.removeEventListener('keydown', handler);
  }, []);

  // Rodinha do mouse rola o quadro na horizontal
  useEffect(() => {
    const el = boardRef.current;
    if (!el) return;
    const handler = (e) => { if (e.deltaY !== 0) { e.preventDefault(); el.scrollLeft += e.deltaY; } };
    el.addEventListener('wheel', handler, { passive: false });
    return () => el.removeEventListener('wheel', handler);
  }, []);

  // Arrastar o quadro pro lado segurando o mouse num espaço vazio (fundo, vão
  // entre colunas, parte vazia da coluna). Card, cabeçalho de coluna e
  // controles continuam com o clique e o arrasto deles.
  useEffect(() => {
    const el = boardRef.current;
    if (!el) return undefined;
    const NAO_ARRASTA = 'button, a, input, textarea, select, label, [role="menu"], [data-rfd-drag-handle-draggable-id]';
    let inicio = null;
    const descer = (e) => {
      if (e.button !== 0 || el.scrollWidth <= el.clientWidth) return;
      const t = e.target;
      if (t.closest(NAO_ARRASTA)) return;
      if (e.offsetX > t.clientWidth || e.offsetY > t.clientHeight) return;  // clique na barra de rolagem
      inicio = { x: e.clientX, scroll: el.scrollLeft, moveu: false };
      e.preventDefault();  // não seleciona texto pelo caminho
    };
    const mover = (e) => {
      if (!inicio) return;
      const dx = e.clientX - inicio.x;
      if (!inicio.moveu && Math.abs(dx) < 4) return;
      inicio.moveu = true;
      document.body.style.cursor = 'grabbing';
      el.scrollLeft = inicio.scroll - dx;
    };
    const soltar = () => {
      if (!inicio) return;
      if (inicio.moveu) {
        // O clique que vem junto com o soltar não pode abrir o que estiver embaixo.
        const engolir = (ev) => { ev.stopPropagation(); ev.preventDefault(); };
        window.addEventListener('click', engolir, { capture: true, once: true });
        setTimeout(() => window.removeEventListener('click', engolir, { capture: true }), 0);
      }
      inicio = null;
      document.body.style.cursor = '';
    };
    el.addEventListener('mousedown', descer);
    window.addEventListener('mousemove', mover);
    window.addEventListener('mouseup', soltar);
    return () => {
      el.removeEventListener('mousedown', descer);
      window.removeEventListener('mousemove', mover);
      window.removeEventListener('mouseup', soltar);
    };
  }, [user, currentScreen]);

  // A borda do quadro escurece do lado em que há colunas escondidas. O
  // ResizeObserver acompanha a janela, o menu recolhendo e colunas novas.
  useEffect(() => {
    const el = boardRef.current;
    if (!el) return;
    const medir = () => setRolagem({
      esq: el.scrollLeft > 4,
      dir: el.scrollLeft + el.clientWidth < el.scrollWidth - 4,
    });
    const ro = new ResizeObserver(medir);
    ro.observe(el);
    if (el.firstElementChild) ro.observe(el.firstElementChild);
    el.addEventListener('scroll', medir, { passive: true });
    return () => { ro.disconnect(); el.removeEventListener('scroll', medir); };
  }, [user, currentScreen]);

  // ============================================================ sessão e sincronização
  // Escolhe o painel a abrir: o do link (?painel=), o da última vez, ou o primeiro.
  const definirPaineis = (lista) => {
    const ids = lista.map(p => p.id);
    const doLink = new URLSearchParams(window.location.search).get('painel');
    const id = [doLink, lerPainel()].find(x => x && ids.includes(x)) || ids[0] || '';
    escolherPainel(id);
    setPaineis(lista);
  };
  const carregarPaineis = async () => {
    const res = await authFetch(`${API}/paineis`);
    if (res.ok) definirPaineis(await res.json());
  };
  // painel novo: entra nele
  const aoCriarPainel = (p) => abrirPainel(p.id);

  // Ao carregar a página, retoma a sessão salva (ou manda pro login)
  useEffect(() => {
    // Link de "criar nova senha" do e-mail: vai pro login, que mostra o formulário.
    if (new URLSearchParams(window.location.search).has('redefinir')) { handleLogout(); return; }
    const savedUser = sessionStorage.getItem(CHAVE_USUARIO);
    const token     = sessionStorage.getItem(CHAVE_TOKEN);
    if (savedUser && token) { setUser(JSON.parse(savedUser)); setCurrentScreen('board'); carregarPaineis(); }
    else handleLogout();
  }, []);

  // recarrega só a lista de usuários
  const fetchUsers = async () => {
    const res = await authFetch(`${API}/users`);
    if (res.ok) setAllUsers(await res.json());
  };

  // Puxa colunas, cards, usuários, cronômetro e permissões do servidor.
  // Não roda durante arrasto nem logo depois de uma mudança local.
  const sync = async () => {
    if (!user || currentScreen !== 'board' || !paineis?.length || isDragging.current || Date.now() < syncBlockedUntil.current) return;
    setIsSyncing(true);
    try {
      const [cRes, kRes, uRes] = await Promise.all([
        authFetch(`${API}/columns`), authFetch(`${API}/cards`), authFetch(`${API}/users`)
      ]);
      if (cRes.ok && kRes.ok && uRes.ok) {
        const [cData, kData, uData] = await Promise.all([cRes.json(), kRes.json(), uRes.json()]);
        setCols(cData);
        setAllUsers(uData);
        const map = {};
        kData.forEach(k => { map[k.id] = k; });
        cardsRef.current = map;
        setCards(map);
      }
      // O cronômetro pode ter sido ligado/desligado em outra aba ou máquina.
      const atual = await buscarCronometroAtual();
      if (atual !== undefined) setCronometro(atual);
      // Cargo dado ou tirado vale sem sair e entrar: as permissões do login
      // ficariam congeladas na sessão até o próximo login.
      const pRes = await authFetch(`${API}/me/permissions`);
      // Saiu do painel (ou ele foi apagado) enquanto estava aberto: vai pra outro.
      if (pRes.status === 403 || pRes.status === 404) {
        escolherPainel('');
        const lista = await authFetch(`${API}/paineis`).then(r => (r.ok ? r.json() : []));
        abrirPainel(lista[0]?.id || '');
        return;
      }
      if (pRes.ok) {
        const { permissions, nome, pedidos_senha, relatorios_nao_lidos, notificacoes_novas, painel: aberto, nao_lidos_por_painel } = await pRes.json();
        setPainel(aberto || null);
        setNaoLidosPorPainel(nao_lidos_por_painel || {});
        setPedidosSenha(pedidos_senha || 0);
        setAvisosNovos(notificacoes_novas || 0);
        setRelatoriosNaoLidos(relatorios_nao_lidos || 0);
        setUser(u => {
          // O nome também pode mudar: alguém renomeou esta conta.
          // superadminDoPainel: tem o cargo Superadmin NESTE painel (dono, por exemplo)
          const superPainel = !!aberto?.sou_superadmin;
          if (!u || (JSON.stringify(u.permissions || []) === JSON.stringify(permissions) && (!nome || u.nome === nome)
            && u.superadminDoPainel === superPainel)) return u;
          const atualizado = { ...u, permissions, nome: nome || u.nome, superadminDoPainel: superPainel };
          guardarSessao({ usuario: atualizado });
          return atualizado;
        });
      }
    } catch (e) { console.error('sync error', e); }
    finally { setTimeout(() => setIsSyncing(false), 500); }
  };

  useEffect(() => { cardsRef.current = cards; }, [cards]);

  // Link de card vindo de e-mail (?card=id): abre assim que os cards chegam.
  const cardDoLink = useRef(new URLSearchParams(window.location.search).get('card'));
  useEffect(() => {
    const id = cardDoLink.current;
    if (!id || Object.keys(cards).length === 0) return;
    cardDoLink.current = null;
    window.history.replaceState(window.history.state, '', window.location.pathname);
    if (cards[id]) { setActiveView('board'); setModal({ card: cards[id], status: cards[id].status }); }
  }, [cards]);

  // ?tela=relatorios (aviso de outro painel no sininho): abre essa tela
  useEffect(() => {
    const tela = new URLSearchParams(window.location.search).get('tela');
    if (!tela || !user || currentScreen !== 'board') return;
    window.history.replaceState(window.history.state, '', window.location.pathname);
    if (tela === TELA_CONFIG.key || TELAS.some(t => t.key === tela)) setActiveView(tela);
  }, [user, currentScreen]);

  // Link de relatório do e-mail: limpa a URL e vai pra tela de Relatórios
  useEffect(() => {
    if (!relatorioDoLink || !user || currentScreen !== 'board') return;
    window.history.replaceState(window.history.state, '', window.location.pathname);
    setActiveView('relatorios');
  }, [relatorioDoLink, user, currentScreen]);

  // sincroniza ao entrar e depois a cada 10s
  useEffect(() => { if (user && currentScreen === 'board') sync(); }, [user, currentScreen, paineis]);
  useEffect(() => {
    if (!user || currentScreen !== 'board' || !paineis?.length) return;
    const t = setInterval(sync, 10000);
    return () => clearInterval(t);
  }, [user, currentScreen, paineis]);

  // acompanha entrar/sair da tela cheia (inclusive pelo Esc)
  useEffect(() => {
    const handler = () => setIsFullscreen(!!document.fullscreenElement);
    document.addEventListener('fullscreenchange', handler);
    return () => document.removeEventListener('fullscreenchange', handler);
  }, []);

  const toggleFullscreen = () =>
    document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();

  // lembra se o menu lateral está recolhido
  useEffect(() => { gravarPreferencia('kyndo_menu_recolhido', menuRecolhido); }, [menuRecolhido]);

  // ============================================================ login, senha e logout
  // senha temporária obriga a trocar antes de entrar no quadro
  const handleLogin = (loggedUser) => {
    guardarSessao({ token: loggedUser.token });
    definirPaineis(loggedUser.paineis || []);
    if (loggedUser.senha_temporaria) {
      setUser(loggedUser); setCurrentScreen('change_password');
    } else {
      setUser(loggedUser);
      guardarSessao({ usuario: loggedUser });
      setCurrentScreen('board');
    }
  };

  const handlePasswordChanged = () => {
    if (!paineis) carregarPaineis();
    const updated = { ...user, senha_temporaria: false };
    setUser(updated);
    guardarSessao({ usuario: updated });
    setCurrentScreen('board');
  };

  // encerra a sessão (no servidor também) e volta pro login
  const handleLogout = () => {
    setUser(null);
    setCronometro(null);
    setPaineis(null);
    setPainel(null);
    encerrarSessao();
    setCurrentScreen('login');
  };

  // Botão Sair: além de encerrar a sessão, nada do painel pode ficar na
  // memória da aba (em máquina compartilhada, quem entrasse depois via os
  // cards do anterior, até de colunas privadas, até o primeiro sync). Zera o
  // que é do painel na hora e, depois que a tela de login aparece, recarrega
  // a página: isso também descarta sync em andamento, timers (título de
  // coluna) e o estado das telas filhas. Não serve pro handleLogout da carga
  // da página, que recarregaria sem fim.
  const [saindo, setSaindo] = useState(false);
  const sair = () => {
    setCards({}); cardsRef.current = {};
    setCols([]); setAllUsers([]); setColOrder({});
    setModal(null); setActiveMenu(null); setShowSearch(false);
    setActiveView('board'); setPendingOpenItem(null); setRelatorioDoLink(null);
    setPedidosSenha(0); setRelatoriosNaoLidos(0); setAvisosNovos(0); setNaoLidosPorPainel({});
    handleLogout();
    setSaindo(true);
  };
  // Só depois do render: o card aberto já saiu da tela e não segura a saída
  // com o "tem alteração não salva". replace() tira da URL ?card=, ?painel=...
  useEffect(() => { if (saindo) window.location.replace(window.location.pathname); }, [saindo]);

  // ============================================================ salvar card e arrastar
  // Resolve true quando o servidor aceitou e o card fechou; false se não salvou.
  // Antes de mandar, move o card conforme o % das etapas: 100% vai pra coluna
  // de concluído (e prioridade Baixa); começou, vai pra coluna de andamento.
  const handleSaveCard = (d) => {
    let finalStatus   = modal.status;
    let finalPriority = d.prioridade;
    const cl  = d.checklist || [];
    const pct = cl.length > 0 ? Math.round(cl.reduce((acc, item) => {
      const subs = item.subetapas || [];
      return acc + (subs.length === 0 ? (item.concluido ? 1 : 0) : subs.filter(s => s.concluido).length / subs.length);
    }, 0) / cl.length * 100) : 0;
    if (cl.length > 0) {
      if (pct === 100) { const dest = cols.find(c => c.auto_concluido); if (dest) finalStatus = dest.id; }
      else if (pct > 0) {
        const dest    = cols.find(c => c.auto_andamento);
        const current = cols.find(c => c.id === finalStatus);
        if (dest && !current?.auto_concluido && !current?.auto_andamento) finalStatus = dest.id;
      }
    }
    const targetCol = cols.find(c => c.id === finalStatus);
    if (targetCol?.auto_concluido) finalPriority = 'Baixa';

    const method  = d.id ? 'PUT' : 'POST';
    const url     = d.id ? `${API}/cards/${d.id}` : `${API}/cards`;
    const payload = { ...d, status: finalStatus, prioridade: finalPriority };
    return authFetch(url, { method, body: JSON.stringify(payload) }).then(async res => {
      // Fechar o modal sem olhar o status jogava fora tudo que a pessoa
      // digitou quando o servidor recusava (403 ao criar em coluna privada,
      // por exemplo) — e sem nenhuma mensagem. Erro mantém o modal aberto.
      if (!res.ok) {
        const corpo = await res.json().catch(() => ({}));
        alert(corpo.detail || 'Não foi possível salvar. Nada foi perdido — tente de novo.');
        return false;
      }
      if (method === 'PUT')
        setCards(prev => prev[d.id] ? { ...prev, [d.id]: { ...prev[d.id], ...payload } } : prev);
      setModal(null);
      sync();
      return true;
    }).catch(() => { alert('Falha de conexão com o servidor. Nada foi salvo.'); return false; });
  };

  const onDragStart = () => { isDragging.current = true; };

  // Ids dos cards da coluna na ordem em que aparecem (igual ao que é desenhado)
  const getColCardIds = (colId, latestCards) => {
    if (colOrder[colId]) {
      // usa a ordem manual, só com os cards que ainda estão nesta coluna
      return colOrder[colId].filter(id => latestCards[id]?.status === colId);
    }
    return Object.values(latestCards)
      .filter(c => c.status === colId)
      .sort(compararCards(ordenacao))
      .map(c => c.id);
  };

  // O mesmo filtro no quadro desenhado e na tradução de posições do arrasto.
  const contextoFiltro = { usuario: user?.nome, concluidas: new Set(cols.filter(c => c.auto_concluido).map(c => c.id)) };
  const cardVisivel = (c) => passaNoFiltro(c, filtro, contextoFiltro);

  // Soltou um arrasto: reordena colunas, ou move/reordena card (otimista na
  // tela, depois grava no servidor).
  const onDragEnd = (result) => {
    isDragging.current = false;
    syncBlockedUntil.current = Date.now() + 2000; // segura o sync por 2s depois do arrasto
    const { destination, source, draggableId, type } = result;
    if (!destination) return;
    if (type === 'column' && !hasPermission(user, 'gerenciar_colunas')) return;
    if (type === 'card' && !hasPermission(user, 'reordenar_cards')) return;

    // arrastou coluna: regrava a ordem de todas
    if (type === 'column') {
      const newCols = Array.from(cols);
      const [removed] = newCols.splice(source.index, 1);
      newCols.splice(destination.index, 0, removed);
      const updated = newCols.map((c, i) => ({ ...c, ordem: i }));
      setCols(updated);
      updated.forEach(c => authFetch(`${API}/columns/${c.id}`, { method: 'PUT', body: JSON.stringify(c) }));
      return;
    }

    const latestCards = cardsRef.current;
    const card      = latestCards[draggableId];
    // Um sync que resolva no meio do arrasto pode ter tirado o card do mapa;
    // sem isso, o acesso a card.prioridade logo abaixo estoura.
    if (!card) return;
    const sameCol   = source.droppableId === destination.droppableId;
    const targetCol = cols.find(c => c.id === destination.droppableId);
    const finalPriority = (targetCol?.auto_concluido) ? 'Baixa' : card.prioridade;

    // source.index/destination.index são posições na lista RENDERIZADA, que o
    // filtro encurta. Aplicar esses índices direto na lista completa move
    // o card errado — por isso os dois ramos abaixo traduzem via âncora.
    const applyFilter = (id) => {
      const c = latestCards[id];
      return !!c && cardVisivel(c);
    };

    // mesma coluna: só reordena
    if (sameCol) {
      const ids = getColCardIds(source.droppableId, latestCards);
      // Tira o card arrastado e reinsere na frente do card que estava na
      // posição de destino da lista visível (mesma tradução do ramo entre
      // colunas, que já fazia isso certo).
      const semMovido = ids.filter(id => id !== draggableId);
      const visiveisSemMovido = semMovido.filter(applyFilter);
      const anchorId = visiveisSemMovido[destination.index];
      const insertAt = anchorId !== undefined ? semMovido.indexOf(anchorId) : semMovido.length;
      const novaOrdem = [...semMovido];
      novaOrdem.splice(insertAt, 0, draggableId);

      const reordered = novaOrdem.map((id, i) => ({ id, ordem: i }));
      setColOrder(prev => ({ ...prev, [source.droppableId]: novaOrdem }));
      setCards(prev => {
        const next = { ...prev };
        reordered.forEach(({ id, ordem }) => { if (next[id]) next[id] = { ...next[id], ordem }; });
        cardsRef.current = next;
        return next;
      });
      authFetch(`${API}/cards/reorder`, {
        method: 'PUT',
        body: JSON.stringify(reordered),
      });
    } else {
      // outra coluna: muda o status do card e reordena as duas colunas
      const updatedCard = { ...card, status: destination.droppableId, prioridade: finalPriority };

      // Origem limpa: tira "fantasmas" (cards que já saíram) e o próprio card arrastado
      const newSrcIds = (colOrder[source.droppableId] || getColCardIds(source.droppableId, latestCards))
        .filter(id => id !== draggableId && latestCards[id]?.status === source.droppableId);

      // Destino limpo: tira fantasmas (cards que não estão mais nesta coluna)
      const cleanDstIds = (colOrder[destination.droppableId] || getColCardIds(destination.droppableId, latestCards))
        .filter(id => id !== draggableId && latestCards[id]?.status === destination.droppableId);

      // destination.index é posição na lista desenhada (filtrada);
      // traduz pro ponto certo de inserção em cleanDstIds.
      const visibleDstIds = cleanDstIds.filter(applyFilter);
      const anchorId = visibleDstIds[destination.index];
      const insertAt = anchorId !== undefined ? cleanDstIds.indexOf(anchorId) : cleanDstIds.length;
      const newDstIds = [...cleanDstIds];
      newDstIds.splice(insertAt, 0, draggableId);

      setCards(prev => {
        const next = { ...prev, [draggableId]: updatedCard };
        cardsRef.current = next;
        return next;
      });
      setColOrder(prev => ({
        ...prev,
        [source.droppableId]: newSrcIds,
        [destination.droppableId]: newDstIds,
      }));
      // Encadeado, não em paralelo: o PUT do card carrega o `ordem` ANTIGO, e
      // disparar os dois juntos deixava a ordem final na sorte de qual
      // resposta chegasse por último — se o reorder ganhasse a corrida, o card
      // voltava pro lugar de origem no próximo reload.
      const ordensNovas = [
        ...newSrcIds.map((id, i) => ({ id, ordem: i })),
        ...newDstIds.map((id, i) => ({ id, ordem: i })),
      ];
      authFetch(`${API}/cards/${draggableId}`, {
        method: 'PUT',
        body: JSON.stringify(updatedCard),
      }).then(() => authFetch(`${API}/cards/reorder`, {
        method: 'PUT',
        body: JSON.stringify(ordensNovas),
      }));
    }
  };

  // renomear coluna: atualiza na hora e grava 500ms depois da última tecla
  const handleColTitleChange = (col, newTitle) => {
    setCols(prev => prev.map(c => c.id === col.id ? { ...c, titulo: newTitle } : c));
    clearTimeout(colTitleTimers.current[col.id]);
    colTitleTimers.current[col.id] = setTimeout(() => {
      authFetch(`${API}/columns/${col.id}`, { method: 'PUT', body: JSON.stringify({ ...col, titulo: newTitle }) });
    }, 500);
  };

  // ============================================================ telas antes do quadro
  if (!user || currentScreen === 'login') return <LoginScreen onLogin={handleLogin} />;
  if (currentScreen === 'change_password') return <ChangePasswordScreen user={user} onPasswordChanged={handlePasswordChanged} />;
  if (paineis === null) return <div className="h-[100dvh] bg-slate-950"/>;  // carregando os painéis
  if (paineis.length === 0) return <SemPainel user={user} onCriado={aoCriarPainel} onSair={sair}/>;

  // ============================================================ dados derivados pra renderizar
  const canManageColumns = hasPermission(user, 'gerenciar_colunas');
  const canReorderCards = hasPermission(user, 'reordenar_cards');
  const canCreateCardAnywhere = hasPermission(user, 'criar_card_coluna_privada');
  const cardsArray = Object.values(cards);

  // abre nota/desenho vinculado: troca de tela e fecha o card
  const openLinkedItem = (type, id) => {
    setActiveView(type === 'nota' ? 'notas' : 'desenho');
    setPendingOpenItem({ type, id });
    setModal(null);
  };

  // telas do menu que a pessoa pode ver, e a atual (título/ícone do topo)
  const telas = TELAS.filter(t => !t.permissao || hasPermission(user, t.permissao));
  const telaAtual = activeView === TELA_CONFIG.key ? TELA_CONFIG
    : activeView === TELA_SITE.key ? TELA_SITE : (TELAS.find(t => t.key === activeView) || TELAS[0]);
  const IconeTela = telaAtual.icone;
  const selecionarTela = (key) => {
    setActiveView(key);
    setMenuAberto(false);
    if (key === TELA_CONFIG.key) fetchUsers();
  };
  // Novidades: a versão mais nova, se esta pessoa ainda não abriu (bolinha do sininho e pop-up).
  const versaoNova = NOVIDADES.length > 0 && NOVIDADES[0].versao !== novidadeVista ? NOVIDADES[0] : null;
  // abre a tela cheia numa versão; abrir conta como "vi a mais nova" (some o pop-up e a bolinha)
  const abrirNovidades = (versao) => {
    if (NOVIDADES.length > 0) setNovidadeVista(NOVIDADES[0].versao);
    setNovidadesAbertas(versao);
  };
  const fecharNovidades = () => setNovidadesAbertas(null);
  // props do menu lateral (o mesmo no desktop e na gaveta do celular)
  const propsMenu = {
    telas, ativa: activeView, onSelecionar: selecionarTela, user, pedidosSenha, onSair: sair,
    pontos: { relatorios: relatoriosNaoLidos },
    recolhido: menuRecolhido, onAlternarRecolhido: () => setMenuRecolhido(r => !r),
    painel: painel || paineis.find(p => p.id === lerPainel()),
  };
  // barra de painéis (a mesma no computador e na gaveta)
  const trilho = (
    <TrilhoPaineis paineis={paineis} atual={lerPainel()} naoLidos={naoLidosPorPainel}
      onAbrir={(id) => abrirPainel(id)} onCriado={aoCriarPainel}/>
  );


  // abre um card pelo id (menções, cronômetro flutuante...)
  const onNavigateToCard = (cardId) => {
    const card = cardsRef.current[cardId];
    if (card) setModal({ card, status: card.status });
  };

  return (
    <div className="relative h-[100dvh] font-sans overflow-hidden flex">
      {/* fundo + versão no cantinho */}
      <div className="fixed inset-0 bg-gradient-to-br from-slate-950 via-slate-900 to-slate-950 -z-10" />
      <span className="fixed bottom-1.5 right-2 z-[5] text-[11px] text-white/40 font-mono pointer-events-none select-none">{APP_VERSION}</span>

      {/* ===== sobreposições: busca, card aberto, cronômetro flutuante ===== */}
      {showSearch && (
        <SearchModal
          cards={cards}
          cols={cols}
          onSelect={card => setModal({ card, status: card.status })}
          onClose={() => setShowSearch(false)}
        />
      )}

      {modal && (
        <CardPage
          // Sem key, navegar de card pra card (menção @[card:...], Cronograma,
          // Dashboard, busca, botão voltar) reaproveita a mesma instância — e
          // o CardPage semeia todo o estado editável em inicializadores
          // useState, que só rodam na montagem. O título/descrição/checklist do
          // card anterior ficavam no estado e "Salvar Tudo" gravava o conteúdo
          // de um card em cima do outro. A key força a remontagem.
          key={modal.card?.id || 'novo-card'}
          card={modal.card}
          col={cols.find(c => c.id === modal.status)}
          allColumns={cols}
          user={user}
          allUsers={allUsers}
          allCards={cardsArray}
          onClose={() => setModal(null)}
          onSave={handleSaveCard}
          // excluir: erro mostra o motivo e mantém o card aberto
          onDelete={id => authFetch(`${API}/cards/${id}`, { method: 'DELETE' }).then(async res => {
            if (!res.ok) {
              const corpo = await res.json().catch(() => ({}));
              alert(corpo.detail || 'Não foi possível excluir este card.');
              return;
            }
            setModal(null);
            sync();
          }).catch(() => alert('Falha de conexão com o servidor.'))}
          onOpenLinkedItem={openLinkedItem}
          onNavigateToCard={onNavigateToCard}
          // transferido pra outro painel: aqui ele não existe mais
          onTransferido={() => { setModal(null); sync(); }}
          cronometro={cronometro}
          onCronometroChange={setCronometro}
          guardaSaidaRef={guardaSaidaCard}
          onMerged={async ({ destino_id }) => {
            // O card aberto acabou de ser apagado no servidor — fecha antes de
            // recarregar, senão o modal fica preso num card que não existe mais.
            setModal(null);
            syncBlockedUntil.current = 0;
            await sync();
            const destino = cardsRef.current[destino_id];
            if (destino) setModal({ card: destino, status: destino.status });
          }}
        />
      )}

      <CronometroFlutuante
        cronometro={cronometro}
        onCronometroChange={setCronometro}
        onAbrirCard={onNavigateToCard}
        onAbrirAtividade={() => setActiveView('cronograma')}
        onParar={() => pararCronometro().then(() => setCronometro(null)).catch(e => alert(e.message))}
      />
      {/* versão nova que a pessoa ainda não viu nem dispensou: pop-up no canto inferior esquerdo */}
      {versaoNova && avisoNovidadeFechado !== versaoNova.versao && !novidadesAbertas && (
        <AvisoNovidade key={versaoNova.versao} v={versaoNova} subir={!!cronometro}
          onAbrir={() => abrirNovidades(versaoNova.versao)}
          onFechar={() => setAvisoNovidadeFechado(versaoNova.versao)}/>
      )}
      {/* tela cheia com tudo o que mudou em cada versão */}
      {novidadesAbertas && <NovidadesTela versaoInicial={novidadesAbertas} onFechar={fecharNovidades}/>}
      {/* 4h de cronômetro sem confirmar: pergunta se a pessoa ainda está trabalhando */}
      <AindaEstaAi cronometro={cronometro} onAtualizar={setCronometro}/>

      {/* Menu lateral: fixo no computador, gaveta no celular */}
      <aside className="hidden md:flex h-full shrink-0">
        {trilho}
        <Sidebar {...propsMenu}/>
      </aside>
      {menuAberto && (
        <div className="md:hidden fixed inset-0 z-[150] flex">
          <div className="h-full shrink-0 flex">{trilho}<Sidebar {...propsMenu} gaveta onFecharGaveta={() => setMenuAberto(false)}/></div>
          <div className="flex-1 bg-black/60" onClick={() => setMenuAberto(false)}/>
        </div>
      )}

      {/* ===== área principal: cabeçalho + tela ativa ===== */}
      <div className="flex-1 min-w-0 h-full flex flex-col">
      {/* cabeçalho: menu (celular), nome da tela, busca, filtros, atualizar, tela cheia */}
      <header className="h-14 shrink-0 flex items-center gap-2 md:gap-3 px-3 md:px-5 bg-slate-900/80 border-b border-slate-800 backdrop-blur-md relative z-[110]">
        <button onClick={() => setMenuAberto(true)} className="md:hidden p-2 -ml-1 rounded-lg text-slate-300 hover:text-white hover:bg-white/10" title="Menu">
          <Menu size={20} />
        </button>
        <h1 className="flex items-center gap-2 min-w-0 text-base md:text-lg font-black text-white tracking-tight">
          <IconeTela size={18} className="text-emerald-400 shrink-0" />
          <span className="truncate">{telaAtual.label}</span>
        </h1>
        <div className="flex-1" />

        <button onClick={() => setShowSearch(true)} className="flex items-center gap-2 p-2 md:px-3 bg-white/10 hover:bg-white/20 rounded-xl text-white border border-white/10 transition-colors" title="Buscar cards (Ctrl+K)">
          <Search size={16} />
          <span className="hidden lg:inline text-xs text-white/50 font-mono">Ctrl K</span>
        </button>

        {/* Filtros e ordenação — só o Quadro usa */}
        {activeView === 'board' && (() => {
          // cards em colunas visíveis + todas as pessoas que aparecem no filtro
          const noQuadro = Object.values(cards).filter(c => cols.some(col => col.id === c.status));
          const pessoas = [...new Set([...allUsers.map(u => (u.nome || '').trim()), ...noQuadro.flatMap(pessoasDoCard)])]
            .filter(Boolean).sort((a, b) => a.localeCompare(b, 'pt-BR'));
          return (
            <FiltrosQuadro filtro={filtro} onFiltro={setFiltro} ordenacao={ordenacao} onOrdenacao={setOrdenacao}
              user={user} pessoas={pessoas} visiveis={noQuadro.filter(cardVisivel).length} total={noQuadro.length}/>
          );
        })()}

        {/* sininho: avisos da pessoa + novidades das versões */}
        <Sininho novas={avisosNovos} onNovas={setAvisosNovos} painelAtual={lerPainel()} variosPaineis={paineis.length > 1}
          onAbrirCard={onNavigateToCard} onAbrirTela={selecionarTela}
          vista={novidadeVista} onVista={setNovidadeVista} onAbrirNovidades={abrirNovidades}/>

        <button onClick={sync} className="flex items-center justify-center p-2 bg-white/10 hover:bg-white/20 rounded-xl text-white border border-white/10 transition-colors" title="Atualizar">
          <RefreshCw size={16} className={isSyncing ? 'animate-spin' : ''} />
        </button>
        <button onClick={toggleFullscreen} className="hidden md:flex items-center justify-center p-2 bg-white/10 hover:bg-white/20 rounded-xl text-white border border-white/10 transition-colors" title={isFullscreen ? 'Sair da tela cheia' : 'Tela cheia'}>
          {isFullscreen ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
        </button>
      </header>

      <div className="relative flex-1 min-h-0">
      {/* Colunas escondidas: a borda do quadro escurece daquele lado. */}
      {activeView === 'board' && rolagem.esq && (
        <div className="hidden md:block absolute top-0 bottom-0 left-0 w-16 z-[100] pointer-events-none bg-gradient-to-r from-slate-950/80 to-transparent"/>
      )}
      {activeView === 'board' && rolagem.dir && (
        <div className="hidden md:block absolute top-0 bottom-0 right-0 w-16 z-[100] pointer-events-none bg-gradient-to-l from-slate-950/80 to-transparent"/>
      )}

      {/* Outras telas (não-Quadro): cada uma ocupa a área inteira */}
      {activeView === 'config' && (
        <div className="absolute inset-0">
          <AdminPanel user={user} currentUsers={allUsers} refreshUsers={fetchUsers} painel={painel}
            onPainelSalvo={(p) => { setPainel(x => ({ ...x, ...p })); setPaineis(l => l.map(y => (y.id === p.id ? { ...y, ...p } : y))); }}/>
        </div>
      )}
      {activeView === 'site' && user.admin_site && (
        <div className="absolute inset-0">
          <AdminSite/>
        </div>
      )}
      {activeView === 'cronograma' && (
        <div className="absolute inset-0">
          <CronogramaView cards={cards} allUsers={allUsers} setModal={setModal} onCronometroChange={setCronometro} />
        </div>
      )}
      {activeView === 'notas' && (
        <div className="absolute inset-0">
          <NotasView user={user} allUsers={allUsers} cards={cardsArray}
            openItemId={pendingOpenItem?.type === 'nota' ? pendingOpenItem.id : null}
            onOpenItemHandled={() => setPendingOpenItem(null)} />
        </div>
      )}
      {activeView === 'relatorios' && (
        <div className="absolute inset-0">
          <RelatoriosView user={user} onAbrirCard={onNavigateToCard}
            abrir={relatorioDoLink} onAbrirUsado={() => setRelatorioDoLink(null)}
            onLido={() => { syncBlockedUntil.current = 0; sync(); }} />
        </div>
      )}
      {activeView === 'desenho' && (
        <div className="absolute inset-0">
          <DesenhoView user={user} allUsers={allUsers} cards={cardsArray}
            openItemId={pendingOpenItem?.type === 'desenho' ? pendingOpenItem.id : null}
            onOpenItemHandled={() => setPendingOpenItem(null)} />
        </div>
      )}
      {activeView === 'dashboard' && (
        <div className="absolute inset-0">
          <DashboardView cardsById={cards} setModal={setModal} />
        </div>
      )}
      {activeView === 'gestao' && hasPermission(user, 'acessar_gestao') && (
        <div className="absolute inset-0">
          <GestaoView onAbrirCard={onNavigateToCard} allUsers={allUsers} />
        </div>
      )}

      {/* ===== Quadro kanban =====
          Fica sempre montado, só invisível nas outras telas (os efeitos de
          rolagem/arrasto presos no boardRef contam com ele existir). */}
      <div
        ref={boardRef}
        className={`h-full overflow-y-auto overflow-x-hidden md:overflow-x-auto md:overflow-y-hidden p-3 md:p-6 custom-scrollbar ${rolagem.esq || rolagem.dir ? 'md:cursor-grab' : ''} ${activeView !== 'board' ? 'invisible pointer-events-none absolute' : ''}`}
      >
        <DragDropContext onDragStart={onDragStart} onDragEnd={onDragEnd}>
          <div className="relative min-h-full md:h-full w-full md:w-max md:min-w-full">
            {/* colunas (arrastáveis por quem gerencia colunas) */}
            <Droppable droppableId="board" direction="horizontal" type="column">
              {(provided) => (
                <div {...provided.droppableProps} ref={provided.innerRef} className="flex flex-col md:flex-row gap-4 items-start w-full md:h-full">
                  {cols.map((col, index) => (
                    <Draggable key={col.id} draggableId={col.id} index={index} isDragDisabled={!canManageColumns}>
                      {(p, snapshot) => (
                        <div ref={p.innerRef} {...p.draggableProps}
                          className={`w-full md:w-[220px] md:flex-[1_0_220px] flex flex-col rounded-2xl shadow-xl border border-t-[6px] border-slate-800 min-h-[120px] max-h-[calc(100dvh-4rem)] md:max-h-full transition-transform ${snapshot.isDragging ? 'rotate-[2deg] scale-105 z-50 ring-2 ring-emerald-400' : ''}`}
                          style={{ ...p.draggableProps.style, borderTopColor: col.cor, background: `linear-gradient(180deg, ${col.cor}2e 0%, #0f172a 60%)` }}>

                          {/* cabeçalho da coluna: cadeado (pública/privada), título editável e menu "..." */}
                          <div {...p.dragHandleProps} className="p-3 pl-4 flex items-center justify-between gap-2 relative shrink-0">
                            <div className="flex items-center gap-2 flex-1 min-w-0">
                              {col.publica ? <Unlock size={12} className="text-emerald-500 shrink-0" /> : <Lock size={12} className="text-slate-500 shrink-0" />}
                              <input
                                disabled={!canManageColumns}
                                value={col.titulo}
                                title={col.titulo}
                                onChange={e => handleColTitleChange(col, e.target.value)}
                                className="bg-transparent font-bold text-slate-100 text-sm w-full min-w-0 outline-none uppercase tracking-widest text-ellipsis disabled:opacity-100"
                              />
                            </div>
                            {canManageColumns && (
                              <button onClick={() => setActiveMenu(activeMenu === col.id ? null : col.id)} className="p-1 text-slate-400 hover:bg-white/5 hover:text-slate-200 rounded transition-colors">
                                <MoreHorizontal size={18} />
                              </button>
                            )}
                            {activeMenu === col.id && (
                              <ListActionsMenu
                                col={col} user={user}
                                onClose={() => setActiveMenu(null)}
                                onAddCard={() => setModal({ status: col.id })}
                                onArchiveList={() => authFetch(`${API}/columns/${col.id}`, { method: 'PUT', body: JSON.stringify({ ...col, arquivado: true }) }).then(sync)}
                                onUpdateCol={data => authFetch(`${API}/columns/${col.id}`, { method: 'PUT', body: JSON.stringify(data) }).then(sync)}
                              />
                            )}
                          </div>

                          {/* cards da coluna: ordem manual ou ordenação, depois o filtro */}
                          <Droppable droppableId={col.id} type="card">
                            {(dp, dpSnap) => (
                              <div {...dp.droppableProps} ref={dp.innerRef} className="px-2 pb-2 flex-grow overflow-y-auto space-y-2 custom-scrollbar min-h-[50px]">
                                {(() => {
                                    // usa a ordem manual (colOrder) se tiver; senão, a ordenação escolhida
                                    const colIds = colOrder[col.id];
                                    let sorted;
                                    if (colIds) {
                                      sorted = colIds
                                        .map(id => cards[id])
                                        .filter(c => c && c.status === col.id);
                                    } else {
                                      sorted = Object.values(cards)
                                        .filter(k => k.status === col.id)
                                        .sort(compararCards(ordenacao));
                                    }
                                    return sorted.filter(cardVisivel)
                                  })().map((card, ki) => {
                                    // % das etapas (mesma conta do CardPage)
                                    const clCard = card.checklist || [];
                                    const totalEtapas = clCard.length;
                                    const progresso = totalEtapas > 0 ? Math.round(
                                      clCard.reduce((acc, item) => {
                                        const subs = item.subetapas || [];
                                        return acc + (subs.length === 0 ? (item.concluido ? 1 : 0) : subs.filter(s => s.concluido).length / subs.length);
                                      }, 0) / totalEtapas * 100
                                    ) : 0;
                                    const qtdComentarios = card.comentarios?.length || 0;
                                    const stylePrioridade = PRIORIDADE_CARD_STYLE[card.prioridade || 'Normal'];

                                    return (
                                      <Draggable key={card.id} draggableId={card.id} index={ki} isDragDisabled={!canReorderCards}>
                                        {(kp, kSnap) => (
                                          <div ref={kp.innerRef} {...kp.draggableProps} {...kp.dragHandleProps}
                                            onClick={() => setModal({ card, status: col.id })}
                                            className={`relative p-4 rounded-xl bg-slate-800 border border-slate-700/80 cursor-pointer hover:bg-slate-700/70 transition-all flex flex-col gap-2 ${stylePrioridade}`}
                                            style={{ ...kp.draggableProps.style, ...(kSnap.isDropAnimating && { transitionDuration: '0.001s' }) }}>

                                            {/* Prioridade e prazo quebram linha quando o card é estreito,
                                                pra que os balões de aviso nunca sejam empurrados pra fora. */}
                                            <div className="flex justify-between items-start gap-1.5">
                                              <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                                                <span className={`text-xs uppercase px-2 py-0.5 rounded shrink-0 ${PRIORIDADES_BADGE[card.prioridade || 'Normal']}`}>
                                                  {card.prioridade || 'Normal'}
                                                </span>
                                                {card.prazo && (
                                                  <span className="flex items-center gap-1 text-xs text-orange-300 bg-orange-500/15 font-bold px-1.5 py-0.5 rounded whitespace-nowrap">
                                                    <Calendar size={12} /> {formatarData(card.prazo)}
                                                  </span>
                                                )}
                                              </div>
                                              <div className="flex items-center gap-1 shrink-0 pt-px">

                                                {/* Âmbar com balão = sugestão esperando decisão. Fica aceso
                                                    pra todos os decisores até alguém aceitar ou recusar —
                                                    diferente do vermelho, que é "você não viu" e some sozinho. */}
                                                {card.sugestoes_pendentes > 0 && (
                                                  <span className="flex items-center gap-0.5 h-[19px] px-1.5 bg-amber-500 rounded-full ring-2 ring-white shadow-md text-white text-[10px] font-black leading-none"
                                                    title={`${card.sugestoes_pendentes} sugest${card.sugestoes_pendentes === 1 ? 'ão aguardando' : 'ões aguardando'} decisão`}>
                                                    <MessageSquare size={9} strokeWidth={3}/>
                                                    {card.sugestoes_pendentes > 9 ? '9+' : card.sugestoes_pendentes}
                                                  </span>
                                                )}
                                                {card.nao_visto && (
                                                  <span className="flex items-center justify-center min-w-[19px] h-[19px] px-1 bg-red-500 rounded-full ring-2 ring-white shadow-md animate-pulse text-white text-[10px] font-black leading-none"
                                                    title={`${card.alteracoes_nao_vistas} alteraç${card.alteracoes_nao_vistas === 1 ? 'ão não vista' : 'ões não vistas'}`}>
                                                    {card.alteracoes_nao_vistas > 9 ? '9+' : card.alteracoes_nao_vistas}
                                                  </span>
                                                )}
                                              </div>
                                            </div>

                                            <p className="text-base font-bold text-slate-100 leading-tight break-words">{card.titulo}</p>

                                            {/* barra de progresso (só se já começou) */}
                                            {totalEtapas > 0 && progresso > 0 && (
                                              <div>
                                                <div className="flex justify-between items-center mb-1">
                                                  <span className="text-xs font-bold text-slate-400 uppercase tracking-wider">Progresso</span>
                                                  <span className="text-xl font-black text-slate-100">{progresso}%</span>
                                                </div>
                                                <div className="w-full h-2 bg-slate-700 rounded-full overflow-hidden">
                                                  <div className={`h-full transition-all duration-300 ${progresso === 100 ? 'bg-emerald-600' : 'bg-teal-500'}`} style={{ width: `${progresso}%` }} />
                                                </div>
                                              </div>
                                            )}

                                            {/* rodapé do card: responsáveis, link do GitHub, nº de comentários */}
                                            <div className="flex justify-between items-center mt-1 border-t pt-2 border-slate-700">
                                              <div className="flex flex-wrap items-center gap-1 min-w-0">
                                                <span className="text-xs text-slate-400 uppercase font-bold">Resp.:</span>
                                                {(card.responsaveis?.length > 0 ? card.responsaveis : [card.autor]).filter(Boolean).map(nome => (
                                                  <span key={nome} className={`text-[9px] font-bold px-1.5 py-0.5 rounded-full ${userColor(nome)}`}>{nome}</span>
                                                ))}
                                              </div>
                                              <div className="flex items-center gap-2">
                                                {/* ícone colorido pela situação das PRs (revisão, CI): a do link e
                                                    as ligadas pelo código. A dica diz o porquê, uma linha por PR */}
                                                {(ehLinkGithub(card.github_url) || card.github) && (
                                                  <a href={ehLinkGithub(card.github_url) ? card.github_url : card.github.url} target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()}
                                                    title={card.github ? `${card.github.motivos.join('\n')}\n(abrir no GitHub)` : 'Abrir no GitHub'}
                                                    className={`flex items-center gap-0.5 ${GITHUB_SINAL_COR[card.github?.cor] || 'text-slate-400'} hover:text-white transition-colors`}>
                                                    <GitHubIcon size={14} />
                                                    {card.github?.prs?.length > 1 && <span className="text-[10px] font-bold">{card.github.prs.length}</span>}
                                                  </a>
                                                )}
                                                {qtdComentarios > 0 && (
                                                  <div className="flex items-center gap-1 text-xs text-slate-300 font-bold bg-slate-900/60 px-1.5 rounded">
                                                    <MessageSquare size={12} /> {qtdComentarios}
                                                  </div>
                                                )}
                                              </div>
                                            </div>
                                          </div>
                                        )}
                                      </Draggable>
                                    );
                                  })}
                                {/* Esconde o espaço reservado na coluna de origem quando o card vai pra outra — ela encolhe na hora */}
                                {!(dpSnap.draggingFromThisWith && !dpSnap.isDraggingOver) && dp.placeholder}
                              </div>
                            )}
                          </Droppable>

                          {/* criar card: em coluna pública qualquer um; privada só com permissão */}
                          {(canCreateCardAnywhere || col.publica) && (
                            <button onClick={() => setModal({ status: col.id })} className="m-2 mt-auto shrink-0 p-2 text-xs font-bold text-slate-400 hover:bg-white/5 hover:text-slate-200 rounded-xl flex items-center gap-2 transition-colors">
                              <Plus size={16} /> Sugerir demanda
                            </button>
                          )}
                        </div>
                      )}
                    </Draggable>
                  ))}
                  {provided.placeholder}
                </div>
              )}
            </Droppable>

            {/* botão "Adicionar Coluna", à direita da última coluna */}
            {canManageColumns && (
              <button
                onClick={() => authFetch(`${API}/columns`, {
                  method: 'POST',
                  body: JSON.stringify({ id: `col-${Date.now()}`, titulo: 'Nova Coluna', cor: '#ebecf0', ordem: cols.length, publica: false, auto_andamento: false, auto_concluido: false }),
                }).then(sync)}
                className="hidden md:flex absolute top-0 w-64 h-16 bg-white/10 hover:bg-white/20 border-2 border-white/30 border-dashed rounded-2xl items-center justify-center text-white transition-all cursor-pointer"
                style={{ left: 'calc(100% + 3rem)' }}>
                <Plus size={20} className="mr-2" />
                <span className="font-bold text-sm">Adicionar Coluna</span>
              </button>
            )}
          </div>
        </DragDropContext>
      </div>
      </div>
      </div>
    </div>
  );
}
