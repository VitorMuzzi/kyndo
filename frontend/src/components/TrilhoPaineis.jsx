// Barra fininha à esquerda com os painéis da pessoa, como a lista de servidores
// do Discord: um quadradinho por painel (iniciais na cor dele), o aberto com a
// marquinha branca do lado, bolinha vermelha quando tem aviso não lido lá, e o
// "+" pra criar um painel novo. Clique direito num painel abre o menu dele
// (sair do painel).
import { useEffect, useState } from 'react';
import { LogOut, Plus, X } from 'lucide-react';
import { API, authFetch } from '../api.js';
import { ConfirmarSaida } from './SairDoPainel.jsx';

// cores que dá pra escolher pro painel
export const CORES_PAINEL = ['#10b981', '#3b82f6', '#8b5cf6', '#ec4899', '#f97316', '#eab308', '#14b8a6', '#64748b'];

// "Projetos da Ana" -> "PA" (pula "da", "de", "e"...); "Kyndo" -> "KY"
const PALAVRAS_PEQUENAS = new Set(['a', 'o', 'e', 'da', 'de', 'do', 'das', 'dos', 'em', 'na', 'no', 'para']);
export const iniciais = (nome) => {
  const todas = (nome || '?').trim().split(/\s+/).filter(p => /[\p{L}\p{N}]/u.test(p[0]));
  const fortes = todas.filter(p => !PALAVRAS_PEQUENAS.has(p.toLowerCase()));
  const partes = fortes.length ? fortes : todas;
  if (partes.length >= 2) return (partes[0][0] + partes[1][0]).toUpperCase();
  return (partes[0] || '?').slice(0, 2).toUpperCase();
};

// o quadradinho do painel (também usado no sininho e na tela sem painel)
export function IconePainel({ painel, tamanho = 'w-12 h-12 text-sm', ativo = false }) {
  return (
    <span className={`${tamanho} shrink-0 flex items-center justify-center font-black text-white select-none transition-all duration-200 ${ativo ? 'rounded-2xl' : 'rounded-[24px] group-hover:rounded-2xl'}`}
      style={{ backgroundColor: painel?.cor || '#10b981' }}>
      {iniciais(painel?.nome)}
    </span>
  );
}

