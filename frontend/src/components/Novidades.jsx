// Novidades das versões do Kyndo (os textos ficam em novidades.js), em três
// tamanhos:
//  - ResumoVersao: cartão curto de cada versão na aba Novidades do sininho;
//  - AvisoNovidade: pop-up pequeno no canto inferior esquerdo quando sai
//    versão nova;
//  - NovidadesTela: tela cheia com tudo o que mudou em cada versão, aberta
//    pelos dois acima.
// Os três usam a mesma cara: borda em degradê verde → ciano → violeta, fundo
// escuro com brilhos e o número da versão em degradê.
import { useEffect, useRef, useState } from 'react';
import {
  Archive, Bell, CheckCircle2, ChevronLeft, ChevronRight, Filter, FlaskConical, LayoutGrid, ListChecks, Mail,
  PanelLeft, Rocket, ShieldCheck, Sparkles, X,
} from 'lucide-react';
import { NOVIDADES } from '../novidades.js';

// ícone de cada marco de uma versão de destaque (chave `icone` em novidades.js)
const MARCO_ICONES = {
  menu: PanelLeft, sino: Bell, email: Mail, etapas: ListChecks, quadro: Filter, seguranca: ShieldCheck,
  paineis: LayoutGrid, backup: Archive,
};

const dataBR = (iso) => (iso ? iso.split('-').reverse().join('/') : '');

// 'v2.0.0'         → { numero: '2.0', etapa: '',        deTeste: false }
// 'v3.0.0-alpha.2' → { numero: '3.0', etapa: 'alpha 2', deTeste: true }
// A etapa (alpha/beta e o número dela) é o que diferencia as versões de teste
// de um mesmo número, então aparece tão grande quanto ele.
const partes = (v) => {
  const [base, sufixo] = v.versao.replace(/^v/, '').split('-');
  return { numero: base.replace(/\.0$/, ''), etapa: (sufixo || '').replace('.', ' '), deTeste: !!sufixo };
};

// "3.0 alpha 5" / "2.0" — o nome da versão por extenso, pra listas e dicas.
const nomeDaVersao = (v) => { const { numero, etapa } = partes(v); return etapa ? `${numero} ${etapa}` : numero; };

// Uma frase sobre a versão: o `resumo` dela, ou o primeiro item se não tiver.
const resumoDe = (v) => v.resumo || v.secoes?.[0]?.itens?.[0] || v.itens?.[0] || '';

// O que mudou, separado por assunto. Versão sem `secoes` vira um assunto só.
const secoesDe = (v) => (v.secoes?.length ? v.secoes : v.itens?.length ? [{ titulo: 'Novo nesta versão', itens: v.itens }] : []);

// Selo "Versão de teste" (alpha, beta) ou "Versão oficial".
function Selo({ deTeste }) {
  return deTeste ? (
    <span className="flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-400/15 border border-amber-400/30 text-[10px] font-black uppercase tracking-wider text-amber-200">
      <FlaskConical size={11}/> Versão de teste
    </span>
  ) : (
    <span className="flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-400/15 border border-emerald-400/30 text-[10px] font-black uppercase tracking-wider text-emerald-200">
      <Rocket size={11}/> Versão oficial
    </span>
  );
}

// Moldura comum: borda em degradê e brilhos no fundo.
function Moldura({ children, className = '', brilho = 'w-52 h-52' }) {
  return (
    <div className={`rounded-2xl p-px bg-gradient-to-br from-emerald-400 via-cyan-400 to-violet-500 shadow-lg shadow-emerald-500/10 ${className}`}>
      <div className="relative h-full rounded-[15px] bg-slate-900 overflow-hidden">
        <div className={`pointer-events-none absolute -top-20 -right-12 rounded-full bg-emerald-500/20 blur-3xl ${brilho}`}/>
        <div className={`pointer-events-none absolute -bottom-20 -left-12 rounded-full bg-violet-500/20 blur-3xl ${brilho}`}/>
        <div className="relative">{children}</div>
      </div>
    </div>
  );
}

