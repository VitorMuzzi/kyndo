"""Conexão com o banco (SQLite por padrão): engine, fábrica de sessões e a
Base dos models. DATABASE_URL no ambiente troca o banco (testes, demo)."""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Caminho ancorado na pasta deste arquivo, nunca relativo ao cwd.
_DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demandas.db")
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{_DEFAULT_DB_PATH}")

# check_same_thread=False: o FastAPI e o agendador usam a conexão em threads diferentes.
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()  # todas as tabelas de models.py herdam daqui


def get_db():
    """Dependência do FastAPI: abre uma sessão por requisição e fecha no fim."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
