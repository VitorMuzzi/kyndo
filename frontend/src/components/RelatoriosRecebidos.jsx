// Caixa de entrada dos relatórios que o gestor recebeu: filtros e lista à
// esquerda, relatório aberto + conversa à direita.
import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, Inbox, MessageSquare, Search, X } from 'lucide-react';
import { API, authFetch } from '../api.js';
import { formatarData, userColor } from '../constants.jsx';
import ConversaRelatorio from './ConversaRelatorio.jsx';

// data/hora curta (dd/mm hh:mm)
const dataHora = (iso) => (iso ? new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '');
// texto de como o relatório chegou (manual não mostra nada)
const ORIGEM = { agendado: 'envio agendado', automatico: 'envio automático' };

// data local em AAAA-MM-DD (toISOString daria o dia em UTC)
const isoLocal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const diasAtras = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return isoLocal(d); };

// atalhos de período (dia do relatório); "escolher" mostra os dois campos de data
const PERIODOS = [
  { val: '', label: 'Qualquer dia' },
  { val: 'hoje', label: 'Hoje', de: () => isoLocal(new Date()) },
  { val: '7', label: 'Últimos 7 dias', de: () => diasAtras(6) },
  { val: '30', label: 'Últimos 30 dias', de: () => diasAtras(29) },
  { val: 'mes', label: 'Este mês', de: () => { const d = new Date(); return isoLocal(new Date(d.getFullYear(), d.getMonth(), 1)); } },
  { val: 'escolher', label: 'Escolher datas...' },
];

const SITUACOES = [
  { val: '', label: 'Todos' },
  { val: 'nao_lidos', label: 'Não lidos' },
  { val: 'resposta_nova', label: 'Com resposta nova' },
];

const FILTROS_VAZIOS = { autor_id: '', periodo: '', de: '', ate: '', busca: '', situacao: '' };
const SELECT = 'text-xs bg-slate-950 text-slate-200 border border-slate-700 rounded-lg px-2 py-1.5 outline-none focus:border-emerald-500';

// filtros da tela → parâmetros da API (/relatorios/recebidos)
function parametros(f) {
  const p = new URLSearchParams();
  if (f.autor_id) p.set('autor_id', f.autor_id);
  if (f.periodo === 'escolher') {
    if (f.de) p.set('de', f.de);
    if (f.ate) p.set('ate', f.ate);
  } else {
    const periodo = PERIODOS.find(x => x.val === f.periodo);
    if (periodo?.de) p.set('de', periodo.de());
  }
  if (f.busca.trim()) p.set('busca', f.busca.trim());
  if (f.situacao) p.set('situacao', f.situacao);
  return p.toString();
}

