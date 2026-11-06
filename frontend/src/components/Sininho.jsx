// Sininho do topo: avisos da pessoa (comentários, responsável, prazos...) e a
// aba "Novidades" com o que mudou em cada versão do Kyndo.
import { useEffect, useRef, useState } from 'react';
import {
  ArrowRightLeft, Bell, Calendar, CheckCircle2, CheckCheck, Clock, FileText, Flag, Lightbulb, MessageSquare,
  Filter, ListChecks, Mail, PanelLeft, Paperclip, PlusSquare, Rocket, ShieldCheck, Sparkles, Timer, UserPlus,
} from 'lucide-react';
import { API, abrirPainel as irParaPainel, authFetch } from '../api.js';
import { NOVIDADES } from '../novidades.js';
import { usePreferencia } from '../preferencias.js';

// ícone de cada tipo de aviso (o resto usa o sino)
const ICONE = {
  comentario: MessageSquare, responsavel: UserPlus, prioridade: Flag, prazo_alterado: Calendar, prazo: Calendar,
  coluna: ArrowRightLeft, concluido: CheckCircle2, etapa: CheckCircle2, anexo: Paperclip, card_criado: PlusSquare,
  sugestao: Lightbulb, sugestao_decidida: Lightbulb, parado: Clock, cronometro: Timer,
  relatorio_recebido: FileText, relatorio_resposta: FileText,
};

// "agora", "há 5 min", "há 3 h", "ontem", senão a data
const quando = (iso) => {
  const d = new Date(iso);
  const min = Math.floor((Date.now() - d.getTime()) / 60000);
  if (min < 1) return 'agora';
  if (min < 60) return `há ${min} min`;
  if (min < 24 * 60) return `há ${Math.floor(min / 60)} h`;
  if (min < 48 * 60) return 'ontem';
  return d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
};

const dataBR = (iso) => (iso ? iso.split('-').reverse().join('/') : '');

const aba = (ativa) => `flex-1 flex items-center justify-center gap-1.5 py-2 text-xs font-bold border-b-2 transition-colors ${ativa
  ? 'border-emerald-400 text-emerald-200' : 'border-transparent text-slate-400 hover:text-slate-200'}`;

// `novas` = avisos ainda não vistos (o número do sino, vem da sincronização do App).
// ícone de cada marco de uma versão de destaque (chave `icone` em novidades.js)
const MARCO_ICONES = { menu: PanelLeft, sino: Bell, email: Mail, etapas: ListChecks, quadro: Filter, seguranca: ShieldCheck };

