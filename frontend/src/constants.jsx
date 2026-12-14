// Constantes e ajudantes usados no app todo: versão, cores, prioridades,
// permissões, formatação de texto/data e as telas do menu lateral.

import React from 'react';
import { SquareKanban, ChartGantt, StickyNote, ClipboardList, PenTool, ChartColumn, Briefcase, Settings, ShieldCheck } from 'lucide-react';

// versão mostrada na tela (sobe junto com o commit)
export const APP_VERSION = 'v3.1.0';

// cores dos chips de usuário
export const USER_COLORS = [
  'bg-blue-500/15 text-blue-300',
  'bg-purple-500/15 text-purple-300',
  'bg-orange-500/15 text-orange-300',
  'bg-pink-500/15 text-pink-300',
  'bg-teal-500/15 text-teal-300',
  'bg-yellow-500/15 text-yellow-300',
  'bg-red-500/15 text-red-300',
  'bg-indigo-500/15 text-indigo-300',
];

// cor fixa por nome (soma dos caracteres), pra mesma pessoa ter sempre a mesma cor
export const userColor = (nome = '') => {
  let hash = 0;
  for (const c of nome) hash += c.charCodeAt(0);
  return USER_COLORS[hash % USER_COLORS.length];
};

// selo de prioridade
export const PRIORIDADES_BADGE = {
  'Baixa':   'bg-gradient-to-r from-green-500 to-emerald-600 text-white shadow-sm',
  'Normal':  'bg-gradient-to-r from-yellow-400 to-amber-400 text-gray-900 shadow-sm',
  'Alta':    'bg-gradient-to-r from-orange-500 to-amber-600 text-white shadow-sm',
  'Urgente': 'bg-gradient-to-r from-red-600 to-rose-600 text-white font-black shadow-sm',
};

// borda colorida + brilho do card no quadro, por prioridade
export const PRIORIDADE_CARD_STYLE = {
  'Baixa':   'border-l-4 border-l-emerald-500 hover:shadow-[0_0_24px_-6px_rgba(16,185,129,0.45)]',
  'Normal':  'border-l-4 border-l-amber-400 hover:shadow-[0_0_24px_-6px_rgba(251,191,36,0.45)]',
  'Alta':    'border-l-4 border-l-orange-500 hover:shadow-[0_0_24px_-6px_rgba(249,115,22,0.45)]',
  'Urgente': 'border-l-4 border-l-red-500 shadow-[0_0_18px_-6px_rgba(239,68,68,0.35)] hover:shadow-[0_0_28px_-6px_rgba(239,68,68,0.55)]',
};

// peso de cada prioridade, pra ordenar
export const PRIORIDADE_ORDEM = { 'Urgente': 4, 'Alta': 3, 'Normal': 2, 'Baixa': 1 };

// paleta dos nós (fundo, borda, texto)
export const NODE_COLORS = {
  blue:    { bg: '#dbeafe', border: '#2563eb', text: '#1e3a8a' },
  emerald: { bg: '#d1fae5', border: '#059669', text: '#064e3b' },
  purple:  { bg: '#ede9fe', border: '#7c3aed', text: '#4c1d95' },
  orange:  { bg: '#ffedd5', border: '#ea580c', text: '#7c2d12' },
  pink:    { bg: '#fce7f3', border: '#db2777', text: '#831843' },
  yellow:  { bg: '#fef9c3', border: '#ca8a04', text: '#713f12' },
};

// tela de Desenho: tamanho do quadro, cores e espessuras do pincel
export const DRAW_W = 2400;
export const DRAW_H = 1400;
export const DRAW_COLORS = ['#ffffff','#f87171','#fb923c','#facc15','#4ade80','#60a5fa','#a78bfa','#f472b6','#94a3b8','#000000'];
export const DRAW_SIZES  = [2, 5, 10, 22];

// o usuário tem essa permissão?
export const hasPermission = (user, key) => (user?.permissions || []).includes(key);

// Cargos que a pessoa tem, tirando o "Usuário" básico — viram chips estilo
// Discord do lado do autor de comentário/sugestão.
export function autorRoleChips(autorNome, allUsers) {
  const autor = (allUsers || []).find(u => u.nome === autorNome);
  const roles = (autor?.roles || []).filter(r => r.nome !== 'Usuário');
  if (roles.length === 0) return null;
  return roles.map(r => (
    <span key={r.id} className="text-[9px] font-bold px-1.5 py-0.5 rounded uppercase tracking-wider text-white" style={{ backgroundColor: r.cor }}>{r.nome}</span>
  ));
}

// "aaaa-mm-dd" → "dd/mm/aaaa"
export function formatarData(dataISO) {
  if (!dataISO) return '';
  const [ano, mes, dia] = dataISO.split('-');
  return `${dia}/${mes}/${ano}`;
}

// só link https do GitHub vira botão clicável (o servidor também confere)
export const ehLinkGithub = (url) => /^https:\/\/github\.com\//i.test(url || '');

