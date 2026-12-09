// Tela de Administração: abas Minha conta (todo mundo), Usuários, Cargos,
// Log de Auditoria, E-mails e Backups — cada aba só aparece pra quem tem a
// permissão (Backups: só a administração do site).
import { useEffect, useState } from 'react';
import { User, Users, Trash2, ScrollText, Shield, Lock, KeyRound, MoreHorizontal, ChevronDown, Pencil, Mail, UserCircle, Network, SlidersHorizontal, LayoutGrid, Archive } from 'lucide-react';
import { API, authFetch } from '../api.js';
import { hasPermission } from '../constants.jsx';
import AuditLogPanel from './AuditLogPanel.jsx';
import RolesPanel from './RolesPanel.jsx';
import PermissoesPessoais from './PermissoesPessoais.jsx';
import { AdicionarMembro, ConfigPainel } from './MembrosPainel.jsx';
import MinhaConta from './MinhaConta.jsx';
import ConfigEmails from './ConfigEmails.jsx';
import Backups from './Backups.jsx';
import SairDoPainel from './SairDoPainel.jsx';

// Painel de edição que abre embaixo do usuário, por tipo.
const EDICOES = {
  nome: { rotulo: 'Novo nome', botao: 'Salvar nome',
    ajuda: 'O nome muda em todo o histórico (cards, comentários, tempo, auditoria) e passa a ser o usuário do login.' },
  senha: { rotulo: 'Senha temporária', botao: 'Definir senha',
    ajuda: 'A pessoa entra com esta senha e é obrigada a criar uma nova. As sessões abertas dela são encerradas.' },
  email: { rotulo: 'E-mail', botao: 'Salvar e-mail',
    ajuda: 'Os dois endereços (antigo e novo) recebem um aviso da troca. Deixe em branco para tirar o e-mail.' },
};

// ids de todos abaixo de `id` na hierarquia (em cascata), pela lista de usuários
const abaixoDe = (usuarios, id) => {
  const achados = new Set();
  const fila = [id];
  while (fila.length) {
    const atual = fila.pop();
    for (const u of usuarios) {
      if (u.chefe_id === atual && !achados.has(u.id)) { achados.add(u.id); fila.push(u.id); }
    }
  }
  return achados;
};