// janelinha de criar painel (nome + cor)
export function CriarPainel({ onFechar, onCriado }) {
  const [nome, setNome] = useState('');
  const [cor, setCor] = useState(CORES_PAINEL[1]);
  const [erro, setErro] = useState('');
  const [salvando, setSalvando] = useState(false);

  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape') onFechar(); };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [onFechar]);

  const criar = async (e) => {
    e.preventDefault();
    setErro('');
    setSalvando(true);
    try {
      const res = await authFetch(`${API}/paineis`, { method: 'POST', body: JSON.stringify({ nome, cor }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErro(data.detail || 'Não foi possível criar o painel.'); return; }
      onCriado(data);
    } catch {
      setErro('Falha de conexão com o servidor.');
    } finally {
      setSalvando(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[260] bg-black/60 backdrop-blur-sm flex items-center justify-center p-3" onClick={onFechar}>
      <form onSubmit={criar} onClick={e => e.stopPropagation()}
        className="w-full max-w-sm bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl p-5 space-y-4">
        <div className="flex items-start gap-3">
          <div className="flex-1">
            <h3 className="text-lg font-black text-slate-100">Criar um painel</h3>
            <p className="text-xs text-slate-400">Um quadro separado, com cards, colunas, cargos e pessoas próprios. Você vira o dono dele.</p>
          </div>
          <button type="button" onClick={onFechar} className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"><X size={18}/></button>
        </div>
        {/* prévia de como fica na barra */}
        <div className="flex items-center gap-3">
          <IconePainel painel={{ nome: nome || 'Novo painel', cor }} tamanho="w-14 h-14 text-base" ativo/>
          <div className="flex-1 min-w-0">
            <label className="block text-xs font-bold text-slate-400 uppercase mb-1">Nome</label>
            <input autoFocus value={nome} onChange={e => setNome(e.target.value)} maxLength={40} placeholder="Ex.: Projetos da equipe"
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
        {erro && <p className="text-xs font-bold text-red-400">{erro}</p>}
        <div className="flex justify-end gap-3">
          <button type="button" onClick={onFechar} className="text-xs font-bold text-slate-400 hover:text-slate-200">Cancelar</button>
          <button type="submit" disabled={salvando || !nome.trim()}
            className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white rounded-lg text-sm font-bold">
            {salvando ? 'Criando...' : 'Criar painel'}
          </button>
        </div>
      </form>
    </div>
  );
}

// menuzinho do clique direito num painel, onde o mouse estava
function MenuDoPainel({ menu, onFechar, onSair }) {
  useEffect(() => {
    const fechar = () => onFechar();
    const tecla = (e) => { if (e.key === 'Escape') onFechar(); };
    window.addEventListener('click', fechar);
    window.addEventListener('keydown', tecla);
    window.addEventListener('resize', fechar);
    return () => {
      window.removeEventListener('click', fechar);
      window.removeEventListener('keydown', tecla);
      window.removeEventListener('resize', fechar);
    };
  }, [onFechar]);
  const { painel, x, y } = menu;
  return (
    <div className="fixed z-[250] w-56 bg-slate-900 border border-slate-700 rounded-xl shadow-2xl p-1.5"
      style={{ left: Math.min(x, window.innerWidth - 232), top: Math.min(y, window.innerHeight - 110) }}
      onClick={e => e.stopPropagation()} onContextMenu={e => e.preventDefault()}>
      <p className="px-2.5 py-1.5 text-xs font-black text-slate-300 truncate">{painel.nome}</p>
      {painel.dono ? (
        <p className="px-2.5 pb-1.5 text-[11px] text-slate-500">Você é o dono. Para sair, passe a posse antes em Configurações → Painel.</p>
      ) : (
        <button onClick={() => onSair(painel)}
          className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-sm font-bold text-red-300 hover:bg-red-500/15">
          <LogOut size={15}/> Sair do painel
        </button>
      )}
    </div>
  );
}

export default function TrilhoPaineis({ paineis, atual, naoLidos = {}, onAbrir, onCriado }) {
  const [criando, setCriando] = useState(false);
  const [menu, setMenu] = useState(null);  // { painel, x, y } do clique direito
  const [saindoDe, setSaindoDe] = useState(null);  // painel com a confirmação de saída aberta
  return (
    <div className="h-full w-[72px] shrink-0 flex flex-col items-center gap-2 py-3 bg-slate-950 border-r border-slate-800/80 overflow-y-auto custom-scrollbar">
      {paineis.map(p => {
        const ativo = p.id === atual;
        return (
          <button key={p.id} onClick={() => !ativo && onAbrir(p.id)} title={p.nome} aria-label={`Painel ${p.nome}`}
            onContextMenu={(e) => { e.preventDefault(); setMenu({ painel: p, x: e.clientX, y: e.clientY }); }}
            className="group relative flex items-center justify-center w-full">
            {/* marquinha do lado: alta no aberto, pequena no hover */}
            <span className={`absolute left-0 w-1 rounded-r-full bg-white transition-all duration-200 ${ativo ? 'h-10' : 'h-0 group-hover:h-5'}`}/>
            <IconePainel painel={p} ativo={ativo}/>
            {naoLidos[p.id] > 0 && !ativo && (
              <span className="absolute -top-0.5 right-2.5 min-w-[18px] h-[18px] px-1 rounded-full bg-red-500 text-white text-[10px] font-black flex items-center justify-center ring-[3px] ring-slate-950">
                {naoLidos[p.id] > 99 ? '99+' : naoLidos[p.id]}
              </span>
            )}
          </button>
        );
      })}
      {paineis.length > 0 && <span className="w-8 h-0.5 rounded bg-slate-800 shrink-0"/>}
      <button onClick={() => setCriando(true)} title="Criar um painel" aria-label="Criar um painel"
        className="group w-12 h-12 shrink-0 flex items-center justify-center rounded-[24px] hover:rounded-2xl bg-slate-800 text-emerald-400 hover:bg-emerald-600 hover:text-white transition-all duration-200">
        <Plus size={22}/>
      </button>
      {criando && <CriarPainel onFechar={() => setCriando(false)} onCriado={(p) => { setCriando(false); onCriado(p); }}/>}
      {menu && <MenuDoPainel menu={menu} onFechar={() => setMenu(null)} onSair={(p) => { setMenu(null); setSaindoDe(p); }}/>}
      {saindoDe && <ConfirmarSaida painel={saindoDe} onFechar={() => setSaindoDe(null)}/>}
    </div>
  );
}
