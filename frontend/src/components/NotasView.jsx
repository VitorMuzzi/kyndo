// Tela de Notas: lista de notas na lateral + editor da nota aberta
// (texto ou mapa mental), com salvamento automático e compartilhamento.
import React, { useState, useEffect, useRef } from 'react';
import { X, Share2 } from 'lucide-react';
import { API, authFetch } from '../api.js';
import TextEditor from './TextEditor.jsx';
import CanvasEditor from './CanvasEditor.jsx';
import ShareControls from './ShareControls.jsx';
import LixeiraPessoal from './LixeiraPessoal.jsx';

// openItemId: nota que deve abrir direto (veio de um "item vinculado" em outro lugar)
export default function NotasView({ user, allUsers, cards, openItemId, onOpenItemHandled }) {
  const [notes, setNotes]           = useState([]);     // todas as notas do usuário
  const [activeId, setActiveId]     = useState(null);   // nota aberta no editor
  const [search, setSearch]         = useState('');     // texto da busca da lateral
  const [loading, setLoading]       = useState(true);
  const [saveStatus, setSaveStatus] = useState('idle'); // 'idle' | 'saving' | 'saved' (selo ao lado do título)
  // Um timer POR nota. Com um timer só, editar a nota B menos de 700ms depois
  // da A cancelava o PUT pendente da A — a edição sumia e a UI dizia "Salvo".
  const saveTimers = useRef({});

  // Carrega as notas e já escolhe a aberta num passo só: se pediram uma nota
  // específica (openItemId, clique num "item vinculado"), abre ela; senão abre
  // a mais recente. Tudo num efeito só pra não ter corrida com um efeito
  // separado de "corrigir a seleção", que podia rodar duas vezes (StrictMode)
  // e voltar pra nota padrão.
  useEffect(() => {
    authFetch(`${API}/notes`)
      .then(r => r.ok ? r.json() : [])
      .then(data => {
        setNotes(data);
        setLoading(false);
        if (openItemId && data.some(n => n.id === openItemId)) {
          setActiveId(openItemId);
          onOpenItemHandled?.();
        } else if (data.length > 0) {
          setActiveId(data[0].id);
        }
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only the mount-time openItemId matters here
  }, []);

  // Se o openItemId mudar com a tela já aberta (ex.: clicou em outra nota
  // vinculada sem sair de Notas), pula pra ela.
  useEffect(() => {
    if (!openItemId || loading) return;
    if (notes.some(n => n.id === openItemId)) {
      setActiveId(openItemId);
      onOpenItemHandled?.();
    }
  }, [openItemId]);

  const activeNote = notes.find(n => n.id === activeId) || null;

  // cria nota nova ('texto' ou 'canvas') e já abre ela
  const createNote = (tipo) => {
    authFetch(`${API}/notes`, {
      method: 'POST',
      body: JSON.stringify({ titulo: 'Nova nota', tipo, conteudo: '', canvas_data: tipo === 'canvas' ? { nodes: [], edges: [] } : null }),
    }).then(r => r.ok ? r.json() : null).then(note => {
      if (!note) return;
      setNotes(prev => [note, ...prev]);
      setActiveId(note.id);
    });
  };

  // atualiza na tela na hora e salva no servidor 700ms depois de parar de mexer
  const updateNote = (changes) => {
    if (!activeId || !activeNote) return;
    const noteId = activeId;  // fixa o alvo: activeId pode mudar antes do timer disparar
    const updated = { ...activeNote, ...changes };
    setNotes(prev => prev.map(n => n.id === noteId ? updated : n));
    setSaveStatus('saving');
    clearTimeout(saveTimers.current[noteId]);
    saveTimers.current[noteId] = setTimeout(() => {
      authFetch(`${API}/notes/${noteId}`, { method: 'PUT', body: JSON.stringify(updated) })
        .then(res => {
          delete saveTimers.current[noteId];
          // servidor recusou (ou caiu a rede, no catch): o selo fica vermelho
          // até a próxima edição dar certo, em vez de mentir "Salvo"
          if (!res.ok) { setSaveStatus('error'); return; }
          setSaveStatus('saved');
          setTimeout(() => setSaveStatus(s => (s === 'saved' ? 'idle' : s)), 2000);
        })
        .catch(() => setSaveStatus('error'));
    }, 700);
  };

  // apaga a nota (vai pra lixeira) e abre a próxima da lista
  const deleteNote = (noteId, e) => {
    e.stopPropagation();
    const remaining = notes.filter(n => n.id !== noteId);
    setNotes(remaining);
    if (activeId === noteId) setActiveId(remaining[0]?.id || null);
    authFetch(`${API}/notes/${noteId}`, { method: 'DELETE' });
  };

  // Nota recuperada da lixeira: recarrega a lista e já abre ela.
  const aoRecuperar = (noteId) => {
    authFetch(`${API}/notes`).then(r => r.ok ? r.json() : null).then(data => {
      if (!data) return;
      setNotes(data);
      if (data.some(n => n.id === noteId)) setActiveId(noteId);
    });
  };

  // busca pelo título ou pelo conteúdo
  const filtered = notes.filter(n =>
    n.titulo?.toLowerCase().includes(search.toLowerCase()) ||
    n.conteudo?.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="absolute inset-0 flex overflow-hidden">
      {/* lateral: busca, lista de notas e botões de criar */}
      <aside className="w-56 shrink-0 flex flex-col bg-black/40 backdrop-blur-sm border-r border-white/10">
        <div className="p-3 border-b border-white/10 shrink-0">
          <p className="text-white/50 font-black text-[10px] uppercase tracking-widest mb-2">Notas · {user.nome}</p>
          <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Buscar..." autoComplete="off"
            className="w-full bg-white/10 hover:bg-white/15 text-white placeholder-white/25 text-xs px-3 py-1.5 rounded-lg outline-none focus:bg-white/20 transition-colors"/>
        </div>
        {/* lista de notas */}
        <div className="flex-1 overflow-y-auto custom-scrollbar py-1 min-h-0">
          {loading ? (
            <p className="text-white/20 text-xs text-center py-6">Carregando...</p>
          ) : filtered.length === 0 ? (
            <p className="text-white/15 text-xs text-center py-6 font-bold">{search ? 'Nenhum resultado' : 'Nenhuma nota'}</p>
          ) : filtered.map(note => (
            <div key={note.id} onClick={() => setActiveId(note.id)}
              className={`px-3 py-2.5 cursor-pointer group flex items-start justify-between gap-1 transition-colors ${activeId === note.id ? 'bg-white/15' : 'hover:bg-white/8'}`}>
              <div className="min-w-0 flex-1">
                <p className={`text-xs font-bold truncate flex items-center gap-1 ${activeId === note.id ? 'text-white' : 'text-white/60'}`}>
                  {note.titulo || 'Sem título'}
                  {note.owner === false && <Share2 size={10} className="text-emerald-300/70 shrink-0" title="Compartilhada com você"/>}
                </p>
                <p className="text-[10px] text-white/22 mt-0.5">{note.tipo === 'canvas' ? '🗺 Mapa' : '📝 Texto'} · {note.criado_em}</p>
              </div>
              {/* só o dono pode apagar */}
              {note.owner !== false && (
                <button onClick={e => deleteNote(note.id, e)} className="opacity-0 group-hover:opacity-100 text-white/25 hover:text-red-400 transition-all shrink-0 p-0.5 mt-0.5"><X size={11}/></button>
              )}
            </div>
          ))}
        </div>
        {/* rodapé: criar nota + lixeira */}
        <div className="p-3 border-t border-white/10 shrink-0 space-y-2">
          <div className="flex gap-2">
            <button onClick={() => createNote('texto')}  className="flex-1 py-1.5 bg-white/10 hover:bg-white/20 text-white text-xs font-bold rounded-lg transition-colors">+ Texto</button>
            <button onClick={() => createNote('canvas')} className="flex-1 py-1.5 bg-white/10 hover:bg-white/20 text-white text-xs font-bold rounded-lg transition-colors">+ Mapa</button>
          </div>
          <LixeiraPessoal tipo="nota" onRecuperado={aoRecuperar}/>
        </div>
      </aside>

      {/* área principal: nota aberta, ou tela vazia se não tem nenhuma */}
      {activeNote ? (
        <div className="flex-1 flex flex-col overflow-hidden min-w-0">
          {/* título editável + selo "Salvando/Salvo" */}
          <div className="shrink-0 flex items-center gap-3 px-5 py-3 border-b border-white/10 bg-black/20">
            <input value={activeNote.titulo || ''} onChange={e => updateNote({ titulo: e.target.value })}
              disabled={activeNote.pode_editar === false}
              className="flex-1 bg-transparent text-white font-black text-lg outline-none placeholder-white/25 min-w-0 disabled:opacity-60" placeholder="Sem título"/>
            <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full transition-all shrink-0 ${saveStatus === 'saving' ? 'bg-yellow-400/20 text-yellow-300' : saveStatus === 'saved' ? 'bg-emerald-400/20 text-emerald-300' : saveStatus === 'error' ? 'bg-red-500/20 text-red-300' : 'opacity-0'}`}>
              {saveStatus === 'saving' ? 'Salvando...' : saveStatus === 'error' ? 'Não salvou ✕' : 'Salvo ✓'}
            </span>
          </div>
          {/* compartilhar com pessoas / vincular a cards */}
          <ShareControls item={activeNote} allUsers={allUsers} allCards={cards} isOwner={activeNote.owner !== false} currentUserId={user.id}
            onChange={changes => updateNote(changes)}/>
          {/* editor certo pro tipo da nota; key força recriar ao trocar de nota */}
          {activeNote.tipo === 'canvas' ? (
            <CanvasEditor key={activeNote.id} noteId={activeNote.id} data={activeNote.canvas_data || { nodes: [], edges: [] }} allNotes={notes} onChange={canvas_data => updateNote({ canvas_data })} onOpenNote={setActiveId} readOnly={activeNote.pode_editar === false}/>
          ) : (
            <TextEditor key={activeNote.id} noteId={activeNote.id} conteudo={activeNote.conteudo || ''} allNotes={notes} onChange={conteudo => updateNote({ conteudo })} onOpenNote={setActiveId} readOnly={activeNote.pode_editar === false}/>
          )}
        </div>
      ) : !loading && (
        <div className="flex-1 flex items-center justify-center">
          <div className="text-center">
            <p className="text-white/18 font-black text-xl mb-4">Nenhuma nota ainda</p>
            <div className="flex gap-3 justify-center">
              <button onClick={() => createNote('texto')}  className="px-5 py-2 bg-white/10 hover:bg-white/20 text-white text-sm font-bold rounded-xl transition-colors">+ Nota de texto</button>
              <button onClick={() => createNote('canvas')} className="px-5 py-2 bg-white/10 hover:bg-white/20 text-white text-sm font-bold rounded-xl transition-colors">+ Mapa mental</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