// Número da versão em degradê e, colada nele, a etapa ("alpha 5") num selo
// âmbar bem visível — é ela que muda de uma versão de teste para a outra.
// `grande` = tamanho da tela cheia; senão, o do pop-up e do sininho.
function Numero({ v, grande = false }) {
  const { numero, etapa } = partes(v);
  return (
    <div className="flex items-center gap-2.5 flex-wrap" title={v.versao}>
      <span className={`${grande ? 'text-6xl md:text-7xl' : 'text-4xl'} font-black leading-none bg-gradient-to-r from-emerald-300 via-cyan-300 to-violet-300 bg-clip-text text-transparent`}>{numero}</span>
      {etapa && (
        <span className={`font-black leading-none uppercase tracking-wide text-amber-200 bg-amber-400/15 border border-amber-400/40 ${grande
          ? 'text-3xl md:text-4xl px-3 py-1.5 rounded-xl' : 'text-xl px-2 py-1 rounded-lg'}`}>{etapa}</span>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ sininho

// Cartão curto de uma versão na aba Novidades do sininho: selo, número,
// título e uma frase. Clicar abre a tela cheia nessa versão.
export function ResumoVersao({ v, nova = false, onAbrir }) {
  return (
    <button onClick={onAbrir} className="group block w-full text-left" title="Ver tudo o que mudou nesta versão">
      <Moldura brilho="w-40 h-40" className="transition-transform group-hover:-translate-y-0.5">
        <div className="p-3.5">
          <div className="flex items-center justify-between gap-2">
            <Selo deTeste={partes(v).deTeste}/>
            <span className="flex items-center gap-1.5 text-[10px] text-slate-400">
              {nova && <span className="px-1.5 py-px rounded-full bg-emerald-400 text-slate-950 font-black">NOVA</span>}
              {dataBR(v.data)}
            </span>
          </div>
          <div className="mt-2.5"><Numero v={v}/></div>
          {v.titulo && <p className="mt-1.5 text-sm font-black text-slate-50 leading-snug">{v.titulo}</p>}
          {resumoDe(v) && <p className="mt-1 text-xs text-slate-300 leading-snug line-clamp-2">{resumoDe(v)}</p>}
          <p className="mt-2.5 flex items-center gap-1 text-[11px] font-bold text-emerald-300 group-hover:text-emerald-200">
            Ver tudo o que mudou <ChevronRight size={13} className="transition-transform group-hover:translate-x-0.5"/>
          </p>
        </div>
      </Moldura>
    </button>
  );
}

// ------------------------------------------------------------------ pop-up

// Pop-up de versão nova no canto inferior esquerdo. Entra deslizando um
// instante depois de a tela abrir. "Ver o que mudou" abre a tela cheia; o X
// só fecha o pop-up (a bolinha do sininho continua até a pessoa abrir as
// novidades). `subir` afasta do rodapé no celular, onde a pílula do
// cronômetro fica embaixo.
export function AvisoNovidade({ v, onAbrir, onFechar, subir = false }) {
  const [visivel, setVisivel] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setVisivel(true), 800);
    return () => clearTimeout(t);
  }, []);

  return (
    <div role="status" aria-live="polite"
      className={`fixed left-4 ${subir ? 'bottom-20 sm:bottom-4' : 'bottom-4'} z-[160] w-[320px] max-w-[calc(100vw-2rem)] transition-all duration-500 ease-out ${visivel ? 'opacity-100 translate-y-0' : 'opacity-0 translate-y-4 pointer-events-none'}`}>
      <Moldura brilho="w-36 h-36" className="shadow-2xl shadow-black/50">
        <div className="p-3.5">
          <div className="flex items-start justify-between gap-2">
            <p className="flex items-center gap-1.5 text-[10px] font-black uppercase tracking-wider text-cyan-300">
              <Sparkles size={12}/> Novidade no Kyndo
            </p>
            <button onClick={onFechar} className="-mt-1 -mr-1 p-1 rounded-lg text-slate-500 hover:text-slate-200 hover:bg-white/10" title="Fechar" aria-label="Fechar aviso de novidade">
              <X size={14}/>
            </button>
          </div>
          <div className="mt-2 flex items-center justify-between gap-2">
            <Numero v={v}/>
            <Selo deTeste={partes(v).deTeste}/>
          </div>
          {v.titulo && <p className="mt-1.5 text-sm font-black text-slate-50 leading-snug">{v.titulo}</p>}
          {resumoDe(v) && <p className="mt-1 text-xs text-slate-300 leading-snug line-clamp-2">{resumoDe(v)}</p>}
          <button onClick={onAbrir}
            className="mt-3 w-full flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 hover:from-emerald-400 hover:to-teal-400 text-white text-xs font-bold transition-colors">
            Ver o que mudou <ChevronRight size={14}/>
          </button>
        </div>
      </Moldura>
    </div>
  );
}

// -------------------------------------------------------------- tela cheia

// Tela cheia das novidades: as versões numa lista (à esquerda no computador,
// numa faixa que desliza no celular) e, ao lado, tudo o que mudou na versão
// escolhida — resumo, marcos e o que mudou, separado por assunto. Fecha pelo
// X ou com Esc.
export function NovidadesTela({ versaoInicial, onFechar }) {
  const [sel, setSel] = useState(() => (NOVIDADES.some(v => v.versao === versaoInicial) ? versaoInicial : NOVIDADES[0]?.versao));
  const conteudo = useRef(null);
  const indice = Math.max(0, NOVIDADES.findIndex(v => v.versao === sel));
  const v = NOVIDADES[indice];

  // Esc fecha
  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape') onFechar(); };
    document.addEventListener('keydown', tecla);
    return () => document.removeEventListener('keydown', tecla);
  }, [onFechar]);

  // trocou de versão: volta pro topo do texto
  useEffect(() => { conteudo.current?.scrollTo({ top: 0 }); }, [sel]);

  if (!v) return null;
  const { deTeste } = partes(v);
  const secoes = secoesDe(v);
  const maisNova = NOVIDADES[indice - 1];
  const anterior = NOVIDADES[indice + 1];

  return (
    <div className="fixed inset-0 z-[270] bg-slate-950 flex flex-col" role="dialog" aria-modal="true" aria-label="Novidades do Kyndo">
      {/* cabeçalho */}
      <header className="shrink-0 h-14 flex items-center gap-3 px-4 md:px-6 border-b border-slate-800 bg-slate-900/80">
        <Sparkles size={18} className="text-emerald-400 shrink-0"/>
        <div className="min-w-0 flex-1">
          <h1 className="text-base font-black text-white leading-tight">Novidades do Kyndo</h1>
          <p className="text-[11px] text-slate-400 truncate">Tudo o que mudou em cada versão</p>
        </div>
        <button onClick={onFechar} className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-white/10" title="Fechar (Esc)" aria-label="Fechar novidades">
          <X size={20}/>
        </button>
      </header>

      <div className="flex-1 min-h-0 flex flex-col md:flex-row">
        {/* lista de versões: coluna no computador, faixa deslizante no celular */}
        <nav className="shrink-0 md:w-72 border-b md:border-b-0 md:border-r border-slate-800 bg-slate-900/40 flex md:flex-col gap-1 p-2 overflow-x-auto md:overflow-x-visible md:overflow-y-auto custom-scrollbar">
          {NOVIDADES.map((x, i) => {
            const ativa = x.versao === v.versao;
            return (
              <button key={x.versao} onClick={() => setSel(x.versao)}
                className={`shrink-0 w-56 md:w-full text-left px-3 py-2 rounded-xl border transition-colors ${ativa
                  ? 'bg-emerald-500/10 border-emerald-500/40' : 'border-transparent hover:bg-white/5'}`}>
                <span className="flex items-center gap-2">
                  <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${partes(x).deTeste ? 'bg-amber-300' : 'bg-emerald-400'}`}
                    title={partes(x).deTeste ? 'Versão de teste' : 'Versão oficial'}/>
                  <span className={`text-sm font-black uppercase tracking-wide ${ativa ? 'text-emerald-200' : 'text-slate-200'}`}>{nomeDaVersao(x)}</span>
                  {i === 0 && <span className="px-1.5 py-px rounded-full bg-emerald-400/15 text-emerald-200 text-[9px] font-black uppercase">mais nova</span>}
                  <span className="ml-auto text-[10px] text-slate-500 shrink-0">{dataBR(x.data)}</span>
                </span>
                <span className={`block mt-0.5 pl-3.5 text-[11px] truncate ${ativa ? 'text-slate-100' : 'text-slate-400'}`}>{x.titulo}</span>
              </button>
            );
          })}
        </nav>

        {/* tudo sobre a versão escolhida */}
        <main ref={conteudo} className="flex-1 min-h-0 overflow-y-auto custom-scrollbar">
          <div className="max-w-3xl mx-auto p-4 md:p-8 space-y-6">
            <Moldura brilho="w-72 h-72">
              <div className="p-5 md:p-7">
                <div className="flex items-center justify-between gap-2">
                  <Selo deTeste={deTeste}/>
                  {v.data && <span className="text-xs text-slate-400">{dataBR(v.data)}</span>}
                </div>
                <div className="mt-4"><Numero v={v} grande/></div>
                {v.titulo && <h2 className="mt-3 text-xl md:text-2xl font-black text-slate-50">{v.titulo}</h2>}
                {v.resumo && <p className="mt-2 text-sm text-slate-300 leading-relaxed">{v.resumo}</p>}
                {deTeste && (
                  <p className="mt-3 text-[11px] text-amber-200/80">
                    Versão de teste: pode mudar até a versão oficial. Se algo estranhar, avise quem cuida do Kyndo.
                  </p>
                )}
              </div>
            </Moldura>

            {/* o que a versão inteira trouxe (versões grandes) */}
            {v.marcos?.length > 0 && (
              <section className="space-y-2">
                <h3 className="text-[11px] font-black uppercase tracking-wider text-cyan-300">O que esta versão trouxe</h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                  {v.marcos.map(m => {
                    const Icone = MARCO_ICONES[m.icone] || Sparkles;
                    return (
                      <div key={m.titulo} className="p-3 rounded-xl bg-white/[0.04] border border-white/[0.06]">
                        <p className="flex items-center gap-2 text-sm font-bold text-slate-100"><Icone size={15} className="text-emerald-300 shrink-0"/>{m.titulo}</p>
                        <p className="mt-1 text-xs text-slate-400 leading-snug">{m.texto}</p>
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {/* o que mudou, por assunto */}
            {secoes.map(s => (
              <section key={s.titulo} className="space-y-2.5">
                <h3 className="flex items-center gap-2 text-sm font-black text-white">
                  <span className="w-1 h-4 rounded-full bg-gradient-to-b from-emerald-400 to-violet-500"/>{s.titulo}
                </h3>
                <ul className="space-y-2">
                  {s.itens.map((t, j) => (
                    <li key={j} className="flex gap-2.5 p-3 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-200 leading-relaxed">
                      <CheckCircle2 size={16} className="text-emerald-400 shrink-0 mt-0.5"/>{t}
                    </li>
                  ))}
                </ul>
              </section>
            ))}

            {/* andar entre as versões */}
            <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-800">
              {anterior ? (
                <button onClick={() => setSel(anterior.versao)} className="flex items-center gap-1 text-xs font-bold text-slate-400 hover:text-slate-100">
                  <ChevronLeft size={14}/> {nomeDaVersao(anterior)}
                </button>
              ) : <span/>}
              {maisNova && (
                <button onClick={() => setSel(maisNova.versao)} className="flex items-center gap-1 text-xs font-bold text-slate-400 hover:text-slate-100">
                  {nomeDaVersao(maisNova)} <ChevronRight size={14}/>
                </button>
              )}
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
