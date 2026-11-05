// Preferências da pessoa salvas no localStorage (ler, gravar e um hook de estado).

import { useState } from 'react';

// Preferências de quem olha, guardadas no navegador. Sem armazenamento
// (aba anônima, bloqueio), vale só enquanto a tela está aberta.
export const lerPreferencia = (chave, padrao) => {
  try { const v = localStorage.getItem(chave); return v === null ? padrao : JSON.parse(v); } catch { return padrao; }
};
export const gravarPreferencia = (chave, valor) => {
  try { localStorage.setItem(chave, JSON.stringify(valor)); } catch { /* fica só na tela */ }
};

// Estado que fica guardado no navegador. A chave pode mudar (outra pessoa
// entrou, outro card aberto): aí o valor é relido da chave nova.
export function usePreferencia(chave, padrao) {
  const [estado, setEstado] = useState(() => ({ chave, valor: lerPreferencia(chave, padrao) }));
  const valor = estado.chave === chave ? estado.valor : lerPreferencia(chave, padrao);
  const definir = (novo) => {
    gravarPreferencia(chave, novo);
    setEstado({ chave, valor: novo });
  };
  return [valor, definir];
}
