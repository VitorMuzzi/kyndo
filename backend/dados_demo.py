"""Monta os bancos de demonstração (pasta dados_demo/) com pessoas, cards,
etapas, tempo registrado e um segundo painel — pra testar telas sem mexer nos
dados de verdade.

    venv\\Scripts\\python dados_demo.py

Depois, suba o backend apontando pra ele (sem e-mails nem agendador):

    set KYNDO_DADOS=dados_demo
    set DATABASE_URL=sqlite:///dados_demo/nao-existe.db
    set SUPERADMIN_PASSWORD=admin
    set SMTP_USER=
    set KYNDO_AGENDADOR=0
    venv\\Scripts\\python -m uvicorn main:app --host 0.0.0.0 --port 8095

Login: admin / admin. As outras pessoas entram com a senha "demo1234".
Rodar de novo apaga e recria a demonstração."""
import os
import random
import shutil
import uuid
from datetime import date, datetime, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
CAMINHO = os.path.join(AQUI, "dados_demo")

# Antes de importar o app: pasta dos bancos, senha do admin e nada de e-mail de verdade.
os.environ["KYNDO_DADOS"] = CAMINHO
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(CAMINHO, 'nao-existe.db')}"  # nada de banco antigo pra converter
os.environ["SUPERADMIN_PASSWORD"] = "admin"
os.environ["SMTP_USER"] = ""
os.environ["SMTP_PASSWORD"] = ""
os.environ["KYNDO_AGENDADOR"] = "0"

# Sempre começa do zero (roda já no import, antes do main criar os bancos).
if os.path.exists(CAMINHO):
    shutil.rmtree(CAMINHO)

from fastapi.testclient import TestClient  # noqa: E402

from database import sessao_principal as SessionLocal  # noqa: E402
from main import app  # noqa: E402
from models import TimeEntryDB, UserDB, UserRoleDB  # noqa: E402

SENHA = "demo1234"
PESSOAS = ["Ana Souza", "Bruno Lima", "Carla Dias", "Diego Rocha"]

hoje = date.today()
# dia(3) = daqui 3 dias, dia(-1) = ontem (AAAA-MM-DD)
dia = lambda n: (hoje + timedelta(days=n)).isoformat()  # noqa: E731


def etapa(texto, concluido=False, subetapas=(), **extra):
    """Monta uma etapa do checklist com ids novos; `extra` = notas/responsavel/prazo.

    Sub-etapa: (texto, concluido) ou (texto, concluido, {notas/responsavel/prazo})."""
    return {"id": f"e-{uuid.uuid4().hex[:8]}", "texto": texto, "concluido": concluido, **extra,
            "subetapas": [{"id": f"s-{uuid.uuid4().hex[:8]}", "texto": s[0], "concluido": s[1], **(s[2] if len(s) > 2 else {})}
                          for s in subetapas]}


