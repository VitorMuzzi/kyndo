// Janela de "Clonar ou transferir para outro painel": escolhe o que fazer, o
// painel e a coluna de destino. O servidor (transferencia.py) confere tudo de
// novo: permissão aqui, participar do destino e poder criar card na coluna.
import { useEffect, useState } from 'react';
import { ArrowRightLeft, Copy, X } from 'lucide-react';
import { API, abrirPainel, authFetch } from '../api.js';
import { IconePainel } from './TrilhoPaineis.jsx';

// o que cada modo leva (mesmas regras do servidor)
const MODOS = {
  clonar: {
    titulo: 'Clonar', icone: Copy,
    explica: 'Cria uma cópia no outro painel com título, descrição, prioridade, prazo, etapas e anexos. Comentários e responsáveis não vão; você vira autor da cópia. Este card continua aqui.',
  },
  transferir: {
    titulo: 'Transferir', icone: ArrowRightLeft,
    explica: 'Leva o card para o outro painel com etapas, comentários, anexos e os responsáveis que participam de lá. Aqui ele vai para a lixeira, mas o tempo já registrado continua contando neste painel.',
  },
};

export default function EnviarCardDialog({ card, temAlteracoes, onFechar, onTransferido }) {
  const [dados, setDados] = useState(null);  // { pode: {clonar, transferir}, paineis: [...] }
  const [erro, setErro] = useState('');
  const [modo, setModo] = useState('clonar');
  const [painelId, setPainelId] = useState('');
  const [colunaId, setColunaId] = useState('');
  const [enviando, setEnviando] = useState(false);
  const [feito, setFeito] = useState(null);  // resposta do servidor depois de clonar

  useEffect(() => {
    let cancelado = false;
    authFetch(`${API}/cards/${card.id}/destinos`).then(async res => {
      const corpo = await res.json().catch(() => ({}));
      if (cancelado) return;
      if (!res.ok) { setErro(corpo.detail || 'Não foi possível carregar os painéis.'); return; }
      setDados(corpo);
    }).catch(() => { if (!cancelado) setErro('Falha de conexão com o servidor.'); });
    return () => { cancelado = true; };
  }, [card.id]);

  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape' && !enviando) onFechar(); };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [onFechar, enviando]);

  const painel = dados?.paineis.find(p => p.id === painelId);
  const escolherPainel = (id) => {
    setPainelId(id);
    setColunaId(dados.paineis.find(p => p.id === id)?.colunas[0]?.id || '');
  };

  const enviar = async () => {
    setErro('');
    setEnviando(true);
    try {
      const res = await authFetch(`${API}/cards/${card.id}/enviar`, {
        method: 'POST', body: JSON.stringify({ painel_id: painelId, coluna_id: colunaId, modo }),
      });
      const corpo = await res.json().catch(() => ({}));
      if (!res.ok) { setErro(corpo.detail || 'Não foi possível enviar o card.'); return; }
      if (modo === 'transferir') onTransferido(corpo);
      else setFeito(corpo);
    } catch {
      setErro('Falha de conexão com o servidor.');
    } finally {
      setEnviando(false);
    }
  };

  const Icone = MODOS[modo].icone;
  return (
    <div className="fixed inset-0 z-[260] bg-black/60 backdrop-blur-sm flex items-center justify-center p-3" onClick={() => !enviando && onFechar()}>
      <div onClick={e => e.stopPropagation()} className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl p-5 space-y-4 max-h-[90vh] overflow-y-auto custom-scrollbar">
        <div className="flex items-start gap-3">
          <div className="flex-1 min-w-0">
            <h3 className="text-lg font-black text-slate-100">Enviar para outro painel</h3>
            <p className="text-xs text-slate-400 truncate">"{card.titulo}"</p>
          </div>
          <button onClick={onFechar} disabled={enviando} className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"><X size={18}/></button>
        </div>

        {feito ? (
          <>
            <p className="text-sm text-emerald-300 font-bold">Cópia criada no painel "{feito.painel_nome}".</p>
            <div className="flex justify-end gap-3">
              <button onClick={onFechar} className="px-3 py-2 rounded-lg text-xs font-bold text-slate-300 hover:bg-slate-800">Fechar</button>
              <button onClick={() => abrirPainel(feito.painel_id)} className="px-4 py-2 rounded-lg text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white">
                Abrir o painel "{feito.painel_nome}"
              </button>
            </div>
          </>
        ) : !dados ? (
          erro ? <p className="text-sm font-bold text-red-400">{erro}</p> : <p className="text-sm text-slate-400">Carregando painéis...</p>
        ) : dados.paineis.length === 0 ? (
          <p className="text-sm text-slate-400">
            Você não participa de outro painel em que possa criar cards. Peça para alguém de lá te adicionar, ou crie um painel pelo "+" da barra à esquerda.
          </p>
        ) : (
          <>
            {temAlteracoes && (
              <p className="text-xs font-bold text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg p-2">
                Este card tem alterações não salvas. Salve antes: só o que está salvo vai para o outro painel.
              </p>
            )}
            {/* clonar ou transferir */}
            <div className="grid grid-cols-2 gap-2">
              {Object.entries(MODOS).map(([chave, m]) => {
                const pode = dados.pode[chave];
                const I = m.icone;
                return (
                  <button key={chave} type="button" disabled={!pode} onClick={() => setModo(chave)}
                    title={pode ? '' : 'Transferir tira o card daqui: precisa também de "Excluir qualquer card".'}
                    className={`flex items-center justify-center gap-2 py-2 rounded-xl border text-sm font-bold transition-colors disabled:opacity-35 disabled:cursor-not-allowed ${modo === chave
                      ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-200' : 'border-slate-700 text-slate-300 hover:border-slate-500'}`}>
                    <I size={15}/> {m.titulo}
                  </button>
                );
              })}
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">{MODOS[modo].explica}</p>

            {/* painel */}
            <div>
              <label className="block text-xs font-bold text-slate-400 uppercase mb-1.5">Painel</label>
              <div className="space-y-1.5">
                {dados.paineis.map(p => (
                  <button key={p.id} type="button" onClick={() => escolherPainel(p.id)}
                    className={`w-full flex items-center gap-3 p-2 rounded-xl border text-left transition-colors ${painelId === p.id
                      ? 'border-emerald-500/50 bg-emerald-500/10' : 'border-slate-700 hover:border-slate-500'}`}>
                    <IconePainel painel={p} tamanho="w-8 h-8 text-[11px]" ativo/>
                    <span className="text-sm font-bold text-slate-100 truncate">{p.nome}</span>
                  </button>
                ))}
              </div>
            </div>

            {/* coluna */}
            {painel && (
              <div>
                <label className="block text-xs font-bold text-slate-400 uppercase mb-1.5">Coluna</label>
                <select value={colunaId} onChange={e => setColunaId(e.target.value)}
                  className="w-full p-2 bg-slate-950 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-emerald-500 text-sm">
                  {painel.colunas.map(c => <option key={c.id} value={c.id}>{c.titulo}</option>)}
                </select>
                <p className="mt-1 text-[11px] text-slate-500">Só aparecem as colunas em que você pode criar cards nesse painel.</p>
              </div>
            )}

            {erro && <p className="text-xs font-bold text-red-400">{erro}</p>}
            <div className="flex justify-end gap-3">
              <button onClick={onFechar} disabled={enviando} className="px-3 py-2 rounded-lg text-xs font-bold text-slate-300 hover:bg-slate-800">Cancelar</button>
              <button onClick={enviar} disabled={enviando || temAlteracoes || !painelId || !colunaId}
                className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-bold text-white disabled:opacity-40 disabled:cursor-not-allowed ${modo === 'transferir'
                  ? 'bg-amber-600 hover:bg-amber-700' : 'bg-emerald-600 hover:bg-emerald-700'}`}>
                <Icone size={14}/> {enviando ? 'Enviando...' : modo === 'transferir' ? 'Transferir card' : 'Clonar card'}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
