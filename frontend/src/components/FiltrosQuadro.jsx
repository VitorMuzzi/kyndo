// Botão "Filtros" do topo do quadro e o painel que abre com filtros e ordenação.
// A lógica de filtrar/ordenar fica em ../filtrosQuadro.js.

import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Filter, X } from 'lucide-react';
import { hasPermission } from '../constants.jsx';
import { ATRIBUTOS, FILTRO_VAZIO, ORDENACOES, PRAZOS, PRIORIDADES, qtdFiltrosAtivos } from '../filtrosQuadro.js';

// cor da bolinha de cada prioridade
const PONTO = { Urgente: 'bg-red-500', Alta: 'bg-orange-500', Normal: 'bg-amber-400', Baixa: 'bg-emerald-500' };

// classes do chip de filtro (ligado/desligado)
const chip = (ativo) => `flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-bold border transition-colors ${ativo
  ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-200'
  : 'border-slate-700 text-slate-400 hover:text-slate-200 hover:border-slate-500'}`;

// bloco do painel: título + chips
function Secao({ titulo, children }) {
  return (
    <div className="space-y-1.5">
      <div className="text-[10px] font-black text-slate-500 uppercase tracking-widest">{titulo}</div>
      <div className="flex flex-wrap gap-1.5">{children}</div>
    </div>
  );
}

// Botão do topo do quadro + painel com os filtros combináveis e a ordenação.
export default function FiltrosQuadro({ filtro, onFiltro, ordenacao, onOrdenacao, user, pessoas, visiveis, total }) {
  const [aberto, setAberto] = useState(false);  // painel aberto?
  const caixa = useRef(null);  // botão + painel, pra saber o que é clique "fora"
  const ativos = qtdFiltrosAtivos(filtro);

  // Fecha com clique em qualquer lugar fora (inclusive no menu lateral) ou Esc.
  useEffect(() => {
    if (!aberto) return undefined;
    const fora = (e) => { if (!caixa.current?.contains(e.target)) setAberto(false); };
    const tecla = (e) => { if (e.key === 'Escape') setAberto(false); };
    document.addEventListener('mousedown', fora);
    document.addEventListener('keydown', tecla);
    return () => { document.removeEventListener('mousedown', fora); document.removeEventListener('keydown', tecla); };
  }, [aberto]);
  // liga/desliga um valor num filtro de lista (prioridades, pessoas, atributos)
  const alternarNaLista = (campo, val) => onFiltro({
    ...filtro, [campo]: filtro[campo].includes(val) ? filtro[campo].filter(x => x !== val) : [...filtro[campo], val],
  });
  // só os atributos que a pessoa pode usar
  const atributos = ATRIBUTOS.filter(a => !a.permissao || hasPermission(user, a.permissao));

  return (
    <div ref={caixa} className="relative">
      {/* botão do topo, com o contador de filtros ativos */}
      <button onClick={() => setAberto(a => !a)} title="Filtrar e ordenar" aria-label={ativos ? `Filtros (${ativos} ativos)` : 'Filtros'}
        className={`flex items-center gap-2 p-2 md:px-3 rounded-xl border transition-colors ${ativos
          ? 'bg-emerald-500/10 border-emerald-500/50 text-emerald-100'
          : 'bg-slate-800/90 border-slate-700 text-slate-100 hover:bg-slate-800'}`}>
        <Filter size={16} className="text-emerald-400 shrink-0"/>
        <span className="hidden sm:inline font-bold text-xs md:text-sm">Filtros</span>
        {ativos > 0 && <span className="min-w-[18px] h-[18px] px-1 rounded-full bg-emerald-500 text-white text-[10px] font-black flex items-center justify-center">{ativos}</span>}
        <ChevronDown size={14} className={`text-slate-400 shrink-0 transition-transform ${aberto ? 'rotate-180' : ''}`}/>
      </button>

      {aberto && (
        <>
          {/* No celular o botão não fica colado na borda: o painel ocupa a largura da tela. */}
          <div className="fixed inset-x-3 top-16 sm:absolute sm:inset-x-auto sm:top-full sm:mt-2 sm:right-0 sm:w-[380px] max-h-[75dvh] flex flex-col bg-slate-900 rounded-2xl shadow-2xl shadow-black/50 border border-slate-700 z-50">
            {/* topo do painel: quantos cards aparecem e limpar */}
            <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
              <div className="text-xs text-slate-400">
                Mostrando <span className="font-bold text-slate-100">{visiveis}</span> de {total} cards
              </div>
              {ativos > 0 && (
                <button onClick={() => onFiltro(FILTRO_VAZIO)} className="flex items-center gap-1 text-[11px] font-bold text-slate-400 hover:text-slate-100">
                  <X size={12}/> Limpar filtros
                </button>
              )}
            </div>

            <div className="flex-1 min-h-0 overflow-y-auto custom-scrollbar p-4 space-y-4">
              <Secao titulo="Rápido">
                <button onClick={() => onFiltro({ ...filtro, minhas: !filtro.minhas })} className={chip(filtro.minhas)}>
                  Minhas demandas
                </button>
              </Secao>

              <Secao titulo="Prioridade">
                {PRIORIDADES.map(p => (
                  <button key={p} onClick={() => alternarNaLista('prioridades', p)} className={chip(filtro.prioridades.includes(p))}>
                    <span className={`w-2 h-2 rounded-full ${PONTO[p]}`}/> {p}
                  </button>
                ))}
              </Secao>

              {pessoas.length > 0 && (
                <Secao titulo="Responsável">
                  {pessoas.map(nome => (
                    <button key={nome} onClick={() => alternarNaLista('pessoas', nome)} className={chip(filtro.pessoas.includes(nome))}>
                      {nome === user.nome ? `${nome} (você)` : nome}
                    </button>
                  ))}
                </Secao>
              )}

              <Secao titulo="Prazo">
                {/* prazo é um só: clicar no ativo desliga */}
                {PRAZOS.map(p => (
                  <button key={p.val} onClick={() => onFiltro({ ...filtro, prazo: filtro.prazo === p.val ? '' : p.val })} className={chip(filtro.prazo === p.val)}>
                    {p.label}
                  </button>
                ))}
              </Secao>

              <Secao titulo="Outros">
                {atributos.map(a => (
                  <button key={a.val} onClick={() => alternarNaLista('atributos', a.val)} className={chip(filtro.atributos.includes(a.val))}>
                    {a.label}
                  </button>
                ))}
              </Secao>

              {/* ordenação: escolhe uma só */}
              <div className="space-y-1">
                <div className="text-[10px] font-black text-slate-500 uppercase tracking-widest">Ordenação</div>
                {ORDENACOES.map(o => (
                  <button key={o.val} onClick={() => onOrdenacao(o.val)}
                    className={`w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-xs font-bold text-left transition-colors ${ordenacao === o.val ? 'bg-emerald-500/15 text-emerald-200' : 'text-slate-300 hover:bg-white/5'}`}>
                    <span className="flex-1">{o.label}</span>
                    {ordenacao === o.val && <Check size={13} className="text-emerald-300"/>}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
