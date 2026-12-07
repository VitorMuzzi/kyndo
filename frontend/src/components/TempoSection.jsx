// Seção "Tempo" do card: iniciar/parar o cronômetro (com a observação do
// período rodando), totais por tarefa e por pessoa, filtros de período/pessoa
// e os períodos trabalhados (mover, anotar, apagar).

import React, { useEffect, useState } from 'react';
import { ArrowRightLeft, MoreHorizontal, Pencil, Play, SlidersHorizontal, Square, Timer, Trash2, X } from 'lucide-react';
import { API, authFetch } from '../api.js';
import { userColor } from '../constants.jsx';
import { MAX_OBSERVACAO, anotarPeriodo, buscarCronometroAtual, formatarDuracao, formatarRelogio, iniciarCronometro, pararCronometro, segundosDesde, useAgora, useDecorrido } from '../cronometro.js';
import { useTarefasOcultas } from '../tarefasOcultas.js';
import ObservacaoCronometro from './ObservacaoCronometro.jsx';
import SeletorDeTarefa, { BotaoOcultar, IconeEtapa } from './SeletorDeTarefa.jsx';

const SEM_ETAPA = '';  // id do grupo "card inteiro (sem etapa)"
const TUDO = '*';  // quem não vê etapas: um grupo só, o card inteiro
const RECUO = '    ↳ ';  // espaço comum some dentro de <option>

// "14:30"
const hora = (d) => d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });

// "qui, 23/10" — com o ano só quando não é o ano corrente.
const rotuloDoDia = (d) => {
  const dia = d.toLocaleDateString('pt-BR', { weekday: 'short' }).replace('.', '');
  const data = d.toLocaleDateString('pt-BR', d.getFullYear() === new Date().getFullYear()
    ? { day: '2-digit', month: '2-digit' } : { day: '2-digit', month: '2-digit', year: 'numeric' });
  return `${dia}, ${data}`;
};

// Fim em outro dia leva a data junto: "23:10 → 25/10 01:30".
const fimDoPeriodo = (inicio, fim) => {
  const b = new Date(fim);
  if (Number.isNaN(b.getTime())) return '';
  return new Date(inicio).toDateString() === b.toDateString()
    ? hora(b)
    : `${b.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' })} ${hora(b)}`;
};

// Etapas e sub-etapas numa lista só, na ordem do card, pra escolha e pra nome.
const listarEtapas = (checklist) => {
  const lista = [];
  for (const item of checklist || []) {
    lista.push({ id: item.id, texto: item.texto, nivel: 0, concluido: !!item.concluido });
    for (const sub of item.subetapas || []) lista.push({ id: sub.id, texto: sub.texto, nivel: 1, concluido: !!sub.concluido });
  }
  return lista;
};

// data local → "aaaa-mm-dd"; diasAtras(6) = 6 dias antes de hoje
const isoDia = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const diasAtras = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return isoDia(d); };

// chips de período do filtro
const PERIODOS = [
  { val: 'tudo', label: 'Tudo' },
  { val: 'hoje', label: 'Hoje' },
  { val: '7', label: '7 dias' },
  { val: '30', label: '30 dias' },
  { val: 'datas', label: 'Datas...' },
];

// [desde, ate] em AAAA-MM-DD; vazio = sem limite daquele lado.
const intervaloDoPeriodo = (periodo, datas) => {
  const hoje = isoDia(new Date());
  if (periodo === 'hoje') return [hoje, hoje];
  if (periodo === '7') return [diasAtras(6), hoje];
  if (periodo === '30') return [diasAtras(29), hoje];
  if (periodo === 'datas') return [datas.desde, datas.ate];
  return ['', ''];
};

// classes dos chips de filtro (ligado/desligado)
const CHIP = 'px-2 py-1 rounded-full text-[10px] font-bold border transition-colors';
const chip = (ativo) => `${CHIP} ${ativo ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-200' : 'border-slate-700 text-slate-400 hover:text-slate-200'}`;

// texto da etapa no <select> de mover período (recuo + ✓ se concluída)
const opcaoDeEtapa = (e) => `${e.nivel === 1 ? RECUO : ''}${e.concluido ? '✓ ' : ''}${e.texto}`;