# Cards da demo. "periodos" não vai pra API: é quantos registros de tempo
# aleatórios criar no card. Prazos relativos a hoje (atrasado, hoje, futuro).
CARDS = [
    {
        "titulo": "Instalação CFTV — Condomínio Jardins", "status": "col-3", "prioridade": "Alta",
        "prazo": dia(6), "responsaveis": ["Ana Souza", "Bruno Lima", "Carla Dias"],
        "checklist": [
            etapa("Visita técnica e levantamento", True,
                  notas="Síndico: Sr. Paulo (61) 99999-0000. Portaria libera acesso das 8h às 17h."),
            etapa("Projeto e lista de materiais", True, [("Planta com posição das câmeras", True), ("Orçamento aprovado pelo síndico", True)]),
            etapa("Passagem de cabos", False, [
                ("Bloco A", True),
                ("Bloco B", False, {"notas": "Falta liberar o shaft com o zelador — pedir a chave na administração.",
                                    "responsavel": "Bruno Lima", "prazo": dia(-1)}),
                ("Área da piscina e portaria", False, {"prazo": dia(3)}),
            ], notas="Usar cabo CAT6 blindado nos blocos A e B.\nEletroduto aparente só na garagem.",
                responsavel="Bruno Lima", prazo=dia(3)),
            etapa("Instalação e configuração do NVR", responsavel="Carla Dias", prazo=dia(5),
                  notas="NVR de 16 canais, HD de 4 TB. Gravação contínua 15 dias."),
            etapa("Treinamento do porteiro e entrega", responsavel="Ana Souza", prazo=dia(6)),
        ],
        "periodos": 34,
    },
    {
        "titulo": "Manutenção preventiva — alarme Loja Centro", "status": "col-3", "prioridade": "Normal",
        "prazo": dia(2), "responsaveis": ["Diego Rocha", "Ana Souza"],
        "checklist": [
            etapa("Teste dos sensores", True),
            etapa("Troca de baterias da central"),
            etapa("Relatório para o cliente"),
        ],
        "periodos": 12,
    },
    {
        "titulo": "Atualizar firmware dos DVRs", "status": "col-2", "prioridade": "Baixa",
        "prazo": dia(15), "responsaveis": ["Carla Dias"], "checklist": [], "periodos": 5,
    },
    {
        "titulo": "Proposta comercial — Clínica Vida", "status": "col-2", "prioridade": "Urgente",
        "prazo": dia(-1), "responsaveis": ["Bruno Lima"],
        "checklist": [etapa("Levantar necessidades"), etapa("Montar proposta"), etapa("Enviar e acompanhar")],
        "periodos": 0,
    },
    {
        "titulo": "Ideia: app para o cliente abrir chamado", "status": "col-1", "prioridade": "Normal",
        "prazo": "", "responsaveis": [], "checklist": [], "periodos": 0,
    },
    {
        "titulo": "Instalação de cerca elétrica — Residência Moura", "status": "col-4", "prioridade": "Baixa",
        "prazo": dia(-8), "responsaveis": ["Diego Rocha"],
        "checklist": [etapa("Instalar hastes", True), etapa("Instalar central e sirene", True)],
        "periodos": 6,
    },
    {
        "titulo": "Backup semanal do servidor de imagens", "status": "col-2", "prioridade": "Normal",
        "prazo": dia(0), "responsaveis": ["Carla Dias"], "checklist": [], "periodos": 3,
        "recorrente": True, "recorrencia_dias": 7,
    },
    {
        "titulo": "Integração do app de chamados com o Kyndo", "status": "col-3", "prioridade": "Alta",
        "prazo": dia(4), "responsaveis": ["Bruno Lima"], "checklist": [etapa("API de chamados"), etapa("Tela de abertura")],
        "periodos": 8, "github_url": "https://github.com/exemplo/app-chamados/pull/12",
    },
    {
        "titulo": "Trocar câmeras queimadas — Portaria Sul", "status": "col-2", "prioridade": "Urgente",
        "prazo": dia(-3), "responsaveis": ["Diego Rocha", "Ana Souza"], "checklist": [], "periodos": 0,
    },
    {
        "titulo": "Treinamento interno: novo NVR", "status": "col-1", "prioridade": "Baixa",
        "prazo": dia(20), "responsaveis": [], "checklist": [], "periodos": 0,
    },
    {
        "titulo": "Orçamento de interfone — Edifício Aurora", "status": "col-2", "prioridade": "Normal",
        "prazo": "", "responsaveis": ["Ana Souza"], "checklist": [], "periodos": 0,
    },
    {
        "titulo": "Vistoria anual dos extintores", "status": "col-4", "prioridade": "Baixa",
        "prazo": dia(-15), "responsaveis": ["Carla Dias"], "checklist": [], "periodos": 2,
    },
]


def auth(token):
    """Header de autenticação pro TestClient."""
    return {"Authorization": f"Bearer {token}"}


def ids_das_etapas(checklist):
    """ids de todas as etapas e sub-etapas (pra sortear onde cai o tempo)."""
    ids = []
    for item in checklist:
        ids.append(item["id"])
        ids += [s["id"] for s in item["subetapas"]]
    return ids


