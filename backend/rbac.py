"""Permissões por cargo (RBAC): a lista de permissões que existem, quais cada
usuário tem, quem é superadmin, quais colunas cada um enxerga e o filtro do
checklist pra quem só pode concluir etapa."""
from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import MembroDB, RoleDB, UserRoleDB
from security import get_current_user

# chave da permissão -> texto que aparece na tela de cargos (e no erro 403)
PERMISSIONS = {
    "gerenciar_usuarios": "Gerenciar usuários",
    "excluir_usuarios": "Excluir usuários",
    "trocar_senha_outros": "Trocar senha de outros usuários",
    "gerenciar_cargos": "Criar, editar e atribuir cargos",
    "ver_log_auditoria": "Ver log de auditoria",
    "gerenciar_colunas": "Criar, editar, arquivar e reordenar colunas",
    "reordenar_cards": "Mover/reordenar cards (drag-and-drop)",
    "criar_card_coluna_privada": "Criar card em qualquer coluna",
    "editar_card": "Editar título/descrição de qualquer card",
    "excluir_card": "Excluir qualquer card",
    "enviar_cards_paineis": "Clonar e transferir cards para outros painéis",
    "editar_prioridade": "Editar prioridade de qualquer card",
    "editar_prazo": "Editar prazo de qualquer card",
    "gerenciar_etapas": "Criar/editar/excluir etapas e sub-etapas",
    "concluir_etapas": "Marcar etapas/sub-etapas como concluídas",
    "ver_etapas": "Ver a aba de Etapas dentro do card",
    "gerenciar_responsaveis": "Gerenciar responsáveis de um card",
    "decidir_sugestoes": "Aceitar/rejeitar sugestões",
    "ver_tempo_equipe": "Ver os registros de tempo (horários) de cada pessoa nos cards",
    "acessar_gestao": "Acessar a tela de Gestão (horas e andamento da equipe)",
    "restaurar_alteracoes": "Recuperar itens excluídos e desfazer alterações (pelo log de auditoria)",
    "configurar_emails": "Configurar os e-mails automáticos (quais são obrigatórios, opcionais ou desligados)",
}


# permissões que vêm só dos cargos (OU entre eles), sem as pessoais
def permissoes_dos_cargos(db: Session, user_id: str) -> set:
    role_ids = [r.role_id for r in db.query(UserRoleDB).filter(UserRoleDB.user_id == user_id).all()]
    if not role_ids:
        return set()
    roles = db.query(RoleDB).filter(RoleDB.id.in_(role_ids)).all()
    perms = set()
    for r in roles:
        perms |= {k for k, v in (r.permissoes or {}).items() if v}
    return perms


# o que vale de verdade: cargos + permissões pessoais por cima (True libera, False bloqueia)
def pode_ver_etapas(perms) -> bool:
    """Quem enxerga as etapas do card. Além de `ver_etapas`, quem conclui ou
    gerencia etapas também vê (a tela mostra a aba pra eles): sem isso,
    quem gerencia receberia a lista vazia e, ao salvar, apagaria as etapas."""
    return bool({"ver_etapas", "concluir_etapas", "gerenciar_etapas"} & set(perms))


def get_user_permissions(db: Session, user_id: str) -> set:
    perms = permissoes_dos_cargos(db, user_id)
    pessoais = db.query(MembroDB.permissoes_pessoais).filter(MembroDB.user_id == user_id).scalar() or {}
    for chave, liberada in pessoais.items():
        if chave not in PERMISSIONS:
            continue
        if liberada is True:
            perms.add(chave)
        elif liberada is False:
            perms.discard(chave)
    return perms


def is_superadmin(db: Session, user) -> bool:
    """Superadmin DO PAINEL: quem tem o cargo protegido daqui (o dono tem).
    Não confundir com a administração do site (security.eh_admin_do_site),
    que não manda em painel nenhum por si só."""
    return db.query(UserRoleDB).join(RoleDB, RoleDB.id == UserRoleDB.role_id).filter(
        UserRoleDB.user_id == user.id, RoleDB.protegido == True,  # noqa: E712
    ).first() is not None


# dependência do FastAPI: barra com 403 quem não tem a permissão `key`
def require_permission(key: str):
    def dependency(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
        if key not in get_user_permissions(db, current_user.id):
            raise HTTPException(status_code=403, detail=f"Sem permissão: {PERMISSIONS.get(key, key)}")
        return current_user
    return dependency


def get_visible_column_ids(db: Session, user_id: str):
    """None = sem restrição (vê toda coluna/card). Um set = só essas colunas.
    Quem tem gerenciar_colunas sempre vê tudo — reordenar/editar o quadro exige
    ver o quadro inteiro, senão o recálculo sequencial de `ordem` no frontend
    (que só cobre as colunas que recebeu) bagunça a ordem das colunas pra
    todo mundo, inclusive quem não tem restrição."""
    if "gerenciar_colunas" in get_user_permissions(db, user_id):
        return None
    role_ids = [r.role_id for r in db.query(UserRoleDB).filter(UserRoleDB.user_id == user_id).all()]
    if not role_ids:
        return set()  # sem cargo = não vê coluna nenhuma (tirar os cargos bloqueia, não libera)
    roles = db.query(RoleDB).filter(RoleDB.id.in_(role_ids)).all()
    visible = set()
    for r in roles:
        if r.colunas_visiveis is None:
            return None  # qualquer cargo sem restrição libera tudo (mesmo OU das permissões)
        visible |= set(r.colunas_visiveis)
    return visible


def filter_checklist_for_permission(old_checklist, new_checklist, can_manage: bool, can_complete: bool):
    """Aplica as permissões de checklist de quem chamou ao payload recebido:
    acesso total -> passa sem mexer; só concluir -> mantém estrutura/ordem do
    banco e só deixa passar concluido/concluidoPor por id (etapa e sub-etapa);
    sem acesso -> volta o checklist inteiro pro que estava gravado."""
    if can_manage:
        return new_checklist
    if not can_complete:
        return old_checklist

    new_by_id = {i.get("id"): i for i in (new_checklist or []) if isinstance(i, dict)}
    result = []
    for old_item in (old_checklist or []):
        item = dict(old_item)
        new_item = new_by_id.get(item.get("id"))
        if new_item:
            item["concluido"] = new_item.get("concluido", item.get("concluido"))
            item["concluidoPor"] = new_item.get("concluidoPor", item.get("concluidoPor"))
            new_subs_by_id = {s.get("id"): s for s in (new_item.get("subetapas") or []) if isinstance(s, dict)}
            merged_subs = []
            for old_sub in (item.get("subetapas") or []):
                sub = dict(old_sub)
                new_sub = new_subs_by_id.get(sub.get("id"))
                if new_sub:
                    sub["concluido"] = new_sub.get("concluido", sub.get("concluido"))
                    sub["concluidoPor"] = new_sub.get("concluidoPor", sub.get("concluidoPor"))
                merged_subs.append(sub)
            item["subetapas"] = merged_subs
        result.append(item)
    return result