// Cor do ícone do GitHub no card, conforme o sinal da PR ligada (ver
// calcular_sinal em backend/github_cliente.py): vermelho pede ação, amarelo
// está esperando, verde está sem pendência.
export const GITHUB_SINAL_COR = {
  vermelho: 'text-red-400',
  amarelo: 'text-amber-400',
  verde: 'text-emerald-400',
  roxo: 'text-purple-400',
  cinza: 'text-slate-500',
};

// texto com URLs viradas em links clicáveis (abre em outra aba)
export function renderTextWithLinks(text) {
  if (!text) return null;
  const parts = text.split(/(https?:\/\/[^\s]+|www\.[^\s]+)/g);
  return parts.map((part, i) => {
    if (/^(https?:\/\/|www\.)/.test(part)) {
      const href = part.startsWith('www.') ? `https://${part}` : part;
      return <a key={i} href={href} target="_blank" rel="noopener noreferrer" className="text-blue-600 hover:underline break-all">{part}</a>;
    }
    return part;
  });
}

// menção no texto: @[rótulo](card:id) ou @[rótulo](etapa:id)
const MENTION_TOKEN_RE = /(@\[[^\]]+\]\((?:card|etapa):[\w-]+\))/g;
const MENTION_PARSE_RE = /^@\[([^\]]+)\]\((card|etapa):([\w-]+)\)$/;

// monta o texto da menção pra inserir na sugestão
export function mentionToken(tipo, id, label) {
  return `@[${label}](${tipo}:${id})`;
}

// texto da sugestão com as menções viradas em botões que abrem o card/etapa
export function renderSuggestionText(text, { onCardClick, onEtapaClick } = {}) {
  if (!text) return null;
  const parts = text.split(MENTION_TOKEN_RE);
  return parts.map((part, i) => {
    const m = part.match(MENTION_PARSE_RE);
    if (!m) return part;
    const [, label, tipo, id] = m;
    return (
      <button
        key={i}
        type="button"
        onClick={() => (tipo === 'card' ? onCardClick?.(id) : onEtapaClick?.(id))}
        className="inline-flex items-center gap-1 px-1.5 py-0.5 mx-0.5 rounded bg-emerald-100 text-emerald-700 text-xs font-bold hover:bg-emerald-200 align-baseline"
      >
        {label}
      </button>
    );
  });
}

// ícone do GitHub em SVG
export const GitHubIcon = ({ size = 20, className = '' }) => (
  <svg viewBox="0 0 24 24" width={size} height={size} fill="currentColor" className={className} aria-hidden="true">
    <path d="M12 0C5.37 0 0 5.37 0 12c0 5.31 3.435 9.795 8.205 11.385.6.105.825-.255.825-.57 0-.285-.015-1.23-.015-2.235-3.015.555-3.795-.735-4.035-1.41-.135-.345-.72-1.41-1.23-1.695-.42-.225-1.02-.78-.015-.795.945-.015 1.62.87 1.845 1.23 1.08 1.815 2.805 1.305 3.495.99.105-.78.42-1.305.765-1.605-2.67-.3-5.46-1.335-5.46-5.925 0-1.305.465-2.385 1.23-3.225-.12-.3-.54-1.53.12-3.18 0 0 1.005-.315 3.3 1.23.96-.27 1.98-.405 3-.405s2.04.135 3 .405c2.295-1.56 3.3-1.23 3.3-1.23.66 1.65.24 2.88.12 3.18.765.84 1.23 1.905 1.23 3.225 0 4.605-2.805 5.625-5.475 5.925.435.375.81 1.095.81 2.22 0 1.605-.015 2.895-.015 3.3 0 .315.225.69.825.57A12.02 12.02 0 0 0 24 12c0-6.63-5.37-12-12-12z"/>
  </svg>
);

// Telas do menu lateral, na ordem em que aparecem. `permissao` esconde a tela
// de quem não tem acesso a ela.
export const TELAS = [
  { key: 'board',      label: 'Quadro',     icone: SquareKanban },
  { key: 'cronograma', label: 'Cronograma', icone: ChartGantt },
  { key: 'notas',      label: 'Notas',      icone: StickyNote },
  { key: 'relatorios', label: 'Relatórios', icone: ClipboardList },
  { key: 'desenho',    label: 'Desenho',    icone: PenTool },
  { key: 'dashboard',  label: 'Dashboard',  icone: ChartColumn },
  { key: 'gestao',     label: 'Gestão',     icone: Briefcase, permissao: 'acessar_gestao' },
];
// Configurações fica separada, no rodapé do menu
export const TELA_CONFIG = { key: 'config', label: 'Configurações', icone: Settings };
// Administração do site: também no rodapé, só para a conta da administração do site
export const TELA_SITE = { key: 'site', label: 'Administração do site', icone: ShieldCheck };
