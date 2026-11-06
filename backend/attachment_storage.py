"""Onde os anexos vivem em disco.

Fica fora de routers/ porque routers/attachments.py e lixeira.py (que apaga
o arquivo quando a lixeira expira) precisam disso."""
import os

# Sobrescrevível por env pra os testes redirecionarem uploads pra um temp
# isolado — mesmo mecanismo que o conftest.py usa pra DATABASE_URL.
UPLOAD_DIR = os.getenv("UPLOAD_DIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "uploads"
)
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20MB — dá pra print/PDF sem encher o disco sem querer


def pasta_de_anexos(painel_id=None) -> str:
    """Pasta dos anexos de um painel. O "principal" (que veio do banco antigo)
    continua na pasta de sempre; os outros ficam em uploads/paineis/<id>."""
    from database import PAINEL_PRINCIPAL, id_de_painel_valido
    if not painel_id or painel_id == PAINEL_PRINCIPAL:
        return UPLOAD_DIR
    if not id_de_painel_valido(painel_id):
        raise ValueError("painel inválido")
    return os.path.join(UPLOAD_DIR, "paineis", painel_id)


def caminho_do_anexo(nome_arquivo: str, painel_id=None) -> str:
    """Caminho completo do arquivo no disco (nome_arquivo é o gerado pelo servidor)."""
    return os.path.join(pasta_de_anexos(painel_id), nome_arquivo)