// Cartão enfeitado das versões grandes (destaque: true): borda em degradê,
// brilho no fundo, o número da versão grandão e os marcos da versão em blocos.
function VersaoDestaque({ v }) {
  const numero = v.versao.replace(/^v/, '').replace(/\.0$/, '');  // 'v2.0.0' -> '2.0'
  return (
    <div className="rounded-2xl p-px bg-gradient-to-br from-emerald-400 via-cyan-400 to-violet-500 shadow-lg shadow-emerald-500/10">
      <div className="relative rounded-[15px] bg-slate-900 overflow-hidden">
        {/* brilhos de fundo */}
        <div className="pointer-events-none absolute -top-20 -right-12 w-52 h-52 rounded-full bg-emerald-500/20 blur-3xl"/>
        <div className="pointer-events-none absolute -bottom-20 -left-12 w-44 h-44 rounded-full bg-violet-500/20 blur-3xl"/>
        <div className="relative p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-400/15 border border-emerald-400/30 text-[10px] font-black uppercase tracking-wider text-emerald-200">
              <Rocket size={11}/> Versão oficial
            </span>
            {v.data && <span className="text-[10px] text-slate-400">{dataBR(v.data)}</span>}
          </div>
          <div className="mt-3 flex items-end gap-3">
            <span className="text-5xl font-black leading-none bg-gradient-to-r from-emerald-300 via-cyan-300 to-violet-300 bg-clip-text text-transparent">{numero}</span>
            <span className="pb-1 text-[11px] font-mono font-bold text-slate-500">{v.versao}</span>
          </div>
          {v.titulo && <p className="mt-2 text-base font-black text-slate-50">{v.titulo}</p>}
          {v.resumo && <p className="mt-1 text-xs text-slate-300 leading-snug">{v.resumo}</p>}

          {/* o que a versão inteira trouxe */}
          {v.marcos?.length > 0 && (
            <div className="mt-3 grid grid-cols-2 gap-1.5">
              {v.marcos.map(m => {
                const Icone = MARCO_ICONES[m.icone] || Sparkles;
                return (
                  <div key={m.titulo} className="p-2 rounded-lg bg-white/[0.04] border border-white/[0.06]">
                    <p className="flex items-center gap-1.5 text-[11px] font-bold text-slate-100"><Icone size={12} className="text-emerald-300 shrink-0"/>{m.titulo}</p>
                    <p className="mt-0.5 text-[10px] text-slate-400 leading-snug">{m.texto}</p>
                  </div>
                );
              })}
            </div>
          )}

          {/* o que chegou só nesta versão */}
          {v.itens?.length > 0 && (
            <>
              <p className="mt-4 mb-1.5 flex items-center gap-1.5 text-[10px] font-black uppercase tracking-wider text-cyan-300">
                <Sparkles size={11}/> Novo nesta versão
              </p>
              <ul className="space-y-1">
                {v.itens.map((t, j) => (
                  <li key={j} className="flex gap-1.5 text-xs text-slate-300 leading-snug"><span className="text-cyan-300">•</span>{t}</li>
                ))}
              </ul>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Sininho({ user, novas, onNovas, onAbrirCard, onAbrirTela, painelAtual, variosPaineis = false }) {
  const [aberto, setAberto] = useState(false);
  const [abaAtiva, setAbaAtiva] = useState('avisos');  // 'avisos' | 'novidades'
  const [itens, setItens] = useState(null);  // null = carregando
  const [naoLidas, setNaoLidas] = useState(0);  // avisos ainda destacados na lista
  const [erro, setErro] = useState(false);
  const caixa = useRef(null);
  // última versão de Novidades que esta pessoa já abriu (fica no navegador)
  const [vista, setVista] = usePreferencia(`kyndo_novidades_vistas:${user?.nome || ''}`, '');
  const novidadeNova = NOVIDADES.length > 0 && NOVIDADES[0].versao !== vista;

  // busca a lista e, como o sino está aberto, marca tudo como visto (zera o número;
  // o destaque de não lido continua até clicar, abrir o card ou "marcar todas")
  const carregar = () => {
    authFetch(`${API}/notificacoes`)
      .then(r => (r.ok ? r.json() : Promise.reject()))
      .then(d => {
        setItens(d.itens); setNaoLidas(d.nao_lidas); setErro(false);
        if (d.novas > 0) {
          authFetch(`${API}/notificacoes/vistas`, { method: 'POST' })
            .then(r => (r.ok ? r.json() : null)).then(c => { if (c) onNovas(c.novas); }).catch(() => {});
        }
      })
      .catch(() => setErro(true));
  };

  // abriu o painel (ou chegou aviso novo com ele aberto): recarrega
  useEffect(() => {
    if (aberto) carregar();
  }, [aberto, aberto && novas > 0]);  // eslint-disable-line react-hooks/exhaustive-deps

  // abrir a aba Novidades conta como "vi a versão mais nova"
  useEffect(() => {
    if (aberto && abaAtiva === 'novidades' && novidadeNova) setVista(NOVIDADES[0].versao);
  }, [aberto, abaAtiva, novidadeNova]);  // eslint-disable-line react-hooks/exhaustive-deps

  // fecha com clique fora ou Esc
  useEffect(() => {
    if (!aberto) return undefined;
    const fora = (e) => { if (!caixa.current?.contains(e.target)) setAberto(false); };
    const tecla = (e) => { if (e.key === 'Escape') setAberto(false); };
    document.addEventListener('mousedown', fora);
    document.addEventListener('keydown', tecla);
    return () => { document.removeEventListener('mousedown', fora); document.removeEventListener('keydown', tecla); };
  }, [aberto]);

  const abrirPainel = () => {
    if (!aberto) setAbaAtiva(novas === 0 && novidadeNova ? 'novidades' : 'avisos');
    setAberto(a => !a);
  };

  // marca como lidas (ids ou todas) e atualiza a tela na hora
  const marcarLidas = (ids) => {
    setItens(atual => (atual || []).map(n => (!ids || ids.includes(n.id) ? { ...n, lida: true, vista: true } : n)));
    authFetch(`${API}/notificacoes/lidas`, { method: 'POST', body: JSON.stringify(ids ? { ids } : {}) })
      .then(r => (r.ok ? r.json() : null))
      .then(d => { if (d) { setNaoLidas(d.nao_lidas); onNovas(d.novas); } })
      .catch(() => {});
  };

  // clicou num aviso: marca lido e leva pra onde ele aponta
  const abrir = (n) => {
    if (!n.lida) marcarLidas([n.id]);
    // aviso de outro painel: troca de painel e abre lá (a página recarrega)
    if (n.painel_id && painelAtual && n.painel_id !== painelAtual && (n.card_id || n.destino)) {
      irParaPainel(n.painel_id, n.card_id ? `?card=${encodeURIComponent(n.card_id)}` : `?tela=${encodeURIComponent(n.destino)}`);
      return;
    }
    if (n.card_id) { onAbrirCard(n.card_id); setAberto(false); }
    else if (n.destino) { onAbrirTela(n.destino); setAberto(false); }
  };

  const total = novas > 99 ? '99+' : novas;

  return (
    <div ref={caixa} className="relative">
      <button onClick={abrirPainel} title="Avisos e novidades"
        aria-label={novas ? `Avisos (${novas} ${novas === 1 ? 'novo' : 'novos'})` : 'Avisos'}
        className={`relative flex items-center justify-center p-2 rounded-xl border transition-colors ${aberto
          ? 'bg-emerald-500/10 border-emerald-500/50 text-emerald-100' : 'bg-white/10 hover:bg-white/20 border-white/10 text-white'}`}>
        <Bell size={16}/>
        {novas > 0 ? (
          <span className="absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-red-500 text-white text-[10px] font-black flex items-center justify-center ring-2 ring-slate-900">
            {total}
          </span>
        ) : novidadeNova && (
          <span className="absolute -top-0.5 -right-0.5 w-2.5 h-2.5" title="Novidade no Kyndo">
            {/* versão grande: a bolinha pulsa pra chamar atenção */}
            {NOVIDADES[0].destaque && <span className="absolute inset-0 rounded-full bg-emerald-400 animate-ping"/>}
            <span className="absolute inset-0 rounded-full bg-emerald-400 ring-2 ring-slate-900"/>
          </span>
        )}
      </button>

      {aberto && (
        // no celular ocupa a largura da tela; no computador abre colado no sino
        <div className="fixed inset-x-3 top-16 sm:absolute sm:inset-x-auto sm:top-full sm:mt-2 sm:right-0 sm:w-[400px] max-h-[75dvh] flex flex-col bg-slate-900 rounded-2xl shadow-2xl shadow-black/50 border border-slate-700 z-50">
          {/* abas */}
          <div className="flex px-2 border-b border-slate-800">
            <button onClick={() => setAbaAtiva('avisos')} className={aba(abaAtiva === 'avisos')}>
              <Bell size={13}/> Notificações
              {naoLidas > 0 && <span className="px-1.5 rounded-full bg-emerald-500/20 text-emerald-200 text-[10px]">{naoLidas > 99 ? '99+' : naoLidas}</span>}
            </button>
            <button onClick={() => setAbaAtiva('novidades')} className={aba(abaAtiva === 'novidades')}>
              <Sparkles size={13}/> Novidades
              {novidadeNova && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400"/>}
            </button>
          </div>

          {abaAtiva === 'avisos' ? (
            <>
              {/* barra: quantas sem ler + marcar tudo como lido (sempre à vista) */}
              <div className="flex items-center justify-between gap-2 px-3 pt-2">
                <span className="text-[11px] text-slate-500">
                  {naoLidas > 0 ? `${naoLidas} não lida${naoLidas !== 1 ? 's' : ''}` : 'Tudo lido'}
                </span>
                <button onClick={() => marcarLidas(null)} disabled={naoLidas === 0}
                  className="flex items-center gap-1 text-[11px] font-bold text-emerald-300 hover:text-emerald-200 disabled:text-slate-600 disabled:cursor-default">
                  <CheckCheck size={13}/> Marcar todas como lidas
                </button>
              </div>
              <div className="flex-1 min-h-0 overflow-y-auto custom-scrollbar p-2 space-y-1">
                {erro && <p className="py-6 text-center text-xs text-red-300">Não foi possível carregar os avisos.</p>}
                {!erro && itens === null && <p className="py-6 text-center text-xs text-slate-500">Carregando...</p>}
                {!erro && itens && itens.length === 0 && (
                  <div className="py-8 text-center space-y-1">
                    <Bell size={22} className="mx-auto text-slate-600"/>
                    <p className="text-xs text-slate-400">Nenhum aviso por aqui.</p>
                    <p className="text-[11px] text-slate-500">O que chega pra você escolhe em Configurações → Minha conta.</p>
                  </div>
                )}
                {!erro && itens && itens.map(n => {
                  const Icone = ICONE[n.tipo] || Bell;
                  const clicavel = n.card_id || n.destino;
                  return (
                    <button key={n.id} onClick={() => abrir(n)}
                      className={`w-full text-left flex gap-2.5 p-2.5 rounded-xl transition-colors ${n.lida ? 'hover:bg-white/5' : 'bg-emerald-500/[0.07] hover:bg-emerald-500/10'} ${clicavel ? '' : 'cursor-default'}`}>
                      <span className={`shrink-0 w-7 h-7 rounded-lg flex items-center justify-center ${n.lida ? 'bg-slate-800 text-slate-500' : 'bg-emerald-500/15 text-emerald-300'}`}>
                        <Icone size={14}/>
                      </span>
                      <span className="flex-1 min-w-0">
                        <span className={`block text-xs leading-snug ${n.lida ? 'text-slate-300' : 'text-slate-100 font-bold'}`}>{n.titulo}</span>
                        {n.texto && <span className="block mt-0.5 text-[11px] text-slate-400 leading-snug line-clamp-3 whitespace-pre-line break-words">{n.texto}</span>}
                        <span className="mt-1 flex items-center gap-1.5 flex-wrap text-[10px] text-slate-500">
                          {/* de qual painel veio (só quando a pessoa está em mais de um) */}
                          {variosPaineis && n.painel_nome && (
                            <span className="inline-flex items-center gap-1 px-1.5 py-px rounded-md font-bold text-slate-200 bg-white/[0.06] border border-white/10 max-w-[140px]">
                              <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ backgroundColor: n.painel_cor || '#10b981' }}/>
                              <span className="truncate">{n.painel_nome}</span>
                            </span>
                          )}
                          <span>{quando(n.criado_em)}{n.ator ? ` · ${n.ator}` : ''}</span>
                        </span>
                      </span>
                      {!n.lida && <span className="shrink-0 mt-1.5 w-2 h-2 rounded-full bg-emerald-400" title="Não lido"/>}
                    </button>
                  );
                })}
              </div>
            </>
          ) : (
            <div className="flex-1 min-h-0 overflow-y-auto custom-scrollbar p-3 space-y-3">
              {NOVIDADES.length === 0 ? (
                <div className="py-8 text-center space-y-1">
                  <Sparkles size={22} className="mx-auto text-slate-600"/>
                  <p className="text-xs text-slate-400">Nenhuma novidade publicada ainda.</p>
                  <p className="text-[11px] text-slate-500">Quando sair uma versão nova, o que mudou aparece aqui.</p>
                </div>
              ) : NOVIDADES.map((v, i) => v.destaque ? (
                <VersaoDestaque key={v.versao} v={v}/>
              ) : (
                <div key={v.versao} className={`p-3 rounded-xl border ${i === 0 ? 'border-emerald-500/30 bg-emerald-500/[0.05]' : 'border-slate-800'}`}>
                  <div className="flex items-baseline gap-2 flex-wrap">
                    <span className="text-[11px] font-mono font-bold text-emerald-300">{v.versao}</span>
                    {v.data && <span className="text-[10px] text-slate-500">{dataBR(v.data)}</span>}
                  </div>
                  {v.titulo && <p className="mt-1 text-sm font-bold text-slate-100">{v.titulo}</p>}
                  <ul className="mt-1.5 space-y-1">
                    {(v.itens || []).map((t, j) => (
                      <li key={j} className="flex gap-1.5 text-xs text-slate-300 leading-snug"><span className="text-emerald-400">•</span>{t}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
