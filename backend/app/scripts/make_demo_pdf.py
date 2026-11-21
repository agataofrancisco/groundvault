"""Gera o PDF de demonstração com texto extraível (reproduzível, sem dependências extra).

Uso (a partir da raiz do projecto):
    .venv/Scripts/python backend/app/scripts/make_demo_pdf.py

Usa a mesma fábrica de PDFs dos testes (`backend/tests/pdf_factory.py`). Executar duas vezes
dá o mesmo ficheiro byte a byte.

Texto em ASCII de propósito: com a fábrica de testes (Helvetica WinAnsi) o pypdf 7.1.1 devolve
substitutos (U+FFFD) para letras acentuadas. Isto é uma limitação do PDF de teste, não da ingestão.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend" / "tests"))

from pdf_factory import make_text_pdf  # noqa: E402

OUTPUT = ROOT / "data" / "demo" / "documentos" / "relatorio-auditoria-interna-2025.pdf"

PAGES: list[list[str]] = [
    [
        "Relatorio de Auditoria Interna 2025",
        "1. Ambito da auditoria",
        "Foram analisados 48 processos de cliente entre janeiro e setembro.",
        "A auditoria cobriu a classificacao de risco e a conservacao de documentos.",
        "2. Resultados principais",
    ],
    [
        "Foram encontradas 3 nao conformidades na classificacao de risco.",
        "Nao foram encontradas falhas no canal de denuncia.",
        "3. Recomendacoes",
        "Rever a classificacao de risco de clientes com mais de 2 empresas associadas.",
    ],
]


def main() -> None:
    OUTPUT.write_bytes(make_text_pdf(PAGES))
    print(f"Escrito {OUTPUT} ({OUTPUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
