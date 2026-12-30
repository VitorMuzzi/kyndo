"""Formatos (Pydantic) do corpo das requisições: o que cada endpoint aceita
receber. Os models do banco ficam em models.py."""
import re
from typing import List, Literal, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator

# Tetos de tamanho: sem eles, um usuário logado mandava JSON de centenas de MB
# que ia inteiro pra memória, pro banco e pra cada GET /cards de todo mundo.
TEXTO_CURTO = 300
TEXTO_LONGO = 100_000
# `ordem` (de card e de coluna) é a posição na lista: o front manda o índice.
# Sem teto, um inteiro maior que 2^63 não cabia no SQLite e dava 500.
ORDEM_MAXIMA = 1_000_000


# corpo do POST /login
class LoginRequest(BaseModel):
    nome: str = Field(max_length=254)  # nome de usuário ou e-mail
    senha: str = Field(max_length=200)


# criar usuário
class UserCreate(BaseModel):
    nome: str
    senha: str
    email: Optional[str] = None
    role_ids: List[str] = []  # cargos que a pessoa já nasce tendo — pelo menos um (conferido no router)
    role: str = "user"  # vestigial — só pra não quebrar quem ainda manda; as permissões ignoram


# trocar senha (a própria ou a de outra pessoa)
class PasswordUpdate(BaseModel):
    nova_senha: str
    # Obrigatória ao trocar a própria senha (exceto a temporária do primeiro login).
    senha_atual: Optional[str] = None


# renomear usuário
class UserRename(BaseModel):
    nome: str


# "esqueci a senha" na tela de login
class EsqueciSenha(BaseModel):
    nome: str


# coluna do quadro (criar/editar) — campos explicados em models.ColumnDB
class ColSchema(BaseModel):
    # Mesmo teto do coluna_id no envio de card pra outro painel.
    id: str = Field(max_length=100)
    titulo: str = Field(max_length=TEXTO_CURTO)
    cor: str = Field(max_length=50)  # "#rrggbb" na prática
    ordem: int = Field(ge=0, le=ORDEM_MAXIMA)
    publica: bool = False
    auto_andamento: bool = False
    auto_concluido: bool = False
    arquivado: bool = False


# card inteiro, como o front manda ao criar/salvar
class CardSchema(BaseModel):
    id: Optional[str] = None
    titulo: str = Field(max_length=TEXTO_CURTO)
    descricao: Optional[str] = Field("", max_length=TEXTO_LONGO)
    status: str  # id da coluna
    prioridade: str = Field("Normal", max_length=20)
    autor: str
    prazo: Optional[str] = Field("", max_length=20)
    checklist: List[Dict[str, Any]] = Field([], max_length=500)
    # Seções que agrupam as etapas. Sem o campo (None) = não mexeu: um cliente
    # que não conhece seções não apaga as que existem.
    secoes: Optional[List[Dict[str, Any]]] = Field(None, max_length=100)
    comentarios: List[Dict[str, Any]] = Field([], max_length=5000)
    responsaveis: List[str] = Field([], max_length=100)
    github_url: Optional[str] = Field("", max_length=TEXTO_CURTO)
    ordem: int = Field(0, ge=0, le=ORDEM_MAXIMA)
    recorrente: bool = False
    # Sem limite, um valor <= 0 punha _apply_due_recurrences em loop infinito
    # (o próximo vencimento nunca passava de agora) e travava o GET /cards.
    recorrencia_dias: Optional[int] = Field(None, ge=1, le=3650)


# nova posição de um card ao arrastar
class CardReorderItem(BaseModel):
    id: str
    ordem: int = Field(ge=0, le=ORDEM_MAXIMA)


# juntar um card em outro (destino_id fica, o da URL some)
class CardMergeRequest(BaseModel):
    destino_id: str
    confirmacao: str  # precisa ser "CONFIRMO" — validado no servidor, nunca só na UI


# com quem uma nota/desenho é compartilhado
class ShareEntry(BaseModel):
    user_id: str
    # Só esses dois: com texto livre o dono gravava 'owner' pro convidado, que
    # passava a mexer no compartilhamento de uma nota que não é dele.
    nivel: Literal['ver', 'editar']


# nota pessoal (texto ou canvas)
class UserNoteSchema(BaseModel):
    titulo: str = Field("Nova Nota", max_length=TEXTO_CURTO)
    conteudo: str = Field("", max_length=2_000_000)
    tipo: str = "texto"
    canvas_data: Optional[Dict[str, Any]] = None
    card_id: Optional[str] = None
    publico: bool = False
    compartilhado_com: List[ShareEntry] = []


# desenho livre
class DrawingSchema(BaseModel):
    titulo: str = Field("Novo Desenho", max_length=TEXTO_CURTO)
    data: str = Field("", max_length=15_000_000)  # PNG do canvas em base64
    card_id: Optional[str] = None
    publico: bool = False
    compartilhado_com: List[ShareEntry] = []

    @field_validator("data")
    @classmethod
    def _so_imagem_embutida(cls, v):
        # Vira o src de um <img>: com URL externa, quem abrisse a lista de
        # desenhos mandava IP e horário pro site de outra pessoa.
        if v and not re.match(r"^data:image/(png|jpeg|webp);base64,", v):
            raise ValueError("o desenho precisa ser uma imagem PNG/JPEG/WebP embutida")
        return v


# nova sugestão num card
class SuggestionCreate(BaseModel):
    texto: str = Field(max_length=10_000)
    identificacao: str = Field(max_length=100)  # nome de quem está escrevendo — obrigatório pois a conta pode ser compartilhada
    campo_alvo: Optional[str] = Field(None, max_length=200)
    valor_proposto: Optional[str] = Field(None, max_length=TEXTO_LONGO)


# aceitar ou recusar uma sugestão
class SuggestionDecision(BaseModel):
    status: str  # 'aceita' | 'rejeitada'
    prazo_entrega: Optional[str] = Field(None, max_length=TEXTO_CURTO)  # obrigatório quando status == 'aceita'
    motivo_recusa: Optional[str] = Field(None, max_length=10_000)  # obrigatório quando status == 'rejeitada'; mesmo teto do texto da sugestão


# criar cargo
class RoleCreate(BaseModel):
    nome: str
    cor: str = "#94a3b8"
    permissoes: Dict[str, bool] = {}
    colunas_restritas: bool = False  # False = vê todas as colunas (ignora colunas_visiveis)
    colunas_visiveis: List[str] = []


# editar cargo — campo None = não mexe
class RoleUpdate(BaseModel):
    nome: Optional[str] = None
    cor: Optional[str] = None
    permissoes: Optional[Dict[str, bool]] = None
    # colunas_visiveis não pode usar o "None = não mexe" dos outros campos,
    # porque None é um valor válido ("sem restrição"). colunas_restritas diz o
    # que a pessoa quer: None = deixa como está, True = aplica colunas_visiveis
    # abaixo, False = tira a restrição.
    colunas_restritas: Optional[bool] = None
    colunas_visiveis: Optional[List[str]] = None


# troca todos os cargos de uma pessoa de uma vez
class UserRolesUpdate(BaseModel):
    role_ids: List[str] = []
