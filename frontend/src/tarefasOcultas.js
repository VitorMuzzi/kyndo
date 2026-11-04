import { useState } from 'react';

// Preferências de quem olha, guardadas no navegador. Sem armazenamento
// (aba anônima, bloqueio), vale só enquanto a tela está aberta.
export const lerPreferencia = (chave, padrao) => {
  try { const v = localStorage.getItem(chave); return v === null ? padrao : JSON.parse(v); } catch { return padrao; }
};
export const gravarPreferencia = (chave, valor) => {
  try { localStorage.setItem(chave, JSON.stringify(valor)); } catch { /* fica só na tela */ }
};

// Tarefas que a pessoa escondeu neste card: somem do seletor e da lista de
// tempo dela (o tempo continua contando nos totais). O CardPage não remonta
// ao navegar de card pra card, por isso o estado lembra de qual card é.
export function useTarefasOcultas(usuario, cardId) {
  const chave = `kyndo_tarefas_ocultas:${usuario}:${cardId}`;
  const [estado, setEstado] = useState(() => ({ chave, ids: lerPreferencia(chave, []) }));
  const ids = estado.chave === chave ? estado.ids : lerPreferencia(chave, []);
  const alternar = (id) => {
    const novos = ids.includes(id) ? ids.filter(x => x !== id) : [...ids, id];
    gravarPreferencia(chave, novos);
    setEstado({ chave, ids: novos });
  };
  return [new Set(ids), alternar];
}
