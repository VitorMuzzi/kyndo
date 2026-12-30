// Tela cheia de um card: título, descrição, etapas, tempo, comentários,
// anexos, sugestões e a barra lateral (prioridade, prazo, responsáveis...).
// Tudo fica em rascunho aqui até o "Salvar Tudo".

import { useState, useEffect } from 'react';
import { AlertTriangle, ArrowLeft, AlignLeft, MessageSquare, Send, Calendar, ChevronDown, MoreHorizontal, FileText, PenLine, ExternalLink, Network, Repeat, Merge, ArrowRightLeft, Trash2, Bell, BellOff, Copy, Check } from 'lucide-react';
import { PRIORIDADES_BADGE, userColor, formatarData, hasPermission, autorRoleChips, renderTextWithLinks, GitHubIcon, ehLinkGithub } from '../constants.jsx';
import { API, authFetch } from '../api.js';
import DrawingThumbnail from './DrawingThumbnail.jsx';
import SuggestionsSection from './SuggestionsSection.jsx';
import AttachmentsSection from './AttachmentsSection.jsx';
import GithubPrSection from './GithubPrSection.jsx';
import MergeCardDialog from './MergeCardDialog.jsx';
import EnviarCardDialog from './EnviarCardDialog.jsx';
import EtapasLista from './EtapasLista.jsx';
import TempoSection from './TempoSection.jsx';

// Bloco da barra lateral: um rótulo pequeno e o conteúdo. Fica fora do
// componente — definido dentro, ele remontaria os campos a cada tecla.
function Campo({ rotulo, children }) {
  return (
    <div className="space-y-1.5">
      <div className="text-[10px] font-black text-slate-500 uppercase tracking-widest">{rotulo}</div>
      {children}
    </div>
  );
}

// classes dos painéis (caixas) da tela
const PAINEL = 'bg-slate-900 border border-slate-800 rounded-2xl p-4 md:p-5';

// Copia pra área de transferência. Fora de https (Kyndo aberto pelo IP da
// rede) o navegador não oferece navigator.clipboard: aí vai pelo jeito antigo.
async function copiarTexto(texto) {
  try {
    await navigator.clipboard.writeText(texto);
    return true;
  } catch {
    const campo = document.createElement('textarea');
    campo.value = texto;
    campo.style.position = 'fixed';
    campo.style.opacity = '0';
    document.body.appendChild(campo);
    campo.select();
    const ok = document.execCommand('copy');
    campo.remove();
    return ok;
  }
}

// Código do card (PRI-42) ao lado do título, com botão de copiar. Citado no
// título ou no branch de um pull request, liga o PR ao card sozinho.
function CodigoDoCard({ codigo }) {
  const [copiado, setCopiado] = useState(false);
  const copiar = async () => {
    if (await copiarTexto(codigo)) {
      setCopiado(true);
      setTimeout(() => setCopiado(false), 1500);
    }
  };
  return (
    <button type="button" onClick={copiar}
      title={`Copiar ${codigo}. Cite no título ou no branch de um pull request para ligar o PR a este card.`}
      className="shrink-0 flex items-center gap-1.5 px-2 py-1 rounded-lg border border-slate-700 bg-slate-900 text-xs font-mono font-bold text-slate-400 hover:text-slate-100 hover:border-slate-500 transition-colors">
      {codigo} {copiado ? <Check size={12} className="text-emerald-400"/> : <Copy size={12}/>}
    </button>
  );
}

// Caixa de confirmação por cima da tela do card. Esc ou clique fora fecham.
function Dialogo({ titulo, children, acoes, onFechar }) {
  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape') onFechar(); };
    document.addEventListener('keydown', tecla);
    return () => document.removeEventListener('keydown', tecla);
  }, [onFechar]);
  return (
    <div className="fixed inset-0 z-[230] bg-black/60 backdrop-blur-sm flex items-center justify-center p-4" onClick={onFechar}>
      <div className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl p-5 space-y-3" onClick={e => e.stopPropagation()}>
        <h3 className="text-base font-black text-slate-100 flex items-center gap-2">{titulo}</h3>
        <div className="text-sm text-slate-400 leading-relaxed">{children}</div>
        <div className="flex flex-wrap justify-end gap-2 pt-2">{acoes}</div>
      </div>
    </div>
  );
}

