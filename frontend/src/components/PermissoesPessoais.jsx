// Permissões pessoais de um usuário (aberto pelo menu "..." na lista do Admin).
// Cada permissão tem 3 posições, no estilo do Discord:
//   ✕ bloqueia só pra esta pessoa, mesmo que o cargo libere
//   / segue o que os cargos dela dizem (padrão)
//   ✓ libera só pra esta pessoa, mesmo que o cargo não libere
// O servidor confere as travas (não mexe no próprio acesso, só no que você tem...).
import React, { useEffect, useState } from 'react';
import { Check, Lock, Slash, SlidersHorizontal, X } from 'lucide-react';
import { API, authFetch } from '../api.js';
import { hasPermission } from '../constants.jsx';
import { INFO_PERMISSOES, gruposComOutras } from '../permissoes.js';

// as 3 posições do botão: valor gravado, ícone e cor quando escolhida
const POSICOES = [
  { valor: false, icone: X, titulo: 'Bloquear para esta pessoa', ligado: 'bg-red-500 text-white', desligado: 'text-red-400' },
  { valor: null, icone: Slash, titulo: 'Seguir os cargos', ligado: 'bg-slate-600 text-white', desligado: 'text-slate-400' },
  { valor: true, icone: Check, titulo: 'Liberar para esta pessoa', ligado: 'bg-emerald-600 text-white', desligado: 'text-emerald-400' },
];

// o botão de 3 posições
function Tres({ valor, onMudar, travado }) {
  return (
    <div className={`flex shrink-0 rounded-lg border border-slate-700 bg-slate-900 overflow-hidden ${travado ? 'opacity-40' : ''}`}>
      {POSICOES.map(p => {
        const escolhida = valor === p.valor;
        const Icone = p.icone;
        return (
          <button key={String(p.valor)} type="button" disabled={travado} title={p.titulo} onClick={() => onMudar(p.valor)}
            className={`w-9 h-8 flex items-center justify-center transition-colors border-l border-slate-700 first:border-l-0 ${escolhida ? p.ligado : `${p.desligado} hover:bg-slate-800`} disabled:cursor-not-allowed`}>
            <Icone size={15} strokeWidth={2.5}/>
          </button>
        );
      })}
    </div>
  );
}

