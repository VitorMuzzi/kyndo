// Peças do Admin ligadas ao painel (3.0):
// - AdicionarMembro: põe no painel alguém que já tem conta no Kyndo;
// - ConfigPainel: nome e cor do painel (só o Superadmin dele).
import React, { useEffect, useState } from 'react';
import { LayoutGrid, Search, UserPlus } from 'lucide-react';
import { API, authFetch } from '../api.js';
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
      <p className="text-xs text-slate-400 mb-4">Para quem já usa o Kyndo em outro painel. Procure pelo nome ou pelo e-mail completo.</p>
      {msg && <div className={`mb-3 text-sm font-bold p-2 rounded ${msg.ok ? 'text-emerald-400 bg-emerald-500/10' : 'text-red-400 bg-red-500/10'}`}>{msg.texto}</div>}
      {!escolhido ? (
        <div className="relative">
          <div className="flex items-center gap-2 bg-slate-900 border border-slate-700 rounded-lg px-2 focus-within:border-emerald-500">
            <Search size={14} className="text-slate-500 shrink-0"/>
            <input value={busca} onChange={e => setBusca(e.target.value)} placeholder="Nome ou e-mail"
              className="flex-1 min-w-0 py-2 bg-transparent text-slate-100 outline-none text-sm"/>
          </div>
          {busca.trim().length >= 2 && (
            <div className="mt-1 rounded-lg border border-slate-700 bg-slate-900 divide-y divide-slate-800 overflow-hidden">
              {achados.length === 0 && <p className="px-3 py-2 text-xs text-slate-500">Ninguém encontrado fora deste painel.</p>}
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

// nome e cor do painel aberto
export function ConfigPainel({ painel, onSalvo }) {
  const [nome, setNome] = useState(painel?.nome || '');
  const [cor, setCor] = useState(painel?.cor || CORES_PAINEL[0]);
  const [msg, setMsg] = useState(null);

  const salvar = async (e) => {
    e.preventDefault();
    setMsg(null);
    const res = await authFetch(`${API}/painel`, { method: 'PUT', body: JSON.stringify({ nome, cor }) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { setMsg({ ok: false, texto: data.detail || 'Não foi possível salvar.' }); return; }
    setMsg({ ok: true, texto: 'Painel atualizado.' });
    onSalvo?.(data);
  };

  return (
    <form onSubmit={salvar} className="max-w-md space-y-5">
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
      {msg && <p className={`text-sm font-bold ${msg.ok ? 'text-emerald-400' : 'text-red-400'}`}>{msg.texto}</p>}
      <button type="submit" disabled={!nome.trim()} className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white rounded-lg text-sm font-bold">
        Salvar
      </button>
    </form>
  );
}
