from pathlib import Path

from dotenv import load_dotenv

# Lê o .env da raiz do projeto (sophia/.env). Variáveis já definidas no ambiente têm prioridade.
load_dotenv(Path(__file__).resolve().parents[2] / ".env")
