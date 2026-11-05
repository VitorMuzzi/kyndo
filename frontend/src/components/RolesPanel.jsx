// Painel de cargos (dentro do Admin): criar/editar cargos, marcar permissões
// e limitar quais colunas o cargo enxerga. Só pra quem gerencia cargos.
import React, { useEffect, useState } from 'react';
import { Shield, Plus, Trash2, Lock } from 'lucide-react';
import { API, authFetch } from '../api.js';
import { hasPermission } from '../constants.jsx';

// permissões agrupadas por assunto na tela
const GRUPOS = [
  { titulo: 'Usuários', chaves: ['gerenciar_usuarios', 'excluir_usuarios', 'trocar_senha_outros', 'gerenciar_cargos', 'ver_log_auditoria', 'restaurar_alteracoes', 'configurar_emails'] },
  { titulo: 'Quadro', chaves: ['gerenciar_colunas', 'reordenar_cards', 'criar_card_coluna_privada'] },
  { titulo: 'Cards', chaves: ['editar_card', 'excluir_card', 'editar_prioridade', 'editar_prazo', 'ver_etapas', 'gerenciar_etapas', 'concluir_etapas', 'gerenciar_responsaveis'] },
  { titulo: 'Sugestões', chaves: ['decidir_sugestoes'] },
  { titulo: 'Tempo e gestão', chaves: ['ver_tempo_equipe', 'acessar_gestao'] },
];
// todas as chaves que já têm grupo
const AGRUPADAS = new Set(GRUPOS.flatMap(g => g.chaves));

