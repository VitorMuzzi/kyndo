// Tela de entrada: login, "esqueci a senha" e redefinir senha pelo link do e-mail (?redefinir=token). Tudo numa tela só, trocando de "modo".
import React, { useState } from 'react';
import { API } from '../api.js';
import { APP_VERSION } from '../constants.jsx';

// classes repetidas dos campos, rótulos e links da tela
const CAMPO = 'w-full p-3 bg-slate-800 text-slate-100 border border-slate-700 rounded-xl outline-none focus:border-emerald-500';
const ROTULO = 'block text-xs font-bold text-slate-400 uppercase mb-1';
const LINK = 'w-full text-xs font-bold text-slate-400 hover:text-emerald-300 transition-colors';

// fetch puro, não authFetch: aqui ainda não há sessão (e um 401 não deve recarregar a página).
const enviar = (url, body, { metodo = 'POST', token } = {}) => fetch(url, {
  method: metodo,
  headers: { 'Content-Type': 'application/json', ...(token && { Authorization: `Bearer ${token}` }) },
  body: JSON.stringify(body),
});

// onLogin recebe os dados do usuário (com o token) quando o login dá certo
// Login recusado: senha errada fica genérica (não diz se o usuário existe);
// trava de tentativas (429) e admin com senha padrão (403) mostram o motivo.
const motivoDoLogin = async (res, padrao) => {
  if (res.status !== 429 && res.status !== 403) return padrao;
  return (await res.json().catch(() => ({}))).detail || padrao;
};

