// Etapas do card: seções (títulos que agrupam etapas), etapas e sub-etapas.
// Tudo se organiza direto na lista: arrastar pela alça (seções, etapas entre
// seções e sub-etapas entre etapas), Tab/Shift+Tab no título pra mudar o nível
// e o painel da etapa (clique nela) pra descrição, responsável, prazo, seção,
// sub-etapa nova e excluir. A lógica de lista mora em etapasTree.js.

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { DragDropContext, Draggable, Droppable } from '@hello-pangea/dnd';
import {
  AlignLeft, Calendar, Check, CheckCircle2, CheckSquare, ChevronDown, ChevronRight, Circle, Eye, GripVertical,
  Heading, IndentDecrease, IndentIncrease, Pencil, Plus, Search, SlidersHorizontal, Trash2, User, X,
} from 'lucide-react';
import { renderTextWithLinks, userColor } from '../constants.jsx';
import { API, authFetch } from '../api.js';
import { usePreferencia } from '../preferencias.js';
import {
  agrupar, desindentar, etapaAcima, excluirItem, excluirSecao, indentar, moverEtapa, moverSecao, moverSub, novoIdSecao,
} from '../etapasTree.js';

// opções de exibição padrão (a pessoa muda no menu e fica salvo)
const EXIBICAO_PADRAO = { descricoes: true };
// chips de filtro da busca de etapas
const FILTROS = [
  { val: 'minhas', label: 'Minhas' },
  { val: 'atrasadas', label: 'Atrasadas' },
  { val: 'descricao', label: 'Com descrição' },
];