// Painel "Equipe" de um usuário: chefe direto e se ele só vê os subordinados.
// O servidor confere as travas (ciclo, próprio acesso, Superadmin...).
function PainelEquipe({ usuario, usuarios, onFechar, onSalvo }) {
  const [chefe, setChefe] = useState(usuario.chefe_id || '');
  const [soSubordinados, setSoSubordinados] = useState(!!usuario.ve_so_subordinados);
  const [erro, setErro] = useState('');
  // não dá pra escolher como chefe ele mesmo nem quem já está abaixo dele
  const proibidos = abaixoDe(usuarios, usuario.id);
  const opcoes = usuarios.filter(u => u.id !== usuario.id && !proibidos.has(u.id))
    .sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR'));
  const subordinados = usuarios.filter(u => u.chefe_id === usuario.id).map(u => u.nome).sort((a, b) => a.localeCompare(b, 'pt-BR'));

  // grava e fecha (o erro do servidor aparece aqui)
  const salvar = async () => {
    setErro('');
    const res = await authFetch(`${API}/users/${usuario.id}/equipe`, {
      method: 'PUT', body: JSON.stringify({ chefe_id: chefe || null, ve_so_subordinados: soSubordinados }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setErro(data.detail || 'Não foi possível salvar.'); return; }
    onSalvo();
    onFechar();
  };

  return (
    <div className="mt-3 pt-3 border-t border-slate-700 space-y-3">
      <div>
        <label className="block text-xs font-bold text-slate-400 uppercase mb-1">Chefe direto</label>
        <select value={chefe} onChange={e => setChefe(e.target.value)}
          className="w-full p-2 bg-slate-900 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-emerald-500 text-sm">
          <option value="">Ninguém (topo da hierarquia)</option>
          {opcoes.map(u => <option key={u.id} value={u.id}>{u.nome}</option>)}
        </select>
      </div>
      {/* chave: limita o que ele vê da equipe na Gestão, relatórios, tempo do card e resumo semanal */}
      <label className="flex items-start gap-2 cursor-pointer">
        <input type="checkbox" checked={soSubordinados} onChange={e => setSoSubordinados(e.target.checked)} className="mt-0.5 accent-emerald-500"/>
        <span className="text-sm text-slate-200">
          Vê só os subordinados dele
          <span className="block text-xs text-slate-500">Na Gestão, nos relatórios, no tempo dos cards e no resumo semanal, só aparece ele mesmo e quem está abaixo dele.</span>
        </span>
      </label>
      <p className="text-xs text-slate-500">
        {subordinados.length ? `Subordinados diretos: ${subordinados.join(', ')}.` : 'Ninguém tem esta pessoa como chefe ainda.'}
      </p>
      {erro && <p className="text-xs font-bold text-red-400">{erro}</p>}
      <div className="flex items-center gap-3">
        <button onClick={salvar} className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-bold">Salvar equipe</button>
        <button onClick={onFechar} className="text-xs font-bold text-slate-400 hover:text-slate-200">Cancelar</button>
      </div>
    </div>
  );
}

// Campo de seleção dos cargos de um usuário: mostra os que ele tem e, ao
// abrir, todos os cargos com caixinha. Cada clique já salva (o servidor
// confere as travas e o erro aparece aqui mesmo).
function SeletorCargos({ usuario, roles, possoRepassar, travado, onSalvo }) {
  const [aberto, setAberto] = useState(false);
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState('');
  const atuais = usuario.roles || [];
  const ids = atuais.map(r => r.id);

  // dá/tira um cargo e salva na hora
  const alternar = async (roleId) => {
    setSalvando(true);
    setErro('');
    const novos = ids.includes(roleId) ? ids.filter(id => id !== roleId) : [...ids, roleId];
    const res = await authFetch(`${API}/users/${usuario.id}/roles`, { method: 'PUT', body: JSON.stringify({ role_ids: novos }) });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      setErro(data.detail || 'Não foi possível salvar os cargos.');
    }
    await onSalvo();
    setSalvando(false);
  };

  const rotulo = atuais.length === 0 ? 'Sem cargo' : atuais.map(r => r.nome).join(', ');
  return (
    <div className="relative w-28 sm:w-32 shrink-0">
      <button
        type="button"
        disabled={travado}
        onClick={() => { setErro(''); setAberto(v => !v); }}
        title={travado ? 'Seus cargos só podem ser mudados por outra pessoa' : rotulo}
        className={`w-full flex items-center gap-1.5 px-2 py-1 rounded-lg border text-xs font-bold transition-colors ${travado
          ? 'border-slate-700 bg-slate-800/60 text-slate-400 cursor-default'
          : 'border-slate-600 bg-slate-900 text-slate-200 hover:border-emerald-500'}`}>
        <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: atuais[0]?.cor || '#64748b' }}/>
        <span className="truncate flex-1 text-left">{rotulo}</span>
        {travado ? <Lock size={12} className="shrink-0"/> : <ChevronDown size={14} className={`shrink-0 transition-transform ${aberto ? 'rotate-180' : ''}`}/>}
      </button>
      {aberto && (
        <>
          {/* fundo invisível: clicar fora fecha */}
          <div className="fixed inset-0 z-40" onClick={() => setAberto(false)}/>
          <div className="absolute right-0 top-full mt-1 w-60 bg-slate-800 border border-slate-700 rounded-xl shadow-2xl z-50 p-1.5">
            {roles.map(r => {
              const bloqueado = !possoRepassar(r);
              return (
                <label key={r.id}
                  className={`flex items-center gap-2 px-2 py-1.5 rounded-lg text-sm ${bloqueado ? 'text-slate-500' : 'text-slate-200 hover:bg-white/5 cursor-pointer'}`}
                  title={bloqueado ? 'Este cargo tem permissões que você não tem — não dá para você dar nem tirar' : undefined}>
                  <input type="checkbox" disabled={bloqueado || salvando} checked={ids.includes(r.id)} onChange={() => alternar(r.id)}/>
                  <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: r.cor }}/>
                  <span className="flex-1 truncate">{r.nome}</span>
                  {bloqueado && <Lock size={11} className="text-slate-600 shrink-0"/>}
                </label>
              );
            })}
            {erro && <p className="px-2 py-1 text-xs font-bold text-red-400">{erro}</p>}
          </div>
        </>
      )}
    </div>
  );
}

