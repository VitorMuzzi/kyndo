// Sair de um painel por conta própria: a confirmação (usada no clique direito
// da barra de painéis e na aba Minha conta) e o bloco da aba Minha conta.
// O dono não sai: precisa passar a posse antes (o servidor confere de novo).
import { useEffect, useState } from 'react';
import { LogOut, X } from 'lucide-react';
import { API, abrirPainel, authFetch, lerPainel } from '../api.js';
import { IconePainel } from './TrilhoPaineis.jsx';

export function ConfirmarSaida({ painel, onFechar }) {
  const [erro, setErro] = useState('');
  const [saindo, setSaindo] = useState(false);

  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape') onFechar(); };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [onFechar]);

  const sair = async () => {
    setErro('');
    setSaindo(true);
    try {
      // o painel vai no cabeçalho: pode não ser o que está aberto na tela
      const res = await authFetch(`${API}/painel/sair`, { method: 'POST', headers: { 'X-Painel': painel.id } });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErro(data.detail || 'Não foi possível sair do painel.'); setSaindo(false); return; }
      // saiu do que estava aberto: vai para o primeiro que sobrou (ou a tela sem painel)
      const aberto = lerPainel();
      abrirPainel(aberto === painel.id ? (data.paineis?.[0]?.id || '') : aberto);
    } catch {
      setErro('Falha de conexão com o servidor.');
      setSaindo(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[260] bg-black/60 backdrop-blur-sm flex items-center justify-center p-3" onClick={onFechar}>
      <div onClick={e => e.stopPropagation()} className="w-full max-w-sm bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl p-5 space-y-4">
        <div className="flex items-start gap-3">
          <IconePainel painel={painel} tamanho="w-12 h-12 text-sm" ativo/>
          <div className="flex-1 min-w-0">
            <h3 className="text-lg font-black text-slate-100 break-words">Sair de {painel.nome}?</h3>
            <p className="text-xs text-slate-400">Sua conta e os outros painéis continuam.</p>
          </div>
          <button onClick={onFechar} className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"><X size={18}/></button>
        </div>
        <ul className="text-sm text-slate-300 space-y-1.5 list-disc pl-5">
          <li>Você deixa de ver os cards deste painel e perde os cargos dele.</li>
          <li>Se o cronômetro estiver ligado aqui, ele é parado.</li>
          <li>Para voltar, alguém que administra o painel precisa trazer você de novo.</li>
        </ul>
        {erro && <p className="text-xs font-bold text-red-400">{erro}</p>}
        <div className="flex justify-end gap-3">
          <button onClick={onFechar} className="text-xs font-bold text-slate-400 hover:text-slate-200">Cancelar</button>
          <button onClick={sair} disabled={saindo}
            className="flex items-center gap-2 px-4 py-2 bg-red-600 hover:bg-red-700 disabled:opacity-50 text-white rounded-lg text-sm font-bold">
            <LogOut size={16}/> {saindo ? 'Saindo...' : 'Sair do painel'}
          </button>
        </div>
      </div>
    </div>
  );
}

// bloco "Este painel" na aba Minha conta
export default function SairDoPainel({ painel, user }) {
  const [confirmando, setConfirmando] = useState(false);
  if (!painel) return null;
  // a lista de painéis traz `dono`; o painel aberto (de /me/permissions) traz `dono_id`
  const souDono = painel.dono ?? painel.dono_id === user?.id;
  return (
    <div className="mt-8 pt-6 border-t border-slate-800">
      <h3 className="text-sm font-black text-slate-200 uppercase tracking-wide mb-1">Este painel</h3>
      {souDono ? (
        <p className="text-sm text-slate-400">Você é o dono de <b className="text-slate-200">{painel.nome}</b>. Para sair, passe a posse para outra pessoa antes (Administração → Painel).</p>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-sm text-slate-400 flex-1 min-w-[200px]">Sair de <b className="text-slate-200">{painel.nome}</b> não apaga sua conta nem tira você dos outros painéis.</p>
          <button onClick={() => setConfirmando(true)}
            className="flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-bold text-red-300 bg-red-500/10 hover:bg-red-500/20 border border-red-500/30">
            <LogOut size={16}/> Sair do painel
          </button>
        </div>
      )}
      {confirmando && <ConfirmarSaida painel={painel} onFechar={() => setConfirmando(false)}/>}
    </div>
  );
}
