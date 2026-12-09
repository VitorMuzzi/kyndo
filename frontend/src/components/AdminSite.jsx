// Tela "Administração do site" (só a conta da administração do site, users.role
// "superadmin"): todos os painéis (passar a posse), todas as contas (criar,
// senha temporária) e os backups. Nada aqui depende do painel aberto.
import { useEffect, useState } from 'react';
import { Archive, Crown, KeyRound, LayoutGrid, User, Users } from 'lucide-react';
import { API, authFetch } from '../api.js';
import Backups from './Backups.jsx';
import { IconePainel } from './TrilhoPaineis.jsx';

// 1536000 -> "1,5 MB"
const tamanhoLegivel = (bytes) => {
  if (bytes == null) return '—';
  if (bytes < 1024) return `${bytes} B`;
  const unidades = ['KB', 'MB', 'GB'];
  let valor = bytes / 1024;
  let i = 0;
  while (valor >= 1024 && i < unidades.length - 1) { valor /= 1024; i += 1; }
  return `${valor.toLocaleString('pt-BR', { maximumFractionDigits: 1 })} ${unidades[i]}`;
};

const dataLegivel = (iso) => (iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '—');

// senha temporária de 8 letras, sem as que se confundem (0/O, 1/l/I)
const gerarSenha = () => {
  const letras = 'abcdefghjkmnpqrstuvwxyz23456789';
  return Array.from(crypto.getRandomValues(new Uint8Array(8)), b => letras[b % letras.length]).join('');
};

const ABAS = [
  { key: 'paineis', label: 'Painéis', icone: LayoutGrid },
  { key: 'contas', label: 'Contas', icone: Users },
  { key: 'backups', label: 'Backups', icone: Archive },
];

const campo = 'w-full p-2 bg-slate-950 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-emerald-500 text-sm';

// ------------------------------------------------------------------ painéis

