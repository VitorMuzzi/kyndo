// Administração > Backups (só a administração do site): o backup diário que o
// servidor faz sozinho, botão de gerar um agora e baixar os zips.
import { useEffect, useState } from 'react';
import { Archive, Download, RefreshCw, FolderOpen } from 'lucide-react';
import { API, authFetch } from '../api.js';

// 1536000 -> "1,5 MB"
const tamanhoLegivel = (bytes) => {
  if (bytes < 1024) return `${bytes} B`;
  const unidades = ['KB', 'MB', 'GB'];
  let valor = bytes / 1024;
  let i = 0;
  while (valor >= 1024 && i < unidades.length - 1) { valor /= 1024; i += 1; }
  return `${valor.toLocaleString('pt-BR', { maximumFractionDigits: 1 })} ${unidades[i]}`;
};

const dataLegivel = (iso) => new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

export default function Backups() {
  const [info, setInfo] = useState(null);  // { pasta, manter_dias, backups: [{ nome, data, tamanho, automatico }] }
  const [gerando, setGerando] = useState(false);
  const [msg, setMsg] = useState({ texto: '', ok: true });

  const carregar = () => authFetch(`${API}/backups`).then(r => (r.ok ? r.json() : null)).then(setInfo);
  useEffect(() => { carregar(); }, []);

  const gerarAgora = async () => {
    setGerando(true);
    setMsg({ texto: '', ok: true });
    const res = await authFetch(`${API}/backups`, { method: 'POST' });
    const data = await res.json().catch(() => ({}));
    setGerando(false);
    if (!res.ok) { setMsg({ texto: data.detail || 'Não foi possível gerar o backup.', ok: false }); return; }
    setMsg({ texto: `Backup ${data.nome} gerado (${data.bancos} banco${data.bancos === 1 ? '' : 's'}).`, ok: true });
    carregar();
  };

  // baixa com o token (fetch + blob, não um link direto)
  const baixar = async (nome) => {
    const res = await authFetch(`${API}/backups/${encodeURIComponent(nome)}`);
    if (!res.ok) { setMsg({ texto: 'Não foi possível baixar.', ok: false }); return; }
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement('a');
    a.href = url; a.download = nome;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  };

  if (!info) return <p className="text-sm text-slate-400">Carregando...</p>;

  return (
    <div className="space-y-6">
      <div>
        <h3 className="text-lg font-bold text-slate-100 flex items-center gap-2"><Archive size={20}/> Backups</h3>
        <p className="text-sm text-slate-400 mt-1">
          O servidor guarda sozinho, uma vez por dia, uma cópia de todos os painéis e das contas.
          Ficam os últimos {info.manter_dias} dias. Os anexos vão para uma pasta à parte, que só cresce.
        </p>
        <p className="text-xs text-slate-500 mt-2 flex items-center gap-1.5 break-all">
          <FolderOpen size={14} className="shrink-0"/> {info.pasta}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button onClick={gerarAgora} disabled={gerando}
          className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-bold bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white transition-colors">
          <RefreshCw size={16} className={gerando ? 'animate-spin' : ''}/> {gerando ? 'Gerando...' : 'Fazer backup agora'}
        </button>
        {msg.texto && <span className={`text-sm ${msg.ok ? 'text-emerald-400' : 'text-red-400'}`}>{msg.texto}</span>}
      </div>

      {info.backups.length === 0 ? (
        <p className="text-sm text-slate-500">Nenhum backup ainda. O primeiro sai logo que o servidor sobe.</p>
      ) : (
        <div className="rounded-xl border border-slate-800 divide-y divide-slate-800">
          {info.backups.map(b => (
            <div key={b.nome} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm">
              <span className="font-mono text-slate-200">{b.nome}</span>
              <span className="text-xs px-2 py-0.5 rounded-full bg-slate-800 text-slate-400">{b.automatico ? 'diário' : 'feito na hora'}</span>
              <span className="text-xs text-slate-500">{dataLegivel(b.data)} · {tamanhoLegivel(b.tamanho)}</span>
              <button onClick={() => baixar(b.nome)} className="ml-auto flex items-center gap-1.5 text-xs font-bold text-emerald-400 hover:underline">
                <Download size={14}/> Baixar
              </button>
            </div>
          ))}
        </div>
      )}

      <p className="text-xs text-slate-500">
        Para restaurar: pare o Kyndo, extraia o zip dentro de <code className="text-slate-400">backend/dados/</code> (substituindo os arquivos) e suba de novo.
        Vale guardar um zip de vez em quando fora deste computador.
      </p>
    </div>
  );
}
