// Lógica dos filtros e ordenações do quadro: opções, teste de cada card e comparador.

import { PRIORIDADE_ORDEM } from './constants.jsx';

// Filtros do quadro. Dentro de um grupo vale qualquer um (Alta OU Urgente);
// entre grupos valem todos (Alta E responsável Ana E vencido).
export const FILTRO_VAZIO = { minhas: false, prioridades: [], pessoas: [], prazo: '', atributos: [] };

// opções que aparecem no painel de filtros
export const PRIORIDADES = ['Urgente', 'Alta', 'Normal', 'Baixa'];

export const PRAZOS = [
  { val: 'vencidos', label: 'Vencidos' },
  { val: 'hoje', label: 'Vencem hoje' },
  { val: 'semana', label: 'Próximos 7 dias' },
  { val: 'sem', label: 'Sem prazo' },
];

// cada atributo traz o teste do card; `permissao` esconde de quem não tem
export const ATRIBUTOS = [
  { val: 'seguindo', label: 'Que eu sigo', teste: c => c.seguindo },
  { val: 'trabalhando', label: 'Alguém trabalhando agora', teste: c => c.trabalhando_agora },
  { val: 'nao_visto', label: 'Com novidade não vista', teste: c => c.nao_visto },
  { val: 'sugestao', label: 'Com sugestão pendente', teste: c => c.sugestoes_pendentes > 0, permissao: 'decidir_sugestoes' },
  { val: 'recorrente', label: 'Recorrentes', teste: c => c.recorrente },
  { val: 'github', label: 'Com GitHub', teste: c => !!c.github_url || !!c.github },
  // c.github.prs: as PRs do card (link e código), ver sinal_dos_prs no backend
  { val: 'ci_falhando', label: 'CI falhando', teste: c => (c.github?.prs || []).some(p => p.ci === 'falha') },
  { val: 'esperando_revisao', label: 'PR esperando revisão', teste: c => (c.github?.prs || []).some(p => p.estado === 'aberta' && p.revisao === 'pendente') },
];

// ordenações dos cards dentro da coluna
export const ORDENACOES = [
  { val: 'prioridade_desc', label: 'Maior prioridade primeiro' },
  { val: 'prioridade_asc', label: 'Menor prioridade primeiro' },
  { val: 'prazo', label: 'Prazo mais próximo primeiro' },
  { val: 'criacao_desc', label: 'Criados mais recentemente' },
  { val: 'criacao_asc', label: 'Criados há mais tempo' },
  { val: 'alteracao', label: 'Alterados mais recentemente' },
  { val: 'padrao', label: 'Sem ordenação (ordem manual)' },
];

// data local → "aaaa-mm-dd" (sem toISOString, que puxa pro UTC)
const isoDia = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

// Quem "é" do card: os responsáveis, ou o autor se ninguém foi colocado.
// (sem os espaços das pontas: "lucas " e "lucas" são a mesma pessoa)
export const pessoasDoCard = (c) => ((c.responsaveis || []).length ? c.responsaveis : [c.autor])
  .map(n => (n || '').trim()).filter(Boolean);

// número que aparece no botão de filtros
export const qtdFiltrosAtivos = (f) =>
  (f.minhas ? 1 : 0) + f.prioridades.length + f.pessoas.length + (f.prazo ? 1 : 0) + f.atributos.length;

// O card passa em todos os filtros ligados?
// `concluidas`: ids das colunas de concluído — card lá dentro não está vencido.
export function passaNoFiltro(card, f, { usuario, concluidas }) {
  if (f.minhas && card.autor !== usuario && !(card.responsaveis || []).includes(usuario)) return false;
  if (f.prioridades.length && !f.prioridades.includes(card.prioridade || 'Normal')) return false;
  if (f.pessoas.length && !pessoasDoCard(card).some(p => f.pessoas.includes(p))) return false;
  if (f.prazo) {
    const hoje = isoDia(new Date());
    const prazo = card.prazo || '';
    if (f.prazo === 'sem') {
      if (prazo) return false;
    } else {
      if (!prazo || concluidas.has(card.status)) return false;
      const daquiA7 = new Date(); daquiA7.setDate(daquiA7.getDate() + 7);
      if (f.prazo === 'vencidos' && !(prazo < hoje)) return false;
      if (f.prazo === 'hoje' && prazo !== hoje) return false;
      if (f.prazo === 'semana' && !(prazo >= hoje && prazo <= isoDia(daquiA7))) return false;
    }
  }
  return f.atributos.every(a => ATRIBUTOS.find(x => x.val === a)?.teste(card) ?? true);
}

// "dd/mm/aaaa" → "aaaa-mm-dd", pra comparar como texto.
const criacaoIso = (c) => (c.data_criacao || '').split('/').reverse().join('-');
// ordem manual (arrastada) — desempate de todas as ordenações
const porOrdem = (a, b) => (a.ordem ?? 0) - (b.ordem ?? 0);

// devolve o comparador pro .sort() conforme a ordenação escolhida
export function compararCards(ordenacao) {
  return (a, b) => {
    let d = 0;
    if (ordenacao === 'prioridade_desc') d = (PRIORIDADE_ORDEM[b.prioridade] || 0) - (PRIORIDADE_ORDEM[a.prioridade] || 0);
    else if (ordenacao === 'prioridade_asc') d = (PRIORIDADE_ORDEM[a.prioridade] || 0) - (PRIORIDADE_ORDEM[b.prioridade] || 0);
    else if (ordenacao === 'prazo') d = (a.prazo || '9999').localeCompare(b.prazo || '9999');  // sem prazo vai pro fim
    else if (ordenacao === 'criacao_desc') d = criacaoIso(b).localeCompare(criacaoIso(a));
    else if (ordenacao === 'criacao_asc') d = criacaoIso(a).localeCompare(criacaoIso(b));
    else if (ordenacao === 'alteracao') d = (b.updated_em || '').localeCompare(a.updated_em || '');
    return d !== 0 ? d : porOrdem(a, b);
  };
}
