// "Ainda está aí?": com o cronômetro ligado há 4 horas sem confirmação, cobre
// a tela com a pergunta e uma contagem de 60 segundos. "Continuo trabalhando"
// zera as 4h; sem resposta, o servidor desliga o cronômetro (e manda o aviso
// por sininho e e-mail) — a tela só pergunta a ele quando a contagem acaba.
// Os tempos vêm do servidor (pergunta_em_segundos / responder_ate_segundos),
// contados a partir de quando a tela buscou, como o resto do cronômetro.

import { useEffect, useState } from 'react';
import { Hand, Square, TimerOff } from 'lucide-react';
import { buscarCronometroAtual, continuarCronometro, pararCronometro, segundosDesde, useAgora } from '../cronometro.js';

const SEGUNDOS_PARA_RESPONDER = 60;  // o mesmo do servidor; só desenha a barra

// "no card "X"" / "na atividade "Y""
const onde = (c) => (c.atividade_id ? `na atividade "${c.atividade_titulo}"` : `no card "${c.card_titulo || 'sem nome'}"`);

export default function AindaEstaAi({ cronometro, onAtualizar }) {
  const agora = useAgora(!!cronometro);
  const [desligado, setDesligado] = useState(null);  // cronômetro que acabou de ser desligado (pro aviso)
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState('');

  const passou = cronometro ? segundosDesde(cronometro, agora) : 0;
  const perguntando = !!cronometro && passou >= cronometro.pergunta_em_segundos;
  const restante = cronometro ? Math.max(0, Math.ceil(cronometro.responder_ate_segundos - passou)) : 0;
  const acabou = perguntando && restante === 0;

  // A contagem zerou: o servidor é quem desliga, então busca de novo. Se ele
  // ainda deu uns segundos (relógios diferentes), a busca traz o prazo novo e
  // isto roda outra vez quando zerar (recebidoEm muda).
  const recebidoEm = cronometro?.recebidoEm;
  useEffect(() => {
    if (!acabou) return undefined;
    let cancelado = false;
    let tentarDeNovo;
    const conferir = () => buscarCronometroAtual().then(atual => {
      if (cancelado) return;
      if (atual === undefined) { tentarDeNovo = setTimeout(conferir, 5000); return; }  // sem conexão: tenta de novo
      if (!atual || atual.id !== cronometro.id) setDesligado(cronometro);
      onAtualizar(atual);
    });
    conferir();
    return () => { cancelado = true; clearTimeout(tentarDeNovo); };
    // cronometro/onAtualizar de fora de propósito: só reage a uma contagem nova zerando
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [acabou, recebidoEm]);

  // aba em segundo plano: o título chama atenção enquanto pergunta
  useEffect(() => {
    if (!perguntando) return undefined;
    const antes = document.title;
    document.title = '⏰ Ainda está aí? · Kyndo';
    return () => { document.title = antes; };
  }, [perguntando]);

  const continuar = async () => {
    setErro('');
    setEnviando(true);
    try {
      onAtualizar(await continuarCronometro());
    } catch (e) {
      if (e.desligado) { setDesligado(cronometro); onAtualizar(null); } else setErro(e.message);
    } finally {
      setEnviando(false);
    }
  };

  const parar = async () => {
    setErro('');
    setEnviando(true);
    try {
      await pararCronometro();
      onAtualizar(null);
    } catch (e) {
      setErro(e.message);
    } finally {
      setEnviando(false);
    }
  };

  if (desligado && !perguntando) {
    return (
      <div className="fixed inset-0 z-[300] bg-black/70 backdrop-blur-sm flex items-center justify-center p-3">
        <div className="w-full max-w-sm bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl p-6 space-y-4 text-center">
          <span className="mx-auto w-14 h-14 rounded-2xl bg-red-500/15 text-red-400 flex items-center justify-center"><TimerOff size={28}/></span>
          <div>
            <h3 className="text-lg font-black text-slate-100">Seu cronômetro foi desligado</h3>
            <p className="mt-2 text-sm text-slate-400">
              Ninguém respondeu em {SEGUNDOS_PARA_RESPONDER} segundos, então o cronômetro {onde(desligado)} parou.
              O tempo até esse momento ficou registrado.
            </p>
            <p className="mt-2 text-xs text-slate-500">O aviso também fica no sininho e vai por e-mail, se você tiver um cadastrado.</p>
          </div>
          <button onClick={() => setDesligado(null)} className="w-full py-2 rounded-lg bg-slate-700 hover:bg-slate-600 text-white font-bold text-sm">Entendi</button>
        </div>
      </div>
    );
  }

  if (!perguntando) return null;

  return (
    <div className="fixed inset-0 z-[300] bg-black/70 backdrop-blur-sm flex items-center justify-center p-3" role="alertdialog" aria-modal="true" aria-labelledby="ainda-esta-ai">
      <div className="w-full max-w-sm bg-slate-900 border border-amber-500/40 rounded-2xl shadow-2xl p-6 space-y-5 text-center">
        <span className="mx-auto w-14 h-14 rounded-2xl bg-amber-500/15 text-amber-300 flex items-center justify-center"><Hand size={28}/></span>
        <div>
          <h3 id="ainda-esta-ai" className="text-xl font-black text-slate-100">Ainda está aí?</h3>
          <p className="mt-2 text-sm text-slate-400">
            Seu cronômetro está ligado {onde(cronometro)} há 4 horas sem pausa. Se ninguém responder, ele será desligado.
          </p>
        </div>
        {/* contagem regressiva */}
        <div>
          <div className={`font-mono text-5xl font-black tabular-nums ${restante <= 10 ? 'text-red-400' : 'text-amber-300'}`}>{restante}s</div>
          <div className="mt-3 h-2 rounded-full bg-slate-800 overflow-hidden">
            <div className={`h-full rounded-full transition-[width] duration-1000 ease-linear ${restante <= 10 ? 'bg-red-500' : 'bg-amber-400'}`}
              style={{ width: `${Math.min(100, (restante / SEGUNDOS_PARA_RESPONDER) * 100)}%` }}/>
          </div>
        </div>
        {erro && <p className="text-xs font-bold text-red-400">{erro}</p>}
        <div className="space-y-2">
          <button autoFocus onClick={continuar} disabled={enviando || acabou}
            className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-black">
            Continuo trabalhando
          </button>
          <button onClick={parar} disabled={enviando || acabou}
            className="w-full py-2 rounded-xl text-sm font-bold text-slate-300 hover:bg-slate-800 disabled:opacity-50 flex items-center justify-center gap-2">
            <Square size={13} fill="currentColor"/> Parar o cronômetro
          </button>
        </div>
      </div>
    </div>
  );
}
