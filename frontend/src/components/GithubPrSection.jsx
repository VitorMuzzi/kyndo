// Seção "GitHub" dentro do card: se o card tem link do GitHub, mostra os dados
// buscados pelo servidor — commits do repositório, ou da pull request a
// situação, as revisões, o CI (job a job) e os commits.
import React, { useEffect, useState } from 'react';
import { GitPullRequest, GitMerge, XCircle, ExternalLink, GitBranch, Lock, AlertTriangle, CheckCircle2, Loader2, MinusCircle, Ban, GitPullRequestDraft } from 'lucide-react';
import { API, authFetch } from '../api.js';
import { GitHubIcon } from '../constants.jsx';

// ícone, cores e rótulo de cada estado da PR
const ESTADO_STYLE = {
  aberta: { icon: GitPullRequest, classes: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/20', label: 'Aberta' },
  mergeada: { icon: GitMerge, classes: 'bg-purple-500/10 text-purple-300 border-purple-500/20', label: 'Mergeada' },
  fechada: { icon: XCircle, classes: 'bg-red-500/10 text-red-300 border-red-500/20', label: 'Fechada' },
};

// ícone e cor de cada situação de job do CI (nomes vindos do backend)
const JOB_STYLE = {
  falha: { icon: XCircle, classes: 'text-red-400', label: 'falhou' },
  rodando: { icon: Loader2, classes: 'text-amber-400 animate-spin', label: 'rodando' },
  sucesso: { icon: CheckCircle2, classes: 'text-emerald-400', label: 'passou' },
  cancelado: { icon: Ban, classes: 'text-slate-500', label: 'cancelado' },
  pulado: { icon: MinusCircle, classes: 'text-slate-500', label: 'pulado' },
  neutro: { icon: MinusCircle, classes: 'text-slate-500', label: 'neutro' },
};

// resumo do CI no título do bloco
const CI_TITULO = { falha: 'CI falhou', rodando: 'CI rodando', sucesso: 'CI passou', neutro: 'CI' };

// 95 → "1min 35s"
function formatarDuracao(seg) {
  if (seg == null) return '';
  const m = Math.floor(seg / 60), s = seg % 60;
  return m ? `${m}min${s ? ` ${s}s` : ''}` : `${s}s`;
}

// data ISO → dd/mm/aaaa (vazio se inválida)
function formatarDataHora(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

// título "GitHub" com espaço à direita pra um link
const Cabecalho = ({ children }) => (
  <div className="flex items-center justify-between flex-wrap gap-2">
    <div className="flex items-center gap-2 text-slate-300 font-bold text-sm"><GitHubIcon size={16}/> GitHub</div>
    {children}
  </div>
);

// selo arredondado (estado da PR, rascunho, conflito...)
const Selo = ({ icon: Icone, classes, children }) => (
  <span className={`flex items-center gap-1 text-[10px] font-bold uppercase px-2 py-1 rounded-full border tracking-wider ${classes}`}>
    {Icone && <Icone size={12}/>} {children}
  </span>
);

// nomes de quem revisou, numa cor por decisão
const Pessoas = ({ nomes, classes }) => nomes.map(n => (
  <span key={n} className={`text-[10px] font-bold px-1.5 py-0.5 rounded-full border ${classes}`}>{n}</span>
));

// revisões: quem aprovou, quem pediu alteração e quem ainda não respondeu
const BlocoRevisao = ({ revisao }) => {
  if (!revisao) return null;
  const { situacao, aprovaram, pediram_alteracao: alteracao, pedidos } = revisao;
  return (
    <div className="space-y-1.5">
      <p className="text-[10px] font-black text-slate-500 uppercase tracking-widest">Revisão</p>
      {situacao === 'sem' ? (
        <p className="text-xs text-slate-500">Ninguém foi chamado para revisar.</p>
      ) : (
        <div className="space-y-1 text-xs text-slate-400">
          {alteracao.length > 0 && <div className="flex items-center gap-1.5 flex-wrap"><XCircle size={13} className="text-red-400"/> Pediram alteração: <Pessoas nomes={alteracao} classes="bg-red-500/10 text-red-300 border-red-500/20"/></div>}
          {pedidos.length > 0 && <div className="flex items-center gap-1.5 flex-wrap"><Loader2 size={13} className="text-amber-400"/> Esperando: <Pessoas nomes={pedidos} classes="bg-amber-500/10 text-amber-300 border-amber-500/20"/></div>}
          {aprovaram.length > 0 && <div className="flex items-center gap-1.5 flex-wrap"><CheckCircle2 size={13} className="text-emerald-400"/> Aprovaram: <Pessoas nomes={aprovaram} classes="bg-emerald-500/10 text-emerald-300 border-emerald-500/20"/></div>}
        </div>
      )}
    </div>
  );
};

// CI do último commit da PR: um job por linha, o que falhou primeiro (link pro log)
const BlocoCi = ({ ci, disponivel }) => {
  if (!disponivel) {
    return <p className="text-[11px] text-slate-500">O CI aparece aqui quando o servidor usa o GitHub App.</p>;
  }
  if (!ci) return <p className="text-xs text-slate-500">Nenhum CI rodou neste pull request.</p>;
  return (
    <div className="space-y-1.5">
      <p className="text-[10px] font-black text-slate-500 uppercase tracking-widest">{CI_TITULO[ci.situacao] || 'CI'}</p>
      <div className="space-y-0.5 max-h-40 overflow-y-auto custom-scrollbar pr-1">
        {ci.jobs.map((j, i) => {
          const st = JOB_STYLE[j.situacao] || JOB_STYLE.neutro;
          const Icone = st.icon;
          return (
            <a key={`${j.nome}-${i}`} href={j.url} target="_blank" rel="noopener noreferrer" title={`${j.nome}: ${st.label}`}
              className="flex items-center gap-2 p-1.5 rounded-lg hover:bg-slate-800 transition-colors group">
              <Icone size={13} className={`shrink-0 ${st.classes}`}/>
              <span className="text-xs text-slate-300 truncate flex-1 group-hover:text-slate-100">{j.nome}</span>
              <span className="text-[10px] text-slate-500 shrink-0">{formatarDuracao(j.duracao)}</span>
            </a>
          );
        })}
      </div>
    </div>
  );
};

// lista de commits (cada um abre no GitHub)
const ListaCommits = ({ commits }) => (
  <div className="space-y-1 max-h-40 overflow-y-auto custom-scrollbar pr-1">
    {commits.map(c => (
      <a key={c.sha} href={c.url} target="_blank" rel="noopener noreferrer"
        className="flex items-center gap-2 p-1.5 rounded-lg hover:bg-slate-800 transition-colors group">
        <span className="text-[10px] font-mono text-slate-500 shrink-0">{c.sha}</span>
        <span className="text-xs text-slate-300 truncate flex-1 group-hover:text-slate-100">{c.titulo}</span>
        <span className="text-[10px] text-slate-500 shrink-0">{c.autor} · {formatarDataHora(c.data)}</span>
      </a>
    ))}
  </div>
);

export default function GithubPrSection({ cardId }) {
  const [info, setInfo] = useState(null);  // resposta do servidor sobre o link do GitHub

  // busca os dados do GitHub quando troca de card
  useEffect(() => {
    if (!cardId) return;
    setInfo(null);
    authFetch(`${API}/cards/${cardId}/github`).then(r => (r.ok ? r.json() : null)).then(setInfo);
  }, [cardId]);

  if (!info || !info.linked) return null;  // card sem link: some a seção

  // servidor sem token do GitHub
  if (!info.configurado) {
    return (
      <div className="space-y-2">
        <Cabecalho/>
        <p className="text-xs text-slate-500">{info.aviso || 'Integração com GitHub não configurada no servidor.'}</p>
      </div>
    );
  }

  // Erro sem nenhum dado: link irreconhecível, repo/PR inexistente, rede fora.
  if (info.erro && !info.nome_completo && !info.titulo) {
    return (
      <div className="space-y-2">
        <Cabecalho/>
        <p className="text-xs text-red-400">{info.erro}</p>
      </div>
    );
  }

  // --- card apontando pro repositório: commits recentes do branch padrão
  if (info.tipo === 'repo') {
    return (
      <div className="space-y-3">
        <Cabecalho>
          <a href={info.url} target="_blank" rel="noopener noreferrer"
            className="flex items-center gap-1 text-xs text-slate-400 hover:text-slate-200 transition-colors">
            {info.nome_completo} <ExternalLink size={11}/>
          </a>
        </Cabecalho>
        <div className="flex items-center gap-2 flex-wrap">
          <span className="flex items-center gap-1 text-[10px] font-bold uppercase px-2 py-1 rounded-full border tracking-wider bg-sky-500/10 text-sky-300 border-sky-500/20">
            <GitBranch size={12}/> {info.branch}
          </span>
          {info.privado && (
            <span className="flex items-center gap-1 text-[10px] font-bold uppercase px-2 py-1 rounded-full border tracking-wider bg-slate-700/40 text-slate-400 border-slate-600">
              <Lock size={11}/> Privado
            </span>
          )}
        </div>

        {/* Dados existem mas os commits falharam — mostra os dois, senão a
            seção parece dizer que o repositório não tem commit nenhum. */}
        {info.erro && (
          <div className="flex items-start gap-2 text-amber-300/90 bg-amber-500/10 border border-amber-500/25 rounded-lg p-2.5">
            <AlertTriangle size={14} className="shrink-0 mt-0.5"/>
            <p className="text-[11px] leading-relaxed">{info.erro}</p>
          </div>
        )}

        {info.commits.length > 0 && <ListaCommits commits={info.commits}/>}
      </div>
    );
  }

  // --- card apontando pra uma pull request
  const estado = ESTADO_STYLE[info.estado] || ESTADO_STYLE.aberta;
  const EstadoIcon = estado.icon;

  return (
    <div className="space-y-3">
      <Cabecalho>
        <a href={info.url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-slate-400 hover:text-slate-200 transition-colors">
          #{info.numero} <ExternalLink size={11}/>
        </a>
      </Cabecalho>
      <div className="flex items-center gap-2 flex-wrap">
        <Selo icon={EstadoIcon} classes={estado.classes}>{estado.label}</Selo>
        {info.estado === 'aberta' && info.rascunho && <Selo icon={GitPullRequestDraft} classes="bg-slate-700/40 text-slate-300 border-slate-600">Rascunho</Selo>}
        {info.conflito && <Selo icon={AlertTriangle} classes="bg-red-500/10 text-red-300 border-red-500/20">Conflito</Selo>}
      </div>
      <div className="min-w-0">
        <p className="text-sm text-slate-200 font-bold truncate">{info.titulo}</p>
        {info.branch_origem && (
          <p className="text-[11px] text-slate-500 truncate font-mono">
            {info.autor && <span className="font-sans">{info.autor} · </span>}{info.branch_origem} → {info.branch_destino}
          </p>
        )}
      </div>

      <BlocoRevisao revisao={info.revisao}/>
      {info.estado === 'aberta' && <BlocoCi ci={info.ci} disponivel={info.ci_disponivel}/>}

      {info.commits.length > 0 && <ListaCommits commits={info.commits}/>}
    </div>
  );
}
