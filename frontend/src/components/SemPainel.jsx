// Tela de quem ainda não participa de painel nenhum: explica o que é um
// painel e deixa criar o primeiro (ou esperar alguém adicionar a pessoa).
import React, { useState } from 'react';
import { LayoutGrid, LogOut, Plus } from 'lucide-react';
import { CriarPainel } from './TrilhoPaineis.jsx';

export default function SemPainel({ user, onCriado, onSair }) {
  const [criando, setCriando] = useState(false);
  return (
    <div className="min-h-[100dvh] bg-slate-950 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl p-8 text-center space-y-4">
        <div className="mx-auto w-14 h-14 rounded-2xl bg-emerald-500/15 text-emerald-300 flex items-center justify-center">
          <LayoutGrid size={28}/>
        </div>
        <h2 className="text-2xl font-black text-slate-100">Olá, {user.nome}!</h2>
        <p className="text-sm text-slate-400">
          Você ainda não está em nenhum painel. Um painel é um quadro com cards, colunas e pessoas próprios.
          Crie o seu ou peça para alguém adicionar você a um painel que já existe.
        </p>
        <button onClick={() => setCriando(true)}
          className="w-full flex items-center justify-center gap-2 py-3 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl font-bold">
          <Plus size={18}/> Criar meu primeiro painel
        </button>
        <button onClick={onSair} className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-400 hover:text-slate-200">
          <LogOut size={13}/> Sair
        </button>
      </div>
      {criando && <CriarPainel onFechar={() => setCriando(false)} onCriado={onCriado}/>}
    </div>
  );
}
