// Seção "GitHub" dentro do card, com os dados buscados pelo servidor:
// - o link escrito no card: commits do repositório, ou da pull request a
//   situação, as revisões, o CI (job a job) e os commits;
// - as pull requests que se ligaram sozinhas por citar o código do card
//   (PRI-42) no título ou no branch, cada uma abrindo os mesmos detalhes;
// - a atividade: o que aconteceu nelas (CI, revisões, merge), mais novo primeiro.
import React, { useEffect, useState } from 'react';
import { GitPullRequest, GitMerge, XCircle, ExternalLink, GitBranch, Lock, AlertTriangle, CheckCircle2, Loader2, MinusCircle, Ban, GitPullRequestDraft, ChevronDown, ChevronRight, X, Link2, Unlink, Eye, RotateCcw } from 'lucide-react';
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

// estado, título, branches, revisão, CI e commits de uma pull request
const DetalhesPr = ({ pr, ciDisponivel, comTitulo = true }) => {
  const estado = ESTADO_STYLE[pr.estado] || ESTADO_STYLE.aberta;
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 flex-wrap">
        <Selo icon={estado.icon} classes={estado.classes}>{estado.label}</Selo>
        {pr.estado === 'aberta' && pr.rascunho && <Selo icon={GitPullRequestDraft} classes="bg-slate-700/40 text-slate-300 border-slate-600">Rascunho</Selo>}
        {pr.conflito && <Selo icon={AlertTriangle} classes="bg-red-500/10 text-red-300 border-red-500/20">Conflito</Selo>}
      </div>
      <div className="min-w-0">
        {comTitulo && <p className="text-sm text-slate-200 font-bold truncate">{pr.titulo}</p>}
        {pr.branch_origem && (
          <p className="text-[11px] text-slate-500 truncate font-mono">
            {pr.autor && <span className="font-sans">{pr.autor} · </span>}{pr.branch_origem} → {pr.branch_destino}
          </p>
        )}
      </div>

      <BlocoRevisao revisao={pr.revisao}/>
      {pr.estado === 'aberta' && <BlocoCi ci={pr.ci} disponivel={ciDisponivel}/>}

      {pr.commits?.length > 0 && <ListaCommits commits={pr.commits}/>}
    </div>
  );
};

// O GitHub está no limite de uso: o que aparece é o último resultado guardado.
const AvisoDeLimite = ({ texto }) => (
  <div className="flex items-start gap-2 text-amber-300/90 bg-amber-500/10 border border-amber-500/25 rounded-lg p-2.5">
    <AlertTriangle size={14} className="shrink-0 mt-0.5"/>
    <p className="text-[11px] leading-relaxed">{texto}</p>
  </div>
);

// o link escrito no card: repositório ou pull request
const LinkDoCard = ({ info }) => {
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
        {info.aviso_limite && <AvisoDeLimite texto={info.aviso_limite}/>}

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
  return (
    <div className="space-y-3">
      <Cabecalho>
        <a href={info.url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-slate-400 hover:text-slate-200 transition-colors">
          #{info.numero} <ExternalLink size={11}/>
        </a>
      </Cabecalho>
      {info.aviso_limite && <AvisoDeLimite texto={info.aviso_limite}/>}
      <DetalhesPr pr={info} ciDisponivel={info.ci_disponivel}/>
    </div>
  );
};

// cor do ícone de estado na linha compacta da PR
const COR_DO_ESTADO = { aberta: 'text-emerald-400', mergeada: 'text-purple-400', fechada: 'text-red-400' };

// Uma PR ligada pelo código: linha com estado, nome e título, que abre os
// detalhes. O X tira a PR do card (código citado por engano).
const PrLigada = ({ pr, ciDisponivel, aberta: abertaNoInicio, onDesligar }) => {
  const [aberta, setAberta] = useState(abertaNoInicio);
  const estado = ESTADO_STYLE[pr.estado];
  const Seta = aberta ? ChevronDown : ChevronRight;
  const nome = pr.repo && pr.numero ? `${pr.repo}#${pr.numero}` : pr.chave;
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950/40">
      <div className="flex items-center gap-2 p-2">
        <button type="button" onClick={() => setAberta(a => !a)} className="flex-1 min-w-0 flex items-center gap-2 text-left group">
          <Seta size={14} className="text-slate-500 shrink-0"/>
          {estado && <estado.icon size={14} className={`shrink-0 ${COR_DO_ESTADO[pr.estado]}`}/>}
          <span className="text-[11px] font-mono text-slate-500 shrink-0">{nome}</span>
          <span className="text-xs text-slate-300 truncate group-hover:text-slate-100">{pr.titulo || pr.erro}</span>
        </button>
        <a href={pr.url} target="_blank" rel="noopener noreferrer" title="Abrir no GitHub" className="p-1 text-slate-500 hover:text-slate-200 shrink-0"><ExternalLink size={12}/></a>
        {onDesligar && (
          <button type="button" onClick={() => onDesligar(pr)} title="Tirar este pull request do card (o código foi citado por engano)"
            className="p-1 text-slate-500 hover:text-red-400 shrink-0"><X size={13}/></button>
        )}
      </div>
      {aberta && (
        <div className="px-3 pb-3">
          {pr.aviso_limite && <AvisoDeLimite texto={pr.aviso_limite}/>}
          {pr.erro && !pr.titulo ? <p className="text-xs text-red-400">{pr.erro}</p> : <DetalhesPr pr={pr} ciDisponivel={ciDisponivel} comTitulo={false}/>}
        </div>
      )}
    </div>
  );
};

