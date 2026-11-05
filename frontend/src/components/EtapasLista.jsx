// Lista de etapas do card (layout novo): concluir, abrir detalhes (descrição,
// responsável, prazo), sub-etapas, busca/filtros e opções de exibição.

import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { AlignLeft, Calendar, Check, CheckCircle2, CheckSquare, ChevronDown, ChevronRight, ChevronUp, Circle, Eye, ListTree, Search, SlidersHorizontal, X } from 'lucide-react';
import { renderTextWithLinks, userColor } from '../constants.jsx';
import { API, authFetch } from '../api.js';
import { usePreferencia } from '../preferencias.js';

// opções de exibição padrão (a pessoa muda no menu e fica salvo)
const EXIBICAO_PADRAO = { descricoes: true, etiquetas: false, densidade: 'confortavel' };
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

// selo do prazo: vermelho se vencido, amarelo se é hoje
function Prazo({ prazo, concluido, hoje }) {
  const [, m, d] = prazo.split('-');
  const cor = concluido ? 'text-slate-500 bg-slate-800'
    : prazo < hoje ? 'text-red-300 bg-red-500/15'
    : prazo === hoje ? 'text-amber-300 bg-amber-500/15'
    : 'text-slate-300 bg-slate-800';
  const texto = prazo === hoje ? 'Hoje' : `${d}/${m}`;
  return (
    <span title={prazo < hoje && !concluido ? 'Prazo vencido' : 'Prazo'}
      className={`flex items-center gap-1 text-[10px] font-bold px-1.5 py-0.5 rounded-full whitespace-nowrap ${cor}`}>
      <Calendar size={10}/> {texto}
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
  // a cada mudança de texto, ajusta a altura antes de pintar (sem piscar)
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${el.scrollHeight}px`;
  }, [value]);
  return <textarea ref={ref} rows={2} value={value} onChange={onChange} {...props}/>;
}

// Menu "Exibição" (ícone de sliders): descrições, etiquetas, ocultar concluídas,
// espaçamento, minimizar/expandir todas e voltar ao layout antigo.
function MenuExibir({ exibicao, setExibicao, ocultarConcluidas, alternarOcultarConcluidas, temSubetapas, definirColapsoDeTodas, onLayoutAntigo }) {
  const [aberto, setAberto] = useState(false);
  const caixa = useRef(null);
  // fecha com clique fora ou Esc
  useEffect(() => {
    if (!aberto) return undefined;
    const fora = (e) => { if (!caixa.current?.contains(e.target)) setAberto(false); };
    const tecla = (e) => { if (e.key === 'Escape') setAberto(false); };
    document.addEventListener('mousedown', fora);
    document.addEventListener('keydown', tecla);
    return () => { document.removeEventListener('mousedown', fora); document.removeEventListener('keydown', tecla); };
  }, [aberto]);

  // linha do menu com checkbox
  const opcao = (label, ligado, onClick) => (
    <button onClick={onClick} className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-xs text-left text-slate-200 hover:bg-white/5">
      <span className={`w-4 h-4 shrink-0 rounded border flex items-center justify-center ${ligado ? 'bg-emerald-500 border-emerald-500' : 'border-slate-600'}`}>
        {ligado && <Check size={11} className="text-white"/>}
      </span>
      {label}
    </button>
  );
  const alternar = (campo) => setExibicao({ ...exibicao, [campo]: !exibicao[campo] });

  return (
    <div ref={caixa} className="relative">
      <button onClick={() => setAberto(a => !a)} title="Como mostrar as etapas" aria-label="Exibição das etapas"
        className={`p-1.5 rounded-lg transition-colors ${aberto ? 'text-emerald-300 bg-slate-800' : 'text-slate-500 hover:text-slate-200 hover:bg-slate-800'}`}>
        <SlidersHorizontal size={14}/>
      </button>
      {aberto && (
        <div className="absolute right-0 top-full mt-1.5 w-64 z-40 p-1.5 rounded-xl border border-slate-700 bg-slate-900 shadow-2xl shadow-black/50">
          {opcao('Mostrar descrição na lista', exibicao.descricoes, () => alternar('descricoes'))}
          {opcao('Mostrar quem criou e concluiu', exibicao.etiquetas, () => alternar('etiquetas'))}
          {opcao('Ocultar concluídas', ocultarConcluidas, alternarOcultarConcluidas)}
          <div className="flex items-center gap-1 px-2.5 py-1.5">
            <span className="flex-1 text-xs text-slate-400">Espaçamento</span>
            {[['compacto', 'Compacto'], ['confortavel', 'Confortável']].map(([val, label]) => (
              <button key={val} onClick={() => setExibicao({ ...exibicao, densidade: val })} className={chip(exibicao.densidade === val)}>{label}</button>
            ))}
          </div>
          {temSubetapas && (
            <div className="flex gap-1 px-2.5 py-1.5">
              <button onClick={() => definirColapsoDeTodas(true)} className={chip(false)}>Minimizar todas</button>
              <button onClick={() => definirColapsoDeTodas(false)} className={chip(false)}>Expandir todas</button>
            </div>
          )}
          <div className="border-t border-slate-800 mt-1 pt-1">
            <button onClick={onLayoutAntigo} className="w-full px-2.5 py-1.5 rounded-lg text-left text-[11px] text-slate-500 hover:text-slate-200 hover:bg-white/5">
              Voltar ao layout antigo
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

// Layout novo da lista de etapas (em teste ao lado do antigo). Clicar numa
// etapa abre os detalhes ali mesmo: descrição, responsável, prazo e, na
// etapa, a caixa de nova sub-etapa.
export default function EtapasLista({
  card, checklist, setChecklist, user, pessoas, canManage, canComplete, novoId, percentual,
  colapsadas, alternarColapso, definirColapsoDeTodas, ocultarConcluidas, alternarOcultarConcluidas,
  onEditar, onLayoutAntigo,
}) {
  const [exibicaoSalva, setExibicao] = usePreferencia('kyndo_etapas_exibicao', EXIBICAO_PADRAO);
  const exibicao = { ...EXIBICAO_PADRAO, ...exibicaoSalva };  // completa com o padrão o que faltar no salvo
  const [abertaId, setAbertaId] = useState(null);  // etapa com o detalhe aberto
  const [focarTitulo, setFocarTitulo] = useState(false);  // abriu clicando no título → foca o campo
  const [titulo, setTitulo] = useState('');  // título em edição da etapa aberta
  const [novaSub, setNovaSub] = useState('');
  const [novaEtapa, setNovaEtapa] = useState('');
  const [buscando, setBuscando] = useState(false);  // barra de busca aberta?
  const [busca, setBusca] = useState('');
  const [filtros, setFiltros] = useState([]);  // chips ligados (FILTROS)

  // Detalhe aberto fecha com clique fora dele ou Esc — salvando o título que
  // estava sendo editado, porque o campo some antes de perder o foco.
  const abertaRef = useRef(null);
  useEffect(() => {
    if (!abertaId) return undefined;
    const fechar = () => {
      for (const i of checklist) {
        for (const no of [i, ...(i.subetapas || [])]) {
          if (no.id === abertaId && titulo.trim() && titulo.trim() !== no.texto) {
            setChecklist(cl => cl.map(x => (x.id === no.id ? { ...x, texto: titulo.trim() }
              : { ...x, subetapas: (x.subetapas || []).map(s => (s.id === no.id ? { ...s, texto: titulo.trim() } : s)) })));
          }
        }
      }
      setAbertaId(null);
    };
    const fora = (e) => { if (abertaRef.current && !abertaRef.current.contains(e.target)) fechar(); };
    const tecla = (e) => { if (e.key === 'Escape') fechar(); };
    document.addEventListener('mousedown', fora);
    document.addEventListener('keydown', tecla);
    return () => { document.removeEventListener('mousedown', fora); document.removeEventListener('keydown', tecla); };
  }, [abertaId, titulo, checklist, setChecklist]);

  const hoje = hojeISO();
  const compacto = exibicao.densidade === 'compacto';
  const temSubetapas = checklist.some(i => (i.subetapas || []).length > 0);

  // Muda um nó (etapa ou sub-etapa) pelo id, onde quer que ele esteja.
  const atualizar = (id, mudar) => setChecklist(cl => cl.map(i => (i.id === id
    ? { ...i, ...mudar(i) }
    : { ...i, subetapas: (i.subetapas || []).map(s => (s.id === id ? { ...s, ...mudar(s) } : s)) })));

  // marca/desmarca e guarda quem concluiu
  const alternarConclusao = (no, pai) => {
    const feito = !no.concluido;
    if (pai) { atualizar(no.id, () => ({ concluido: feito, concluidoPor: feito ? user.nome : null })); return; }
    // Concluir a etapa conclui as sub-etapas; reabrir não mexe nelas (igual ao layout antigo).
    atualizar(no.id, i => ({
      concluido: feito, concluidoPor: feito ? user.nome : null,
      subetapas: feito ? (i.subetapas || []).map(s => ({ ...s, concluido: true, concluidoPor: s.concluidoPor || user.nome })) : i.subetapas,
    }));
  };

  // abre/fecha o detalhe; se a descrição era novidade, avisa o servidor que foi vista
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

  // sub-etapa nova; expande a etapa se estava minimizada
  const addSub = (item) => {
    if (!novaSub.trim()) return;
    atualizar(item.id, i => ({ subetapas: [...(i.subetapas || []), { id: novoId('sub'), texto: novaSub.trim(), concluido: false, criador: user.nome }] }));
    setNovaSub('');
    if (colapsadas[item.id]) alternarColapso(item.id);
  };

  const addEtapa = () => {
    if (!novaEtapa.trim()) return;
    setChecklist(cl => [...cl, { id: novoId('sub'), texto: novaEtapa.trim(), concluido: false, criador: user.nome }]);
    setNovaEtapa('');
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
  const ocultando = ocultarConcluidas;
  // grupos visíveis: etapa + sub-etapas que passam; `contexto` = etapa só de referência (apagada)
  const grupos = [];
  for (const item of checklist) {
    if (ocultando && item.concluido) continue;
    const subs = (item.subetapas || []).filter(s => !(ocultando && s.concluido) && (!filtrando || passa(s, item)));
    const itemPassa = !filtrando || passa(item, null);
    if (itemPassa || subs.length) grupos.push({ item, subs, contexto: !itemPassa });
  }
  // quantas concluídas estão escondidas (pro botão "mostrar")
  const ocultasEtapas = checklist.filter(i => i.concluido).length;
  const ocultasSubs = checklist.filter(i => !i.concluido).reduce((n, i) => n + (i.subetapas || []).filter(s => s.concluido).length, 0);
  const totalOcultas = ocultasEtapas + ocultasSubs;
  const alternarFiltro = (val) => setFiltros(f => (f.includes(val) ? f.filter(x => x !== val) : [...f, val]));
  const fecharBusca = () => { setBuscando(false); setBusca(''); setFiltros([]); };

  // ------------------------------------------------------------ linha
  // chips de quem criou e quem concluiu (um só, se foi a mesma pessoa)
  const etiquetas = (no) => (
    no.concluido && no.concluidoPor && no.concluidoPor === no.criador
      ? <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-full whitespace-nowrap ring-1 ring-emerald-400 ${userColor(no.concluidoPor)}`}>✓ {no.concluidoPor}</span>
      : <>
          {no.criador && <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-full whitespace-nowrap ${userColor(no.criador)}`}>{no.criador}</span>}
          {no.concluido && no.concluidoPor && <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-full whitespace-nowrap ring-1 ring-emerald-400 ${userColor(no.concluidoPor)}`}>✓ {no.concluidoPor}</span>}
        </>
  );

  // painel aberto embaixo da etapa: descrição, responsável, prazo e nova sub-etapa
  // (quem não gerencia só vê, sem editar)
  const detalhe = (no, pai) => {
    // garante que o responsável atual aparece no select mesmo se saiu da lista
    const opcoesPessoas = [...new Set([...pessoas, ...(no.responsavel ? [no.responsavel] : [])])];
    const campo = 'bg-slate-950 border border-slate-700 rounded-lg text-xs text-slate-100 outline-none focus:border-emerald-400';
    return (
      <div className="mt-2 space-y-2.5" onClick={e => e.stopPropagation()}>
        {/* descrição */}
        {canManage ? (
          <TextoCrescente value={no.notas || ''} onChange={e => atualizar(no.id, () => ({ notas: e.target.value }))}
            placeholder={`Descrição da ${pai ? 'sub-etapa' : 'etapa'}: detalhes, materiais, contatos...`}
            className={`w-full p-2.5 resize-none leading-relaxed text-sm ${campo}`}/>
        ) : (
          <div className="text-sm text-slate-300 whitespace-pre-wrap break-words leading-relaxed">
            {temTexto(no.notas) ? renderTextWithLinks(no.notas) : <span className="text-slate-500 italic">Sem descrição.</span>}
          </div>
        )}
        {/* responsável e prazo */}
        <div className="flex flex-wrap items-center gap-2">
          {canManage ? (
            <>
              <label className="flex items-center gap-1.5 text-[11px] text-slate-400">
                Responsável
                <select value={no.responsavel || ''} onChange={e => atualizar(no.id, () => ({ responsavel: e.target.value }))}
                  className={`px-2 py-1 ${campo}`}>
                  <option value="">{pai?.responsavel ? `Mesmo da etapa (${pai.responsavel})` : 'Ninguém'}</option>
                  {opcoesPessoas.map(n => <option key={n} value={n}>{n === user.nome ? `${n} (você)` : n}</option>)}
                </select>
              </label>
              <label className="flex items-center gap-1.5 text-[11px] text-slate-400">
                Prazo
                <input type="date" value={no.prazo || ''} onChange={e => atualizar(no.id, () => ({ prazo: e.target.value }))}
                  className={`px-2 py-1 [color-scheme:dark] ${campo}`}/>
                {no.prazo && (
                  <button onClick={() => atualizar(no.id, () => ({ prazo: '' }))} title="Tirar o prazo" className="p-0.5 text-slate-500 hover:text-slate-200"><X size={12}/></button>
                )}
              </label>
            </>
          ) : (
            <>
              {(no.responsavel || pai?.responsavel) && <span className="text-[11px] text-slate-400">Responsável: <span className="text-slate-200 font-bold">{no.responsavel || pai.responsavel}</span></span>}
              {no.prazo && <span className="text-[11px] text-slate-400">Prazo: <span className="text-slate-200 font-bold">{no.prazo.split('-').reverse().join('/')}</span></span>}
            </>
          )}
        </div>
        {/* nova sub-etapa (só em etapa) */}
        {!pai && canManage && (
          <div className="flex gap-2">
            <input value={novaSub} onChange={e => setNovaSub(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') addSub(no); }}
              placeholder="Adicionar sub-etapa..." className={`flex-1 min-w-0 px-2.5 py-1.5 ${campo}`}/>
            <button onClick={() => addSub(no)} className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg text-xs font-bold">Add</button>
          </div>
        )}
        {/* rodapé: quem criou/concluiu + Fechar */}
        <div className="flex items-center justify-between gap-2">
          <div className="text-[10px] text-slate-500">
            {no.criador && <>Criada por {no.criador}</>}
            {no.concluido && no.concluidoPor && <> · concluída por {no.concluidoPor}</>}
          </div>
          <button onClick={() => setAbertaId(null)}
            className="shrink-0 flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-bold text-slate-400 hover:text-slate-100 hover:bg-white/5">
            <ChevronUp size={13}/> Fechar
          </button>
        </div>
      </div>
    );
  };

  // uma etapa/sub-etapa da lista (`pai` = etapa-mãe, quando é sub-etapa)
  const linha = (no, pai, { contexto = false, subsTotais = [] } = {}) => {
    const aberta = abertaId === no.id;
    const colapsada = !pai && !filtrando && !!colapsadas[no.id];
    const temDesc = temTexto(no.notas);
    const responsavel = no.responsavel || pai?.responsavel;
    const editandoTitulo = aberta && canManage;
    return (
      <div key={no.id} id={`etapa-${no.id}`} ref={aberta ? abertaRef : undefined}
        className={`group/linha rounded-lg transition-colors ${compacto ? 'px-1.5 py-0.5' : 'px-2 py-1.5'} ${aberta ? 'bg-slate-800/70 ring-1 ring-slate-700' : 'hover:bg-slate-800/40'} ${contexto ? 'opacity-50' : ''}`}>
        <div className="flex items-start gap-2 cursor-pointer" onClick={() => abrir(no)}>
          {/* setinha de minimizar (só etapa com sub-etapas) */}
          {!pai && (subsTotais.length > 0 ? (
            <button onClick={e => { e.stopPropagation(); alternarColapso(no.id); }} disabled={filtrando}
              title={colapsada ? 'Mostrar sub-etapas' : 'Esconder sub-etapas'}
              className="shrink-0 mt-0.5 -ml-1 p-0.5 text-slate-500 hover:text-emerald-400 disabled:opacity-30">
              {colapsada ? <ChevronRight size={14}/> : <ChevronDown size={14}/>}
            </button>
          ) : <span className="shrink-0 -ml-1 w-[18px]"/>)}
          {/* bolinha de concluir */}
          <button disabled={!canComplete} onClick={e => { e.stopPropagation(); alternarConclusao(no, pai); }}
            title={no.concluido ? 'Reabrir' : 'Concluir'}
            className={`shrink-0 mt-0.5 ${canComplete ? 'hover:scale-110 transition-transform' : 'cursor-default'}`}>
            {no.concluido ? <CheckCircle2 size={16} className="text-emerald-500"/> : <Circle size={16} className="text-slate-600"/>}
          </button>
          {/* título (vira campo quando aberta) + 1ª linha da descrição */}
          <div className="flex-1 min-w-0">
            {editandoTitulo ? (
              <input value={titulo} autoFocus={focarTitulo} onClick={e => e.stopPropagation()}
                onChange={e => setTitulo(e.target.value)} onBlur={() => salvarTitulo(no)}
                onKeyDown={e => {
                  if (e.key === 'Enter') e.target.blur();
                  // Esc no título desfaz a edição e fecha, sem passar pelo fechar-e-salvar de fora.
                  if (e.key === 'Escape') { e.stopPropagation(); setTitulo(no.texto); setAbertaId(null); }
                }}
                className="w-full text-sm font-semibold bg-transparent text-slate-100 border-b border-transparent hover:border-slate-600 focus:border-emerald-400 outline-none py-0"/>
            ) : (
              <span onClick={e => { e.stopPropagation(); abrir(no, { noTitulo: true }); }}
                className={`block text-sm break-words ${no.concluido ? 'text-slate-500 line-through' : pai ? 'text-slate-300' : 'text-slate-100 font-medium'}`}>
                {no.texto}
              </span>
            )}
            {!aberta && exibicao.descricoes && temDesc && (
              <p className="text-xs text-slate-500 truncate mt-0.5">{no.notas.trim().split('\n')[0]}</p>
            )}
          </div>
          {/* à direita: ícones, prazo, responsável, etiquetas e setinha */}
          <div className="flex items-center gap-1 shrink-0 mt-0.5">
            {!aberta && !exibicao.descricoes && temDesc && <span title="Tem descrição"><AlignLeft size={13} className="text-slate-500"/></span>}
            {no.notas_nao_vista && !aberta && <span className="w-2 h-2 rounded-full bg-red-500 animate-pulse" title="Descrição nova que você ainda não viu"/>}
            {colapsada && (
              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded-full bg-slate-800 text-slate-400">
                {subsTotais.filter(s => s.concluido).length}/{subsTotais.length}
              </span>
            )}
            {no.prazo && <Prazo prazo={no.prazo} concluido={no.concluido} hoje={hoje}/>}
            {responsavel && <Avatar nome={responsavel} herdado={!no.responsavel}/>}
            {exibicao.etiquetas && etiquetas(no)}
            <button onClick={e => { e.stopPropagation(); abrir(no); }} aria-expanded={aberta}
              title={aberta ? 'Fechar detalhes' : 'Ver descrição, responsável e prazo'}
              className={`p-0.5 -mr-0.5 rounded transition-colors ${aberta ? 'text-emerald-400' : 'text-slate-500 group-hover/linha:text-slate-200'}`}>
              <ChevronDown size={16} className={`transition-transform ${aberta ? '' : '-rotate-90'}`}/>
            </button>
          </div>
        </div>
        {aberta && <div className={pai ? 'pl-6' : 'pl-[46px]'}>{detalhe(no, pai)}</div>}
      </div>
    );
  };

  return (
    <div className="space-y-3">
      {/* cabeçalho: título, busca, exibição, Organizar e % */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-slate-300 font-bold text-sm shrink-0"><CheckSquare size={16}/> Etapas</div>
        <div className="flex items-center gap-0.5 min-w-0">
          {checklist.length > 0 && (
            <button onClick={() => (buscando ? fecharBusca() : setBuscando(true))} title="Buscar e filtrar etapas" aria-label="Buscar e filtrar etapas"
              className={`relative p-1.5 rounded-lg transition-colors ${buscando ? 'text-emerald-300 bg-slate-800' : 'text-slate-500 hover:text-slate-200 hover:bg-slate-800'}`}>
              <Search size={14}/>
              {filtrando && <span className="absolute top-0.5 right-0.5 w-1.5 h-1.5 rounded-full bg-emerald-400"/>}
            </button>
          )}
          <MenuExibir exibicao={exibicao} setExibicao={setExibicao} ocultarConcluidas={ocultarConcluidas}
            alternarOcultarConcluidas={alternarOcultarConcluidas} temSubetapas={temSubetapas}
            definirColapsoDeTodas={definirColapsoDeTodas} onLayoutAntigo={onLayoutAntigo}/>
          {canManage && checklist.length > 0 && (
            <button onClick={onEditar} title="Reordenar, indentar e excluir etapas"
              className="flex items-center gap-1 px-2 py-1 rounded-lg text-[10px] font-bold text-slate-400 hover:text-emerald-400 hover:bg-slate-800 transition-colors">
              <ListTree size={13}/> Organizar
            </button>
          )}
          {checklist.length > 0 && <span className="text-sm font-bold text-slate-400 ml-1 shrink-0">{percentual}%</span>}
        </div>
      </div>
      {/* barra de progresso */}
      {checklist.length > 0 && (
        <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
          <div className={`h-full transition-all duration-300 ${percentual === 100 ? 'bg-emerald-500' : 'bg-teal-500'}`} style={{ width: `${percentual}%` }}/>
        </div>
      )}

      {/* barra de busca + chips de filtro */}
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

      {/* a lista: cada etapa com as sub-etapas recuadas embaixo */}
      <div className={compacto ? 'space-y-0' : 'space-y-0.5'}>
        {grupos.map(({ item, subs, contexto }) => {
          const subsTotais = item.subetapas || [];
          const colapsada = !filtrando && !!colapsadas[item.id];
          return (
            <div key={item.id}>
              {linha(item, null, { contexto, subsTotais })}
              {subs.length > 0 && !colapsada && (
                <div className={`ml-[30px] pl-2 border-l-2 border-slate-800 ${compacto ? '' : 'space-y-0.5 my-0.5'}`}>
                  {subs.map(s => linha(s, item))}
                </div>
              )}
            </div>
          );
        })}
        {filtrando && grupos.length === 0 && (
          <div className="py-4 text-center text-xs text-slate-500">Nenhuma etapa encontrada</div>
        )}
        {ocultando && totalOcultas > 0 && (
          <button onClick={alternarOcultarConcluidas}
            className="w-full flex items-center justify-center gap-1.5 mt-2 py-1.5 rounded-lg text-[10px] font-bold text-slate-500 hover:text-emerald-400 hover:bg-slate-800/60 transition-colors">
            <Eye size={12}/>
            {totalOcultas} concluída{totalOcultas !== 1 ? 's' : ''} oculta{totalOcultas !== 1 ? 's' : ''} · mostrar
          </button>
        )}
      </div>

      {/* adicionar etapa nova */}
      {canManage && (
        <div className="flex items-center gap-2 pt-1">
          <input value={novaEtapa} onChange={e => setNovaEtapa(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') addEtapa(); }}
            className="flex-grow min-w-0 p-2 bg-slate-800 text-slate-100 border border-slate-700 rounded-lg text-sm outline-none focus:border-emerald-400" placeholder="Adicionar etapa..."/>
          <button onClick={addEtapa} className="shrink-0 px-4 py-2 bg-emerald-600 text-white rounded-lg text-xs font-bold shadow-md">Add</button>
        </div>
      )}
    </div>
  );
}