export default function RolesPanel({ user, meusCargos = [], souSuperadmin = false }) {
  const [roles, setRoles] = useState([]);
  const [permissoesCatalogo, setPermissoesCatalogo] = useState([]);  // chave + nome de cada permissão
  const [colunasDisponiveis, setColunasDisponiveis] = useState([]);
  const [editando, setEditando] = useState(null);  // cargo aberto ({} = novo, null = fechado)
  // campos do formulário do cargo
  const [nome, setNome] = useState('');
  const [cor, setCor] = useState('#94a3b8');
  const [permissoes, setPermissoes] = useState({});
  const [colunasRestritas, setColunasRestritas] = useState(false);
  const [colunasVisiveis, setColunasVisiveis] = useState([]);
  const [erro, setErro] = useState('');

  // O próprio cargo é só leitura (pra quem não é Superadmin), e permissão
  // que a pessoa não tem não pode ser ligada nem desligada por ela.
  const ehMeu = (role) => !souSuperadmin && meusCargos.includes(role?.id);
  const possoMexer = (chave) => souSuperadmin || hasPermission(user, chave);

  const carregarRoles = () => {
    authFetch(`${API}/roles`).then(r => (r.ok ? r.json() : [])).then(setRoles);
  };

  // carrega cargos, catálogo de permissões e colunas
  useEffect(() => {
    carregarRoles();
    authFetch(`${API}/permissions`).then(r => (r.ok ? r.json() : [])).then(setPermissoesCatalogo);
    authFetch(`${API}/columns`).then(r => (r.ok ? r.json() : [])).then(setColunasDisponiveis);
  }, []);

  const labelDe = (chave) => permissoesCatalogo.find(p => p.key === chave)?.label || chave;
  // Permissão nova no backend que ainda não ganhou grupo aqui aparece em
  // "Outras" — sem isso ela existe mas não tem como ser marcada em cargo nenhum.
  const outras = permissoesCatalogo.map(p => p.key).filter(k => !AGRUPADAS.has(k));
  const grupos = outras.length ? [...GRUPOS, { titulo: 'Outras', chaves: outras }] : GRUPOS;

  // abre o formulário vazio / com um cargo existente
  const iniciarNovo = () => {
    setErro('');
    setEditando({}); setNome(''); setCor('#94a3b8'); setPermissoes({});
    setColunasRestritas(false); setColunasVisiveis([]);
  };
  const iniciarEdicao = (role) => {
    setErro('');
    setEditando(role); setNome(role.nome); setCor(role.cor); setPermissoes(role.permissoes || {});
    setColunasRestritas(role.colunas_visiveis != null); setColunasVisiveis(role.colunas_visiveis || []);
  };

  // cria (POST) ou atualiza (PUT) o cargo
  const salvar = async () => {
    const body = { nome, cor, permissoes, colunas_restritas: colunasRestritas, colunas_visiveis: colunasVisiveis };
    const res = editando?.id
      ? await authFetch(`${API}/roles/${editando.id}`, { method: 'PUT', body: JSON.stringify(body) })
      : await authFetch(`${API}/roles`, { method: 'POST', body: JSON.stringify(body) });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      setErro(data.detail || 'Não foi possível salvar o cargo.');
      return;
    }
    setEditando(null);
    carregarRoles();
  };

  // exclui o cargo depois de confirmar
  const excluir = async (role) => {
    if (!window.confirm(`Excluir o cargo "${role.nome}"?`)) return;
    const res = await authFetch(`${API}/roles/${role.id}`, { method: 'DELETE' });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      alert(data.detail || 'Não foi possível excluir o cargo.');
    }
    carregarRoles();
  };

  return (
    <div>
      <div className="flex justify-between items-center mb-4">
        <h3 className="text-lg font-bold text-slate-100 flex items-center gap-2"><Shield size={20}/> Cargos</h3>
        {!editando && (
          <button onClick={iniciarNovo} className="flex items-center gap-1 px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-bold transition-colors">
            <Plus size={14}/> Novo cargo
          </button>
        )}
      </div>

      {/* formulário do cargo aberto */}
      {editando && (
        <div className="bg-slate-800 border border-slate-700 rounded-xl p-4 space-y-4 mb-4">
          {/* nome e cor */}
          <div className="flex gap-3 items-end">
            <div className="flex-1">
              <label className="block text-xs font-bold text-slate-400 uppercase mb-1">Nome</label>
              <input value={nome} onChange={e => setNome(e.target.value)} disabled={editando.protegido || ehMeu(editando)} className="w-full p-2 bg-slate-900 text-slate-100 border border-slate-700 rounded-lg outline-none focus:border-emerald-500 disabled:bg-slate-800 disabled:text-slate-500" />
            </div>
            <div>
              <label className="block text-xs font-bold text-slate-400 uppercase mb-1">Cor</label>
              <input type="color" value={cor} onChange={e => setCor(e.target.value)} disabled={editando.protegido || ehMeu(editando)} className="w-12 h-9 rounded border border-slate-700 bg-slate-900" />
            </div>
          </div>

          {editando.protegido ? (
            <p className="text-xs text-slate-400 italic">Este cargo é protegido — sempre tem todas as permissões e não pode ser alterado ou excluído.</p>
          ) : (
            <>
              {ehMeu(editando) ? (
                <p className="text-xs text-amber-300/80">Você tem este cargo, então não pode alterá-lo — peça a outra pessoa.</p>
              ) : !souSuperadmin && (
                <p className="text-xs text-slate-500">Permissões que você não tem aparecem bloqueadas: você só repassa o que já tem.</p>
              )}
              {/* checkboxes de permissão por grupo */}
              <div className="space-y-3">
                {grupos.map(g => (
                  <div key={g.titulo}>
                    <p className="text-[10px] font-black text-slate-500 uppercase tracking-widest mb-1">{g.titulo}</p>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1">
                      {g.chaves.map(chave => {
                        const bloqueada = ehMeu(editando) || !possoMexer(chave);
                        return (
                          <label key={chave} className={`flex items-center gap-2 text-sm p-1 ${bloqueada ? 'text-slate-500' : 'text-slate-300'}`}>
                            <input type="checkbox" disabled={bloqueada} checked={!!permissoes[chave]} onChange={e => setPermissoes({ ...permissoes, [chave]: e.target.checked })} />
                            {labelDe(chave)}
                            {!possoMexer(chave) && <Lock size={11} className="text-slate-600 shrink-0"/>}
                          </label>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>

              {/* quais colunas o cargo enxerga */}
              <div>
                <p className="text-[10px] font-black text-slate-500 uppercase tracking-widest mb-1">Colunas visíveis</p>
                {permissoes.gerenciar_colunas ? (
                  <p className="text-xs text-slate-400 italic">Cargos com "Criar, editar, arquivar e reordenar colunas" sempre enxergam o quadro inteiro — a restrição abaixo não se aplica.</p>
                ) : (
                  <>
                    <div className="flex gap-4 mb-2">
                      <label className="flex items-center gap-2 text-sm text-slate-300">
                        <input type="radio" name="colunas-modo" checked={!colunasRestritas} onChange={() => setColunasRestritas(false)} /> Ver todas as colunas
                      </label>
                      <label className="flex items-center gap-2 text-sm text-slate-300">
                        <input type="radio" name="colunas-modo" checked={colunasRestritas} onChange={() => setColunasRestritas(true)} /> Restringir a colunas específicas
                      </label>
                    </div>
                    {colunasRestritas && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1">
                        {colunasDisponiveis.map(c => (
                          <label key={c.id} className="flex items-center gap-2 text-sm text-slate-300 p-1">
                            <input
                              type="checkbox"
                              checked={colunasVisiveis.includes(c.id)}
                              onChange={e => setColunasVisiveis(prev => e.target.checked ? [...prev, c.id] : prev.filter(id => id !== c.id))}
                            />
                            {c.titulo}
                          </label>
                        ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            </>
          )}

          {erro && <p className="text-xs font-bold text-red-400">{erro}</p>}
          <div className="flex gap-2">
            {!editando.protegido && !ehMeu(editando) && <button onClick={salvar} className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-sm font-bold transition-colors">Salvar</button>}
            <button onClick={() => setEditando(null)} className="px-4 py-2 bg-slate-900 border border-slate-700 hover:bg-slate-700 rounded-lg text-sm font-bold text-slate-300 transition-colors">Fechar</button>
          </div>
        </div>
      )}

      {/* lista de cargos */}
      <div className="space-y-2">
        {roles.map(r => (
          <div key={r.id} className="flex justify-between items-center p-3 bg-slate-800 border border-slate-700 rounded-xl shadow-sm">
            <div className="flex items-center gap-2">
              <span className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: r.cor }}/>
              <span className="font-bold text-slate-100">{r.nome}</span>
              {r.protegido && <Lock size={12} className="text-slate-500"/>}
            </div>
            <div className="flex items-center gap-2">
              {ehMeu(r) && <span className="text-[10px] text-slate-500">seu cargo</span>}
              <button onClick={() => iniciarEdicao(r)} className="text-xs font-bold text-emerald-400 hover:underline">{r.protegido || ehMeu(r) ? 'Ver' : 'Editar'}</button>
              {!r.protegido && !ehMeu(r) && (
                <button onClick={() => excluir(r)} className="p-1.5 text-red-400 hover:bg-red-500/10 rounded-lg transition-colors"><Trash2 size={16}/></button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