// ícone e cor de cada acontecimento do histórico (ações gravadas no backend, github_eventos.py)
const EVENTO_STYLE = {
  github_pr_ligado: { icon: Link2, classes: 'text-sky-400' },
  github_pr_desligado: { icon: Unlink, classes: 'text-slate-500' },
  github_ci_falhou: { icon: XCircle, classes: 'text-red-400' },
  github_ci_passou: { icon: CheckCircle2, classes: 'text-emerald-400' },
  github_pr_aprovado: { icon: CheckCircle2, classes: 'text-emerald-400' },
  github_alteracao_pedida: { icon: AlertTriangle, classes: 'text-red-400' },
  github_revisao_pedida: { icon: Eye, classes: 'text-amber-400' },
  github_pr_mergeado: { icon: GitMerge, classes: 'text-purple-400' },
  github_pr_fechado: { icon: XCircle, classes: 'text-slate-500' },
  github_pr_reaberto: { icon: RotateCcw, classes: 'text-emerald-400' },
};
const EVENTOS_FECHADO = 5;  // quantos aparecem antes do "ver tudo"

// link de PR → "repo#123" (o resto volta como veio)
const nomeDoLink = (url) => (url || '').replace(/^https:\/\/github\.com\/[^/]+\/([^/]+)\/pull\/(\d+)\/?$/i, '$1#$2');

// frase de cada acontecimento; ligar e tirar trazem o nome da PR pelo link
function fraseDoEvento(e) {
  if (e.acao === 'github_pr_ligado') return `${nomeDoLink(e.url)} ligado pelo código: ${e.texto}`;
  if (e.acao === 'github_pr_desligado') return `${e.usuario} tirou ${nomeDoLink(e.url)} do card`;
  return e.texto;
}

// ISO → "dd/mm hh:mm"
function formatarQuando(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return `${d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' })} ${d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}`;
}

// histórico do GitHub no card: PR ligada/tirada, CI, revisões, merge
const Atividade = ({ eventos }) => {
  const [tudo, setTudo] = useState(false);
  if (!eventos?.length) return null;
  const mostrados = tudo ? eventos : eventos.slice(0, EVENTOS_FECHADO);
  return (
    <div className="space-y-1.5">
      <p className="text-[10px] font-black text-slate-500 uppercase tracking-widest">Atividade</p>
      <div className="space-y-1">
        {mostrados.map((e, i) => {
          const st = EVENTO_STYLE[e.acao] || { icon: GitPullRequest, classes: 'text-slate-500' };
          const Icone = st.icon;
          return (
            <div key={`${e.data}-${i}`} className="flex items-start gap-2 text-xs">
              <Icone size={13} className={`shrink-0 mt-0.5 ${st.classes}`}/>
              <span className="flex-1 min-w-0 text-slate-300 break-words">
                {fraseDoEvento(e)}
              </span>
              <span className="shrink-0 text-[10px] text-slate-500">{formatarQuando(e.data)}</span>
            </div>
          );
        })}
      </div>
      {eventos.length > EVENTOS_FECHADO && (
        <button type="button" onClick={() => setTudo(t => !t)} className="text-[11px] font-bold text-slate-400 hover:text-slate-200">
          {tudo ? 'Ver menos' : `Ver tudo (${eventos.length})`}
        </button>
      )}
    </div>
  );
};

export default function GithubPrSection({ cardId }) {
  const [info, setInfo] = useState(null);  // resposta do servidor: link do card e PRs ligadas pelo código
  const [erroDesligar, setErroDesligar] = useState('');

  // busca os dados do GitHub quando troca de card
  useEffect(() => {
    if (!cardId) return;
    setInfo(null);
    authFetch(`${API}/cards/${cardId}/github`).then(r => (r.ok ? r.json() : null)).then(setInfo);
  }, [cardId]);

  // tira a PR do card na hora (e no servidor, que não liga de novo)
  const desligar = async (pr) => {
    if (!window.confirm(`Tirar ${pr.repo ? `${pr.repo}#${pr.numero}` : pr.chave} deste card? Ele não volta a se ligar sozinho, mesmo citando o código.`)) return;
    setErroDesligar('');
    const res = await authFetch(`${API}/cards/${cardId}/github/desligar`, { method: 'POST', body: JSON.stringify({ chave: pr.chave }) });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      setErroDesligar(data.detail || 'Não foi possível tirar o pull request.');
      return;
    }
    setInfo(i => ({ ...i, automaticas: i.automaticas.filter(a => a.chave !== pr.chave) }));
  };

  const automaticas = info?.automaticas || [];
  if (!info || (!info.linked && automaticas.length === 0)) return null;  // nada do GitHub: some a seção

  // servidor sem App nem token
  if (!info.configurado) {
    return (
      <div className="space-y-2">
        <Cabecalho/>
        <p className="text-xs text-slate-500">{info.aviso || 'Integração com GitHub não configurada no servidor.'}</p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {info.linked && <LinkDoCard info={info}/>}
      {automaticas.length > 0 && (
        <div className="space-y-2">
          {!info.linked && <Cabecalho/>}
          <p className="text-[10px] font-black text-slate-500 uppercase tracking-widest"
            title={`Pull requests que citam ${info.codigo} no título ou no branch se ligam sozinhos (em até 5 minutos).`}>
            Ligados pelo código {info.codigo}
          </p>
          {automaticas.map(pr => (
            <PrLigada key={pr.chave} pr={pr} ciDisponivel={info.ci_disponivel}
              aberta={!info.linked && automaticas.length === 1} onDesligar={info.pode_desligar ? desligar : null}/>
          ))}
          {erroDesligar && <p className="text-xs text-red-400">{erroDesligar}</p>}
        </div>
      )}
      <Atividade eventos={info.eventos}/>
    </div>
  );
}