export default function PermissoesPessoais({ usuario, user, souSuperadmin, onFechar, onSalvo }) {
  const [catalogo, setCatalogo] = useState([]);  // [{ key, label }] vindo do servidor
  const [escolhas, setEscolhas] = useState(() => ({ ...(usuario.permissoes_pessoais || {}) }));  // só true/false; ausente = segue o cargo
  const [erro, setErro] = useState('');
  const [salvando, setSalvando] = useState(false);
  const doCargo = new Set(usuario.permissoes_cargos || []);

  useEffect(() => {
    authFetch(`${API}/permissions`).then(r => (r.ok ? r.json() : [])).then(setCatalogo);
  }, []);

  // Esc fecha
  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape') onFechar(); };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [onFechar]);

  const mudar = (chave, valor) => setEscolhas(atual => {
    const novo = { ...atual };
    if (valor === null) delete novo[chave]; else novo[chave] = valor;
    return novo;
  });

  // só mexe no que você mesmo tem (o Superadmin mexe em tudo)
  const possoMexer = (chave) => souSuperadmin || hasPermission(user, chave);
  const antes = usuario.permissoes_pessoais || {};
  const chavesMudadas = [...new Set([...Object.keys(antes), ...Object.keys(escolhas)])].filter(k => antes[k] !== escolhas[k]);
  const qtdPessoais = Object.keys(escolhas).length;

  // manda só o que mudou (null = volta a seguir o cargo)
  const salvar = async () => {
    setErro('');
    setSalvando(true);
    try {
      const corpo = Object.fromEntries(chavesMudadas.map(k => [k, k in escolhas ? escolhas[k] : null]));
      const res = await authFetch(`${API}/users/${usuario.id}/permissoes`, { method: 'PUT', body: JSON.stringify({ permissoes: corpo }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { setErro(data.detail || 'Não foi possível salvar.'); return; }
      onSalvo();
      onFechar();
    } catch {
      setErro('Falha de conexão com o servidor.');
    } finally {
      setSalvando(false);
    }
  };

  // volta tudo (que dá pra mexer) a seguir o cargo
  const limparTudo = () => setEscolhas(atual => Object.fromEntries(Object.entries(atual).filter(([k]) => !possoMexer(k))));

  return (
    <div className="fixed inset-0 z-[240] bg-black/60 backdrop-blur-sm flex items-center justify-center p-3" onClick={onFechar}>
      <div className="w-full max-w-2xl max-h-[90vh] flex flex-col bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl" onClick={e => e.stopPropagation()}>
        {/* topo */}
        <div className="px-5 pt-4 pb-3 border-b border-slate-800 flex items-start gap-3">
          <SlidersHorizontal size={20} className="text-emerald-400 mt-0.5 shrink-0"/>
          <div className="flex-1 min-w-0">
            <h3 className="text-lg font-bold text-slate-100 truncate">Permissões de {usuario.nome}</h3>
            <p className="text-xs text-slate-400">
              Vale só para esta pessoa, por cima dos cargos dela.{' '}
              <span className="text-red-400 font-bold">✕</span> bloqueia,{' '}
              <span className="text-slate-300 font-bold">/</span> segue os cargos,{' '}
              <span className="text-emerald-400 font-bold">✓</span> libera.
            </p>
          </div>
          <button onClick={onFechar} title="Fechar" className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"><X size={18}/></button>
        </div>

        {/* lista */}
        <div className="flex-1 overflow-y-auto custom-scrollbar px-5 py-2">
          {catalogo.length === 0 && <p className="py-4 text-sm text-slate-500">Carregando...</p>}
          {catalogo.length > 0 && gruposComOutras(catalogo).map(g => (
            <div key={g.titulo} className="pt-3">
              <h4 className="text-[11px] font-bold uppercase tracking-wide text-slate-500">{g.titulo}</h4>
              {g.chaves.filter(k => catalogo.some(p => p.key === k)).map(chave => {
                const [titulo, descricao] = INFO_PERMISSOES[chave] || [catalogo.find(p => p.key === chave)?.label || chave, ''];
                const valor = chave in escolhas ? escolhas[chave] : null;
                const travado = !possoMexer(chave);
                const pelosCargos = doCargo.has(chave);
                const vale = valor === null ? pelosCargos : valor;  // como fica no fim
                return (
                  <div key={chave} className="py-3 flex items-start gap-4 border-b border-slate-800 last:border-b-0">
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-bold text-slate-100 flex items-center gap-1.5">
                        {titulo}
                        {travado && <span title="Você não tem esta permissão, então não pode mexer nela"><Lock size={11} className="text-slate-500"/></span>}
                      </p>
                      {descricao && <p className="text-xs text-slate-400 leading-snug">{descricao}</p>}
                      <p className="mt-0.5 text-[11px] text-slate-500">
                        Pelos cargos: {pelosCargos ? 'liberada' : 'bloqueada'}
                        {valor !== null && (
                          <> · fica <span className={`font-bold ${vale ? 'text-emerald-400' : 'text-red-400'}`}>{vale ? 'liberada' : 'bloqueada'}</span></>
                        )}
                      </p>
                    </div>
                    <Tres valor={valor} travado={travado} onMudar={v => mudar(chave, v)}/>
                  </div>
                );
              })}
            </div>
          ))}
        </div>

        {/* rodapé */}
        <div className="px-5 py-3 border-t border-slate-800 flex items-center gap-3 flex-wrap">
          <span className="text-xs text-slate-500 flex-1 min-w-[150px]">
            {qtdPessoais ? `${qtdPessoais} permiss${qtdPessoais === 1 ? 'ão diferente' : 'ões diferentes'} dos cargos` : 'Segue só os cargos'}
          </span>
          {erro && <span className="w-full text-xs font-bold text-red-400 order-first">{erro}</span>}
          {qtdPessoais > 0 && (
            <button onClick={limparTudo} className="text-xs font-bold text-slate-400 hover:text-slate-200">Voltar tudo para os cargos</button>
          )}
          <button onClick={onFechar} className="text-xs font-bold text-slate-400 hover:text-slate-200">Cancelar</button>
          <button onClick={salvar} disabled={salvando || chavesMudadas.length === 0}
            className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 disabled:hover:bg-emerald-600 text-white rounded-lg text-xs font-bold">
            {salvando ? 'Salvando...' : 'Salvar'}
          </button>
        </div>
      </div>
    </div>
  );
}
