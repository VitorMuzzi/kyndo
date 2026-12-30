// Acesso ao backend: endereço da API, a sessão guardada na aba, o painel
// aberto e o fetch que já manda o token de login e o painel.

// backend no mesmo host da página, porta 8095
export const API = `http://${window.location.hostname}:8095`;

// Onde a sessão fica (sessionStorage: some quando a aba fecha).
export const CHAVE_TOKEN = 'kyndo_token';
export const CHAVE_USUARIO = 'kyndo_user';
// Painel aberto (3.0): um por aba; o último aberto fica no navegador (ver lerPainel).
const CHAVE_PAINEL = 'kyndo_painel';

// Nome antigo do projeto: quem estava logado antes da troca não cai, a sessão
// só muda de chave na primeira carga.
try {
  for (const [antiga, nova] of [['demandaflow_token', CHAVE_TOKEN], ['demandaflow_user', CHAVE_USUARIO]]) {
    const valor = sessionStorage.getItem(antiga);
    if (valor !== null) {
      if (sessionStorage.getItem(nova) === null) sessionStorage.setItem(nova, valor);
      sessionStorage.removeItem(antiga);
    }
  }
} catch { /* storage bloqueado: não há sessão pra migrar */ }

// leitura e escrita da sessão num lugar só
export const lerToken = () => sessionStorage.getItem(CHAVE_TOKEN);
export const guardarSessao = ({ token, usuario }) => {
  if (token !== undefined) sessionStorage.setItem(CHAVE_TOKEN, token);
  if (usuario !== undefined) sessionStorage.setItem(CHAVE_USUARIO, JSON.stringify(usuario));
};
export const limparSessao = () => {
  sessionStorage.removeItem(CHAVE_USUARIO);
  sessionStorage.removeItem(CHAVE_TOKEN);
};

// painel aberto: o servidor sabe por este cabeçalho em que painel cada chamada mexe.
// Cada aba tem o SEU (sessionStorage, como o login): se ficasse só no
// localStorage, que é um para todas as abas, abrir outro painel numa aba fazia
// a aba antiga salvar, excluir ou renomear no painel errado. O localStorage
// guarda só o último aberto, pra aba nova começar nele.
let painelDaCarga = '';  // reserva se o storage estiver bloqueado
try {
  if (!sessionStorage.getItem(CHAVE_PAINEL)) {
    const ultimo = localStorage.getItem(CHAVE_PAINEL);
    if (ultimo) sessionStorage.setItem(CHAVE_PAINEL, ultimo);
  }
} catch { /* storage bloqueado: fica só nesta carga */ }
export const lerPainel = () => {
  try { return sessionStorage.getItem(CHAVE_PAINEL) || ''; } catch { return painelDaCarga; }
};
export const escolherPainel = (id) => {
  painelDaCarga = id || '';
  try {
    if (id) {
      sessionStorage.setItem(CHAVE_PAINEL, id);
      localStorage.setItem(CHAVE_PAINEL, id);
    } else {
      sessionStorage.removeItem(CHAVE_PAINEL);
      localStorage.removeItem(CHAVE_PAINEL);
    }
  } catch { /* storage bloqueado: fica só nesta carga */ }
};
// troca de painel: grava e recarrega a página (tudo da tela é do painel)
export const abrirPainel = (id, extra = '') => {
  escolherPainel(id);
  window.location.href = `${window.location.pathname}${extra}`;
};

// fetch com o token da sessão e o painel aberto; se o servidor responder 401, desloga
export const authFetch = (url, options = {}) => {
  const token = lerToken();
  const headers = { ...options.headers };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const painel = lerPainel();
  if (painel && !headers['X-Painel']) headers['X-Painel'] = painel;
  // FormData precisa que o navegador monte o próprio boundary do multipart —
  // nunca forçar JSON por cima, senão o upload chega ilegível no servidor.
  if (!headers['Content-Type'] && options.method !== 'GET' && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }

  return fetch(url, { ...options, headers }).then(res => {
    // token vencido/inválido: limpa a sessão e recarrega (volta pro login)
    if (res.status === 401) {
      limparSessao();
      window.location.reload();
    }
    return res;
  });
};

// Sair: avisa o servidor (derruba o token em todas as abas) e limpa a aba.
export const encerrarSessao = () => {
  const token = lerToken();
  if (token) {
    fetch(`${API}/logout`, { method: 'POST', headers: { Authorization: `Bearer ${token}` }, keepalive: true }).catch(() => {});
  }
  limparSessao();
};
