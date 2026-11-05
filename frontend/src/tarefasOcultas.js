// Hook das tarefas escondidas por pessoa em cada card (guardado no navegador).

import { usePreferencia } from './preferencias.js';

// Tarefas que a pessoa escondeu neste card: somem do seletor e da lista de
// tempo dela (o tempo continua contando nos totais). O CardPage não remonta
// ao navegar de card pra card, por isso a chave leva o card.
export function useTarefasOcultas(usuario, cardId) {
  const [ids, setIds] = usePreferencia(`kyndo_tarefas_ocultas:${usuario}:${cardId}`, []);
  // esconde ou mostra de novo
  const alternar = (id) => setIds(ids.includes(id) ? ids.filter(x => x !== id) : [...ids, id]);
  return [new Set(ids), alternar];
}