// Menu "..." de ações do usuário (senha, e-mail, renomear, excluir).
function MenuAcoes({ itens }) {
  const [aberto, setAberto] = useState(false);
  if (itens.length === 0) return <span className="w-6 shrink-0"/>;
  return (
    <div className="relative shrink-0">
      <button type="button" onClick={() => setAberto(v => !v)} title="Mais ações"
        className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-white/10 transition-colors">
        <MoreHorizontal size={16}/>
      </button>
      {aberto && (
        <>
          <div className="fixed inset-0 z-40" onClick={() => setAberto(false)}/>
          <div className="absolute right-0 top-full mt-1 min-w-[170px] bg-slate-800 border border-slate-700 rounded-xl shadow-2xl z-50 overflow-hidden">
            {itens.map(item => (
              <button key={item.rotulo} type="button" onClick={() => { setAberto(false); item.acao(); }}
                className={`w-full flex items-center gap-2 px-4 py-2.5 text-sm font-bold transition-colors ${item.perigo
                  ? 'text-red-400 hover:bg-red-500/10' : 'text-slate-200 hover:bg-emerald-500/10'}`}>
                <item.icone size={14}/> {item.rotulo}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export default function AdminPanel({ user, currentUsers, refreshUsers, painel, onPainelSalvo }) {
  // permissões de quem está olhando
  const canManageUsers = hasPermission(user, 'gerenciar_usuarios');
  // Conta nova só pela administração do site (o site é fechado); chefe de painel
  // só traz quem já tem conta. O servidor confere de novo.
  const canCreateAccounts = canManageUsers && !!user.admin_site;
  const canDeleteUsers = hasPermission(user, 'excluir_usuarios');
  const canManageRoles = hasPermission(user, 'gerenciar_cargos');
  const canViewAuditLog = hasPermission(user, 'ver_log_auditoria');
  const canChangePasswords = hasPermission(user, 'trocar_senha_outros');
  // Ver a lista de usuários só faz sentido se dá pra fazer algo nela —
  // criar/excluir/renomear, trocar senha ou dar cargos.
  const canSeeUsersTab = canManageUsers || canDeleteUsers || canManageRoles || canChangePasswords;
  const canConfigEmails = hasPermission(user, 'configurar_emails');
  const canBackups = !!user.admin_site;  // backups são do site inteiro, não do painel
  // Quem gerencia cargos não mexe no próprio acesso e só repassa o que tem
  // (o servidor confere). O Superadmin fica de fora dessas travas.
  const eu = currentUsers.find(u => u.id === user.id);
  const meusCargos = (eu?.roles || []).map(r => r.id);
  // Superadmin DESTE painel (o cargo protegido daqui); o admin do site não manda em painel por si só
  const souSuperadmin = !!user.superadminDoPainel || (eu?.roles || []).some(r => r.protegido);
  // só dá/tira um cargo se tiver todas as permissões dele
  const possoRepassar = (role) => souSuperadmin
    || Object.entries(role.permissoes || {}).every(([k, v]) => !v || hasPermission(user, k));

  // "Minha conta" é de todo mundo; o resto depende das permissões.
  const [aba, setAba] = useState(() => (canSeeUsersTab ? 'usuarios' : 'conta'));
  // formulário de novo usuário
  const [novoNome, setNovoNome] = useState('');
  const [novoEmail, setNovoEmail] = useState('');
  const [novaSenha, setNovaSenha] = useState('');
  const [novosCargos, setNovosCargos] = useState([]);  // cargos do usuário novo (pelo menos um)
  const [msg, setMsg] = useState('');  // aviso de sucesso/erro do formulário
  const [rolesDisponiveis, setRolesDisponiveis] = useState([]);
  // Renomear / e-mail / definir senha temporária: um painel aberto por vez, embaixo do usuário.
  const [editando, setEditando] = useState(null);  // { id, tipo: 'nome' | 'email' | 'senha' | 'equipe' | 'permissoes' }
  const [valorEdicao, setValorEdicao] = useState('');
  const [erroEdicao, setErroEdicao] = useState('');
  const [senhaDefinida, setSenhaDefinida] = useState(null);  // { nome, senha } para mostrar depois de salvar
  const [pedidosSenha, setPedidosSenha] = useState([]);  // pedidos de "esqueci a senha"

  // carrega os cargos (pra quem dá cargos ou cria usuários — criar já exige escolher)
  useEffect(() => {
    if (canManageRoles || canManageUsers) authFetch(`${API}/roles`).then(r => (r.ok ? r.json() : [])).then(setRolesDisponiveis);
  }, [canManageRoles, canManageUsers]);

  // pedidos de nova senha (só pra quem pode trocar senha dos outros)
  const carregarPedidos = () => {
    if (canChangePasswords) authFetch(`${API}/pedidos-senha`).then(r => (r.ok ? r.json() : [])).then(setPedidosSenha);
  };
  useEffect(carregarPedidos, [canChangePasswords]);

  // senha temporária aleatória de 8 caracteres
  const gerarSenha = () => {
    // Sem caracteres que se confundem (0/O, 1/l/I) — a pessoa vai digitar o que ouviu.
    const letras = 'abcdefghjkmnpqrstuvwxyz23456789';
    const bytes = crypto.getRandomValues(new Uint8Array(8));
    return Array.from(bytes, b => letras[b % letras.length]).join('');
  };

  // abre/fecha o painel de edição; senha já vem gerada
  const abrirEdicao = (u, tipo) => {
    if (editando?.id === u.id && editando.tipo === tipo) { setEditando(null); return; }
    setErroEdicao('');
    setSenhaDefinida(null);
    setEditando({ id: u.id, tipo });
    setValorEdicao(tipo === 'nome' ? u.nome : tipo === 'email' ? (u.email || '') : tipo === 'senha' ? gerarSenha() : '');
  };

  // salva nome, e-mail ou senha conforme o painel aberto
  const salvarEdicao = async (u) => {
    setErroEdicao('');
    const [url, corpo] = {
      nome: [`${API}/users/${u.id}`, { nome: valorEdicao }],
      email: [`${API}/users/${u.id}/email`, { email: valorEdicao }],
      senha: [`${API}/users/${u.id}/password`, { nova_senha: valorEdicao }],
    }[editando.tipo];
    const res = await authFetch(url, { method: 'PUT', body: JSON.stringify(corpo) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setErroEdicao(data.detail || 'Não foi possível salvar.'); return; }
    if (editando.tipo === 'senha') { setSenhaDefinida({ nome: u.nome, senha: valorEdicao }); carregarPedidos(); }
    setEditando(null);
    refreshUsers();
  };

  // some com um pedido de senha sem atender
  const descartarPedido = async (pedido) => {
    await authFetch(`${API}/pedidos-senha/${pedido.id}`, { method: 'DELETE' });
    carregarPedidos();
  };

  // cria o usuário do formulário
  const criarUsuario = async (e) => {
    e.preventDefault();
    const res = await authFetch(`${API}/users`, {
      method: 'POST',
      body: JSON.stringify({ nome: novoNome, senha: novaSenha, email: novoEmail, role_ids: novosCargos }),
    });
    if (res.ok) {
      setNovoNome(''); setNovaSenha(''); setNovoEmail(''); setNovosCargos([]); setMsg('Usuário criado com sucesso!');
      refreshUsers();
      setTimeout(() => setMsg(''), 3000);
    } else {
      const data = await res.json().catch(() => ({}));
      setMsg(`Erro: ${data.detail || 'não foi possível criar'}`);
    }
  };

  // exclui depois de confirmar
  // tira a pessoa deste painel (a conta dela continua, e ela segue nos outros painéis)
  const deletarUsuario = async (u) => {
    if (!window.confirm(`Tirar ${u.nome} deste painel? A conta continua existindo e dá para recuperar pelo log por 30 dias.`)) return;
    const res = await authFetch(`${API}/users/${u.id}`, { method: 'DELETE' });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      setMsg(`Erro: ${data.detail || 'não foi possível tirar do painel'}`);
    }
    refreshUsers();
  };

  return (
    <div className="h-full overflow-y-auto custom-scrollbar p-3 md:p-6">
      <div className="max-w-4xl mx-auto bg-slate-900 border border-slate-800 rounded-2xl shadow-xl flex flex-col">
        {/* botões das abas */}
        <div className="flex flex-wrap gap-2 px-4 md:px-8 pt-6">
          <button onClick={() => setAba('conta')} className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-bold transition-colors ${aba === 'conta' ? 'bg-gradient-to-r from-emerald-500 to-teal-500 text-white' : 'bg-slate-800 text-slate-400 hover:bg-slate-700'}`}>
            <UserCircle size={16}/> Minha conta
          </button>
          {canSeeUsersTab && (
            <button onClick={() => setAba('usuarios')} className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-bold transition-colors ${aba === 'usuarios' ? 'bg-gradient-to-r from-emerald-500 to-teal-500 text-white' : 'bg-slate-800 text-slate-400 hover:bg-slate-700'}`}>
              <Users size={16}/> Usuários
            </button>
          )}
          {canManageRoles && (
            <button onClick={() => setAba('cargos')} className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-bold transition-colors ${aba === 'cargos' ? 'bg-gradient-to-r from-emerald-500 to-teal-500 text-white' : 'bg-slate-800 text-slate-400 hover:bg-slate-700'}`}>
              <Shield size={16}/> Cargos
            </button>
          )}
          {canViewAuditLog && (
            <button onClick={() => setAba('log')} className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-bold transition-colors ${aba === 'log' ? 'bg-gradient-to-r from-emerald-500 to-teal-500 text-white' : 'bg-slate-800 text-slate-400 hover:bg-slate-700'}`}>
              <ScrollText size={16}/> Log de Auditoria
            </button>
          )}
          {souSuperadmin && (
            <button onClick={() => setAba('painel')} className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-bold transition-colors ${aba === 'painel' ? 'bg-gradient-to-r from-emerald-500 to-teal-500 text-white' : 'bg-slate-800 text-slate-400 hover:bg-slate-700'}`}>
              <LayoutGrid size={16}/> Painel
            </button>
          )}
          {canConfigEmails && (
            <button onClick={() => setAba('emails')} className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-bold transition-colors ${aba === 'emails' ? 'bg-gradient-to-r from-emerald-500 to-teal-500 text-white' : 'bg-slate-800 text-slate-400 hover:bg-slate-700'}`}>
              <Mail size={16}/> E-mails
            </button>
          )}
          {canBackups && (
            <button onClick={() => setAba('backups')} className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-bold transition-colors ${aba === 'backups' ? 'bg-gradient-to-r from-emerald-500 to-teal-500 text-white' : 'bg-slate-800 text-slate-400 hover:bg-slate-700'}`}>
              <Archive size={16}/> Backups
            </button>
          )}
        </div>

        {/* conteúdo da aba (confere a permissão de novo) */}
        {aba === 'conta' ? (
          <div className="p-8">
            <MinhaConta user={user}/>
            <SairDoPainel painel={painel} user={user}/>
          </div>
        ) : aba === 'painel' && souSuperadmin ? (
          <div className="p-8">
            <ConfigPainel key={painel?.id} painel={painel} user={user} onSalvo={onPainelSalvo}/>
          </div>
        ) : aba === 'backups' && canBackups ? (
          <div className="p-8">
            <Backups/>
          </div>
        ) : aba === 'emails' && canConfigEmails ? (
          <div className="p-8">
            <ConfigEmails/>
          </div>
        ) : aba === 'log' && canViewAuditLog ? (
          <div className="p-8">
            <AuditLogPanel/>
          </div>
        ) : aba === 'cargos' && canManageRoles ? (
          <div className="p-8">
            <RolesPanel user={user} meusCargos={meusCargos} souSuperadmin={souSuperadmin}/>
          </div>
        ) : aba === 'usuarios' && canSeeUsersTab ? (
        <div className="p-8 grid grid-cols-1 md:grid-cols-2 gap-8">
          {/* avisos: senha recém-definida e pedidos de nova senha */}
          {(pedidosSenha.length > 0 || senhaDefinida) && (
            <div className="md:col-span-2 space-y-3">
              {senhaDefinida && (
                <div className="p-4 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-sm text-emerald-200 flex flex-wrap items-center gap-2">
                  <KeyRound size={16} className="shrink-0"/>
                  <span>Senha temporária de <b>{senhaDefinida.nome}</b>:</span>
                  <code className="px-2 py-0.5 rounded bg-slate-900 text-emerald-300 font-mono select-all">{senhaDefinida.senha}</code>
                  <span className="text-emerald-200/70">— passe para a pessoa; ela cria uma nova no próximo login.</span>
                  <button onClick={() => setSenhaDefinida(null)} className="ml-auto text-xs font-bold text-emerald-300 hover:underline">OK</button>
                </div>
              )}
              {pedidosSenha.length > 0 && (
                <div className="p-4 rounded-xl border border-amber-500/30 bg-amber-500/10">
                  <h3 className="text-sm font-black text-amber-300 mb-1 flex items-center gap-2"><KeyRound size={16}/> Pedidos de nova senha</h3>
                  <p className="text-xs text-amber-200/70 mb-3">Confirme com a pessoa que o pedido é dela antes de definir a senha.</p>
                  <div className="space-y-2">
                    {pedidosSenha.map(p => {
                      const alvo = currentUsers.find(u => u.id === p.user_id);
                      return (
                        <div key={p.id} className="flex flex-wrap items-center gap-3 text-sm">
                          <span className="font-bold text-slate-100">{p.nome}</span>
                          <span className="text-xs text-slate-400">pediu em {new Date(p.criado_em).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })}</span>
                          <div className="ml-auto flex gap-3">
                            {alvo && <button onClick={() => abrirEdicao(alvo, 'senha')} className="text-xs font-bold text-emerald-400 hover:underline">Definir senha</button>}
                            <button onClick={() => descartarPedido(p)} className="text-xs font-bold text-slate-400 hover:underline">Descartar</button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}
          {/* coluna da esquerda: criar conta + adicionar quem já tem conta (a lista fica à direita, desde o topo) */}
          {canManageUsers && (
          <div className="space-y-8">
            {/* formulário de novo usuário (só a administração do site) */}
            {canCreateAccounts && (
            <div className="bg-slate-800 p-6 rounded-xl border border-slate-700">
              <h3 className="text-lg font-bold text-slate-100 mb-1 flex items-center gap-2"><User size={20}/> Nova conta</h3>
              <p className="text-xs text-slate-400 mb-4">Para quem ainda não usa o Kyndo. A pessoa já entra neste painel.</p>
              {msg && <div className="mb-4 text-sm font-bold text-emerald-400 bg-emerald-500/10 p-2 rounded">{msg}</div>}
              <form onSubmit={criarUsuario} className="space-y-4">
                <div>
                  <label className="block text-xs font-bold text-slate-400 uppercase mb-1">Nome</label>
                  <input type="text" value={novoNome} onChange={e => setNovoNome(e.target.value)} className="w-full p-2 bg-slate-900 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-emerald-500" required />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-400 uppercase mb-1">E-mail <span className="normal-case font-normal text-slate-500">(opcional)</span></label>
                  <input type="email" value={novoEmail} onChange={e => setNovoEmail(e.target.value)} placeholder="pessoa@empresa.com.br" className="w-full p-2 bg-slate-900 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-emerald-500" />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-400 uppercase mb-1">Senha Temporária</label>
                  <input type="text" value={novaSenha} onChange={e => setNovaSenha(e.target.value)} className="w-full p-2 bg-slate-900 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-emerald-500" required />
                </div>
                {/* cargos: obrigatório escolher pelo menos um (sem cargo a pessoa não vê nada) */}
                <div>
                  <label className="block text-xs font-bold text-slate-400 uppercase mb-1">Cargos</label>
                  <div className="flex flex-wrap gap-1.5">
                    {rolesDisponiveis.map(r => {
                      const marcado = novosCargos.includes(r.id);
                      const pode = possoRepassar(r);
                      return (
                        <button key={r.id} type="button" disabled={!pode}
                          title={pode ? '' : 'Este cargo tem permissões que você não tem'}
                          onClick={() => setNovosCargos(c => (marcado ? c.filter(x => x !== r.id) : [...c, r.id]))}
                          className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold border transition-colors disabled:opacity-35 disabled:cursor-not-allowed ${marcado
                            ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-200' : 'border-slate-600 text-slate-300 hover:border-slate-400'}`}>
                          <span className="w-2 h-2 rounded-full" style={{ background: r.cor }}/> {r.nome}
                        </button>
                      );
                    })}
                  </div>
                  <p className="mt-1.5 text-xs text-slate-500">Escolha pelo menos um. Sem cargo a pessoa entra mas não vê nenhuma coluna.</p>
                </div>
                <button type="submit" disabled={novosCargos.length === 0}
                  className="w-full bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 disabled:cursor-not-allowed text-white font-bold py-2 rounded-lg transition-colors">Criar conta</button>
              </form>
            </div>
            )}
            {/* quem já tem conta (em outro painel) entra por aqui */}
            <AdicionarMembro rolesDisponiveis={rolesDisponiveis} possoRepassar={possoRepassar} onAdicionado={refreshUsers}/>
          </div>
          )}

          {/* lista de usuários */}
          <div>
            <h3 className="text-lg font-bold text-slate-100 mb-4 flex items-center gap-2"><Users size={20}/> Pessoas neste painel</h3>
            <div className="space-y-2">
              {currentUsers.map(u => {
                const isProtected = (u.roles || []).some(r => r.protegido);
                // Mesmas travas do servidor: a conta admin não muda de nome, e
                // Superadmin só é renomeado ou tem a senha trocada por outro Superadmin.
                const podeRenomear = canManageUsers && u.nome !== 'admin' && (!isProtected || souSuperadmin);
                const podeTrocarSenha = canChangePasswords && u.id !== user.id && (!isProtected || souSuperadmin);
                const aberto = editando?.id === u.id ? editando.tipo : null;  // painel aberto neste usuário
                // O próprio e-mail se troca em "Minha conta" (lá pede a senha atual).
                // Equipe (chefe e alcance): nunca o próprio acesso; Superadmin só por outro Superadmin
                const podeEquipe = canManageUsers && u.id !== user.id && (!isProtected || souSuperadmin);
                const chefe = u.chefe_id && currentUsers.find(x => x.id === u.chefe_id);
                // Permissões pessoais: nunca as próprias, e o Superadmin já tem tudo
                const podePermissoes = canManageRoles && u.id !== user.id && !isProtected;
                const pessoais = Object.values(u.permissoes_pessoais || {});
                const liberadas = pessoais.filter(v => v === true).length;
                const bloqueadas = pessoais.filter(v => v === false).length;
                const acoes = [
                  podeEquipe && { rotulo: 'Equipe', icone: Network, acao: () => abrirEdicao(u, 'equipe') },
                  podePermissoes && { rotulo: 'Permissões', icone: SlidersHorizontal, acao: () => abrirEdicao(u, 'permissoes') },
                  podeTrocarSenha && { rotulo: 'Definir senha', icone: KeyRound, acao: () => abrirEdicao(u, 'senha') },
                  podeTrocarSenha && { rotulo: 'E-mail', icone: Mail, acao: () => abrirEdicao(u, 'email') },
                  podeRenomear && { rotulo: 'Renomear', icone: Pencil, acao: () => abrirEdicao(u, 'nome') },
                  canDeleteUsers && !isProtected && u.id !== user.id && { rotulo: 'Tirar do painel', icone: Trash2, perigo: true, acao: () => deletarUsuario(u) },
                ].filter(Boolean);
                return (
                  <div key={u.id} className="px-3 py-2 bg-slate-800 border border-slate-700 rounded-xl shadow-sm">
                    <div className="flex items-center gap-2">
                      <div className="flex-1 min-w-0">
                        <p className="font-bold text-slate-100 truncate">{u.nome}</p>
                        {u.email && <p className="text-[11px] text-slate-500 truncate">{u.email}</p>}
                        {/* hierarquia: chefe direto e se está limitado à equipe */}
                        {(chefe || u.ve_so_subordinados) && (
                          <p className="text-[11px] text-slate-400 truncate">
                            {chefe && <>Chefe: <span className="text-slate-300">{chefe.nome}</span></>}
                            {chefe && u.ve_so_subordinados && ' · '}
                            {u.ve_so_subordinados && <span className="text-amber-300/90">vê só os subordinados</span>}
                          </p>
                        )}
                        {/* permissões que esta pessoa tem diferente dos cargos */}
                        {(liberadas > 0 || bloqueadas > 0) && (
                          <p className="text-[11px] text-slate-400">
                            Pessoais:
                            {liberadas > 0 && <span className="text-emerald-400"> {liberadas} liberada{liberadas > 1 ? 's' : ''}</span>}
                            {liberadas > 0 && bloqueadas > 0 && ','}
                            {bloqueadas > 0 && <span className="text-red-400"> {bloqueadas} bloqueada{bloqueadas > 1 ? 's' : ''}</span>}
                          </p>
                        )}
                        {!canManageRoles && (
                          <div className="flex flex-wrap gap-1 mt-1">
                            {(u.roles || []).length === 0 && <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-slate-700 text-slate-300">Sem cargo</span>}
                            {(u.roles || []).map(r => (
                              <span key={r.id} className="text-[10px] font-bold uppercase px-2 py-0.5 rounded text-white" style={{ backgroundColor: r.cor }}>{r.nome}</span>
                            ))}
                          </div>
                        )}
                      </div>
                      {/* cargos: editáveis pra quem gerencia cargos, senão só etiquetas */}
                      {canManageRoles && (
                        <SeletorCargos usuario={u} roles={rolesDisponiveis} possoRepassar={possoRepassar}
                          travado={u.id === user.id && !souSuperadmin} onSalvo={refreshUsers}/>
                      )}
                      <MenuAcoes itens={acoes}/>
                    </div>
                    {/* painel de edição: equipe (próprio componente) ou nome / e-mail / senha */}
                    {aberto === 'equipe' && (
                      <PainelEquipe usuario={u} usuarios={currentUsers} onFechar={() => setEditando(null)} onSalvo={refreshUsers}/>
                    )}
                    {aberto === 'permissoes' && (
                      <PermissoesPessoais usuario={u} user={user} souSuperadmin={souSuperadmin}
                        onFechar={() => setEditando(null)} onSalvo={refreshUsers}/>
                    )}
                    {aberto && aberto !== 'equipe' && aberto !== 'permissoes' && (
                      <div className="mt-3 pt-3 border-t border-slate-700 space-y-2">
                        <label className="block text-xs font-bold text-slate-400 uppercase">{EDICOES[aberto].rotulo}</label>
                        <div className="flex gap-2">
                          <input type="text" autoFocus value={valorEdicao} onChange={e => setValorEdicao(e.target.value)}
                            onKeyDown={e => { if (e.key === 'Enter') salvarEdicao(u); }}
                            className={`flex-1 min-w-0 p-2 bg-slate-900 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-emerald-500 text-sm ${aberto === 'senha' ? 'font-mono' : ''}`}/>
                          {aberto === 'senha' && (
                            <button onClick={() => setValorEdicao(gerarSenha())} className="px-2 text-xs font-bold text-slate-400 hover:text-slate-200" title="Gerar outra">Gerar</button>
                          )}
                        </div>
                        <p className="text-xs text-slate-500">{EDICOES[aberto].ajuda}</p>
                        {erroEdicao && <p className="text-xs font-bold text-red-400">{erroEdicao}</p>}
                        <div className="flex items-center gap-3">
                          <button onClick={() => salvarEdicao(u)} className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-bold">
                            {EDICOES[aberto].botao}
                          </button>
                          <button onClick={() => setEditando(null)} className="text-xs font-bold text-slate-400 hover:text-slate-200">Cancelar</button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
        ) : (
          <div className="p-8 text-slate-500 text-sm">Você não tem permissão para ver nenhuma seção aqui.</div>
        )}
      </div>
    </div>
  );
}