def main():
    """Cria cargo, pessoas e cards pela própria API (mesmas regras do app) e
    grava os registros de tempo direto no banco."""
    random.seed(42)  # semente fixa: a demo sai sempre igual
    client = TestClient(app, headers={"X-Painel": "principal"})
    admin = client.post("/login", json={"nome": "admin", "senha": "admin"}).json()["token"]
    # Cargo que vê e mexe nas etapas — o cargo padrão de quem é criado não vê.
    tecnico = client.post("/roles", json={
        "nome": "Técnico", "permissoes": {"ver_etapas": True, "concluir_etapas": True, "gerenciar_etapas": True},
    }, headers=auth(admin))
    assert tecnico.status_code == 200, tecnico.text
    for nome in PESSOAS:
        r = client.post("/users", json={"nome": nome, "senha": SENHA, "role_ids": [tecnico.json()["id"]]}, headers=auth(admin))
        assert r.status_code == 200, r.text

    db = SessionLocal()
    usuarios = {u.nome: u for u in db.query(UserDB).all()}
    id_de = {nome: u.id for nome, u in usuarios.items()}  # guardado: a sessão fecha antes do 2º painel
    # Pessoas de demonstração já entram direto (sem a troca da senha temporária).
    for nome in PESSOAS:
        usuarios[nome].senha_temporaria = False
    db.commit()
    # Soma o cargo Técnico aos cargos que cada pessoa já ganhou ao ser criada.
    for nome in PESSOAS:
        atuais = [ur.role_id for ur in db.query(UserRoleDB).filter(UserRoleDB.user_id == usuarios[nome].id).all()]
        r = client.put(f"/users/{usuarios[nome].id}/roles", json={"role_ids": atuais + [tecnico.json()["id"]]},
                       headers=auth(admin))
        assert r.status_code == 200, r.text
    agora = datetime.now().replace(second=0, microsecond=0)
    ids = {}
    for c in CARDS:
        corpo = {k: v for k, v in c.items() if k != "periodos"}
        corpo["autor"] = "admin"
        r = client.post("/cards", json=corpo, headers=auth(admin))
        assert r.status_code == 200, r.text
        card_id = ids[c["titulo"]] = r.json()["id"]

        # Períodos nos últimos 10 dias úteis, de quem é responsável (ou do admin),
        # quase sempre numa etapa, às vezes no card inteiro.
        quem = c["responsaveis"] or ["admin"]
        etapas = ids_das_etapas(c["checklist"])
        for _ in range(c["periodos"]):
            nome = random.choice(quem)
            d = agora - timedelta(days=random.randint(1, 12))
            inicio = d.replace(hour=random.randint(8, 16), minute=random.choice([0, 10, 15, 30, 45]))
            fim = inicio + timedelta(minutes=random.choice([15, 25, 40, 60, 90, 120, 180]))
            item = random.choice(etapas) if etapas and random.random() < 0.8 else None
            db.add(TimeEntryDB(id=f"tempo-{uuid.uuid4().hex[:10]}", card_id=card_id, item_id=item,
                               user_id=usuarios[nome].id, usuario=nome,
                               inicio=inicio.isoformat(), fim=fim.isoformat()))
        if c["periodos"] and etapas:
            # Tempo numa etapa que depois foi apagada do card.
            nome = quem[0]
            inicio = (agora - timedelta(days=13)).replace(hour=9, minute=0)
            db.add(TimeEntryDB(id=f"tempo-{uuid.uuid4().hex[:10]}", card_id=card_id, item_id="e-apagada",
                               user_id=usuarios[nome].id, usuario=nome,
                               inicio=inicio.isoformat(), fim=(inicio + timedelta(minutes=50)).isoformat()))
    # Alguém trabalhando agora, e um card que o admin segue — pros filtros do quadro.
    bruno = usuarios["Bruno Lima"]
    db.add(TimeEntryDB(id=f"tempo-{uuid.uuid4().hex[:10]}", card_id=ids["Integração do app de chamados com o Kyndo"],
                       user_id=bruno.id, usuario=bruno.nome, inicio=(agora - timedelta(minutes=35)).isoformat()))
    db.commit()
    db.close()
    r = client.put(f"/cards/{ids['Instalação CFTV — Condomínio Jardins']}/seguir", json={"seguir": True}, headers=auth(admin))
    assert r.status_code == 200, r.text

    # Segundo painel: a Ana cria um e chama o Bruno (o admin fica de fora).
    ana = client.post("/login", json={"nome": "Ana Souza", "senha": SENHA}).json()["token"]
    painel = client.post("/paineis", json={"nome": "Projetos da Ana", "cor": "#8b5cf6"}, headers=auth(ana)).json()["id"]
    no_painel = {**auth(ana), "X-Painel": painel}
    usuario = next(x["id"] for x in client.get("/roles", headers=no_painel).json() if x["nome"] == "Admin")
    r = client.post("/membros", json={"user_id": id_de["Bruno Lima"], "role_ids": [usuario]}, headers=no_painel)
    assert r.status_code == 200, r.text
    for titulo, resp in [("Planejar a feira de tecnologia", ["Ana Souza"]), ("Orçar estande", ["Bruno Lima"])]:
        r = client.post("/cards", json={"titulo": titulo, "descricao": "", "status": "col-2", "prioridade": "Normal",
                                        "autor": "Ana Souza", "checklist": [], "comentarios": [], "responsaveis": resp},
                        headers=no_painel)
        assert r.status_code == 200, r.text
    print(f"Demonstração criada em {CAMINHO}")
    print(f"Login: admin / admin — pessoas: {', '.join(PESSOAS)} (senha {SENHA})")


if __name__ == "__main__":
    main()
