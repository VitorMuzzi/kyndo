// Acesso ao backend: endereço da API, a sessão guardada na aba e o fetch que
// já manda o token de login.

// backend no mesmo host da página, porta 8095
export const API = `http://${window.location.hostname}:8095`;

// Onde a sessão fica (sessionStorage: some quando a aba fecha).
export const CHAVE_TOKEN = 'kyndo_token';
export const CHAVE_USUARIO = 'kyndo_user';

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

// fetch com o token da sessão; se o servidor responder 401, desloga
export const authFetch = (url, options = {}) => {
  const token = lerToken();
  const headers = { ...options.headers };
  if (token) headers['Authorization'] = `Bearer ${token}`;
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