// `checklist` é o da tela, com o que ainda não foi salvo: dá pra ligar o
// cronômetro numa etapa recém-criada sem antes clicar em "Salvar Tudo".
export default function TempoSection({ cardId, usuario, checklist, mostrarEtapas, cronometro, onCronometroChange }) {
  const [dados, setDados] = useState(null);  // resposta do servidor (totais, registros...)
  const [etapaEscolhida, setEtapaEscolhida] = useState('');  // onde o próximo cronômetro vai contar
  const [erro, setErro] = useState('');
  const [aberta, setAberta] = useState(null);  // tarefa com o histórico de períodos aberto
  const [filtrosAbertos, setFiltrosAbertos] = useState(false);
  const [periodo, setPeriodo] = useState('tudo');
  const [datas, setDatas] = useState({ desde: '', ate: '' });  // usado com periodo 'datas'
  const [pessoa, setPessoa] = useState('');  // filtro por pessoa ('' = todos)
  const [verOcultas, setVerOcultas] = useState(false);
  const [ocultas, alternarOculta] = useTarefasOcultas(usuario, cardId);
  const [editandoObs, setEditandoObs] = useState(null);  // { id, texto } do período com a observação aberta pra editar

  const [desde, ate] = intervaloDoPeriodo(periodo, datas);
  // query string do filtro (só com o que está preenchido)
  const consulta = new URLSearchParams(Object.entries({ desde, ate, usuario: pessoa }).filter(([, v]) => v)).toString();
  const filtrando = consulta !== '';

  // meu cronômetro está rodando neste card?
  const rodandoAqui = cronometro?.card_id === cardId;
  const decorrido = useDecorrido(rodandoAqui ? cronometro : null);
  const agora = useAgora(rodandoAqui);
  const etapas = listarEtapas(checklist);
  const usaEtapas = mostrarEtapas && etapas.length > 0;
  // A etapa escolhida pode ter sido apagada da tela depois.
  const etapaValida = etapas.some(e => e.id === etapaEscolhida) ? etapaEscolhida : '';

  // busca o tempo do card com o filtro atual
  const carregar = () => {
    authFetch(`${API}/cards/${cardId}/tempo${consulta ? `?${consulta}` : ''}`)
      .then(r => (r.ok ? r.json() : null))
      .then(d => setDados(d ? { ...d, recebidoEm: Date.now() } : null));
  };

  // Recarrega quando o cronômetro liga, desliga ou troca de card, e quando o filtro muda.
  useEffect(carregar, [cardId, cronometro?.id, consulta]);

  // inicia na etapa escolhida (o servidor encerra outro que estiver rodando)
  const iniciar = async () => {
    setErro('');
    try {
      onCronometroChange(await iniciarCronometro(cardId, etapaValida));
    } catch (e) {
      setErro(e.message);
    }
  };

  const parar = async () => {
    setErro('');
    try {
      await pararCronometro();
      onCronometroChange(null);
    } catch (e) {
      setErro(e.message);
    }
  };

  // Mover um período próprio para outra tarefa (ou para "sem etapa").
  const moverPeriodo = async (id, itemId) => {
    setErro('');
    const res = await authFetch(`${API}/tempo/${id}`, { method: 'PUT', body: JSON.stringify({ item_id: itemId || null }) });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      setErro(data.detail || 'Não foi possível mover o período.');
      return;
    }
    // O que está rodando mostra a etapa no cronômetro flutuante também.
    if (cronometro?.id === id) {
      const atual = await buscarCronometroAtual();
      if (atual !== undefined) onCronometroChange(atual);
    }
    carregar();
  };

  // grava a observação editada num período meu do histórico
  const salvarObsPeriodo = async () => {
    const { id, texto } = editandoObs;
    setEditandoObs(null);
    setErro('');
    try {
      const gravada = await anotarPeriodo(id, texto);
      // o que está rodando mostra a observação no campo de cima e na pílula também
      onCronometroChange(atual => (atual?.id === id ? { ...atual, observacao: gravada } : atual));
      carregar();
    } catch (e) {
      setErro(e.message);
    }
  };

  // apaga um período meu; se era o que está rodando, o cronômetro some
  const apagarPeriodo = async (id) => {
    if (!window.confirm('Apagar este período de tempo?')) return;
    const res = await authFetch(`${API}/tempo/${id}`, { method: 'DELETE' });
    if (!res.ok) { setErro('Não foi possível apagar o período.'); return; }
    if (cronometro?.id === id) onCronometroChange(null);
    else carregar();
  };

  // Os totais vêm do servidor na hora da busca; o cronômetro próprio rodando
  // aqui continua somando na tela até a próxima busca — se o filtro inclui
  // hoje e a própria pessoa.
  const hoje = isoDia(new Date());
  const contaAoVivo = rodandoAqui && (!desde || desde <= hoje) && (!ate || ate >= hoje) && (!pessoa || pessoa === usuario);
  const extra = contaAoVivo && dados ? segundosDesde(dados, agora) : 0;
  const total = (dados?.total_segundos || 0) + extra;
  const registros = dados?.registros || [];

  // A linha de quem está com o cronômetro rodando aqui soma ao vivo, como o total.
  const porPessoa = (dados?.por_pessoa || [])
    .map(p => (p.usuario === usuario ? { ...p, segundos: p.segundos + extra } : p))
    .sort((a, b) => b.segundos - a.segundos);
  if (contaAoVivo && dados && !porPessoa.some(p => p.usuario === usuario)) porPessoa.push({ usuario, segundos: extra });
  const maxPessoa = Math.max(1, ...porPessoa.map(p => p.segundos));

  // Por tarefa: o tempo de todas as vezes que alguém trabalhou nela, somado.
  // Cada etapa é um grupo com as sub-etapas dela; o total do grupo soma as
  // sub-etapas. O total por tarefa é de todo mundo; os períodos (horários)
  // seguem a mesma regra do servidor — os seus, ou de todos com ver_tempo_equipe.
  let grupos = [];
  if (dados && total > 0) {
    if (usaEtapas) {
      const porEtapa = { ...dados.por_etapa };
      if (contaAoVivo && cronometro.item_id) porEtapa[cronometro.item_id] = (porEtapa[cronometro.item_id] || 0) + extra;
      const conhecidas = new Set(etapas.map(e => e.id));
      // um grupo por etapa que tem tempo; etapas apagadas e "sem etapa" vão no fim
      grupos = (checklist || []).map(item => {
        const subs = (item.subetapas || []).filter(s => porEtapa[s.id] > 0)
          .map(s => ({ id: s.id, texto: s.texto, concluido: !!s.concluido, segundos: porEtapa[s.id] }));
        const proprio = porEtapa[item.id] || 0;
        return { id: item.id, texto: item.texto, concluido: !!item.concluido, proprio, subs,
                 segundos: proprio + subs.reduce((s, x) => s + x.segundos, 0) };
      }).filter(g => g.segundos > 0);
      for (const id of Object.keys(porEtapa).filter(id => !conhecidas.has(id) && porEtapa[id] > 0)) {
        grupos.push({ id, texto: 'Etapa removida', removida: true, proprio: porEtapa[id], subs: [], segundos: porEtapa[id] });
      }
      const semEtapa = total - Object.values(porEtapa).reduce((s, v) => s + v, 0);
      if (semEtapa > 0) grupos.push({ id: SEM_ETAPA, texto: 'Card inteiro (sem etapa)', semEtapa: true, proprio: semEtapa, subs: [], segundos: semEtapa });
    } else {
      // sem etapas: um grupo só com tudo
      grupos = [{ id: TUDO, texto: 'Card inteiro', semEtapa: true, proprio: total, subs: [], segundos: total }];
    }
  }

  // Sem ver_tempo_equipe, o servidor só deixa filtrar pela própria pessoa.
  const pessoasDoFiltro = (dados?.pessoas || []).filter(p => dados.pode_ver_equipe || p === usuario);
  // "aaaa-mm-dd" → "dd/mm"
  const dataCurta = (iso) => iso.split('-').reverse().slice(0, 2).join('/');
  // texto curto do filtro ativo, do lado do botão (ex.: "Hoje · Ana")
  const resumoDoFiltro = [
    { hoje: 'Hoje', 7: 'Últimos 7 dias', 30: 'Últimos 30 dias' }[periodo]
      || (desde && ate ? `${dataCurta(desde)} a ${dataCurta(ate)}` : desde ? `Desde ${dataCurta(desde)}` : ate ? `Até ${dataCurta(ate)}` : ''),
    pessoa,
  ].filter(Boolean).join(' · ');
  const limparFiltros = () => { setPeriodo('tudo'); setDatas({ desde: '', ate: '' }); setPessoa(''); };

  // Escondidas por quem olha: somem da lista (a não ser com "mostrar ocultas"),
  // mas o tempo delas continua nos totais.
  const qtdOcultas = grupos.reduce((n, g) => n + (ocultas.has(g.id) ? 1 : g.subs.filter(s => ocultas.has(s.id)).length), 0);
  const gruposVisiveis = verOcultas ? grupos : grupos
    .filter(g => !ocultas.has(g.id))
    .map(g => ({ ...g, subs: g.subs.filter(s => !ocultas.has(s.id)) }))
    .filter(g => g.proprio > 0 || g.subs.length > 0);

  // Períodos de uma tarefa, separados por dia (o mais antigo primeiro).
  const diasDe = (id) => {
    const dias = [];
    for (const r of registros.filter(r => id === TUDO || (r.item_id || SEM_ETAPA) === id).sort((a, b) => a.inicio.localeCompare(b.inicio))) {
      const rotulo = rotuloDoDia(new Date(r.inicio));
      if (dias.at(-1)?.rotulo !== rotulo) dias.push({ rotulo, periodos: [] });
      dias.at(-1).periodos.push(r);
    }
    return dias;
  };
  // id da linha que ganha a bolinha "rodando"
  const tarefaRodando = rodandoAqui ? (usaEtapas ? (cronometro.item_id || SEM_ETAPA) : TUDO) : null;
  // Etapa ainda não salva: o servidor só sabe o nome dela depois do "Salvar Tudo".
  const etapaRodando = rodandoAqui && (etapas.find(e => e.id === cronometro.item_id)?.texto || cronometro.etapa_texto);

  // Uma tarefa (etapa, sub-etapa, card inteiro...) com o "..." que abre os períodos dela.
  const linhaDeTarefa = ({ id, texto, segundos, concluido, sub, etapa, semEtapa, removida, ocultavel = true }) => {
    const dias = diasDe(id);
    const qtd = dias.reduce((s, d) => s + d.periodos.length, 0);
    const expandida = aberta === id;
    const apagado = semEtapa || removida;
    const oculta = ocultavel && ocultas.has(id);
    return (
      <div key={id || 'sem-etapa'}>
        <div className={`group/linha flex items-center gap-2 text-xs px-2 py-1.5 ${expandida ? 'bg-white/5' : ''} ${oculta ? 'opacity-50' : ''}`}>
          {etapa && <IconeEtapa concluido={concluido}/>}
          <span className={`flex-1 min-w-0 truncate ${apagado ? 'text-slate-400 italic' : concluido ? 'text-slate-400' : sub ? 'text-slate-300' : 'text-slate-100 font-semibold'}`}>{texto}</span>
          {tarefaRodando === id && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse shrink-0" title="Cronômetro rodando aqui"/>}
          {ocultavel && id !== TUDO && <BotaoOcultar oculta={oculta} onClick={() => alternarOculta(id)}/>}
          <span className={`font-mono shrink-0 ${sub ? 'text-slate-300' : 'text-slate-100 font-bold'}`}>{formatarDuracao(segundos)}</span>
          <button onClick={() => setAberta(expandida ? null : id)} disabled={qtd === 0}
            title={qtd ? 'Ver quando foi trabalhado' : 'Sem períodos seus aqui'}
            className={`shrink-0 p-0.5 rounded transition-colors ${expandida ? 'text-emerald-300 bg-white/10' : 'text-slate-500 hover:text-slate-200 hover:bg-white/10'} disabled:opacity-30 disabled:hover:bg-transparent`}>
            <MoreHorizontal size={14}/>
          </button>
        </div>
        {/* histórico aberto: períodos agrupados por dia */}
        {expandida && (
          <div className="px-2.5 pt-1.5 pb-2 space-y-2 bg-slate-950/50 border-y border-slate-800">
            <div className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">
              {dados.pode_ver_equipe ? 'Períodos trabalhados' : 'Seus períodos'} ({qtd})
            </div>
            {dias.map(d => (
              <div key={d.rotulo}>
                <div className="text-[10px] font-bold text-slate-400 mb-0.5">{d.rotulo}</div>
                {d.periodos.map(r => (
                  <div key={r.id} className="group">
                  <div className="flex items-center gap-2 text-[11px] pl-2 py-0.5">
                    <span className="font-mono text-slate-300 shrink-0 tabular-nums">
                      {hora(new Date(r.inicio))} → {r.fim ? fimDoPeriodo(r.inicio, r.fim) : <span className="text-emerald-300">agora</span>}
                    </span>
                    {dados.pode_ver_equipe && <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-full truncate min-w-0 ${userColor(r.usuario)}`}>{r.usuario}</span>}
                    <span className="flex-1"/>
                    {r.fim && <span className="font-mono text-slate-400 shrink-0">{formatarDuracao(r.segundos)}</span>}
                    {r.meu && usaEtapas && (
                      // Ícone com o <select> transparente por cima: o clique abre a lista do navegador.
                      <label title="Mover para outra tarefa"
                        className="relative shrink-0 p-0.5 rounded text-slate-500 hover:text-slate-200 hover:bg-white/10 cursor-pointer md:opacity-0 md:group-hover:opacity-100 focus-within:opacity-100 transition-opacity">
                        <ArrowRightLeft size={12}/>
                        <select value={r.item_id || ''} onChange={e => moverPeriodo(r.id, e.target.value)}
                          className="absolute inset-0 w-full opacity-0 cursor-pointer text-xs bg-slate-900 text-slate-100">
                          <option value="">Card inteiro (sem etapa)</option>
                          {r.item_id && !etapas.some(e => e.id === r.item_id) && <option value={r.item_id}>Etapa removida</option>}
                          {etapas.map(e => <option key={e.id} value={e.id}>{opcaoDeEtapa(e)}</option>)}
                        </select>
                      </label>
                    )}
                    {r.meu && (
                      <button onClick={() => setEditandoObs({ id: r.id, texto: r.observacao || '' })}
                        className="shrink-0 p-0.5 rounded text-slate-500 hover:text-slate-200 hover:bg-white/10 md:opacity-0 md:group-hover:opacity-100 focus:opacity-100 transition-opacity"
                        title={r.observacao ? 'Editar observação' : 'Escrever observação'}>
                        <Pencil size={12}/>
                      </button>
                    )}
                    {r.meu && (
                      <button onClick={() => apagarPeriodo(r.id)} className="shrink-0 p-0.5 text-slate-600 hover:text-red-400 md:opacity-0 md:group-hover:opacity-100 transition-opacity" title="Apagar período">
                        <Trash2 size={12}/>
                      </button>
                    )}
                  </div>
                  {/* observação do período: editando (só os meus) ou só o texto */}
                  {editandoObs?.id === r.id ? (
                    <div className="pl-2 pb-1 flex items-center gap-1.5">
                      <input autoFocus value={editandoObs.texto} maxLength={MAX_OBSERVACAO}
                        onChange={e => setEditandoObs(o => ({ ...o, texto: e.target.value }))}
                        onKeyDown={e => {
                          if (e.key === 'Enter') salvarObsPeriodo();
                          if (e.key === 'Escape') { e.stopPropagation(); setEditandoObs(null); }
                        }}
                        placeholder="O que foi feito nesse período"
                        className="flex-1 min-w-0 text-[11px] bg-slate-950 text-slate-100 border border-slate-700 rounded-md px-2 py-1 outline-none focus:border-emerald-400"/>
                      <span className="text-[10px] font-mono text-slate-600 shrink-0">{editandoObs.texto.length}/{MAX_OBSERVACAO}</span>
                      <button onClick={salvarObsPeriodo} className="shrink-0 px-2 py-1 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-[10px] font-bold">Salvar</button>
                      <button onClick={() => setEditandoObs(null)} className="shrink-0 p-1 text-slate-500 hover:text-slate-200" title="Cancelar"><X size={12}/></button>
                    </div>
                  ) : r.observacao && (
                    <div className="pl-2 pb-1 text-[11px] text-slate-400 italic break-words">“{r.observacao}”</div>
                  )}
                  </div>
                ))}
              </div>
            ))}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="space-y-3">
      {/* cabeçalho: total do card e o seu */}
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-2 text-slate-300 font-bold text-sm"><Timer size={16}/> Tempo</div>
        {dados && (
          <div className="text-[11px] text-slate-400">
            {filtrando ? 'No filtro' : 'Total'} <span className="font-bold text-slate-200">{formatarDuracao(total)}</span>
            <span className="mx-1.5 text-slate-600">·</span>
            Seu <span className="font-bold text-slate-200">{formatarDuracao(dados.meu_total_segundos + extra)}</span>
          </div>
        )}
      </div>

      {/* rodando aqui: relógio + Parar + observação do período; senão: seletor de tarefa + Iniciar */}
      {rodandoAqui ? (
        <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 space-y-2.5">
        <div className="flex items-center gap-3">
          <span className="relative flex h-2.5 w-2.5 shrink-0">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-60"/>
            <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-500"/>
          </span>
          <div className="flex-1 min-w-0">
            <div className="font-mono text-lg font-bold text-emerald-300 tabular-nums">{formatarRelogio(decorrido)}</div>
            {mostrarEtapas && etapaRodando && <div className="text-[11px] text-slate-400 truncate">em {etapaRodando}</div>}
          </div>
          <button onClick={parar} className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-red-500/15 text-red-300 hover:bg-red-500/30 text-xs font-bold transition-colors">
            <Square size={12} fill="currentColor"/> Parar
          </button>
        </div>
        <ObservacaoCronometro cronometro={cronometro} onCronometroChange={onCronometroChange} onSalvo={carregar}/>
        </div>
      ) : (
        <div className="space-y-1.5">
          <div className="flex flex-col gap-2">
            {usaEtapas && (
              <SeletorDeTarefa checklist={checklist} valor={etapaValida} onEscolher={setEtapaEscolhida}
                ocultas={ocultas} alternarOculta={alternarOculta}/>
            )}
            <button onClick={iniciar} className="flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-600 text-white hover:bg-emerald-700 text-xs font-bold transition-colors">
              <Play size={12} fill="currentColor"/> Iniciar cronômetro
            </button>
          </div>
          {cronometro && (
            <div className="text-[11px] text-amber-300/80">
              Seu cronômetro está rodando em "{cronometro.card_titulo}" — iniciar aqui encerra aquele.
            </div>
          )}
        </div>
      )}

      {erro && <div className="text-xs text-red-400">{erro}</div>}

      {/* filtros de período e pessoa */}
      {dados && dados.pessoas?.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 min-w-0">
            <button onClick={() => setFiltrosAbertos(a => !a)}
              className={`shrink-0 flex items-center gap-1.5 px-2 py-1 rounded-lg text-[11px] font-bold border transition-colors ${filtrosAbertos || filtrando ? 'border-emerald-500/50 text-emerald-200 bg-emerald-500/10' : 'border-slate-700 text-slate-400 hover:text-slate-200'}`}>
              <SlidersHorizontal size={12}/> Filtros
            </button>
            {filtrando && <span className="flex-1 min-w-0 truncate text-[11px] text-slate-400">{resumoDoFiltro}</span>}
            {filtrando && (
              <button onClick={limparFiltros} title="Limpar filtros"
                className="shrink-0 flex items-center gap-1 text-[11px] font-bold text-slate-400 hover:text-slate-200">
                <X size={12}/> Limpar
              </button>
            )}
          </div>
          {filtrosAbertos && (
            <div className="p-2.5 rounded-xl border border-slate-800 bg-slate-950/40 space-y-2.5">
              <div className="space-y-1.5">
                <div className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">Período</div>
                <div className="flex flex-wrap gap-1.5">
                  {PERIODOS.map(p => <button key={p.val} onClick={() => setPeriodo(p.val)} className={chip(periodo === p.val)}>{p.label}</button>)}
                </div>
                {periodo === 'datas' && (
                  <div className="grid grid-cols-2 gap-2">
                    {[['desde', 'De'], ['ate', 'Até']].map(([campo, rotulo]) => (
                      <label key={campo} className="text-[10px] font-bold text-slate-500 space-y-1">
                        <span>{rotulo}</span>
                        <input type="date" value={datas[campo]} onChange={e => setDatas(d => ({ ...d, [campo]: e.target.value }))}
                          className="w-full text-xs bg-slate-950 text-slate-100 border border-slate-700 rounded-lg px-2 py-1.5 outline-none focus:border-emerald-400 [color-scheme:dark]"/>
                      </label>
                    ))}
                  </div>
                )}
              </div>
              {pessoasDoFiltro.length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">Pessoa</div>
                  <div className="flex flex-wrap gap-1.5">
                    <button onClick={() => setPessoa('')} className={chip(!pessoa)}>Todos</button>
                    {pessoasDoFiltro.map(p => (
                      <button key={p} onClick={() => setPessoa(p)} className={chip(pessoa === p)}>{p === usuario ? `${p} (você)` : p}</button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
          {filtrando && total === 0 && <div className="text-xs text-slate-500">Nenhum tempo registrado neste filtro.</div>}
        </div>
      )}

      {/* tempo por tarefa (etapas com as sub-etapas dentro) */}
      {grupos.length > 0 && (
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <div className="text-[10px] font-black text-slate-500 uppercase tracking-widest">Por tarefa</div>
            {qtdOcultas > 0 && (
              <button onClick={() => setVerOcultas(v => !v)} className="text-[10px] font-bold text-slate-500 hover:text-slate-200">
                {verOcultas ? 'Esconder ocultas' : `${qtdOcultas} oculta${qtdOcultas > 1 ? 's' : ''} · mostrar`}
              </button>
            )}
          </div>
          {gruposVisiveis.map(g => (
            <div key={g.id || 'sem-etapa'} className="rounded-lg border border-slate-800 bg-slate-900/40 overflow-hidden">
              {g.subs.length === 0 ? linhaDeTarefa({ ...g, etapa: !g.semEtapa && !g.removida }) : (
                <>
                  {/* cabeça do grupo: etapa com o total somado */}
                  <div className={`group/linha flex items-center gap-2 text-xs px-2 py-1.5 ${ocultas.has(g.id) ? 'opacity-50' : ''}`}>
                    <IconeEtapa concluido={g.concluido}/>
                    <span className={`flex-1 min-w-0 truncate font-semibold ${g.concluido ? 'text-slate-400' : 'text-slate-100'}`}>{g.texto}</span>
                    <BotaoOcultar oculta={ocultas.has(g.id)} onClick={() => alternarOculta(g.id)}/>
                    <span className="font-mono font-bold text-slate-100 shrink-0">{formatarDuracao(g.segundos)}</span>
                    <span className="w-[18px] shrink-0"/>
                  </div>
                  <div className="ml-[13px] mb-1 border-l border-slate-700/70">
                    {g.proprio > 0 && linhaDeTarefa({ id: g.id, texto: 'Na etapa, sem sub-etapa', segundos: g.proprio, sub: true, semEtapa: true, ocultavel: false })}
                    {g.subs.map(s => linhaDeTarefa({ ...s, sub: true, etapa: true }))}
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      )}

      {/* tempo por pessoa, com barrinha proporcional */}
      {porPessoa.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-[10px] font-black text-slate-500 uppercase tracking-widest">Por pessoa</div>
          {porPessoa.map(p => (
            <div key={p.usuario} className="flex items-center gap-2 text-xs">
              <span className={`w-24 shrink-0 truncate text-[11px] font-bold px-2 py-0.5 rounded-full ${userColor(p.usuario)}`}>{p.usuario}</span>
              <div className="flex-1 h-1.5 bg-slate-800 rounded-full overflow-hidden">
                <div className="h-full rounded-full bg-indigo-500" style={{ width: `${Math.max(4, (p.segundos / maxPessoa) * 100)}%` }}/>
              </div>
              <span className="w-16 shrink-0 text-right text-slate-300 font-mono">{formatarDuracao(p.segundos)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
