// Campo de observação do cronômetro rodando: o que a pessoa está fazendo
// nesse período, em poucas palavras. Vai pro relatório do dia.

import { useEffect, useRef, useState } from 'react';
import { MAX_OBSERVACAO, anotarPeriodo } from '../cronometro.js';

// Salva ao sair do campo ou com Enter; Esc desfaz o que não foi salvo.
// Usado na seção Tempo do card e na pílula flutuante, que mostram o mesmo
// cronômetro: o que for salvo num aparece no outro.
export default function ObservacaoCronometro({ cronometro, onCronometroChange, autoFocus = false, onSalvo }) {
  const salvo = cronometro?.observacao || '';
  const [texto, setTexto] = useState(salvo);
  const [estado, setEstado] = useState('ok');  // ok | salvando | salvo | erro
  const [erro, setErro] = useState('');
  const focado = useRef(false);
  const cancelado = useRef(false);  // Esc: sair do campo sem salvar

  // Outro lugar salvou (ou o cronômetro trocou): atualiza, menos no meio da digitação.
  useEffect(() => { if (!focado.current) setTexto(salvo); }, [cronometro?.id, salvo]);

  const sair = () => {
    focado.current = false;
    if (cancelado.current) { cancelado.current = false; setTexto(salvo); setEstado('ok'); return; }
    salvar();
  };

  const salvar = async () => {
    if (!cronometro || texto.trim() === salvo) { setTexto(salvo); return; }
    const id = cronometro.id;
    setEstado('salvando');
    try {
      const gravada = await anotarPeriodo(id, texto);
      setTexto(gravada);
      setEstado('salvo');
      setErro('');
      // Com função: se o cronômetro parou enquanto salvava (o clique no
      // "Parar" tira o foco daqui), não volta a aparecer.
      onCronometroChange(atual => (atual?.id === id ? { ...atual, observacao: gravada } : atual));
      onSalvo?.();
    } catch (e) {
      setEstado('erro');
      setErro(e.message);
    }
  };

  if (!cronometro) return null;
  const restam = MAX_OBSERVACAO - texto.length;
  return (
    <div className="space-y-1">
      <input value={texto} maxLength={MAX_OBSERVACAO} autoFocus={autoFocus}
        onChange={e => { setTexto(e.target.value); setEstado('ok'); }}
        onFocus={() => { focado.current = true; }}
        onBlur={sair}
        onKeyDown={e => {
          if (e.key === 'Enter') e.currentTarget.blur();
          if (e.key === 'Escape') { e.stopPropagation(); cancelado.current = true; e.currentTarget.blur(); }
        }}
        placeholder="Observação: o que você está fazendo? (opcional)"
        className="w-full text-xs bg-slate-950/70 text-slate-100 border border-slate-700 rounded-lg px-2.5 py-1.5 outline-none focus:border-emerald-400 placeholder:text-slate-500"/>
      <div className="flex items-center justify-between gap-2 text-[10px]">
        <span className={estado === 'erro' ? 'text-red-400' : 'text-slate-500'}>
          {estado === 'erro' ? erro : estado === 'salvando' ? 'Salvando…' : estado === 'salvo' ? 'Salvo — vai para o relatório do dia' : 'Aparece no seu relatório do dia'}
        </span>
        <span className={`font-mono shrink-0 ${restam <= 20 ? 'text-amber-300' : 'text-slate-600'}`}>{texto.length}/{MAX_OBSERVACAO}</span>
      </div>
    </div>
  );
}
