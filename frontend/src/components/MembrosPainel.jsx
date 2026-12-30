// Peças do Admin ligadas ao painel (3.0):
// - AdicionarMembro: põe no painel alguém que já tem conta no Kyndo;
// - ConfigPainel: nome e cor do painel (só o Superadmin dele), passar a posse e
//   excluir o painel (esses dois só o dono).
import React, { useEffect, useState } from 'react';
import { AlertTriangle, Crown, LayoutGrid, Search, Trash2, UserPlus, X } from 'lucide-react';
import { API, abrirPainel, authFetch } from '../api.js';
import { CORES_PAINEL, IconePainel } from './TrilhoPaineis.jsx';

// procura por nome (ou e-mail inteiro) quem ainda não está aqui, escolhe os cargos e adiciona
export function AdicionarMembro({ rolesDisponiveis, possoRepassar, onAdicionado }) {
  const [busca, setBusca] = useState('');
  const [achados, setAchados] = useState([]);
  const [escolhido, setEscolhido] = useState(null);  // { id, nome }
  const [cargos, setCargos] = useState([]);
  const [msg, setMsg] = useState(null);  // { ok, texto }

  // procura 300ms depois da última tecla
  useEffect(() => {
    const termo = busca.trim();
    if (termo.length < 2 || escolhido) { setAchados([]); return; }
    const t = setTimeout(() => {
      authFetch(`${API}/membros/procurar?q=${encodeURIComponent(termo)}`)
        .then(r => (r.ok ? r.json() : [])).then(setAchados).catch(() => setAchados([]));
    }, 300);
    return () => clearTimeout(t);
  }, [busca, escolhido]);

  const adicionar = async () => {
    setMsg(null);
    const res = await authFetch(`${API}/membros`, { method: 'POST', body: JSON.stringify({ user_id: escolhido.id, role_ids: cargos }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setMsg({ ok: false, texto: data.detail || 'Não foi possível adicionar.' }); return; }
    setMsg({ ok: true, texto: `${escolhido.nome} agora faz parte deste painel.` });
    setEscolhido(null); setBusca(''); setCargos([]);
    onAdicionado();
  };

  return (
    <div className="bg-slate-800 p-6 rounded-xl border border-slate-700">
      <h3 className="text-lg font-bold text-slate-100 mb-1 flex items-center gap-2"><UserPlus size={20}/> Adicionar quem já tem conta</h3>
      <p className="text-xs text-slate-400 mb-4">Para quem já usa o Kyndo em outro painel. Digite o nome de usuário exato ou o e-mail completo da pessoa.</p>
      {msg && <div className={`mb-3 text-sm font-bold p-2 rounded ${msg.ok ? 'text-emerald-400 bg-emerald-500/10' : 'text-red-400 bg-red-500/10'}`}>{msg.texto}</div>}
      {!escolhido ? (
        <div className="relative">
          <div className="flex items-center gap-2 bg-slate-900 border border-slate-700 rounded-lg px-2 focus-within:border-emerald-500">
            <Search size={14} className="text-slate-500 shrink-0"/>
            <input value={busca} onChange={e => setBusca(e.target.value)} placeholder="Nome de usuário ou e-mail"
              className="flex-1 min-w-0 py-2 bg-transparent text-slate-100 outline-none text-sm"/>
          </div>
          {busca.trim().length >= 2 && (
            <div className="mt-1 rounded-lg border border-slate-700 bg-slate-900 divide-y divide-slate-800 overflow-hidden">
              {achados.length === 0 && <p className="px-3 py-2 text-xs text-slate-500">Ninguém fora deste painel com esse nome ou e-mail. Confira se está escrito igual ao login da pessoa.</p>}
              {achados.map(a => (
                <button key={a.id} onClick={() => setEscolhido(a)} className="w-full text-left px-3 py-2 text-sm font-bold text-slate-200 hover:bg-slate-800">
                  {a.nome}
                </button>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <span className="flex-1 font-bold text-slate-100">{escolhido.nome}</span>
            <button onClick={() => { setEscolhido(null); setCargos([]); }} className="text-xs font-bold text-slate-400 hover:text-slate-200">Trocar</button>
          </div>
          <div>
            <label className="block text-xs font-bold text-slate-400 uppercase mb-1">Cargos neste painel</label>
            <div className="flex flex-wrap gap-1.5">
              {rolesDisponiveis.map(r => {
                const marcado = cargos.includes(r.id);
                const pode = possoRepassar(r);
                return (
                  <button key={r.id} type="button" disabled={!pode} title={pode ? '' : 'Este cargo tem permissões que você não tem'}
                    onClick={() => setCargos(c => (marcado ? c.filter(x => x !== r.id) : [...c, r.id]))}
                    className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold border transition-colors disabled:opacity-35 disabled:cursor-not-allowed ${marcado
                      ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-200' : 'border-slate-600 text-slate-300 hover:border-slate-400'}`}>
                    <span className="w-2 h-2 rounded-full" style={{ background: r.cor }}/> {r.nome}
                  </button>
                );
              })}
            </div>
          </div>
          <button onClick={adicionar} disabled={cargos.length === 0}
            className="w-full bg-emerald-600 hover:bg-emerald-700 disabled:opacity-40 disabled:cursor-not-allowed text-white font-bold py-2 rounded-lg">
            Adicionar ao painel
          </button>
        </div>
      )}
    </div>
  );
}

const PALAVRA_PARA_EXCLUIR = 'DELETAR';

// Janela de excluir o painel, em duas etapas: 1) "tem certeza?", 2) escrever
// DELETAR à mão (sem colar, arrastar ou copiar) e confirmar de novo. O
// servidor também confere a palavra e se quem pede é o dono.
function ExcluirPainel({ painel, onFechar }) {
  const [etapa, setEtapa] = useState(1);
  const [palavra, setPalavra] = useState('');
  const [erro, setErro] = useState('');
  const [excluindo, setExcluindo] = useState(false);

  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape' && !excluindo) onFechar(); };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [onFechar, excluindo]);

  // bloqueia colar/arrastar/copiar/recortar e o menu do botão direito na caixa
  const bloquear = (e) => e.preventDefault();
  // Pega o que escapa do onPaste (colar pelo teclado do celular, arrastar,
  // preenchimento automático): só aceita digitar uma letra por vez.
  const soDigitando = (e) => {
    const tipo = e.nativeEvent?.inputType || '';
    if (tipo.startsWith('insertFromPaste') || tipo.startsWith('insertFromDrop') || tipo === 'insertReplacementText'
      || (typeof e.data === 'string' && e.data.length > 1)) e.preventDefault();
  };

  const confere = palavra === PALAVRA_PARA_EXCLUIR;

  const excluir = async () => {
    if (!confere) return;
    setErro('');
    setExcluindo(true);
    try {
      const res = await authFetch(`${API}/painel`, { method: 'DELETE', body: JSON.stringify({ confirmacao: palavra }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErro(data.detail || 'Não foi possível excluir o painel.'); setExcluindo(false); return; }
      abrirPainel('');  // recarrega e abre outro painel da pessoa (ou a tela sem painel)
    } catch {
      setErro('Falha de conexão com o servidor.');
      setExcluindo(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[260] bg-black/70 backdrop-blur-sm flex items-center justify-center p-3" onClick={() => !excluindo && onFechar()}>
      <div onClick={e => e.stopPropagation()} className="w-full max-w-md bg-slate-900 border border-red-500/40 rounded-2xl shadow-2xl p-5 space-y-4">
        <div className="flex items-start gap-3">
          <span className="p-2 rounded-xl bg-red-500/15 text-red-400 shrink-0"><AlertTriangle size={20}/></span>
          <div className="flex-1 min-w-0">
            <h3 className="text-lg font-black text-slate-100">Excluir o painel "{painel.nome}"?</h3>
            <p className="text-xs text-slate-400">Etapa {etapa} de 2</p>
          </div>
          <button type="button" onClick={onFechar} disabled={excluindo} className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"><X size={18}/></button>
        </div>

        {etapa === 1 ? (
          <>
            <div className="text-sm text-slate-300 space-y-2">
              <p>Todos os <b>cards, colunas, cargos, relatórios, log e lixeira</b> deste painel deixam de existir para todo mundo.</p>
              <p>As pessoas continuam com a conta e com os outros painéis, mas saem deste. Os avisos dele somem do sininho.</p>
              <p className="text-red-300 font-bold">Isso não pode ser desfeito pelo Kyndo.</p>
            </div>
            <div className="flex justify-end gap-3">
              <button type="button" onClick={onFechar} className="px-4 py-2 rounded-lg text-sm font-bold text-slate-300 hover:bg-slate-800">Cancelar</button>
              <button type="button" onClick={() => setEtapa(2)} className="px-4 py-2 rounded-lg text-sm font-bold bg-red-600 hover:bg-red-700 text-white">
                Sim, quero excluir
              </button>
            </div>
          </>
        ) : (
          <>
            <div>
              <label htmlFor="confirma-exclusao" className="block text-sm text-slate-300 mb-2">
                Para confirmar, digite <b className="select-none font-mono text-red-300" onCopy={bloquear}>{PALAVRA_PARA_EXCLUIR}</b> na caixa abaixo:
              </label>
              <input id="confirma-exclusao" autoFocus value={palavra} disabled={excluindo}
                onChange={e => setPalavra(e.target.value)} onBeforeInput={soDigitando}
                onPaste={bloquear} onDrop={bloquear} onCopy={bloquear} onCut={bloquear} onContextMenu={bloquear} onDragStart={bloquear}
                autoComplete="off" autoCorrect="off" autoCapitalize="characters" spellCheck={false}
                className="w-full p-2 bg-slate-950 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-red-500 font-mono tracking-widest"/>
              <p className="mt-1 text-xs text-slate-500">Colar não funciona aqui: precisa digitar.</p>
            </div>
            {erro && <p className="text-xs font-bold text-red-400">{erro}</p>}
            <div className="flex justify-end gap-3">
              <button type="button" onClick={() => { setEtapa(1); setPalavra(''); setErro(''); }} disabled={excluindo}
                className="px-4 py-2 rounded-lg text-sm font-bold text-slate-300 hover:bg-slate-800">Voltar</button>
              <button type="button" onClick={excluir} disabled={!confere || excluindo}
                className="px-4 py-2 rounded-lg text-sm font-bold bg-red-600 hover:bg-red-700 disabled:opacity-40 disabled:cursor-not-allowed text-white">
                {excluindo ? 'Excluindo...' : 'Excluir painel para sempre'}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

// nome e cor do painel aberto; o dono também pode excluir o painel
// passa o painel para outra pessoa dele (só o dono, confirmando a senha)
function PassarPosse({ painel, user }) {
  const [membros, setMembros] = useState([]);
  const [escolhido, setEscolhido] = useState('');
  const [senha, setSenha] = useState('');
  const [erro, setErro] = useState('');
  const [enviando, setEnviando] = useState(false);

  useEffect(() => {
    authFetch(`${API}/users`).then(r => (r.ok ? r.json() : [])).then(lista =>
      setMembros(lista.filter(u => u.id !== user?.id).sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR'))));
  }, [user?.id]);

  const passar = async (e) => {
    e.preventDefault();
    const novo = membros.find(u => u.id === escolhido);
    if (!novo) return;
    if (!window.confirm(`Passar a posse de "${painel.nome}" para ${novo.nome}? Só ${novo.nome} vai poder devolver.`)) return;
    setErro('');
    setEnviando(true);
    try {
      const res = await authFetch(`${API}/painel/posse`, { method: 'POST', body: JSON.stringify({ user_id: novo.id, senha }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErro(data.detail || 'Não foi possível passar a posse.'); setEnviando(false); return; }
      abrirPainel(painel.id);  // recarrega: a tela inteira muda de quem é o dono
    } catch {
      setErro('Falha de conexão com o servidor.');
      setEnviando(false);
    }
  };

  return (
    <form onSubmit={passar} className="p-5 rounded-xl border border-amber-500/30 bg-amber-500/5 space-y-3">
      <h3 className="text-sm font-black text-amber-300 flex items-center gap-2"><Crown size={16}/> Passar a posse</h3>
      <p className="text-xs text-slate-400">
        A pessoa escolhida vira dona do painel e ganha o cargo Superadmin. Você continua no painel com os seus cargos
        e pode sair depois, se quiser.
      </p>
      {membros.length === 0 ? (
        <p className="text-xs text-slate-500">Ainda não há outra pessoa neste painel.</p>
      ) : (
        <>
          <select value={escolhido} onChange={e => setEscolhido(e.target.value)}
            className="w-full p-2 bg-slate-950 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-amber-500 text-sm">
            <option value="">Escolha a pessoa...</option>
            {membros.map(u => <option key={u.id} value={u.id}>{u.nome}</option>)}
          </select>
          <input type="password" value={senha} onChange={e => setSenha(e.target.value)} placeholder="Sua senha, para confirmar"
            autoComplete="current-password"
            className="w-full p-2 bg-slate-950 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-amber-500 text-sm"/>
          {erro && <p className="text-xs font-bold text-red-400">{erro}</p>}
          <button type="submit" disabled={!escolhido || !senha || enviando}
            className="px-4 py-2 rounded-lg text-sm font-bold border border-amber-500/50 text-amber-200 hover:bg-amber-600 hover:text-white disabled:opacity-50 disabled:hover:bg-transparent transition-colors">
            {enviando ? 'Passando...' : 'Passar a posse'}
          </button>
        </>
      )}
    </form>
  );
}

export function ConfigPainel({ painel, user, onSalvo }) {
  const [excluindo, setExcluindo] = useState(false);
  const souDono = !!painel?.dono_id && painel.dono_id === user?.id;
  const ehPrincipal = painel?.id === 'principal';
  const [nome, setNome] = useState(painel?.nome || '');
  const [cor, setCor] = useState(painel?.cor || CORES_PAINEL[0]);
  const [prefixo, setPrefixo] = useState(painel?.prefixo || '');
  const [msg, setMsg] = useState(null);

  const salvar = async (e) => {
    e.preventDefault();
    setMsg(null);
    const corpo = { nome, cor, ...(prefixo.trim() ? { prefixo } : {}) };
    const res = await authFetch(`${API}/painel`, { method: 'PUT', body: JSON.stringify(corpo) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setMsg({ ok: false, texto: data.detail || 'Não foi possível salvar.' }); return; }
    setMsg({ ok: true, texto: 'Painel atualizado.' });
    setPrefixo(data.prefixo || '');
    onSalvo?.(data);
  };

  return (
    <div className="max-w-md space-y-10">
    <form onSubmit={salvar} className="space-y-5">
      <h3 className="text-lg font-bold text-slate-100 flex items-center gap-2"><LayoutGrid size={20}/> Este painel</h3>
      <div className="flex items-center gap-4">
        <IconePainel painel={{ nome: nome || '?', cor }} tamanho="w-16 h-16 text-lg" ativo/>
        <div className="flex-1 min-w-0">
          <label className="block text-xs font-bold text-slate-400 uppercase mb-1">Nome</label>
          <input value={nome} onChange={e => setNome(e.target.value)} maxLength={40}
            className="w-full p-2 bg-slate-950 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-emerald-500 text-sm"/>
        </div>
      </div>
      <div>
        <label className="block text-xs font-bold text-slate-400 uppercase mb-1.5">Cor</label>
        <div className="flex flex-wrap gap-2">
          {CORES_PAINEL.map(c => (
            <button key={c} type="button" onClick={() => setCor(c)} title={c}
              className={`w-7 h-7 rounded-full transition-transform ${cor === c ? 'ring-2 ring-white ring-offset-2 ring-offset-slate-900 scale-110' : 'hover:scale-110'}`}
              style={{ backgroundColor: c }}/>
          ))}
        </div>
      </div>
      {/* começo do código dos cards (PRI-42), que liga os pull requests ao card */}
      <div>
        <label className="block text-xs font-bold text-slate-400 uppercase mb-1">Prefixo dos códigos</label>
        <div className="flex items-center gap-3">
          <input value={prefixo} onChange={e => setPrefixo(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ''))} maxLength={6}
            className="w-28 p-2 bg-slate-950 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-emerald-500 text-sm font-mono font-bold"/>
          <span className="text-xs font-mono text-slate-500">ex.: {prefixo || 'PRI'}-42</span>
        </div>
        <p className="text-[11px] text-slate-500 mt-1.5 leading-relaxed">
          Cada card tem um código ({prefixo || 'PRI'}-42). Quem cita o código no título ou no branch de um pull request
          liga o PR ao card sozinho. De 2 a 6 letras ou números, começando por letra, e diferente dos outros painéis.
          Mudar o prefixo muda o código de todos os cards; os PRs já ligados continuam ligados.
        </p>
      </div>
      {msg && <p className={`text-sm font-bold ${msg.ok ? 'text-emerald-400' : 'text-red-400'}`}>{msg.texto}</p>}
      <button type="submit" disabled={!nome.trim()} className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white rounded-lg text-sm font-bold">
        Salvar
      </button>
    </form>

    {souDono && <PassarPosse painel={painel} user={user}/>}

    {/* zona de perigo: excluir o painel (só o dono; o principal nunca) */}
    <div className="p-5 rounded-xl border border-red-500/30 bg-red-500/5 space-y-3">
      <h3 className="text-sm font-black text-red-300 flex items-center gap-2"><Trash2 size={16}/> Excluir painel</h3>
      {ehPrincipal ? (
        <p className="text-xs text-slate-400">O painel principal não pode ser excluído.</p>
      ) : souDono ? (
        <>
          <p className="text-xs text-slate-400">Apaga o painel com tudo que tem dentro, para todas as pessoas. Pede duas confirmações.</p>
          <button type="button" onClick={() => setExcluindo(true)}
            className="px-4 py-2 rounded-lg text-sm font-bold border border-red-500/50 text-red-300 hover:bg-red-600 hover:text-white transition-colors">
            Excluir este painel
          </button>
        </>
      ) : (
        <p className="text-xs text-slate-400">Só o dono do painel pode excluí-lo.</p>
      )}
    </div>
    {excluindo && <ExcluirPainel painel={painel} onFechar={() => setExcluindo(false)}/>}
    </div>
  );
}
