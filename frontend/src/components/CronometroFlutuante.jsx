// Pílula flutuante do cronômetro em andamento: o que está contando, o tempo,
// a observação do período e o botão de parar.

import React, { useState } from 'react';
import { MessageSquareText, Square, Timer } from 'lucide-react';
import { formatarRelogio, useDecorrido } from '../cronometro.js';
import ObservacaoCronometro from './ObservacaoCronometro.jsx';

// Fica no canto da tela em qualquer aba enquanto houver cronômetro rodando —
// o cabeçalho some quando o mouse sai dele, e o tempo correndo não pode sumir.
export default function CronometroFlutuante({ cronometro, onCronometroChange, onAbrirCard, onAbrirAtividade, onParar }) {
  // segundos rodando, atualiza a cada 1s
  const decorrido = useDecorrido(cronometro);
  const [anotando, setAnotando] = useState(false);  // caixinha da observação aberta
  if (!cronometro) return null;
  const temObs = !!cronometro.observacao;

  return (
    <div className="fixed bottom-4 right-4 z-[150] max-w-[calc(100vw-2rem)]">
      {/* observação do período, acima da pílula */}
      {anotando && (
        <div className="absolute bottom-full right-0 mb-2 w-80 max-w-[calc(100vw-2rem)] p-2.5 bg-slate-900/95 border border-slate-700 rounded-xl shadow-2xl backdrop-blur-md">
          <ObservacaoCronometro cronometro={cronometro} onCronometroChange={onCronometroChange} autoFocus/>
        </div>
      )}
      <div className="flex items-center gap-2 bg-slate-900/95 border border-emerald-500/40 rounded-2xl shadow-2xl backdrop-blur-md pl-3 pr-1.5 py-1.5">
        {/* bolinha verde pulsando */}
        <span className="relative flex h-2.5 w-2.5 shrink-0">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-60"/>
          <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-500"/>
        </span>
        {/* nome do card/atividade: clicar abre ele (atividade abre o Cronograma) */}
        <button onClick={() => (cronometro.atividade_id ? onAbrirAtividade() : onAbrirCard(cronometro.card_id))}
          className="min-w-0 text-left hover:opacity-80 transition-opacity" title={cronometro.atividade_id ? 'Abrir o Cronograma' : 'Abrir o card'}>
          <div className="text-xs font-bold text-slate-100 truncate max-w-[220px]">
            {cronometro.atividade_id ? cronometro.atividade_titulo : (cronometro.card_titulo || 'Card')}
          </div>
          {cronometro.atividade_id && <div className="text-[10px] text-violet-300">atividade</div>}
          {cronometro.etapa_texto && <div className="text-[10px] text-slate-400 truncate max-w-[220px]">{cronometro.etapa_texto}</div>}
        </button>
        {/* relógio */}
        <span className="flex items-center gap-1 font-mono text-sm font-bold text-emerald-300 tabular-nums shrink-0">
          <Timer size={14}/> {formatarRelogio(decorrido)}
        </span>
        <button onClick={() => setAnotando(a => !a)}
          className={`relative shrink-0 p-2 rounded-xl transition-colors ${anotando ? 'bg-white/10 text-slate-100' : 'text-slate-400 hover:text-slate-100 hover:bg-white/10'}`}
          title={temObs ? `Observação: ${cronometro.observacao}` : 'Escrever uma observação'}>
          <MessageSquareText size={14}/>
          {temObs && <span className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full bg-emerald-400"/>}
        </button>
        <button onClick={onParar} className="shrink-0 p-2 rounded-xl bg-red-500/15 text-red-300 hover:bg-red-500/30 transition-colors" title="Parar cronômetro">
          <Square size={14} fill="currentColor"/>
        </button>
      </div>
    </div>
  );
}