export default function LoginScreen({ onLogin }) {
  const [nome, setNome] = useState('');
  const [senha, setSenha] = useState('');
  const [erro, setErro] = useState('');   // mensagem vermelha
  // 'login' | 'esqueci' | 'redefinir' (link do e-mail, ?redefinir=token)
  const [tokenRedefinir] = useState(() => new URLSearchParams(window.location.search).get('redefinir'));
  const [modo, setModo] = useState(() => (tokenRedefinir ? 'redefinir' : 'login'));
  const [aviso, setAviso] = useState('');  // mensagem verde
  const [novaSenha, setNovaSenha] = useState('');
  const [confirmarSenha, setConfirmarSenha] = useState('');

  // troca de modo limpando mensagens e senhas digitadas
  const irPara = (novoModo) => {
    setModo(novoModo); setAviso(''); setErro(''); setSenha(''); setNovaSenha(''); setConfirmarSenha('');
  };

  // "Esqueci a senha": manda link por e-mail ou avisa um admin
  const pedirNovaSenha = async (e) => {
    e.preventDefault();
    setErro('');
    try {
      const res = await enviar(`${API}/esqueci-senha`, { nome });
      const data = await res.json().catch(() => ({}));
      if (res.ok) setAviso(data.msg);
      else setErro(data.detail || 'Não foi possível registrar o pedido.');
    } catch {
      setErro('Erro ao conectar com o servidor.');
    }
  };

  // veio pelo link do e-mail: cria a senha nova usando o token da URL
  const redefinirSenha = async (e) => {
    e.preventDefault();
    setErro('');
    if (novaSenha !== confirmarSenha) { setErro('As senhas novas não coincidem.'); return; }
    if (novaSenha.length < 8) { setErro('A senha deve ter pelo menos 8 caracteres.'); return; }
    try {
      const res = await enviar(`${API}/redefinir-senha`, { token: tokenRedefinir, nova_senha: novaSenha });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErro(data.detail || 'Não foi possível redefinir a senha.'); return; }
      // Tira o token da barra de endereço: ele já foi usado.
      window.history.replaceState(null, '', window.location.pathname);
      irPara('login');
      setAviso(data.msg);
    } catch {
      setErro('Erro ao conectar com o servidor.');
    }
  };

  // login normal
  const handleLogin = async (e) => {
    e.preventDefault();
    try {
      const res = await enviar(`${API}/login`, { nome, senha });
      if (res.ok) {
        onLogin(await res.json());
      } else {
        setErro(await motivoDoLogin(res, 'Usuário ou senha incorretos.'));
      }
    } catch {
      setErro('Erro ao conectar com o servidor.');
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-4">
      {/* versão do app no canto */}
      <span className="fixed bottom-1.5 right-2 text-[9px] text-white/20 font-mono pointer-events-none select-none">{APP_VERSION}</span>
      <div className="bg-slate-900 border border-slate-800 p-8 rounded-2xl shadow-2xl w-full max-w-md">
        <h1 className="text-3xl font-black text-emerald-400 italic tracking-tighter uppercase mb-2 text-center">Kyndo</h1>
        <p className="text-slate-400 text-center mb-8 text-sm">
          {modo === 'esqueci' ? 'Esqueci a senha' : modo === 'redefinir' ? 'Criar nova senha' : 'Acesse o quadro de tarefas'}
        </p>

        {/* mensagens de erro / aviso */}
        {erro && <div className="bg-red-500/10 text-red-400 border border-red-500/20 p-3 rounded-lg mb-4 text-sm font-bold text-center">{erro}</div>}
        {aviso && <div className="bg-emerald-500/10 text-emerald-300 border border-emerald-500/20 p-3 rounded-lg mb-4 text-sm text-center">{aviso}</div>}

        {/* formulário de cada modo: esqueci → redefinir → login (trocar senha fica em Configurações → Minha conta) */}
        {modo === 'esqueci' ? (
          aviso ? (
            <button onClick={() => irPara('login')} className="w-full bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold py-3 rounded-xl transition-colors">Voltar ao login</button>
          ) : (
            <form onSubmit={pedirNovaSenha} className="space-y-4">
              <p className="text-sm text-slate-400">Digite seu usuário ou e-mail. Se você tiver e-mail cadastrado, chega um link para criar uma nova senha; senão, um administrador recebe o pedido.</p>
              <div>
                <label className={ROTULO}>Usuário ou e-mail</label>
                <input type="text" autoFocus value={nome} onChange={e => setNome(e.target.value)} className={CAMPO} required />
              </div>
              <button type="submit" className="w-full bg-emerald-600 hover:bg-emerald-700 text-white font-bold py-3 rounded-xl transition-colors shadow-lg">Pedir nova senha</button>
              <button type="button" onClick={() => irPara('login')} className={LINK}>Voltar ao login</button>
            </form>
          )
        ) : modo === 'redefinir' ? (
          <form onSubmit={redefinirSenha} className="space-y-4">
            <div>
              <label className={ROTULO}>Nova senha</label>
              <input type="password" autoFocus value={novaSenha} onChange={e => setNovaSenha(e.target.value)} className={CAMPO} required />
            </div>
            <div>
              <label className={ROTULO}>Confirmar nova senha</label>
              <input type="password" value={confirmarSenha} onChange={e => setConfirmarSenha(e.target.value)} className={CAMPO} required />
            </div>
            <button type="submit" className="w-full bg-emerald-600 hover:bg-emerald-700 text-white font-bold py-3 rounded-xl transition-colors shadow-lg mt-4">Salvar nova senha</button>
            <button type="button" onClick={() => { window.history.replaceState(null, '', window.location.pathname); irPara('login'); }} className={LINK}>Voltar ao login</button>
          </form>
        ) : (
          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className={ROTULO}>Usuário ou e-mail</label>
              <input type="text" value={nome} onChange={e => setNome(e.target.value)} className={CAMPO} required />
            </div>
            <div>
              <label className={ROTULO}>Senha</label>
              <input type="password" value={senha} onChange={e => setSenha(e.target.value)} className={CAMPO} required />
            </div>
            <button type="submit" className="w-full bg-emerald-600 hover:bg-emerald-700 text-white font-bold py-3 rounded-xl transition-colors shadow-lg mt-4">
              Entrar
            </button>
            {/* atalhos pros outros modos */}
            <div className="flex justify-center">
              <button type="button" onClick={() => irPara('esqueci')} className="text-xs font-bold text-slate-400 hover:text-emerald-300 transition-colors">
                Esqueci a senha
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