function Paineis() {
  const [paineis, setPaineis] = useState(null);
  const [contas, setContas] = useState([]);
  const [passando, setPassando] = useState(null);  // id do painel com a escolha de novo dono aberta
  const [escolhido, setEscolhido] = useState('');
  const [msg, setMsg] = useState({ texto: '', ok: true });

  const carregar = () => authFetch(`${API}/site/paineis`).then(r => (r.ok ? r.json() : [])).then(setPaineis);
  useEffect(() => {
    carregar();
    authFetch(`${API}/site/contas`).then(r => (r.ok ? r.json() : [])).then(setContas);
  }, []);

  const abrir = (p) => {
    setMsg({ texto: '', ok: true });
    setEscolhido('');
    setPassando(passando === p.id ? null : p.id);
  };

  const passar = async (p) => {
    const novo = contas.find(c => c.id === escolhido);
    if (!novo) return;
    const fora = !novo.paineis.some(x => x.id === p.id);
    if (!window.confirm(`Passar a posse de "${p.nome}" para ${novo.nome}?${fora ? ` ${novo.nome} ainda não está no painel e vai entrar como Superadmin.` : ''}`)) return;
    const res = await authFetch(`${API}/site/paineis/${p.id}/posse`, { method: 'POST', body: JSON.stringify({ user_id: novo.id }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setMsg({ texto: data.detail || 'Não foi possível passar a posse.', ok: false }); return; }
    setMsg({ texto: `${data.dono} agora é o dono de "${p.nome}".`, ok: true });
    setPassando(null);
    carregar();
  };

  if (!paineis) return <p className="text-sm text-slate-400">Carregando...</p>;
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-400">
        Todos os painéis do Kyndo. Se o dono de um painel saiu da empresa, passe a posse para outra pessoa: ela entra no
        painel (se ainda não estava) com o cargo Superadmin.
      </p>
      {msg.texto && <p className={`text-sm font-bold ${msg.ok ? 'text-emerald-400' : 'text-red-400'}`}>{msg.texto}</p>}
      <div className="rounded-xl border border-slate-800 divide-y divide-slate-800">
        {paineis.map(p => (
          <div key={p.id} className="px-4 py-3 space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              <IconePainel painel={p} tamanho="w-10 h-10 text-xs" ativo/>
              <div className="flex-1 min-w-[180px]">
                <p className="font-bold text-slate-100 truncate">{p.nome}</p>
                <p className="text-xs text-slate-400 flex items-center gap-1">
                  <Crown size={12} className="text-amber-400"/> {p.dono || <span className="italic">sem dono</span>}
                </p>
              </div>
              <div className="text-xs text-slate-500 flex flex-wrap gap-x-4 gap-y-1">
                <span>{p.pessoas} pessoa{p.pessoas === 1 ? '' : 's'}</span>
                <span>{p.cards ?? '—'} card{p.cards === 1 ? '' : 's'}</span>
                <span>{tamanhoLegivel(p.tamanho)}</span>
                <span title="Última alteração registrada no log">mexido em {dataLegivel(p.ultima_atividade)}</span>
              </div>
              <button onClick={() => abrir(p)} className="text-xs font-bold text-amber-300 hover:underline">
                {passando === p.id ? 'Cancelar' : 'Passar a posse'}
              </button>
            </div>
            {passando === p.id && (
              <div className="flex flex-wrap items-center gap-2 pl-[52px]">
                <select value={escolhido} onChange={e => setEscolhido(e.target.value)} className={`${campo} max-w-xs`}>
                  <option value="">Escolha a nova dona ou o novo dono...</option>
                  {contas.filter(c => c.id !== p.dono_id).map(c => (
                    <option key={c.id} value={c.id}>{c.nome}{c.paineis.some(x => x.id === p.id) ? '' : ' (vai entrar no painel)'}</option>
                  ))}
                </select>
                <button onClick={() => passar(p)} disabled={!escolhido}
                  className="px-3 py-2 rounded-lg text-sm font-bold bg-amber-600 hover:bg-amber-500 disabled:opacity-50 text-white">
                  Passar a posse
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------- contas

function NovaConta({ onCriada }) {
  const [nome, setNome] = useState('');
  const [email, setEmail] = useState('');
  const [senha, setSenha] = useState(gerarSenha);
  const [msg, setMsg] = useState({ texto: '', ok: true });

  const criar = async (e) => {
    e.preventDefault();
    const res = await authFetch(`${API}/site/contas`, { method: 'POST', body: JSON.stringify({ nome, email, senha }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setMsg({ texto: data.detail || 'Não foi possível criar a conta.', ok: false }); return; }
    setMsg({ texto: `Conta "${data.nome}" criada. Senha temporária: ${senha}`, ok: true });
    setNome(''); setEmail(''); setSenha(gerarSenha());
    onCriada();
  };

  return (
    <form onSubmit={criar} className="bg-slate-800/60 p-5 rounded-xl border border-slate-700 space-y-3">
      <h3 className="text-sm font-black text-slate-100 flex items-center gap-2"><User size={16}/> Nova conta</h3>
      <p className="text-xs text-slate-400">
        A conta nasce sem painel. Depois, quem administra um painel traz a pessoa em Configurações → Usuários →
        "Adicionar quem já tem conta". A pessoa troca a senha temporária no primeiro login.
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <input value={nome} onChange={e => setNome(e.target.value)} placeholder="Nome de usuário" maxLength={40} required className={campo}/>
        <input type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="E-mail (opcional)" className={campo}/>
        <input value={senha} onChange={e => setSenha(e.target.value)} placeholder="Senha temporária" required className={`${campo} font-mono`}/>
      </div>
      {msg.texto && <p className={`text-sm font-bold ${msg.ok ? 'text-emerald-400' : 'text-red-400'} select-all`}>{msg.texto}</p>}
      <button type="submit" disabled={!nome.trim() || !senha}
        className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white rounded-lg text-sm font-bold">
        Criar conta
      </button>
    </form>
  );
}

function Contas() {
  const [contas, setContas] = useState(null);
  const [busca, setBusca] = useState('');
  const [editando, setEditando] = useState(null);  // id da conta com a senha temporária aberta
  const [senha, setSenha] = useState('');
  const [aviso, setAviso] = useState(null);  // { nome, senha } definida agora, ou { erro }

  const carregar = () => authFetch(`${API}/site/contas`).then(r => (r.ok ? r.json() : [])).then(setContas);
  useEffect(() => { carregar(); }, []);

  const abrirSenha = (c) => {
    setAviso(null);
    if (editando === c.id) { setEditando(null); return; }
    setEditando(c.id);
    setSenha(gerarSenha());
  };

  const salvarSenha = async (c) => {
    const res = await authFetch(`${API}/site/contas/${c.id}/senha`, { method: 'PUT', body: JSON.stringify({ nova_senha: senha }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setAviso({ erro: data.detail || 'Não foi possível definir a senha.' }); return; }
    setAviso({ nome: c.nome, senha });
    setEditando(null);
    carregar();
  };

  if (!contas) return <p className="text-sm text-slate-400">Carregando...</p>;
  const termo = busca.trim().toLowerCase();
  const visiveis = contas.filter(c => !termo || c.nome.toLowerCase().includes(termo) || (c.email || '').includes(termo));
  return (
    <div className="space-y-6">
      <NovaConta onCriada={carregar}/>
      {aviso?.senha && (
        <div className="p-4 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-sm text-emerald-200 flex flex-wrap items-center gap-2">
          <KeyRound size={16} className="shrink-0"/>
          <span>Senha temporária de <b>{aviso.nome}</b>:</span>
          <code className="px-2 py-0.5 rounded bg-slate-900 text-emerald-300 font-mono select-all">{aviso.senha}</code>
          <span className="text-emerald-200/70">— passe para a pessoa; ela cria uma nova no próximo login.</span>
        </div>
      )}
      {aviso?.erro && <p className="text-sm font-bold text-red-400">{aviso.erro}</p>}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <h3 className="text-sm font-black text-slate-200">{contas.length} conta{contas.length === 1 ? '' : 's'}</h3>
          <input value={busca} onChange={e => setBusca(e.target.value)} placeholder="Procurar por nome ou e-mail"
            className={`${campo} max-w-xs ml-auto`}/>
        </div>
        <div className="rounded-xl border border-slate-800 divide-y divide-slate-800">
          {visiveis.map(c => (
            <div key={c.id} className="px-4 py-3 space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-bold text-slate-100">{c.nome}</span>
                {c.admin_site && <span className="text-[10px] font-black uppercase px-2 py-0.5 rounded-full bg-orange-500/15 text-orange-300">administração do site</span>}
                {c.senha_temporaria && <span className="text-[10px] font-black uppercase px-2 py-0.5 rounded-full bg-slate-800 text-slate-400">senha temporária</span>}
                {c.pediu_senha && <span className="text-[10px] font-black uppercase px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300">pediu nova senha</span>}
                <span className="text-xs text-slate-500">{c.email || 'sem e-mail'}</span>
                {!c.admin_site && (
                  <button onClick={() => abrirSenha(c)} className="ml-auto text-xs font-bold text-emerald-400 hover:underline">
                    {editando === c.id ? 'Cancelar' : 'Definir senha temporária'}
                  </button>
                )}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {c.paineis.length === 0 && <span className="text-xs text-slate-500 italic">sem painel</span>}
                {c.paineis.map(p => (
                  <span key={p.id} className="flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">
                    <span className="w-2 h-2 rounded-full" style={{ backgroundColor: p.cor || '#10b981' }}/>
                    {p.nome}{p.dono && <Crown size={11} className="text-amber-400"/>}
                  </span>
                ))}
              </div>
              {editando === c.id && (
                <div className="flex flex-wrap items-center gap-2">
                  <input value={senha} onChange={e => setSenha(e.target.value)} className={`${campo} max-w-[200px] font-mono`}/>
                  <button onClick={() => salvarSenha(c)} disabled={!senha}
                    className="px-3 py-2 rounded-lg text-sm font-bold bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white">
                    Definir senha
                  </button>
                  <span className="text-xs text-slate-500">As sessões abertas da pessoa são encerradas.</span>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// -------------------------------------------------------------------- tela

export default function AdminSite() {
  const [aba, setAba] = useState('paineis');
  return (
    <div className="h-full overflow-y-auto custom-scrollbar p-3 md:p-6">
      <div className="max-w-4xl mx-auto bg-slate-900 border border-slate-800 rounded-2xl shadow-xl flex flex-col">
        <div className="flex flex-wrap gap-2 px-4 md:px-8 pt-6">
          {ABAS.map(({ key, label, icone: Icone }) => (
            <button key={key} onClick={() => setAba(key)}
              className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-bold transition-colors ${aba === key ? 'bg-gradient-to-r from-emerald-500 to-teal-500 text-white' : 'bg-slate-800 text-slate-400 hover:bg-slate-700'}`}>
              <Icone size={16}/> {label}
            </button>
          ))}
        </div>
        <div className="p-4 md:p-8">
          {aba === 'paineis' && <Paineis/>}
          {aba === 'contas' && <Contas/>}
          {aba === 'backups' && <Backups/>}
        </div>
      </div>
    </div>
  );
}
