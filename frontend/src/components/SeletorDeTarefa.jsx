// Seletor de etapa/sub-etapa do card (pra qual tarefa o tempo vai contar),
// com busca, filtro de não concluídas e tarefas escondidas.

import { useEffect, useRef, useState } from 'react';
import { Check, CheckCircle2, ChevronDown, Circle, Eye, EyeOff, Layers, Search } from 'lucide-react';
import { gravarPreferencia as gravar, lerPreferencia as ler } from '../preferencias.js';

// minúsculo e sem acento, pra busca
const normalizar = (t) => (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

// bolinha vazia ou check verde, conforme concluída
export const IconeEtapa = ({ concluido }) => (concluido
  ? <CheckCircle2 size={13} className="shrink-0 text-emerald-400"/>
  : <Circle size={13} className="shrink-0 text-slate-600"/>);

// Botão de esconder/mostrar de uma linha; aparece ao passar o mouse
// (sempre, no celular, e sempre quando a tarefa está oculta).
export function BotaoOcultar({ oculta, onClick, grupo = 'linha' }) {
  const Icone = oculta ? Eye : EyeOff;
  return (
    <button type="button" onClick={(e) => { e.stopPropagation(); onClick(); }}
      title={oculta ? 'Mostrar esta tarefa de novo' : 'Esconder esta tarefa (só para você)'}
      className={`shrink-0 p-0.5 rounded text-slate-500 hover:text-slate-200 hover:bg-white/10 transition-opacity ${oculta ? '' : `md:opacity-0 ${grupo === 'linha' ? 'md:group-hover/linha:opacity-100' : 'md:group-hover/opcao:opacity-100'}`}`}>
      <Icone size={12}/>
    </button>
  );
}

// `valor` é o id da tarefa escolhida ('' = card inteiro)
export default function SeletorDeTarefa({ checklist, valor, onEscolher, ocultas, alternarOculta }) {
  const [aberto, setAberto] = useState(false);  // lista aberta?
  const [busca, setBusca] = useState('');
  const [soAbertas, setSoAbertas] = useState(() => ler('kyndo_seletor_so_abertas', false));  // lembrado no navegador
  const [verOcultas, setVerOcultas] = useState(false);  // mostra também as escondidas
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

  // liga/desliga "só não concluídas" e grava a escolha
  const alternarSoAbertas = () => { gravar('kyndo_seletor_so_abertas', !soAbertas); setSoAbertas(!soAbertas); };
  const escolher = (id) => { onEscolher(id); setAberto(false); setBusca(''); };

  // A etapa oculta esconde o grupo inteiro. Na busca, a sub-etapa encontrada
  // aparece com a etapa dela por cima, só como referência.
  const termo = normalizar(busca);
  const casa = (texto) => !termo || normalizar(texto).includes(termo);
  const passa = (t) => (verOcultas || !ocultas.has(t.id)) && (!soAbertas || !t.concluido);
  const grupos = [];
  for (const item of checklist || []) {
    if (!verOcultas && ocultas.has(item.id)) continue;
    const subs = (item.subetapas || []).filter(s => passa(s) && (casa(item.texto) || casa(s.texto)));
    const escolhivel = passa(item) && casa(item.texto);
    if (escolhivel || subs.length) grupos.push({ item, escolhivel, subs });
  }
  // "Card inteiro" também entra na busca
  const mostraCardInteiro = casa('card inteiro sem etapa');
  // quantas tarefas a pessoa escondeu (pro botão "Mostrar ocultas")
  const qtdOcultas = (checklist || []).reduce((n, i) => n + (ocultas.has(i.id) ? 1 : 0)
    + (i.subetapas || []).filter(s => ocultas.has(s.id)).length, 0);

  // primeira opção da lista: o Enter na busca escolhe ela
  const primeira = mostraCardInteiro ? '' : grupos.map(g => (g.escolhivel ? g.item.id : g.subs[0]?.id)).find(Boolean);

  // acha a tarefa escolhida (e a etapa-mãe, se for sub-etapa) pra mostrar no botão
  let escolhida = null;
  for (const item of checklist || []) {
    if (item.id === valor) escolhida = { texto: item.texto, concluido: item.concluido };
    const sub = (item.subetapas || []).find(s => s.id === valor);
    if (sub) escolhida = { texto: sub.texto, concluido: sub.concluido, etapa: item.texto };
  }

  // uma linha da lista; `referencia` = etapa-mãe só de contexto, não clicável
  const opcao = (t, { sub = false, referencia = false } = {}) => {
    const oculta = ocultas.has(t.id);
    const marcada = valor === t.id;
    return (
      <div key={t.id} role="option" aria-selected={marcada}
        onClick={referencia ? undefined : () => escolher(t.id)}
        className={`group/opcao flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-xs ${referencia
          ? 'text-slate-500 cursor-default'
          : `cursor-pointer ${marcada ? 'bg-emerald-500/15 text-emerald-200' : 'hover:bg-white/5'}`} ${oculta ? 'opacity-50' : ''}`}>
        <IconeEtapa concluido={t.concluido}/>
        <span className={`flex-1 min-w-0 truncate ${referencia ? '' : t.concluido ? 'text-slate-400' : sub ? 'text-slate-200' : 'text-slate-100 font-semibold'}`}>{t.texto}</span>
        {marcada && <Check size={13} className="shrink-0 text-emerald-300"/>}
        {!referencia && <BotaoOcultar grupo="opcao" oculta={oculta} onClick={() => alternarOculta(t.id)}/>}
      </div>
    );
  };

  return (
    <div ref={caixa} className="relative w-full">
      {/* botão fechado: mostra a tarefa escolhida */}
      <button type="button" onClick={() => setAberto(a => !a)} aria-expanded={aberto}
        className={`w-full flex items-center gap-2 text-left text-xs bg-slate-950 text-slate-100 border rounded-lg px-2.5 py-2 transition-colors ${aberto ? 'border-emerald-400' : 'border-slate-700 hover:border-slate-500'}`}>
        {escolhida ? <IconeEtapa concluido={escolhida.concluido}/> : <Layers size={13} className="shrink-0 text-slate-500"/>}
        <span className="flex-1 min-w-0 truncate">
          {escolhida?.etapa && <span className="text-slate-500">{escolhida.etapa} › </span>}
          {escolhida ? escolhida.texto : 'Card inteiro (sem etapa)'}
        </span>
        <ChevronDown size={14} className={`shrink-0 text-slate-500 transition-transform ${aberto ? 'rotate-180' : ''}`}/>
      </button>

      {aberto && (
        <div className="absolute z-40 left-0 right-0 top-full mt-1.5 min-w-[260px] rounded-xl border border-slate-700 bg-slate-900 shadow-2xl shadow-black/50 overflow-hidden">
          {/* busca + chips de filtro */}
          <div className="p-2 space-y-2 border-b border-slate-800">
            <div className="flex items-center gap-2 px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 focus-within:border-emerald-400">
              <Search size={13} className="shrink-0 text-slate-500"/>
              <input autoFocus value={busca} onChange={e => setBusca(e.target.value)} placeholder="Buscar tarefa..."
                onKeyDown={e => { if (e.key === 'Enter' && primeira !== undefined) { e.preventDefault(); escolher(primeira); } }}
                className="flex-1 min-w-0 bg-transparent text-xs text-slate-100 placeholder:text-slate-500 outline-none"/>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <button type="button" onClick={alternarSoAbertas}
                className={`px-2 py-1 rounded-full text-[10px] font-bold border transition-colors ${soAbertas ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-200' : 'border-slate-700 text-slate-400 hover:text-slate-200'}`}>
                Só não concluídas
              </button>
              {qtdOcultas > 0 && (
                <button type="button" onClick={() => setVerOcultas(v => !v)}
                  className={`px-2 py-1 rounded-full text-[10px] font-bold border transition-colors ${verOcultas ? 'bg-slate-700 border-slate-600 text-slate-100' : 'border-slate-700 text-slate-400 hover:text-slate-200'}`}>
                  {verOcultas ? 'Esconder ocultas' : `Mostrar ocultas (${qtdOcultas})`}
                </button>
              )}
            </div>
          </div>

          {/* lista: card inteiro + etapas com as sub-etapas recuadas */}
          <div role="listbox" className="max-h-72 overflow-y-auto custom-scrollbar p-1.5 space-y-0.5">
            {mostraCardInteiro && (
              <div role="option" aria-selected={!valor} onClick={() => escolher('')}
                className={`flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-xs cursor-pointer ${!valor ? 'bg-emerald-500/15 text-emerald-200' : 'text-slate-300 hover:bg-white/5'}`}>
                <Layers size={13} className="shrink-0 text-slate-500"/>
                <span className="flex-1 italic">Card inteiro (sem etapa)</span>
                {!valor && <Check size={13} className="shrink-0 text-emerald-300"/>}
              </div>
            )}
            {grupos.map(g => (
              <div key={g.item.id}>
                {opcao(g.item, { referencia: !g.escolhivel })}
                {g.subs.length > 0 && (
                  <div className="ml-[15px] pl-1 border-l border-slate-700/70">
                    {g.subs.map(s => opcao(s, { sub: true }))}
                  </div>
                )}
              </div>
            ))}
            {!mostraCardInteiro && grupos.length === 0 && (
              <div className="px-2.5 py-4 text-center text-xs text-slate-500">Nenhuma tarefa encontrada</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
