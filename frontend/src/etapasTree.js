// Lógica pura das etapas do card com seções. Fica fora do componente pra
// poder ser conferida sem React: é tudo aritmética de lista.
//
// Formato (o mesmo que o servidor guarda):
// - `secoes`: [{id, titulo}] na ordem da tela. Seção é só um título que
//   agrupa etapas: não se conclui e não conta no progresso.
// - `checklist`: etapas [{id, texto, ..., secao?, subetapas: [...]}]. A etapa
//   aponta pra sua seção com `secao`; sem ela (ou com uma seção que não existe
//   mais) a etapa fica no grupo "sem seção", que vem antes da primeira seção.
//   Sub-etapa não tem `secao`: fica sempre com a etapa dela.
// A ordem dentro de cada grupo é a ordem do array do checklist.

// id de seção novo (o servidor só aceita letras, números, _ e -)
export const novoIdSecao = () => `sec-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

// id da seção da etapa, ou null se não tem (ou se a dela não existe mais)
const secaoDe = (etapa, validas) => (validas.has(etapa.secao) ? etapa.secao : null);

// etapa sem a chave `secao`
const semSecao = (etapa) => {
  const resto = { ...etapa };
  delete resto.secao;
  return resto;
};

// [{secao: null | {id, titulo}, etapas}] — grupo "sem seção" primeiro, depois cada seção
export const agrupar = (checklist, secoes) => {
  const validas = new Set(secoes.map(s => s.id));
  const porSecao = new Map(secoes.map(s => [s.id, []]));
  const soltas = [];
  for (const etapa of checklist) {
    const sid = secaoDe(etapa, validas);
    (sid ? porSecao.get(sid) : soltas).push(etapa);
  }
  return [{ secao: null, etapas: soltas }, ...secoes.map(s => ({ secao: s, etapas: porSecao.get(s.id) }))];
};

// Leva a etapa pra seção `secaoId` (null = sem seção), antes da etapa
// `antesDeId` (null = no fim do grupo). Etapas de outros grupos não mudam de lugar.
export const moverEtapa = (checklist, secoes, etapaId, secaoId, antesDeId) => {
  const etapa = checklist.find(e => e.id === etapaId);
  if (!etapa) return checklist;
  const movida = secaoId ? { ...etapa, secao: secaoId } : semSecao(etapa);
  const resto = checklist.filter(e => e.id !== etapaId);
  let i = antesDeId ? resto.findIndex(e => e.id === antesDeId) : -1;
  if (i < 0) {
    // fim do grupo: logo depois da última etapa dele (grupo vazio: fim da lista)
    const validas = new Set(secoes.map(s => s.id));
    let ultima = -1;
    resto.forEach((e, idx) => { if (secaoDe(e, validas) === (secaoId || null)) ultima = idx; });
    i = ultima >= 0 ? ultima + 1 : resto.length;
  }
  return [...resto.slice(0, i), movida, ...resto.slice(i)];
};

// muda a seção de lugar (antes de `antesDeId`; null = vira a última)
export const moverSecao = (secoes, secaoId, antesDeId) => {
  const secao = secoes.find(s => s.id === secaoId);
  if (!secao) return secoes;
  const resto = secoes.filter(s => s.id !== secaoId);
  const i = antesDeId ? resto.findIndex(s => s.id === antesDeId) : -1;
  return i < 0 ? [...resto, secao] : [...resto.slice(0, i), secao, ...resto.slice(i)];
};

// leva a sub-etapa da etapa `deId` pra etapa `paraId`, antes da sub `antesDeId` (null = fim)
export const moverSub = (checklist, subId, deId, paraId, antesDeId) => {
  const sub = checklist.find(e => e.id === deId)?.subetapas?.find(s => s.id === subId);
  if (!sub) return checklist;
  return checklist.map(e => {
    if (e.id !== deId && e.id !== paraId) return e;
    let subs = (e.subetapas || []).filter(s => s.id !== subId);
    if (e.id === paraId) {
      const i = antesDeId ? subs.findIndex(s => s.id === antesDeId) : -1;
      subs = i < 0 ? [...subs, sub] : [...subs.slice(0, i), sub, ...subs.slice(i)];
    }
    return { ...e, subetapas: subs };
  });
};

// etapa logo acima desta, no mesmo grupo (é quem vira a mãe ao indentar)
export const etapaAcima = (checklist, secoes, etapaId) => {
  const grupo = agrupar(checklist, secoes).find(g => g.etapas.some(e => e.id === etapaId));
  const i = grupo ? grupo.etapas.findIndex(e => e.id === etapaId) : -1;
  return i > 0 ? grupo.etapas[i - 1] : null;
};

// Etapa vira a última sub-etapa da etapa de cima. Só existem 2 níveis, então
// as sub-etapas dela vão junto, no mesmo nível, logo depois dela.
export const indentar = (checklist, secoes, etapaId) => {
  const mae = etapaAcima(checklist, secoes, etapaId);
  const etapa = checklist.find(e => e.id === etapaId);
  if (!mae || !etapa) return checklist;
  const { subetapas = [], ...propria } = semSecao(etapa);  // sub-etapa não tem seção
  return checklist
    .filter(e => e.id !== etapaId)
    .map(e => (e.id === mae.id ? { ...e, subetapas: [...(e.subetapas || []), propria, ...subetapas] } : e));
};

// sub-etapa vira etapa logo depois da mãe, na mesma seção dela
export const desindentar = (checklist, subId, maeId) => {
  const mae = checklist.find(e => e.id === maeId);
  const sub = mae?.subetapas?.find(s => s.id === subId);
  if (!sub) return checklist;
  const nova = { ...sub, subetapas: [], ...(mae.secao ? { secao: mae.secao } : {}) };
  return checklist.flatMap(e => (e.id === maeId
    ? [{ ...e, subetapas: e.subetapas.filter(s => s.id !== subId) }, nova]
    : [e]));
};

// apaga uma etapa (com as sub-etapas) ou uma sub-etapa, pelo id
export const excluirItem = (checklist, id) => checklist
  .filter(e => e.id !== id)
  .map(e => ((e.subetapas || []).some(s => s.id === id) ? { ...e, subetapas: e.subetapas.filter(s => s.id !== id) } : e));

// Apaga a seção (só o título): as etapas dela passam pra seção de cima, ou
// ficam sem seção se ela era a primeira. Nenhuma etapa é apagada.
export const excluirSecao = (checklist, secoes, secaoId) => {
  const i = secoes.findIndex(s => s.id === secaoId);
  const destino = i > 0 ? secoes[i - 1].id : null;
  return {
    secoes: secoes.filter(s => s.id !== secaoId),
    checklist: checklist.map(e => (e.secao !== secaoId ? e : destino ? { ...e, secao: destino } : semSecao(e))),
  };
};