// `card` sem id = card novo sendo criado.
export default function CardPage({ card, col, allColumns, user, allUsers, allCards, onClose, onSave, onDelete, onOpenLinkedItem, onNavigateToCard, onMerged, onTransferido, cronometro, onCronometroChange, guardaSaidaRef }) {
  // ---------------------------------------------------- rascunho do card (vai no "Salvar Tudo")
  const [titulo, setTitulo] = useState(card?.titulo || '');
  const [desc, setDesc] = useState(card?.descricao || '');
  const [checklist, setChecklist] = useState(card?.checklist || []);
  const [secoes, setSecoes] = useState(card?.secoes || []);  // títulos que agrupam as etapas
  const [prioridade, setPrioridade] = useState(card?.prioridade || 'Normal');
  const [comentarios, setComentarios] = useState(card?.comentarios || []);
  const [prazo, setPrazo] = useState(card?.prazo || '');
  // Seguir vale na hora (não espera o "Salvar Tudo"): só decide quais avisos
  // por e-mail a pessoa recebe deste card.
  const [seguindo, setSeguindo] = useState(!!card?.seguindo);
  const alternarSeguir = async () => {
    const res = await authFetch(`${API}/cards/${card.id}/seguir`, { method: 'PUT', body: JSON.stringify({ seguir: !seguindo }) });
    if (res.ok) setSeguindo((await res.json()).seguindo);
  };
  // sem responsável salvo, começa com o autor (ou quem está criando)
  const [responsaveis, setResponsaveis] = useState(
    card?.responsaveis?.length > 0 ? card.responsaveis : (card?.autor ? [card.autor] : [user.nome])
  );
  const [githubUrl, setGithubUrl] = useState(card?.github_url || '');
  const [recorrente, setRecorrente] = useState(card?.recorrente || false);
  const [recorrenciaDias, setRecorrenciaDias] = useState(card?.recorrencia_dias || 7);
  // botão marcado na recorrência (1/7/15/30 dias ou personalizado)
  const [recorrenciaPreset, setRecorrenciaPreset] = useState(
    [1, 7, 15, 30].includes(card?.recorrencia_dias) ? card.recorrencia_dias : 'custom'
  );

  // Retrato de tudo que o "Salvar Tudo" grava. Comparado com o da abertura,
  // diz se há alteração que se perderia ao sair. notas_nao_vista é marca de
  // leitura (abrir uma observação), não edição — fica de fora.
  const retrato = () => JSON.stringify({
    titulo, desc, prioridade, comentarios, prazo, responsaveis, githubUrl, recorrente, recorrenciaDias, secoes,
    checklist: checklist.map(i => ({ ...i, notas_nao_vista: undefined })),
  });
  const [retratoInicial] = useState(retrato);  // tirado só na abertura
  const temAlteracoes = retrato() !== retratoInicial;
  const [saidaPendente, setSaidaPendente] = useState(null);  // o que fazer se a pessoa confirmar a saída
  const [confirmandoExclusao, setConfirmandoExclusao] = useState(false);
  const [salvando, setSalvando] = useState(false);

  // ---------------------------------------------------- estado da tela (campos, menus abertos)
  const [novoComentario, setNovoComentario] = useState('');
  const [prioridadeAberto, setPrioridadeAberto] = useState(false);  // menu de prioridade
  const [githubMenuAberto, setGithubMenuAberto] = useState(false);  // editar link do GitHub
  const [githubUrlTemp, setGithubUrlTemp] = useState('');
  const [mergeAberto, setMergeAberto] = useState(false);  // diálogo de fundir cards
  const [enviarAberto, setEnviarAberto] = useState(false);  // diálogo de clonar/transferir pra outro painel

  // Etapas e seções minimizadas ficam no navegador de cada pessoa, por card: é
  // preferência de leitura, não dado do card — não faz sentido a minimização
  // de um vazar pro outro nem ocupar tabela no servidor.
  const chaveColapso = card?.id ? `kyndo_etapas_colapsadas_${card.id}` : null;
  const [colapsadas, setColapsadas] = useState(() => {
    if (!chaveColapso) return {};
    try {
      return JSON.parse(localStorage.getItem(chaveColapso) || '{}');
    } catch {
      return {};  // storage bloqueado ou JSON corrompido não pode derrubar o modal
    }
  });

  // Ao contrário da minimização (que é por card), ocultar concluídas é jeito
  // de ler: quem gosta, gosta em todo card. Por isso é uma chave só, global.
  const CHAVE_OCULTAR = 'kyndo_ocultar_etapas_concluidas';
  const [ocultarConcluidas, setOcultarConcluidas] = useState(() => {
    try {
      return localStorage.getItem(CHAVE_OCULTAR) === '1';
    } catch {
      return false;
    }
  });

  // liga/desliga e grava no navegador
  const alternarOcultarConcluidas = () => {
    setOcultarConcluidas(prev => {
      const proximo = !prev;
      try {
        localStorage.setItem(CHAVE_OCULTAR, proximo ? '1' : '0');
      } catch { /* storage bloqueado: vale só nesta sessão */ }
      return proximo;
    });
  };

  // minimiza/expande uma etapa ou seção (só guarda as minimizadas)
  const alternarColapso = (itemId) => {
    setColapsadas(prev => {
      const proximo = { ...prev, [itemId]: !prev[itemId] };
      if (!proximo[itemId]) delete proximo[itemId];
      try {
        if (chaveColapso) localStorage.setItem(chaveColapso, JSON.stringify(proximo));
      } catch { /* modo privado / storage cheio: minimiza só nesta sessão */ }
      return proximo;
    });
  };

  // "Minimizar tudo" (seções e etapas com sub-etapas) / "Expandir tudo"
  const definirColapsoDeTodas = (colapsar) => {
    const proximo = colapsar
      ? Object.fromEntries([
          ...secoes.map(s => s.id),
          ...checklist.filter(i => (i.subetapas || []).length > 0).map(i => i.id),
        ].map(id => [id, true]))
      : {};
    setColapsadas(proximo);
    try {
      if (chaveColapso) localStorage.setItem(chaveColapso, JSON.stringify(proximo));
    } catch { /* idem */ }
  };
  // notas e desenhos ligados a este card
  const [linkedNotes, setLinkedNotes] = useState([]);
  const [linkedDrawings, setLinkedDrawings] = useState([]);

  // busca notas e desenhos vinculados quando abre outro card
  useEffect(() => {
    if (!card?.id) return;
    authFetch(`${API}/notes?card_id=${card.id}`).then(r => r.ok ? r.json() : []).then(setLinkedNotes);
    authFetch(`${API}/drawings?card_id=${card.id}`).then(r => r.ok ? r.json() : []).then(setLinkedDrawings);
  }, [card?.id]);

  // ---------------------------------------------------- permissões (o que a pessoa pode ver/mexer)
  const canEditCard = hasPermission(user, 'editar_card');
  const canDeleteCard = hasPermission(user, 'excluir_card');
  const canEditPrioridade = hasPermission(user, 'editar_prioridade');
  const canEditPrazo = hasPermission(user, 'editar_prazo');
  const canManageEtapas = hasPermission(user, 'gerenciar_etapas');
  const canCompleteEtapas = canManageEtapas || hasPermission(user, 'concluir_etapas');
  const canManageResponsaveis = hasPermission(user, 'gerenciar_responsaveis');
  const canDecideSugestoes = hasPermission(user, 'decidir_sugestoes');
  const isAuthor = card?.autor === user.nome;
  // Fundir apaga um card inteiro e mexe em sete tabelas — fica no cargo mais
  // forte do painel (Superadmin), não numa permissão de cargo. O papel da
  // conta (administração do site) não conta. O backend revalida.
  const isAdmin = !!user?.superadminDoPainel;  // fundir cards
  const podeFundir = isAdmin && card?.id && (allCards || []).some(c => c.id !== card.id);
  // clonar/transferir pra outro painel (o servidor confere o destino e o resto)
  const podeEnviar = !!card?.id && hasPermission(user, 'enviar_cards_paineis');

  // Mantido igual a antes dos cargos (RBAC): o autor ainda edita o próprio card
  // em coluna pública / card novo, além do que os cargos dele permitem.
  const podeEditarDescricao = canEditCard || (col?.publica && (isAuthor || !card?.id));
  const podeDeletar = card?.id && (canDeleteCard || (isAuthor && col?.id === 'col-1'));
  const mostrarPrioridade = canEditPrioridade || prioridade !== 'Normal' || col?.id !== 'col-1';
  const mostrarPrazo = canEditPrazo || prazo;
  const mostrarEtapas = canCompleteEtapas || (checklist.length > 0 && hasPermission(user, 'ver_etapas'));

  // ---------------------------------------------------- ações
  // põe https:// se a pessoa colou sem
  const normalizeGithubUrl = (url) => {
    const trimmed = url.trim();
    if (!trimmed) return '';
    if (/^http:\/\//i.test(trimmed)) return `https://${trimmed.slice(7)}`;  // sempre https (o servidor também troca)
    return /^https?:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
  };

  // lista simples na descrição: "- " vira "• "
  const handleDescChange = (e) => { setDesc(e.target.value.replace(/(^|\n)-\s/g, '$1• ')); };
  // Enter numa linha "• " continua a lista; Enter num "• " vazio encerra
  const handleDescKeyDown = (e) => {
    if (e.key === 'Enter') {
      const pos = e.target.selectionStart;
      const lines = desc.substring(0, pos).split('\n');
      const curLine = lines[lines.length - 1];
      if (curLine === '• ') { e.preventDefault(); setDesc(desc.substring(0, pos - 2) + '\n' + desc.substring(pos)); setTimeout(() => e.target.selectionStart = e.target.selectionEnd = pos - 1, 0); return; }
      if (curLine.startsWith('• ')) { e.preventDefault(); setDesc(desc.substring(0, pos) + '\n• ' + desc.substring(pos)); setTimeout(() => e.target.selectionStart = e.target.selectionEnd = pos + 3, 0); return; }
    }
  };

  // id único gerado no navegador (etapas e comentários novos)
  const novoId = (prefixo) => `${prefixo}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  const addComentario = () => { if (!novoComentario.trim()) return; const dataAtual = new Date().toLocaleDateString('pt-BR', { hour: '2-digit', minute: '2-digit' }); setComentarios([...comentarios, { id: novoId('msg'), autor: user.nome, texto: novoComentario, data: dataAtual }]); setNovoComentario(''); };

  // ---------------------------------------------------- progresso das etapas
  // % concluído (seções não contam: são só títulos): cada etapa vale 1; com sub-etapas, vale a fração delas feita
  const percentual = checklist.length > 0 ? Math.round(
    checklist.reduce((acc, item) => {
      const subs = item.subetapas || [];
      return acc + (subs.length === 0 ? (item.concluido ? 1 : 0) : subs.filter(s => s.concluido).length / subs.length);
    }, 0) / checklist.length * 100
  ) : 0;

  // ---------------------------------------------------- salvar e sair
  // Resolve true se o servidor aceitou (o App já fecha o card nesse caso).
  const salvar = async () => {
    setSalvando(true);
    try {
      return await onSave({ ...card, titulo, descricao: desc, checklist, secoes, prioridade, comentarios, prazo, autor: card?.autor || user.nome, responsaveis, github_url: githubUrl, recorrente, recorrencia_dias: recorrente ? recorrenciaDias : null });
    } finally {
      setSalvando(false);
    }
  };

  // Toda saída do card passa por aqui: com alteração pendente, pergunta antes.
  const sairOu = (acao) => (temAlteracoes ? setSaidaPendente(() => acao) : acao());

  // botão "Salvar e sair" do aviso de alterações pendentes
  const salvarESair = async () => {
    const acao = saidaPendente;
    if (await salvar()) { setSaidaPendente(null); acao(); }
  };

  // O voltar do navegador e o fechar/recarregar a aba saem sem passar pelos
  // botões daqui — o App consulta esta guarda e o navegador mostra o aviso dele.
  useEffect(() => {
    if (!temAlteracoes) return;
    if (guardaSaidaRef) guardaSaidaRef.current = (acao) => setSaidaPendente(() => acao);
    const aviso = (e) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', aviso);
    return () => {
      if (guardaSaidaRef) guardaSaidaRef.current = null;
      window.removeEventListener('beforeunload', aviso);
    };
  }, [temAlteracoes, guardaSaidaRef]);

  return (
    // Tela própria do card: cobre o quadro inteiro (o cabeçalho do app fica
    // em z-110). Voltar do navegador fecha, como antes — o App já põe o card
    // aberto no histórico.
    <div className="fixed inset-0 z-[200] bg-slate-950 flex flex-col">
      {/* ===== barra do topo: voltar, coluna, seguir, Salvar Tudo ===== */}
      <div className="shrink-0 flex items-center gap-2 md:gap-3 px-3 md:px-8 py-3 border-b border-slate-800 bg-slate-900/80 backdrop-blur-md">
        <button onClick={() => sairOu(onClose)} className="flex items-center gap-1.5 px-2.5 md:px-3 py-2 rounded-lg text-xs md:text-sm font-bold text-slate-300 hover:bg-slate-800 transition-colors">
          <ArrowLeft size={16}/> <span className="hidden sm:inline">Voltar</span>
        </button>
        {col && (
          <span className="flex items-center gap-1.5 text-[10px] md:text-xs font-bold uppercase tracking-widest text-slate-400 min-w-0">
            <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: col.cor || '#64748b' }}/>
            <span className="truncate">{col.titulo}</span>
          </span>
        )}
        <div className="flex-1"/>
        {card?.id && (
          <button onClick={alternarSeguir}
            title={seguindo ? 'Você segue este card — clique para deixar de seguir' : 'Seguir: receber por e-mail os avisos deste card que você escolheu em "Meus e os que sigo"'}
            className={`flex items-center gap-1.5 px-2.5 py-2 rounded-lg text-xs font-bold transition-colors ${seguindo ? 'text-emerald-300 bg-emerald-500/10 hover:bg-emerald-500/20' : 'text-slate-400 hover:bg-slate-800 hover:text-slate-200'}`}>
            {seguindo ? <Bell size={14}/> : <BellOff size={14}/>}
            <span className="hidden sm:inline">{seguindo ? 'Seguindo' : 'Seguir'}</span>
          </button>
        )}
        {temAlteracoes && <span className="hidden sm:inline text-[11px] font-bold text-amber-300/80">Alterações não salvas</span>}
        <button onClick={salvar} disabled={salvando} className="px-4 md:px-6 py-2 bg-emerald-600 text-white rounded-lg font-bold text-xs md:text-sm shadow-lg hover:bg-emerald-700 disabled:opacity-60 transition-colors">{salvando ? 'Salvando...' : 'Salvar Tudo'}</button>
      </div>

      <div className="flex-1 overflow-y-auto custom-scrollbar">
        {/* No celular vale a ordem do DOM: título, barra lateral (detalhes e
            cronômetro primeiro), depois o conteúdo. Do lg pra cima o grid põe
            a barra lateral à direita do conteúdo. */}
        <div className="max-w-7xl mx-auto px-3 md:px-8 py-5 md:py-8 grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_380px] gap-5 lg:gap-x-8 items-start">
          {/* título do card e o código dele, ocupando as duas colunas */}
          <div className="lg:col-span-2 flex items-center gap-3 min-w-0">
            <input disabled={!podeEditarDescricao} value={titulo} onChange={e => setTitulo(e.target.value)}
              className={`flex-1 min-w-0 text-2xl md:text-3xl font-black outline-none bg-transparent ${!podeEditarDescricao ? 'text-slate-300' : 'text-slate-100'}`}
              placeholder="Título da demanda..."/>
            {card?.codigo && <CodigoDoCard codigo={card.codigo}/>}
          </div>

          {/* ===== barra lateral: detalhes do card + cronômetro ===== */}
          <aside className="lg:col-start-2 lg:row-start-2 space-y-5 min-w-0">
            <div className={`${PAINEL} space-y-4`}>
              {/* prioridade: menu pra quem pode editar, selo pra quem só vê */}
              {mostrarPrioridade && (
                <Campo rotulo="Prioridade">
                  {canEditPrioridade ? (
                    <div className="relative">
                      <button onClick={() => setPrioridadeAberto(!prioridadeAberto)} className={`flex items-center gap-1 text-xs font-bold uppercase rounded-lg px-2.5 py-1.5 outline-none cursor-pointer transition-colors ${PRIORIDADES_BADGE[prioridade]}`}>
                        {prioridade} <ChevronDown size={12}/>
                      </button>
                      {prioridadeAberto && (
                        <>
                          {/* fundo invisível: clicar fora fecha o menu */}
                          <div className="fixed inset-0 z-[210]" onClick={() => setPrioridadeAberto(false)}/>
                          <div className="absolute top-full mt-1 left-0 w-32 bg-slate-800 rounded-xl shadow-xl border border-slate-700 z-[220] overflow-hidden animate-in fade-in zoom-in-95">
                            {['Baixa', 'Normal', 'Alta', 'Urgente'].map(prio => (
                              <div key={prio} onClick={() => { setPrioridade(prio); setPrioridadeAberto(false); }} className={`p-2 px-3 hover:bg-slate-700 cursor-pointer flex items-center transition-colors ${prioridade === prio ? 'bg-slate-700/60' : ''}`}>
                                <span className={`text-[9px] uppercase px-1.5 py-0.5 rounded w-full text-center ${PRIORIDADES_BADGE[prio]}`}>{prio}</span>
                              </div>
                            ))}
                          </div>
                        </>
                      )}
                    </div>
                  ) : (
                    <span className={`inline-block text-xs font-bold uppercase rounded-lg px-2.5 py-1.5 ${PRIORIDADES_BADGE[prioridade]}`}>{prioridade}</span>
                  )}
                </Campo>
              )}

              {mostrarPrazo && (
                <Campo rotulo="Prazo">
                  <div className="inline-flex items-center gap-1.5 bg-slate-800 border border-slate-700 px-2.5 py-1.5 rounded-lg text-sm text-slate-300">
                    <Calendar size={14} className="text-orange-400"/>
                    {canEditPrazo ? (
                      <input type="date" value={prazo} onChange={e => setPrazo(e.target.value)} className="bg-transparent outline-none cursor-pointer text-slate-100 [color-scheme:dark]"/>
                    ) : (
                      <span className="font-bold text-slate-100">{formatarData(prazo)}</span>
                    )}
                  </div>
                </Campo>
              )}

              {/* responsáveis: chips com × e select "+ add" (sempre fica pelo menos 1) */}
              <Campo rotulo="Responsáveis">
                <div className="flex flex-wrap items-center gap-1.5">
                  {responsaveis.map(nome => (
                    <span key={nome} className={`flex items-center gap-1 text-[11px] font-bold px-2 py-0.5 rounded-full ${userColor(nome)}`}>
                      {nome}
                      {canManageResponsaveis && responsaveis.length > 1 && (
                        <button onClick={e => { e.stopPropagation(); setResponsaveis(responsaveis.filter(r => r !== nome)); }} className="hover:text-red-500 leading-none">×</button>
                      )}
                    </span>
                  ))}
                  {canManageResponsaveis && (
                    <select value="" onChange={e => { if (e.target.value && !responsaveis.includes(e.target.value)) setResponsaveis([...responsaveis, e.target.value]); }} className="text-[11px] font-bold border border-dashed border-slate-600 rounded-full px-2 py-0.5 outline-none bg-transparent text-slate-400 cursor-pointer">
                      <option value="">+ add</option>
                      {(allUsers || []).filter(u => !responsaveis.includes(u.nome)).map(u => <option key={u.id} value={u.nome}>{u.nome}</option>)}
                    </select>
                  )}
                </div>
              </Campo>

              {/* GitHub: link + menu "..." pra editar, clonar/transferir pra outro painel e (admin) fundir cards */}
              <Campo rotulo="GitHub">
                <div className="relative flex items-center gap-1.5">
                  {ehLinkGithub(githubUrl) ? (
                    <a href={githubUrl} target="_blank" rel="noopener noreferrer" title="Abrir no GitHub" className="flex-1 min-w-0 flex items-center gap-2 px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded-lg text-xs text-slate-200 hover:border-slate-500 transition-colors">
                      <GitHubIcon size={16}/> <span className="truncate">{githubUrl.replace(/^https?:\/\/(www\.)?github\.com\//i, '')}</span>
                    </a>
                  ) : (
                    <span className="flex-1 text-xs text-slate-500">Sem link</span>
                  )}
                  {(canEditCard || podeFundir || podeEnviar) && <button onClick={() => { setGithubUrlTemp(githubUrl); setGithubMenuAberto(true); }} title="Mais opções do card" className="flex items-center justify-center w-8 h-8 shrink-0 rounded-lg text-slate-500 hover:text-slate-200 hover:bg-slate-800 transition-colors">
                    <MoreHorizontal size={16}/>
                  </button>}
                  {githubMenuAberto && (canEditCard || podeFundir || podeEnviar) && (
                    <>
                      {/* fundo invisível: clicar fora fecha */}
                      <div className="fixed inset-0 z-[210]" onClick={() => setGithubMenuAberto(false)}/>
                      {/* right-0: o botão fica na borda direita da barra lateral. */}
                      <div className="absolute top-full mt-1 right-0 w-64 bg-slate-800 rounded-xl shadow-xl border border-slate-700 z-[220] p-3 animate-in fade-in zoom-in-95">
                        {/* editar o link: só quem pode editar o card (o servidor confere de novo) */}
                        {canEditCard && <>
                        <p className="text-[10px] font-black text-slate-500 uppercase tracking-widest mb-1">Link do GitHub</p>
                        <p className="text-[10px] text-slate-500 leading-relaxed mb-2">
                          Repositório mostra os commits recentes; pull request mostra o estado dela e os commits dela.
                        </p>
                        <div className="flex gap-1.5">
                          <input autoFocus type="text" value={githubUrlTemp} onChange={e => setGithubUrlTemp(e.target.value)}
                            onKeyDown={e => { if (e.key === 'Enter') { setGithubUrl(normalizeGithubUrl(githubUrlTemp)); setGithubMenuAberto(false); } if (e.key === 'Escape') setGithubMenuAberto(false); }}
                            placeholder="github.com/dono/repo ou .../pull/123" className="flex-1 text-xs bg-slate-900 text-slate-100 border border-slate-700 rounded-lg px-2 py-1.5 outline-none focus:border-emerald-400"/>
                          <button onClick={() => { setGithubUrl(normalizeGithubUrl(githubUrlTemp)); setGithubMenuAberto(false); }} className="px-2 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-bold transition-colors">OK</button>
                        </div>
                        {/* O OK só mexe em estado local — sem esse aviso a pessoa
                            fecha o card achando que salvou, e nada persiste. */}
                        <p className="text-[10px] text-amber-400/80 mt-1.5 leading-relaxed">
                          O OK não salva: precisa clicar em <span className="font-bold">Salvar Tudo</span> no card depois.
                        </p>
                        {githubUrl && (
                          <button onClick={() => { setGithubUrl(''); setGithubUrlTemp(''); setGithubMenuAberto(false); }} className="mt-2 text-[10px] text-red-400 hover:text-red-300 font-bold">Remover link</button>
                        )}
                        </>}
                        {podeEnviar && (
                          <>
                            {canEditCard && <div className="border-t border-slate-700 my-3"/>}
                            <p className="text-[10px] font-black text-slate-500 uppercase tracking-widest mb-2">Outros painéis</p>
                            <button
                              onClick={() => { setGithubMenuAberto(false); setEnviarAberto(true); }}
                              className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg text-emerald-300 hover:bg-emerald-500/10 transition-colors text-xs font-bold"
                            >
                              <ArrowRightLeft size={14}/> Clonar ou transferir
                            </button>
                          </>
                        )}
                        {podeFundir && (
                          <>
                            {(canEditCard || podeEnviar) && <div className="border-t border-slate-700 my-3"/>}
                            <p className="text-[10px] font-black text-slate-500 uppercase tracking-widest mb-2">Administração</p>
                            <button
                              onClick={() => { setGithubMenuAberto(false); setMergeAberto(true); }}
                              className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg text-amber-300 hover:bg-amber-500/10 transition-colors text-xs font-bold"
                            >
                              <Merge size={14}/> Fundir com outro cartão
                            </button>
                          </>
                        )}
                      </div>
                    </>
                  )}
                </div>
              </Campo>

              {/* recorrência: o card volta pra uma coluna a cada N dias */}
              {canManageEtapas && (
                <div className="bg-slate-800 border border-slate-700 rounded-xl p-3 space-y-2">
                  <label className="flex items-center gap-2 text-xs font-bold text-slate-300 cursor-pointer">
                    <input type="checkbox" checked={recorrente} onChange={e => setRecorrente(e.target.checked)}/>
                    <Repeat size={14} className="text-slate-500"/> Tarefa recorrente
                  </label>
                  {recorrente && (
                    <div className="flex flex-wrap items-center gap-2 pl-6">
                      <select
                        value={recorrenciaPreset}
                        onChange={e => {
                          const v = e.target.value;
                          setRecorrenciaPreset(v === 'custom' ? 'custom' : Number(v));
                          if (v !== 'custom') setRecorrenciaDias(Number(v));
                        }}
                        className="text-xs bg-slate-900 text-slate-100 border border-slate-700 rounded-lg px-2 py-1.5 outline-none focus:border-emerald-400"
                      >
                        <option value={1}>Diária</option>
                        <option value={7}>Semanal</option>
                        <option value={15}>Quinzenal</option>
                        <option value={30}>Mensal</option>
                        <option value="custom">Personalizado</option>
                      </select>
                      {recorrenciaPreset === 'custom' && (
                        <span className="flex items-center gap-1 text-xs text-slate-400">
                          a cada
                          <input type="number" min="1" value={recorrenciaDias} onChange={e => setRecorrenciaDias(Math.max(1, Number(e.target.value) || 1))} className="w-16 text-xs bg-slate-900 text-slate-100 border border-slate-700 rounded-lg px-2 py-1.5 outline-none focus:border-emerald-400"/>
                          dia(s)
                        </span>
                      )}
                      {card?.recorrente && card?.recorrencia_proximo_reset && (
                        <span className="text-[10px] text-slate-500">
                          Próximo reinício: {formatarData(card.recorrencia_proximo_reset.slice(0, 10))} — volta para "{allColumns?.find(c => c.id === card.recorrencia_coluna_reset)?.titulo || card.recorrencia_coluna_reset}"
                        </span>
                      )}
                    </div>
                  )}
                </div>
              )}

              {card?.data_criacao && (
                <div className="text-[11px] text-slate-500 pt-3 border-t border-slate-800">
                  Criado em {card.data_criacao}{card.autor ? <> por <span className="font-bold text-slate-400">{card.autor}</span></> : null}
                </div>
              )}
            </div>

            {/* cronômetro / tempo (só card já salvo) */}
            {card?.id && (
              <div className={PAINEL}>
                <TempoSection
                  cardId={card.id}
                  usuario={user.nome}
                  checklist={checklist}
                  mostrarEtapas={mostrarEtapas}
                  cronometro={cronometro}
                  onCronometroChange={onCronometroChange}
                />
              </div>
            )}

            {/* commits/PR do GitHub e anexos */}
            {card?.id && (
              <div className={`${PAINEL} space-y-5`}>
                <GithubPrSection cardId={card.id}/>
                <AttachmentsSection cardId={card.id} user={user} canManage={canEditCard}/>
              </div>
            )}
          </aside>

          {/* ===== conteúdo principal: descrição, etapas, sugestões, vínculos, comentários ===== */}
          <main className="lg:col-start-1 lg:row-start-2 space-y-6 md:space-y-8 min-w-0">
            {/* descrição (editável ou só leitura com links clicáveis) */}
            <div className="space-y-2">
              <div className="flex items-center gap-2 text-slate-300 font-bold text-sm"><AlignLeft size={16}/> Descrição</div>
              {podeEditarDescricao ? (
                <textarea value={desc} onChange={handleDescChange} onKeyDown={handleDescKeyDown} className="w-full h-40 md:h-56 p-3 md:p-4 bg-slate-900 text-slate-100 rounded-xl border border-slate-800 outline-none focus:border-emerald-500 text-sm font-mono shadow-inner resize-y" placeholder="Dica: Use '- ' para criar listas..."/>
              ) : (
                <div className="w-full min-h-[6rem] p-3 md:p-4 bg-slate-900 rounded-xl border border-slate-800 text-sm font-mono text-slate-200 shadow-inner whitespace-pre-wrap break-words">
                  {desc ? renderTextWithLinks(desc) : <span className="text-slate-500">Apenas visualização.</span>}
                </div>
              )}
            </div>

            {/* ----- etapas (com seções) ----- */}
            {mostrarEtapas && (
              <div className={PAINEL}>
                <EtapasLista
                  card={card} checklist={checklist} setChecklist={setChecklist} secoes={secoes} setSecoes={setSecoes} user={user}
                  pessoas={[...new Set([...responsaveis, ...(allUsers || []).map(u => u.nome).sort((a, b) => a.localeCompare(b, 'pt-BR'))])]}
                  canManage={canManageEtapas} canComplete={canCompleteEtapas} novoId={novoId} percentual={percentual}
                  colapsadas={colapsadas} alternarColapso={alternarColapso} definirColapsoDeTodas={definirColapsoDeTodas}
                  ocultarConcluidas={ocultarConcluidas} alternarOcultarConcluidas={alternarOcultarConcluidas}
                />
              </div>
            )}

            {/* ----- notas e desenhos vinculados (clicar abre, perguntando se há alteração) ----- */}
            {(linkedNotes.length > 0 || linkedDrawings.length > 0) && (
              <div className="space-y-2">
                <div className="flex items-center gap-2 text-slate-300 font-bold text-sm"><FileText size={16}/> Notas e Desenhos vinculados</div>
                <div className="flex flex-wrap gap-2">
                  {linkedNotes.map(n => (
                    <button key={n.id} onClick={() => sairOu(() => onOpenLinkedItem?.('nota', n.id))}
                      className="flex flex-col gap-1.5 p-2 w-36 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded-lg text-slate-200 transition-colors">
                      <div className="w-32 h-32 rounded bg-slate-900 border border-slate-700 p-2 overflow-hidden">
                        {n.tipo === 'canvas' ? (
                          <div className="w-full h-full flex items-center justify-center">
                            <Network size={36} className="text-blue-400"/>
                          </div>
                        ) : (
                          <p className="text-[10px] text-slate-400 leading-snug line-clamp-6 whitespace-pre-wrap break-words text-left">
                            {n.conteudo || 'Nota vazia'}
                          </p>
                        )}
                      </div>
                      <span className="flex items-center gap-1 text-xs font-bold truncate">
                        <FileText size={12} className="text-emerald-500 shrink-0"/> <span className="truncate">{n.titulo || 'Sem título'}</span> <ExternalLink size={11} className="text-slate-500 shrink-0"/>
                      </span>
                    </button>
                  ))}
                  {linkedDrawings.map(d => (
                    <button key={d.id} onClick={() => sairOu(() => onOpenLinkedItem?.('desenho', d.id))}
                      className="flex flex-col gap-1.5 p-2 w-36 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded-lg text-slate-200 transition-colors">
                      {d.data ? (
                        <DrawingThumbnail src={d.data} size={128}/>
                      ) : (
                        <div className="w-32 h-32 flex items-center justify-center rounded" style={{ background: '#0f172a' }}>
                          <PenLine size={20} className="text-emerald-400"/>
                        </div>
                      )}
                      <span className="flex items-center gap-1 text-xs font-bold truncate">
                        <span className="truncate">{d.titulo || 'Sem título'}</span> <ExternalLink size={11} className="text-slate-500 shrink-0"/>
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* ----- sugestões ----- */}
            {card?.id && (
              <>
                <SuggestionsSection
                  cardId={card.id}
                  checklist={checklist}
                  allCards={allCards}
                  allUsers={allUsers}
                  user={user}
                  canDecide={canDecideSugestoes}
                  onNavigateToCard={(id) => sairOu(() => onNavigateToCard(id))}
                  // rola até a etapa citada, abrindo antes a seção e a etapa-mãe
                  // se estiverem minimizadas (senão ela nem está na tela)
                  onNavigateToEtapa={(itemId) => {
                    const mae = checklist.find(i => (i.subetapas || []).some(s => s.id === itemId));
                    const etapa = checklist.find(i => i.id === itemId) || mae;
                    for (const id of [etapa?.secao, mae?.id]) if (id && colapsadas[id]) alternarColapso(id);
                    setTimeout(() => document.getElementById(`etapa-${itemId}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 0);
                  }}
                />
                <hr className="border-slate-800"/>
              </>
            )}

            {/* ----- comentários (só gravam no Salvar Tudo) ----- */}
            <div className="space-y-4">
              <div className="flex items-center gap-2 text-slate-300 font-bold text-sm"><MessageSquare size={16}/> Comentários</div>
              <div className="space-y-3">
                {comentarios.map(msg => {
                  // cor da caixa: laranja = tem cargo, verde = quem pediu o card
                  const roleChips = autorRoleChips(msg.autor, allUsers);
                  const isAuthorComment = msg.autor === (card?.autor || user.nome);
                  let boxClass = 'bg-slate-800 border-slate-700';
                  if (roleChips) boxClass = 'bg-orange-500/10 border-orange-500/20';
                  else if (isAuthorComment) boxClass = 'bg-emerald-500/10 border-emerald-500/20';
                  return (
                    <div key={msg.id} className={`p-3 rounded-xl border ${boxClass}`}>
                      <div className="flex justify-between items-center mb-1">
                        <div className="flex items-center flex-wrap gap-1">
                          <span className="text-xs font-bold text-slate-100">{msg.autor}</span>
                          {roleChips || (isAuthorComment && (
                            <span className="text-[9px] bg-emerald-500/20 text-emerald-300 px-1.5 py-0.5 rounded font-bold uppercase tracking-wider">Solicitante</span>
                          ))}
                        </div>
                        <span className="text-[10px] text-slate-500 font-semibold">{msg.data}</span>
                      </div>
                      <p className="text-sm text-slate-300">{msg.texto}</p>
                    </div>
                  );
                })}
              </div>
              <div className="flex flex-row gap-2 items-center mt-2 w-full">
                <textarea value={novoComentario} onChange={e => setNovoComentario(e.target.value)} className="flex-grow min-w-0 p-3 bg-slate-800 text-slate-100 border border-slate-700 rounded-xl text-sm outline-none focus:border-emerald-400 resize-none h-16 md:h-20" placeholder="Escreva um comentário..."/>
                <button onClick={addComentario} className="shrink-0 w-16 h-16 md:w-20 md:h-20 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl transition-colors flex items-center justify-center"><Send size={18} className="ml-1"/></button>
              </div>
            </div>
          </main>
        </div>

        {/* Excluir mora longe do Salvar, pequeno e no fim da página — e ainda
            pede confirmação. */}
        {podeDeletar && (
          <div className="max-w-7xl mx-auto px-3 md:px-8 pb-8">
            <div className="border-t border-slate-800 pt-4">
              <button onClick={() => setConfirmandoExclusao(true)}
                className="flex items-center gap-1.5 px-2 py-1 rounded-lg text-[11px] font-bold text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors">
                <Trash2 size={12}/> Excluir tarefa
              </button>
            </div>
          </div>
        )}
      </div>

      {/* ===== diálogos: sair sem salvar, excluir, enviar pra outro painel, fundir ===== */}
      {saidaPendente && (
        <Dialogo titulo={<><AlertTriangle size={18} className="text-amber-400"/> Sair sem salvar?</>} onFechar={() => setSaidaPendente(null)}
          acoes={<>
            <button onClick={() => setSaidaPendente(null)} className="px-3 py-2 rounded-lg text-xs font-bold text-slate-300 hover:bg-slate-800 transition-colors">Continuar editando</button>
            <button onClick={() => { const acao = saidaPendente; setSaidaPendente(null); acao(); }} className="px-3 py-2 rounded-lg text-xs font-bold text-red-300 hover:bg-red-500/10 transition-colors">Sair sem salvar</button>
            <button autoFocus onClick={salvarESair} disabled={salvando} className="px-4 py-2 rounded-lg text-xs font-bold bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-60 transition-colors">{salvando ? 'Salvando...' : 'Salvar e sair'}</button>
          </>}>
          Você alterou esta tarefa e ainda não salvou. Se sair agora, as alterações se perdem.
        </Dialogo>
      )}

      {confirmandoExclusao && (
        <Dialogo titulo={<><Trash2 size={18} className="text-red-400"/> Excluir esta tarefa?</>} onFechar={() => setConfirmandoExclusao(false)}
          acoes={<>
            <button autoFocus onClick={() => setConfirmandoExclusao(false)} className="px-3 py-2 rounded-lg text-xs font-bold text-slate-300 hover:bg-slate-800 transition-colors">Cancelar</button>
            <button onClick={() => { setConfirmandoExclusao(false); onDelete(card.id); }} className="px-4 py-2 rounded-lg text-xs font-bold bg-red-600 text-white hover:bg-red-700 transition-colors">Excluir tarefa</button>
          </>}>
          <span className="font-bold text-slate-200">{titulo || card?.titulo}</span> vai para a lixeira junto com as etapas, os comentários, os anexos e o tempo registrado nela. Dá para recuperar pelo log de auditoria em até 30 dias.
        </Dialogo>
      )}

      {enviarAberto && (
        <EnviarCardDialog card={card} temAlteracoes={temAlteracoes} onFechar={() => setEnviarAberto(false)}
          onTransferido={resultado => { setEnviarAberto(false); onTransferido?.(resultado); }}/>
      )}

      {mergeAberto && (
        <MergeCardDialog
          card={card}
          allCards={allCards}
          allColumns={allColumns}
          onCancel={() => setMergeAberto(false)}
          onMerged={resultado => { setMergeAberto(false); onMerged?.(resultado); }}
        />
      )}
    </div>
  );
}