// Aba "Recebidos" dos Relatórios: o que mandaram para quem está olhando
// (gestor). Abrir um relatório marca como lido; a resposta vai para quem escreveu.
export default function RelatoriosRecebidos({ user, abrir, onLido }) {
  const [lista, setLista] = useState(null);  // relatórios recebidos (null = carregando)
  // relatório selecionado; `abrir` vem de um link/aviso e já abre um direto
  const [sel, setSel] = useState(abrir ? { autor_id: abrir.autor_id, data: abrir.data } : null);
  const [detalhe, setDetalhe] = useState(null);  // conteúdo + conversa do selecionado
  const [filtros, setFiltros] = useState(FILTROS_VAZIOS);
  const [pessoas, setPessoas] = useState([]);  // quem já mandou relatório (opções do filtro)

  // A busca por texto espera a pessoa parar de digitar; o resto vale na hora.
  const [buscaFeita, setBuscaFeita] = useState('');
  useEffect(() => {
    const t = setTimeout(() => setBuscaFeita(filtros.busca), 350);
    return () => clearTimeout(t);
  }, [filtros.busca]);
  const consulta = parametros({ ...filtros, busca: buscaFeita });
  const consultaRef = useRef(consulta);  // a recarga de 30s e a de "marcar lido" usam os filtros de agora
  useEffect(() => { consultaRef.current = consulta; }, [consulta]);  // antes do efeito que carrega a lista
  const filtrando = consulta !== '';

  const carregarLista = () => authFetch(`${API}/relatorios/recebidos${consultaRef.current ? `?${consultaRef.current}` : ''}`)
    .then(r => (r.ok ? r.json() : [])).then(setLista);
  const mudar = (campo, valor) => setFiltros(f => ({ ...f, [campo]: valor }));

  // opções do filtro de pessoa (uma vez)
  useEffect(() => {
    authFetch(`${API}/relatorios/recebidos/pessoas`).then(r => (r.ok ? r.json() : [])).then(setPessoas);
  }, []);

  // carrega a lista (de novo a cada mudança de filtro) e atualiza a cada 30s
  useEffect(() => {
    carregarLista();
    const t = setInterval(carregarLista, 30000);
    return () => clearInterval(t);
  }, [consulta]);

  // abre o relatório selecionado (marca como lido) e busca respostas novas a cada 30s;
  // `vivo` evita gravar resposta atrasada de um relatório que já foi trocado
  useEffect(() => {
    if (!sel) { setDetalhe(null); return; }
    let vivo = true;
    const buscar = () => authFetch(`${API}/relatorios/recebidos/${sel.autor_id}/${sel.data}`)
      .then(r => (r.ok ? r.json() : null)).then(d => {
        if (!vivo) return;
        setDetalhe(d);
        carregarLista();
        onLido();
      });
    setDetalhe(null);
    buscar();
    const t = setInterval(buscar, 30000);
    return () => { vivo = false; clearInterval(t); };
  }, [sel?.autor_id, sel?.data]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-5 gap-4 items-start">
      {/* lista de recebidos — no celular some quando há um aberto */}
      <section className={`lg:col-span-2 bg-slate-900 border border-slate-800 rounded-2xl p-3 ${sel ? 'hidden lg:block' : ''}`}>
        <h2 className="flex items-center gap-2 px-2 pb-2 text-base font-black text-white">
          <Inbox size={16} className="text-slate-400"/> Recebidos
          {lista && filtrando && <span className="text-[11px] font-bold text-slate-500">{lista.length >= 200 ? '200+' : lista.length} encontrado{lista.length === 1 ? '' : 's'}</span>}
          {filtrando && (
            <button onClick={() => { setFiltros(FILTROS_VAZIOS); setBuscaFeita(''); }}
              className="ml-auto flex items-center gap-1 text-[11px] font-bold text-slate-400 hover:text-white"><X size={12}/> Limpar filtros</button>
          )}
        </h2>

        {/* filtros: texto, pessoa, período e situação */}
        <div className="px-2 pb-3 space-y-2">
          <div className="flex items-center gap-2 px-2 py-1.5 bg-slate-950 border border-slate-700 rounded-lg focus-within:border-emerald-500">
            <Search size={13} className="text-slate-500 shrink-0"/>
            <input value={filtros.busca} onChange={e => mudar('busca', e.target.value)} placeholder="Buscar no texto ou no nome..."
              className="flex-1 min-w-0 bg-transparent text-xs text-slate-100 placeholder-slate-500 outline-none"/>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <select value={filtros.autor_id} onChange={e => mudar('autor_id', e.target.value)} className={SELECT} title="Quem escreveu">
              <option value="">Todas as pessoas</option>
              {pessoas.map(p => <option key={p.id} value={p.id}>{p.nome}</option>)}
            </select>
            <select value={filtros.periodo} onChange={e => mudar('periodo', e.target.value)} className={SELECT} title="Dia do relatório">
              {PERIODOS.map(p => <option key={p.val} value={p.val}>{p.label}</option>)}
            </select>
            <select value={filtros.situacao} onChange={e => mudar('situacao', e.target.value)} className={SELECT}>
              {SITUACOES.map(s => <option key={s.val} value={s.val}>{s.label}</option>)}
            </select>
          </div>
          {filtros.periodo === 'escolher' && (
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
              de <input type="date" value={filtros.de} onChange={e => mudar('de', e.target.value)} className={SELECT}/>
              até <input type="date" value={filtros.ate} min={filtros.de || undefined} onChange={e => mudar('ate', e.target.value)} className={SELECT}/>
            </div>
          )}
        </div>

        {lista === null ? <p className="px-2 text-sm text-slate-500">Carregando…</p>
          : lista.length === 0 ? (
            <p className="px-2 pb-2 text-sm text-slate-500">
              {filtrando ? 'Nenhum relatório com esses filtros.' : 'Ninguém enviou relatório para você ainda.'}
            </p>
          ) : (
          <ul className="space-y-0.5 max-h-[70dvh] overflow-y-auto custom-scrollbar">
            {lista.map(r => {
              const ativo = sel?.autor_id === r.autor_id && sel?.data === r.data;
              // bolinha verde: não lido ou com resposta nova
              const novo = !r.lido || r.mensagens_nao_lidas > 0;
              return (
                <li key={`${r.autor_id}-${r.data}`}>
                  <button onClick={() => setSel({ autor_id: r.autor_id, data: r.data })}
                    className={`w-full text-left px-2 py-2 rounded-lg transition-colors ${ativo ? 'bg-emerald-500/10' : 'hover:bg-white/5'}`}>
                    <div className="flex items-center gap-2">
                      {novo && <span className="w-2 h-2 rounded-full bg-emerald-400 shrink-0" title={!r.lido ? 'Não lido' : 'Resposta nova'}/>}
                      <span className={`text-[11px] font-bold px-2 py-0.5 rounded-full ${userColor(r.autor_nome)}`}>{r.autor_nome}</span>
                      <span className={`text-xs ${novo ? 'font-black text-white' : 'font-bold text-slate-300'}`}>{formatarData(r.data)}</span>
                      {r.mensagens_nao_lidas > 0 && (
                        <span className="ml-auto flex items-center gap-1 text-[10px] font-bold text-emerald-300"><MessageSquare size={11}/> {r.mensagens_nao_lidas}</span>
                      )}
                    </div>
                    <span className="block mt-0.5 text-[11px] text-slate-500 truncate">{r.resumo}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        {lista?.length >= 200 && (
          <p className="px-2 pt-2 text-[11px] text-slate-500">Mostrando os 200 mais recentes. Use os filtros para achar os mais antigos.</p>
        )}
      </section>

      {/* relatório aberto + conversa com o autor */}
      <section className={`lg:col-span-3 bg-slate-900 border border-slate-800 rounded-2xl p-4 md:p-5 space-y-4 ${sel ? '' : 'hidden lg:block'}`}>
        {!sel ? <p className="text-sm text-slate-500">Escolha um relatório na lista.</p>
          : !detalhe ? <p className="text-sm text-slate-500">Carregando…</p> : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <button onClick={() => setSel(null)} className="lg:hidden p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/5" title="Voltar"><ArrowLeft size={16}/></button>
              <h2 className="text-base font-black text-white">Relatório de {detalhe.autor_nome} — {formatarData(detalhe.data)}</h2>
              <span className="text-[11px] text-slate-500">
                recebido em {dataHora(detalhe.enviado_em)}{ORIGEM[detalhe.origem] ? ` (${ORIGEM[detalhe.origem]})` : ''}
                {detalhe.envios > 1 ? ` · enviado ${detalhe.envios} vezes, esta é a última versão` : ''}
              </span>
            </div>
            <div className="p-3 bg-slate-950 border border-slate-800 rounded-xl text-sm text-slate-100 leading-relaxed whitespace-pre-wrap break-words">{detalhe.conteudo}</div>
            <div className="pt-3 border-t border-slate-800 space-y-2">
              <h3 className="text-xs font-bold text-slate-400 uppercase">Conversa com {detalhe.autor_nome}</h3>
              <ConversaRelatorio autorId={detalhe.autor_id} data={detalhe.data} gestorId={user.id} mensagens={detalhe.mensagens}
                onMensagens={m => setDetalhe(d => ({ ...d, mensagens: m }))}
                vazio={`Escreva aqui para responder — ${detalhe.autor_nome} vê a resposta no Kyndo e recebe um aviso por e-mail.`}/>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