// minúsculo e sem acento, pra busca
const normalizar = (t) => (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
// hoje em "aaaa-mm-dd", no fuso local
const hojeISO = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
// "Ana Souza" → "AS"
const iniciais = (nome) => nome.split(/\s+/).filter(Boolean).slice(0, 2).map(p => p[0].toUpperCase()).join('');
const temTexto = (t) => !!(t || '').trim();

// classes do chip (ligado/desligado)
const chip = (ativo) => `px-2 py-0.5 rounded-full text-[10px] font-bold border transition-colors ${ativo
  ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-200'
  : 'border-slate-700 text-slate-400 hover:text-slate-200 hover:border-slate-500'}`;

// prefixo do draggableId → tipo do arrasto (o mesmo `type` dos Droppable)
const TIPO_DO_ARRASTO = { secao: 'SECAO', etapa: 'ETAPA', sub: 'SUB' };

// Alça de arrastar: some até passar o mouse (no celular fica sempre à mostra).
const ALCA = 'shrink-0 p-0.5 rounded text-slate-600 hover:text-slate-300 cursor-grab active:cursor-grabbing touch-none md:opacity-0 transition-opacity';

// selo do prazo: vermelho se vencido, amarelo se é hoje
function Prazo({ prazo, concluido, hoje }) {
  const [, m, d] = prazo.split('-');
  const cor = concluido ? 'text-slate-500'
    : prazo < hoje ? 'text-red-300 bg-red-500/15'
    : prazo === hoje ? 'text-amber-300 bg-amber-500/15'
    : 'text-slate-400';
  return (
    <span title={prazo < hoje && !concluido ? 'Prazo vencido' : 'Prazo'}
      className={`flex items-center gap-1 text-[10px] font-bold px-1.5 py-0.5 rounded-full whitespace-nowrap ${cor}`}>
      <Calendar size={10}/> {prazo === hoje ? 'Hoje' : `${d}/${m}`}
    </span>
  );
}

// bolinha com as iniciais do responsável; apagada se herdou da etapa-mãe
function Avatar({ nome, herdado }) {
  return (
    <span title={herdado ? `${nome} (responsável pela etapa)` : `Responsável: ${nome}`}
      className={`w-5 h-5 shrink-0 rounded-full flex items-center justify-center text-[9px] font-black ${userColor(nome)} ${herdado ? 'opacity-40' : ''}`}>
      {iniciais(nome)}
    </span>
  );
}

// Textarea que cresce com o texto, pra descrição longa não virar barra de rolagem.
function TextoCrescente({ value, onChange, ...props }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${el.scrollHeight}px`;
  }, [value]);
  return <textarea ref={ref} rows={2} value={value} onChange={onChange} {...props}/>;
}

// Campo do painel da etapa (responsável, prazo, seção): ícone + controle, num "pill".
function Propriedade({ icone: Icone, titulo, children }) {
  return (
    <label title={titulo} className="flex items-center gap-1.5 pl-2 pr-1 py-1 rounded-lg bg-slate-950/60 border border-slate-700/70 text-slate-400 focus-within:border-emerald-500 transition-colors">
      <Icone size={12} className="shrink-0"/>
      {children}
    </label>
  );
}

// botão pequeno de ícone do rodapé do painel
function BotaoIcone({ icone: Icone, titulo, onClick, perigo = false }) {
  return (
    <button onClick={onClick} title={titulo} aria-label={titulo}
      className={`p-1.5 rounded-lg transition-colors ${perigo ? 'text-slate-500 hover:text-red-300 hover:bg-red-500/10' : 'text-slate-500 hover:text-slate-100 hover:bg-white/5'}`}>
      <Icone size={14}/>
    </button>
  );
}

// "+ Adicionar etapa" de um grupo: vira campo ao clicar; Enter adiciona e
// continua no campo (pra digitar várias seguidas); Esc fecha.
function AdicionarEtapa({ onAdicionar, recuo }) {
  const [aberto, setAberto] = useState(false);
  const [texto, setTexto] = useState('');
  const cancelou = useRef(false);  // Esc: o blur que vem junto não pode salvar o texto
  const adicionar = () => {
    if (texto.trim()) onAdicionar(texto.trim());
    setTexto('');
  };
  if (!aberto) {
    return (
      <button onClick={() => { cancelou.current = false; setAberto(true); }} style={{ paddingLeft: recuo }}
        className="flex items-center gap-1.5 py-1.5 rounded-lg text-xs text-slate-500 hover:text-emerald-400 transition-colors">
        <Plus size={13}/> Adicionar etapa
      </button>
    );
  }
  return (
    <div className="flex items-center gap-2 py-1" style={{ paddingLeft: recuo }}>
      <input autoFocus value={texto} onChange={e => setTexto(e.target.value)}
        onKeyDown={e => {
          if (e.key === 'Enter') adicionar();
          if (e.key === 'Escape') { e.stopPropagation(); cancelou.current = true; setTexto(''); setAberto(false); }
        }}
        onBlur={() => { if (!cancelou.current) adicionar(); setAberto(false); }}
        placeholder="Nome da etapa · Enter adiciona, Esc fecha"
        className="flex-1 min-w-0 px-2.5 py-1.5 bg-slate-950 border border-slate-700 rounded-lg text-sm text-slate-100 placeholder:text-slate-600 outline-none focus:border-emerald-400"/>
    </div>
  );
}

// Menu "Exibição" (ícone de sliders): descrição na lista, ocultar concluídas,
// minimizar/expandir tudo.
function MenuExibir({ exibicao, setExibicao, ocultarConcluidas, alternarOcultarConcluidas, definirColapsoDeTodas }) {
  const [aberto, setAberto] = useState(false);
  const caixa = useRef(null);
  useEffect(() => {
    if (!aberto) return undefined;
    const fora = (e) => { if (!caixa.current?.contains(e.target)) setAberto(false); };
    const tecla = (e) => { if (e.key === 'Escape') setAberto(false); };
    document.addEventListener('mousedown', fora);
    document.addEventListener('keydown', tecla);
    return () => { document.removeEventListener('mousedown', fora); document.removeEventListener('keydown', tecla); };
  }, [aberto]);

  const opcao = (label, ligado, onClick) => (
    <button onClick={onClick} className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-xs text-left text-slate-200 hover:bg-white/5">
      <span className={`w-4 h-4 shrink-0 rounded border flex items-center justify-center ${ligado ? 'bg-emerald-500 border-emerald-500' : 'border-slate-600'}`}>
        {ligado && <Check size={11} className="text-white"/>}
      </span>
      {label}
    </button>
  );

  return (
    <div ref={caixa} className="relative">
      <button onClick={() => setAberto(a => !a)} title="Como mostrar as etapas" aria-label="Exibição das etapas"
        className={`p-1.5 rounded-lg transition-colors ${aberto ? 'text-emerald-300 bg-slate-800' : 'text-slate-500 hover:text-slate-200 hover:bg-slate-800'}`}>
        <SlidersHorizontal size={14}/>
      </button>
      {aberto && (
        <div className="absolute right-0 top-full mt-1.5 w-60 z-40 p-1.5 rounded-xl border border-slate-700 bg-slate-900 shadow-2xl shadow-black/50">
          {opcao('Mostrar descrição na lista', exibicao.descricoes, () => setExibicao({ ...exibicao, descricoes: !exibicao.descricoes }))}
          {opcao('Ocultar concluídas', ocultarConcluidas, alternarOcultarConcluidas)}
          <div className="flex gap-1 px-2.5 py-1.5">
            <button onClick={() => { definirColapsoDeTodas(true); setAberto(false); }} className={chip(false)}>Minimizar tudo</button>
            <button onClick={() => { definirColapsoDeTodas(false); setAberto(false); }} className={chip(false)}>Expandir tudo</button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function EtapasLista({
  card, checklist, setChecklist, secoes, setSecoes, user, pessoas, canManage, canComplete, novoId, percentual,
  colapsadas, alternarColapso, definirColapsoDeTodas, ocultarConcluidas, alternarOcultarConcluidas,
}) {
  const [exibicaoSalva, setExibicao] = usePreferencia('kyndo_etapas_exibicao', EXIBICAO_PADRAO);
  const exibicao = { ...EXIBICAO_PADRAO, ...exibicaoSalva };
  const [abertaId, setAbertaId] = useState(null);  // etapa com o painel aberto
  const [focarTitulo, setFocarTitulo] = useState(false);  // abriu clicando no título → foca o campo
  const [titulo, setTitulo] = useState('');  // título em edição da etapa aberta
  const [novaSub, setNovaSub] = useState('');
  const [buscando, setBuscando] = useState(false);
  const [busca, setBusca] = useState('');
  const [filtros, setFiltros] = useState([]);
  const [renomeando, setRenomeando] = useState(null);  // id da seção com o título em edição
  const [tituloSecao, setTituloSecao] = useState('');
  const [arrastando, setArrastando] = useState(null);  // tipo do que está sendo arrastado

  // Painel aberto fecha com clique fora ou Esc — salvando o título que estava
  // sendo editado, porque o campo some antes de perder o foco.
  const abertaRef = useRef(null);
  useEffect(() => {
    if (!abertaId) return undefined;
    const fechar = () => {
      const novo = titulo.trim();
      if (novo) {
        setChecklist(cl => cl.map(i => (i.id === abertaId ? (i.texto === novo ? i : { ...i, texto: novo })
          : { ...i, subetapas: (i.subetapas || []).map(s => (s.id === abertaId && s.texto !== novo ? { ...s, texto: novo } : s)) })));
      }
      setAbertaId(null);
    };
    const fora = (e) => { if (abertaRef.current && !abertaRef.current.contains(e.target)) fechar(); };
    const tecla = (e) => { if (e.key === 'Escape') fechar(); };
    document.addEventListener('mousedown', fora);
    document.addEventListener('keydown', tecla);
    return () => { document.removeEventListener('mousedown', fora); document.removeEventListener('keydown', tecla); };
  }, [abertaId, titulo, setChecklist]);

  const hoje = hojeISO();
  const totalEtapas = checklist.length;
  const feitas = checklist.filter(i => i.concluido).length;

  // Muda um nó (etapa ou sub-etapa) pelo id, onde quer que ele esteja.
  const atualizar = (id, mudar) => setChecklist(cl => cl.map(i => (i.id === id
    ? { ...i, ...mudar(i) }
    : { ...i, subetapas: (i.subetapas || []).map(s => (s.id === id ? { ...s, ...mudar(s) } : s)) })));

  // marca/desmarca e guarda quem concluiu; concluir a etapa conclui as sub-etapas
  const alternarConclusao = (no, pai) => {
    const feito = !no.concluido;
    if (pai) { atualizar(no.id, () => ({ concluido: feito, concluidoPor: feito ? user.nome : null })); return; }
    atualizar(no.id, i => ({
      concluido: feito, concluidoPor: feito ? user.nome : null,
      subetapas: feito ? (i.subetapas || []).map(s => ({ ...s, concluido: true, concluidoPor: s.concluidoPor || user.nome })) : i.subetapas,
    }));
  };

  // abre/fecha o painel; se a descrição era novidade, avisa o servidor que foi vista
  const abrir = (no, { noTitulo = false } = {}) => {
    if (abertaId === no.id) { setAbertaId(null); return; }
    setAbertaId(no.id);
    setTitulo(no.texto);
    setFocarTitulo(noTitulo && canManage);
    setNovaSub('');
    if (no.notas_nao_vista && card?.id) {
      authFetch(`${API}/cards/${card.id}/items/${no.id}/seen`, { method: 'POST' });
      atualizar(no.id, () => ({ notas_nao_vista: false }));
    }
  };

  const salvarTitulo = (no) => {
    if (titulo.trim() && titulo.trim() !== no.texto) atualizar(no.id, () => ({ texto: titulo.trim() }));
  };

  // ------------------------------------------------------------ mudar nível, excluir, adicionar
  const podeIndentar = (etapa) => !!etapaAcima(checklist, secoes, etapa.id);

  const aoIndentar = (etapa) => {
    const mae = etapaAcima(checklist, secoes, etapa.id);
    if (!mae) return;
    salvarTitulo(etapa);
    setFocarTitulo(true);  // a linha remonta como sub-etapa: o campo volta com o foco
    setChecklist(cl => indentar(cl, secoes, etapa.id));
    if (colapsadas[mae.id]) alternarColapso(mae.id);  // senão a etapa some de vista
  };

  const aoDesindentar = (sub, mae) => {
    salvarTitulo(sub);
    setFocarTitulo(true);
    setChecklist(cl => desindentar(cl, sub.id, mae.id));
  };

  const excluir = (no, pai) => {
    const oQue = pai ? 'sub-etapa' : 'etapa';
    let msg = `Excluir a ${oQue} "${no.texto}"?`;
    const subs = pai ? [] : no.subetapas || [];
    if (subs.length) msg += `\n\nAs ${subs.length} sub-etapa(s) dela vão junto:\n${subs.map(s => `  • ${s.texto}`).join('\n')}`;
    if (temTexto(no.notas)) msg += `\n\nA descrição desta ${oQue} também será perdida.`;
    if (!window.confirm(msg)) return;
    setAbertaId(null);
    setChecklist(cl => excluirItem(cl, no.id));
  };

  const addEtapa = (texto, secaoId) => {
    const nova = { id: novoId('sub'), texto, concluido: false, criador: user.nome };
    setChecklist(cl => moverEtapa([...cl, nova], secoes, nova.id, secaoId, null));
  };

  const addSub = (etapa) => {
    if (!novaSub.trim()) return;
    atualizar(etapa.id, i => ({ subetapas: [...(i.subetapas || []), { id: novoId('sub'), texto: novaSub.trim(), concluido: false, criador: user.nome }] }));
    setNovaSub('');
    if (colapsadas[etapa.id]) alternarColapso(etapa.id);
  };

  // ------------------------------------------------------------ seções
  const novaSecao = () => {
    const id = novoIdSecao();
    setSecoes(ss => [...ss, { id, titulo: 'Nova seção' }]);
    setRenomeando(id);
    setTituloSecao('Nova seção');
  };

  const salvarSecao = () => {
    const novo = tituloSecao.trim();
    if (novo) setSecoes(ss => ss.map(s => (s.id === renomeando ? { ...s, titulo: novo } : s)));
    setRenomeando(null);
  };

  const apagarSecao = (secao, qtd) => {
    const i = secoes.findIndex(s => s.id === secao.id);
    const destino = i > 0 ? `a seção "${secoes[i - 1].titulo}"` : 'o topo, sem seção';
    const msg = qtd
      ? `Excluir a seção "${secao.titulo}"?\n\nSó o título é apagado: as ${qtd} etapa(s) dela vão para ${destino}.`
      : `Excluir a seção "${secao.titulo}"?`;
    if (!window.confirm(msg)) return;
    const r = excluirSecao(checklist, secoes, secao.id);
    setSecoes(r.secoes);
    setChecklist(r.checklist);
  };

  // ------------------------------------------------------------ filtros
  // Sub-etapa sem responsável é de quem é responsável pela etapa dela.
  const termo = normalizar(busca);
  const filtrando = !!termo || filtros.length > 0;
  const passa = (no, pai) => {
    if (termo && !normalizar(`${no.texto} ${no.notas || ''} ${pai ? pai.texto : ''}`).includes(termo)) return false;
    if (filtros.includes('minhas') && (no.responsavel || pai?.responsavel) !== user.nome) return false;
    if (filtros.includes('atrasadas') && !(no.prazo && no.prazo < hoje && !no.concluido)) return false;
    if (filtros.includes('descricao') && !temTexto(no.notas)) return false;
    return true;
  };
  const alternarFiltro = (val) => setFiltros(f => (f.includes(val) ? f.filter(x => x !== val) : [...f, val]));
  const fecharBusca = () => { setBuscando(false); setBusca(''); setFiltros([]); };

  // O que aparece na tela, por grupo: etapas visíveis (com as sub-etapas
  // visíveis); `contexto` = etapa que só aparece por causa de uma sub-etapa
  // que bateu na busca (fica apagada).
  const visiveis = (etapas) => {
    const out = [];
    for (const item of etapas) {
      if (ocultarConcluidas && item.concluido) continue;
      const subs = (item.subetapas || []).filter(s => !(ocultarConcluidas && s.concluido) && (!filtrando || passa(s, item)));
      const itemPassa = !filtrando || passa(item, null);
      if (itemPassa || subs.length) out.push({ item, subs, contexto: !itemPassa });
    }
    return out;
  };
  const grupos = agrupar(checklist, secoes).map(g => ({ ...g, linhas: visiveis(g.etapas) }));
  const soltas = grupos[0];
  const gruposDeSecao = grupos.slice(1).filter(g => !filtrando || g.linhas.length > 0);
  const nadaEncontrado = filtrando && grupos.every(g => g.linhas.length === 0);
  const totalOcultas = ocultarConcluidas
    ? checklist.filter(i => i.concluido).length
      + checklist.filter(i => !i.concluido).reduce((n, i) => n + (i.subetapas || []).filter(s => s.concluido).length, 0)
    : 0;
  // Arrastar só com a lista inteira à mostra: com busca, o lugar de soltar
  // seria ambíguo. Com concluídas ocultas funciona (a posição vem do vizinho).
  const podeArrastar = canManage && !filtrando;
  // Recuo (px) até o título, pra alinhar painel e "Adicionar etapa" com o
  // texto: alça (quando aparece) + seta de minimizar + bolinha de concluir.
  const ALCA_PX = podeArrastar ? 23 : 0;
  const RECUO_ETAPA = 4 + ALCA_PX + 24 + 22;
  const RECUO_SUB = 4 + ALCA_PX + 22;
  const iniciarRenomeio = (secao) => { setRenomeando(secao.id); setTituloSecao(secao.titulo); };

  // ------------------------------------------------------------ arrastar
  const onDragEnd = (r) => {
    setArrastando(null);
    if (!r.destination) return;
    const [tipo, id] = [r.type, r.draggableId.split(':').slice(1).join(':')];
    const destino = r.destination.droppableId.split(':').slice(1).join(':');
    if (tipo === 'SECAO') {
      const ordem = gruposDeSecao.map(g => g.secao.id).filter(x => x !== id);
      setSecoes(ss => moverSecao(ss, id, ordem[r.destination.index] ?? null));
    } else if (tipo === 'ETAPA') {
      // a posição é dada pela etapa VISÍVEL que fica logo depois (as ocultas não contam)
      const grupo = grupos.find(g => (g.secao?.id || '') === destino);
      const vizinhas = (grupo?.linhas || []).map(l => l.item.id).filter(x => x !== id);
      setChecklist(cl => moverEtapa(cl, secoes, id, destino || null, vizinhas[r.destination.index] ?? null));
    } else if (tipo === 'SUB') {
      const origem = r.source.droppableId.split(':').slice(1).join(':');
      const linhaDestino = grupos.flatMap(g => g.linhas).find(l => l.item.id === destino);
      const vizinhas = (linhaDestino?.subs || []).map(s => s.id).filter(x => x !== id);
      setChecklist(cl => moverSub(cl, id, origem, destino, vizinhas[r.destination.index] ?? null));
      if (colapsadas[destino]) alternarColapso(destino);
    }
  };

  // ------------------------------------------------------------ painel da etapa
  const painel = (no, pai) => {
    const opcoesPessoas = [...new Set([...pessoas, ...(no.responsavel ? [no.responsavel] : [])])];
    const controle = 'bg-transparent text-xs text-slate-100 outline-none [color-scheme:dark] min-w-0';
    return (
      <div className="mt-2 space-y-3" style={{ paddingLeft: (pai ? RECUO_SUB : RECUO_ETAPA) - 4 }} onClick={e => e.stopPropagation()}>
        {/* descrição */}
        {canManage ? (
          <TextoCrescente value={no.notas || ''} onChange={e => atualizar(no.id, () => ({ notas: e.target.value }))}
            placeholder="Adicionar descrição: detalhes, materiais, contatos..."
            className="w-full px-3 py-2 resize-none leading-relaxed text-sm bg-slate-950/50 border border-slate-700/70 rounded-lg text-slate-100 placeholder:text-slate-600 outline-none focus:border-emerald-500"/>
        ) : (
          <div className="text-sm text-slate-300 whitespace-pre-wrap break-words leading-relaxed">
            {temTexto(no.notas) ? renderTextWithLinks(no.notas) : <span className="text-slate-500 italic">Sem descrição.</span>}
          </div>
        )}

        {/* responsável, prazo e seção */}
        {canManage ? (
          <div className="flex flex-wrap items-center gap-2">
            <Propriedade icone={User} titulo="Responsável">
              <select value={no.responsavel || ''} onChange={e => atualizar(no.id, () => ({ responsavel: e.target.value }))} className={controle}>
                <option value="">{pai?.responsavel ? `Mesmo da etapa (${pai.responsavel})` : 'Sem responsável'}</option>
                {opcoesPessoas.map(n => <option key={n} value={n}>{n === user.nome ? `${n} (você)` : n}</option>)}
              </select>
            </Propriedade>
            <Propriedade icone={Calendar} titulo="Prazo">
              <input type="date" value={no.prazo || ''} onChange={e => atualizar(no.id, () => ({ prazo: e.target.value }))} className={controle}/>
              {no.prazo && (
                <button onClick={() => atualizar(no.id, () => ({ prazo: '' }))} title="Tirar o prazo" className="p-0.5 text-slate-500 hover:text-slate-200"><X size={12}/></button>
              )}
            </Propriedade>
            {!pai && secoes.length > 0 && (
              <Propriedade icone={Heading} titulo="Seção">
                <select value={secoes.some(s => s.id === no.secao) ? no.secao : ''}
                  onChange={e => setChecklist(cl => moverEtapa(cl, secoes, no.id, e.target.value || null, null))} className={controle}>
                  <option value="">Sem seção</option>
                  {secoes.map(s => <option key={s.id} value={s.id}>{s.titulo}</option>)}
                </select>
              </Propriedade>
            )}
          </div>
        ) : (
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-400">
            {(no.responsavel || pai?.responsavel) && <span>Responsável: <span className="text-slate-200 font-bold">{no.responsavel || pai.responsavel}</span></span>}
            {no.prazo && <span>Prazo: <span className="text-slate-200 font-bold">{no.prazo.split('-').reverse().join('/')}</span></span>}
          </div>
        )}

        {/* nova sub-etapa (só em etapa) */}
        {!pai && canManage && (
          <div className="flex items-center gap-2 pl-2 pr-1 py-1 rounded-lg bg-slate-950/50 border border-slate-700/70 focus-within:border-emerald-500">
            <Plus size={13} className="shrink-0 text-slate-500"/>
            <input value={novaSub} onChange={e => setNovaSub(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') addSub(no); }}
              placeholder="Adicionar sub-etapa · Enter" className="flex-1 min-w-0 bg-transparent text-xs text-slate-100 placeholder:text-slate-600 outline-none py-0.5"/>
          </div>
        )}

        {/* rodapé: autoria + ações */}
        <div className="flex items-center justify-between gap-2">
          <div className="text-[10px] text-slate-500 min-w-0 truncate">
            {no.criador && <>Criada por {no.criador}</>}
            {no.concluido && no.concluidoPor && <> · concluída por {no.concluidoPor}</>}
          </div>
          <div className="flex items-center shrink-0">
            {canManage && !pai && podeIndentar(no) && <BotaoIcone icone={IndentIncrease} titulo="Virar sub-etapa da etapa de cima (Tab no título)" onClick={() => aoIndentar(no)}/>}
            {canManage && pai && <BotaoIcone icone={IndentDecrease} titulo="Virar etapa (Shift+Tab no título)" onClick={() => aoDesindentar(no, pai)}/>}
            {canManage && <BotaoIcone icone={Trash2} titulo={`Excluir ${pai ? 'sub-etapa' : 'etapa'}`} onClick={() => excluir(no, pai)} perigo/>}
            <BotaoIcone icone={X} titulo="Fechar (Esc)" onClick={() => setAbertaId(null)}/>
          </div>
        </div>
      </div>
    );
  };

  // ------------------------------------------------------------ linha de etapa / sub-etapa
  // `alca` = props de arrastar do Draggable; `pai` = etapa-mãe, quando é sub-etapa
  const linha = (no, pai, { alca, contexto = false, subsTotais = [] } = {}) => {
    const aberta = abertaId === no.id;
    const colapsada = !pai && !filtrando && !!colapsadas[no.id];
    const temDesc = temTexto(no.notas);
    const responsavel = no.responsavel || pai?.responsavel;
    return (
      <div id={`etapa-${no.id}`} ref={aberta ? abertaRef : undefined}
        className={`group/linha rounded-lg transition-colors ${aberta ? 'bg-slate-800/60 ring-1 ring-slate-700 px-1.5 py-2 my-1' : 'px-1 py-1 hover:bg-slate-800/40'} ${contexto ? 'opacity-50' : ''}`}>
        <div className="flex items-start gap-1.5 cursor-pointer" onClick={() => abrir(no)}>
          {/* alça (só quem organiza) */}
          <span {...(alca || {})} onClick={e => e.stopPropagation()} title="Arrastar"
            className={`${ALCA} mt-0.5 group-hover/linha:opacity-100 ${podeArrastar ? '' : 'hidden'}`}>
            <GripVertical size={13}/>
          </span>
          {/* minimizar sub-etapas (só etapa com sub-etapas) */}
          {!pai && (subsTotais.length > 0 ? (
            <button onClick={e => { e.stopPropagation(); alternarColapso(no.id); }} disabled={filtrando}
              title={colapsada ? 'Mostrar sub-etapas' : 'Esconder sub-etapas'}
              className="shrink-0 mt-0.5 p-0.5 text-slate-500 hover:text-emerald-400 disabled:opacity-30">
              {colapsada ? <ChevronRight size={14}/> : <ChevronDown size={14}/>}
            </button>
          ) : <span className="shrink-0 w-[18px]"/>)}
          {/* concluir */}
          <button disabled={!canComplete} onClick={e => { e.stopPropagation(); alternarConclusao(no, pai); }}
            title={no.concluido ? 'Reabrir' : 'Concluir'}
            className={`shrink-0 mt-0.5 ${canComplete ? 'hover:scale-110 transition-transform' : 'cursor-default'}`}>
            {no.concluido ? <CheckCircle2 size={pai ? 15 : 16} className="text-emerald-500"/> : <Circle size={pai ? 15 : 16} className="text-slate-600"/>}
          </button>
          {/* título (vira campo com o painel aberto) + 1ª linha da descrição */}
          <div className="flex-1 min-w-0">
            {aberta && canManage ? (
              <input value={titulo} autoFocus={focarTitulo} onClick={e => e.stopPropagation()}
                onChange={e => setTitulo(e.target.value)} onBlur={() => salvarTitulo(no)}
                onKeyDown={e => {
                  if (e.key === 'Enter') e.target.blur();
                  if (e.key === 'Escape') { e.stopPropagation(); setTitulo(no.texto); setAbertaId(null); }
                  // Tab: vira sub-etapa da de cima · Shift+Tab: volta a ser etapa
                  if (e.key === 'Tab' && !e.shiftKey && !pai && podeIndentar(no)) { e.preventDefault(); aoIndentar(no); }
                  if (e.key === 'Tab' && e.shiftKey && pai) { e.preventDefault(); aoDesindentar(no, pai); }
                }}
                className="w-full text-sm font-semibold bg-transparent text-slate-100 border-b border-slate-600 focus:border-emerald-400 outline-none"/>
            ) : (
              <span onClick={e => { e.stopPropagation(); abrir(no, { noTitulo: true }); }}
                className={`block break-words ${pai ? 'text-[13px]' : 'text-sm'} ${no.concluido ? 'text-slate-500 line-through' : pai ? 'text-slate-300' : 'text-slate-100'}`}>
                {no.texto}
              </span>
            )}
            {!aberta && exibicao.descricoes && temDesc && (
              <p className="text-xs text-slate-500 truncate mt-0.5">{no.notas.trim().split('\n')[0]}</p>
            )}
          </div>
          {/* à direita: só o que existe (prazo, responsável, aviso de descrição nova) */}
          {!aberta && (
            <div className="flex items-center gap-1.5 shrink-0 mt-0.5">
              {!exibicao.descricoes && temDesc && <span title="Tem descrição"><AlignLeft size={12} className="text-slate-600"/></span>}
              {no.notas_nao_vista && <span className="w-2 h-2 rounded-full bg-red-500 animate-pulse" title="Descrição nova que você ainda não viu"/>}
              {colapsada && (
                <span className="text-[10px] font-bold text-slate-500">
                  {subsTotais.filter(s => s.concluido).length}/{subsTotais.length}
                </span>
              )}
              {no.prazo && <Prazo prazo={no.prazo} concluido={no.concluido} hoje={hoje}/>}
              {responsavel && <Avatar nome={responsavel} herdado={!no.responsavel}/>}
            </div>
          )}
        </div>
        {aberta && painel(no, pai)}
      </div>
    );
  };

  // etapa arrastável + sub-etapas (arrastáveis entre etapas)
  const blocoEtapa = ({ item, subs, contexto }, idx) => {
    const colapsada = !filtrando && !!colapsadas[item.id];
    // Na hora de arrastar sub-etapa, toda etapa aberta vira lugar de soltar
    // (mesmo sem sub-etapas), pra dar pra mudar a sub-etapa de mãe.
    const mostraSubs = !colapsada && (subs.length > 0 || arrastando === 'SUB');
    return (
      <Draggable key={item.id} draggableId={`etapa:${item.id}`} index={idx} isDragDisabled={!podeArrastar}>
        {(p, snap) => (
          <div ref={p.innerRef} {...p.draggableProps}
            className={snap.isDragging ? 'rounded-lg bg-slate-800 shadow-2xl shadow-black/40 ring-1 ring-emerald-500/50' : ''}>
            {linha(item, null, { alca: p.dragHandleProps, contexto, subsTotais: item.subetapas || [] })}
            {mostraSubs && (
              <Droppable droppableId={`subs:${item.id}`} type="SUB" isDropDisabled={!podeArrastar}>
                {(dp, dsnap) => (
                  <div ref={dp.innerRef} {...dp.droppableProps} style={{ marginLeft: ALCA_PX + 30 }}
                    className={`pl-2 border-l transition-colors ${dsnap.isDraggingOver ? 'border-emerald-500/60' : 'border-slate-800'} ${subs.length ? '' : 'min-h-[14px]'}`}>
                    {subs.map((s, j) => (
                      <Draggable key={s.id} draggableId={`sub:${s.id}`} index={j} isDragDisabled={!podeArrastar}>
                        {(sp, ssnap) => (
                          <div ref={sp.innerRef} {...sp.draggableProps}
                            className={ssnap.isDragging ? 'rounded-lg bg-slate-800 shadow-2xl ring-1 ring-emerald-500/50' : ''}>
                            {linha(s, item, { alca: sp.dragHandleProps })}
                          </div>
                        )}
                      </Draggable>
                    ))}
                    {dp.placeholder}
                  </div>
                )}
              </Droppable>
            )}
          </div>
        )}
      </Draggable>
    );
  };

  // lista de etapas de um grupo, como lugar de soltar etapas
  const listaDeEtapas = (secaoId, linhas, vazia) => (
    <Droppable droppableId={`etapas:${secaoId}`} type="ETAPA" isDropDisabled={!podeArrastar}>
      {(dp, dsnap) => (
        <div ref={dp.innerRef} {...dp.droppableProps}
          className={`rounded-lg transition-colors ${dsnap.isDraggingOver ? 'bg-emerald-500/5' : ''} ${vazia ? 'min-h-[32px]' : ''}`}>
          {linhas.map(blocoEtapa)}
          {dp.placeholder}
          {vazia && linhas.length === 0 && !dsnap.isDraggingOver && (
            <p className="py-1.5 text-xs text-slate-600 italic" style={{ paddingLeft: RECUO_ETAPA }}>{vazia}</p>
          )}
        </div>
      )}
    </Droppable>
  );

  // cabeçalho + etapas de uma seção (o bloco inteiro arrasta junto)
  const blocoSecao = ({ secao, etapas, linhas }, idx) => {
    const colapsada = !filtrando && !!colapsadas[secao.id];
    const feitasSecao = etapas.filter(e => e.concluido).length;
    const pct = etapas.length ? Math.round((feitasSecao / etapas.length) * 100) : 0;
    return (
      <Draggable key={secao.id} draggableId={`secao:${secao.id}`} index={idx} isDragDisabled={!podeArrastar}>
        {(p, snap) => (
          <div ref={p.innerRef} {...p.draggableProps}
            className={`pt-5 ${snap.isDragging ? 'rounded-xl bg-slate-900 px-2 pb-2 shadow-2xl shadow-black/50 ring-1 ring-emerald-500/50' : ''}`}>
            <div className="group/secao flex items-center gap-1.5 pb-2 mb-1 border-b border-slate-800">
              <span {...p.dragHandleProps} title="Arrastar a seção" className={`${ALCA} group-hover/secao:opacity-100 ${podeArrastar ? '' : 'hidden'}`}>
                <GripVertical size={13}/>
              </span>
              <button onClick={() => alternarColapso(secao.id)} disabled={filtrando}
                title={colapsada ? 'Mostrar a seção' : 'Minimizar a seção'}
                className="shrink-0 p-0.5 text-slate-500 hover:text-emerald-400 disabled:opacity-30">
                {colapsada ? <ChevronRight size={15}/> : <ChevronDown size={15}/>}
              </button>
              {renomeando === secao.id ? (
                <input autoFocus value={tituloSecao} onChange={e => setTituloSecao(e.target.value)} onFocus={e => e.target.select()}
                  onBlur={salvarSecao}
                  onKeyDown={e => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') setRenomeando(null); }}
                  maxLength={200}
                  className="flex-1 min-w-0 bg-transparent text-sm font-bold text-slate-100 border-b border-emerald-400 outline-none"/>
              ) : (
                <h4 onClick={() => (canManage ? iniciarRenomeio(secao) : alternarColapso(secao.id))}
                  title={canManage ? 'Clique para renomear' : undefined}
                  className={`min-w-0 truncate text-sm font-bold text-slate-100 ${canManage ? 'cursor-text' : 'cursor-pointer'}`}>
                  {secao.titulo}
                </h4>
              )}
              {renomeando !== secao.id && etapas.length > 0 && (
                <span className="shrink-0 flex items-center gap-1.5 ml-1">
                  <span className="text-[10px] font-bold text-slate-500">{feitasSecao}/{etapas.length}</span>
                  <span className="w-10 h-1 rounded-full bg-slate-800 overflow-hidden">
                    <span className={`block h-full rounded-full ${pct === 100 ? 'bg-emerald-500' : 'bg-teal-500'}`} style={{ width: `${pct}%` }}/>
                  </span>
                </span>
              )}
              <div className="flex-1"/>
              {canManage && renomeando !== secao.id && (
                <div className="flex items-center shrink-0 md:opacity-0 group-hover/secao:opacity-100 transition-opacity">
                  <BotaoIcone icone={Pencil} titulo="Renomear a seção" onClick={() => iniciarRenomeio(secao)}/>
                  <BotaoIcone icone={Trash2} titulo="Excluir a seção (as etapas ficam)" onClick={() => apagarSecao(secao, etapas.length)} perigo/>
                </div>
              )}
            </div>
            {!colapsada && listaDeEtapas(secao.id, linhas, canManage ? 'Nenhuma etapa nesta seção — arraste uma para cá' : 'Nenhuma etapa nesta seção')}
            {!colapsada && canManage && !filtrando && <AdicionarEtapa recuo={RECUO_ETAPA} onAdicionar={t => addEtapa(t, secao.id)}/>}
          </div>
        )}
      </Draggable>
    );
  };

  const temSecoes = secoes.length > 0;
  // grupo "sem seção": aparece se tem etapa, se não há seções, ou como lugar de soltar durante o arrasto
  const mostraSoltas = soltas.linhas.length > 0 || !temSecoes || arrastando === 'ETAPA';

  return (
    <div className="space-y-3">
      {/* cabeçalho: título, contagem, busca, exibição e % */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-slate-300 font-bold text-sm min-w-0">
          <CheckSquare size={16} className="shrink-0"/> Etapas
          {totalEtapas > 0 && <span className="text-xs font-semibold text-slate-500 truncate">{feitas} de {totalEtapas}</span>}
        </div>
        <div className="flex items-center gap-0.5 shrink-0">
          {totalEtapas > 0 && (
            <button onClick={() => (buscando ? fecharBusca() : setBuscando(true))} title="Buscar e filtrar etapas" aria-label="Buscar e filtrar etapas"
              className={`relative p-1.5 rounded-lg transition-colors ${buscando ? 'text-emerald-300 bg-slate-800' : 'text-slate-500 hover:text-slate-200 hover:bg-slate-800'}`}>
              <Search size={14}/>
              {filtrando && <span className="absolute top-0.5 right-0.5 w-1.5 h-1.5 rounded-full bg-emerald-400"/>}
            </button>
          )}
          <MenuExibir exibicao={exibicao} setExibicao={setExibicao} ocultarConcluidas={ocultarConcluidas}
            alternarOcultarConcluidas={alternarOcultarConcluidas} definirColapsoDeTodas={definirColapsoDeTodas}/>
          {totalEtapas > 0 && <span className="text-sm font-bold text-slate-400 ml-1">{percentual}%</span>}
        </div>
      </div>
      {totalEtapas > 0 && (
        <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
          <div className={`h-full transition-all duration-300 ${percentual === 100 ? 'bg-emerald-500' : 'bg-teal-500'}`} style={{ width: `${percentual}%` }}/>
        </div>
      )}

      {/* busca + chips de filtro */}
      {buscando && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 focus-within:border-emerald-400">
            <Search size={13} className="shrink-0 text-slate-500"/>
            <input autoFocus value={busca} onChange={e => setBusca(e.target.value)} onKeyDown={e => { if (e.key === 'Escape') fecharBusca(); }}
              placeholder="Buscar nas etapas e descrições..." className="flex-1 min-w-0 bg-transparent text-xs text-slate-100 placeholder:text-slate-500 outline-none"/>
            <button onClick={fecharBusca} title="Fechar busca" className="text-slate-500 hover:text-slate-200"><X size={13}/></button>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {FILTROS.map(f => <button key={f.val} onClick={() => alternarFiltro(f.val)} className={chip(filtros.includes(f.val))}>{f.label}</button>)}
          </div>
        </div>
      )}

      {/* onBeforeCapture roda antes da biblioteca medir a tela: é a hora de
          fazer aparecer os lugares extras de soltar (grupo "sem seção" vazio,
          etapas sem sub-etapas). flushSync garante que já estejam no DOM. */}
      <DragDropContext onBeforeCapture={b => flushSync(() => { setAbertaId(null); setArrastando(TIPO_DO_ARRASTO[b.draggableId.split(':')[0]]); })}
        onDragEnd={onDragEnd}>
        {/* etapas sem seção (no topo) */}
        {mostraSoltas && listaDeEtapas('', soltas.linhas, temSecoes && soltas.linhas.length === 0 ? 'Solte aqui para tirar da seção' : null)}
        {mostraSoltas && canManage && !filtrando && (!temSecoes || soltas.linhas.length > 0) && (
          <AdicionarEtapa onAdicionar={t => addEtapa(t, null)} recuo={totalEtapas > 0 ? RECUO_ETAPA : 4}/>
        )}

        {/* seções */}
        <Droppable droppableId="secoes:" type="SECAO" isDropDisabled={!podeArrastar}>
          {(dp) => (
            <div ref={dp.innerRef} {...dp.droppableProps}>
              {gruposDeSecao.map(blocoSecao)}
              {dp.placeholder}
            </div>
          )}
        </Droppable>
      </DragDropContext>

      {nadaEncontrado && <div className="py-4 text-center text-xs text-slate-500">Nenhuma etapa encontrada</div>}
      {totalOcultas > 0 && (
        <button onClick={alternarOcultarConcluidas}
          className="w-full flex items-center justify-center gap-1.5 py-1.5 rounded-lg text-[10px] font-bold text-slate-500 hover:text-emerald-400 hover:bg-slate-800/60 transition-colors">
          <Eye size={12}/>
          {totalOcultas} concluída{totalOcultas !== 1 ? 's' : ''} oculta{totalOcultas !== 1 ? 's' : ''} · mostrar
        </button>
      )}

      {/* nova seção */}
      {canManage && !filtrando && (
        <div className="pt-2 border-t border-slate-800/70">
          <button onClick={novaSecao}
            className="flex items-center gap-1.5 px-2 py-1.5 rounded-lg text-xs font-bold text-slate-400 hover:text-emerald-400 hover:bg-slate-800/60 transition-colors">
            <Heading size={13}/> Nova seção
          </button>
        </div>
      )}
    </div>
  );
}
