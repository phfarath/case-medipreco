"""Extrai o texto literal das cláusulas dos PDFs de contrato para app/contratos/clausulas/*.yaml.

Roda uma vez por versão de contrato (o PDF é a fonte; o YAML é o catálogo que a memória de cálculo cita).
Nada é reescrito: cada cláusula guarda o texto como saiu do PDF, só com espaços normalizados.

    python -m ferramentas.extrair_clausulas
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]
APP = Path(__file__).resolve().parents[1]
PDFS = {
    "CT-AURORA": "aurora-logistica.pdf", "CT-BRAVO": "bravo-tecnologia.pdf", "CT-DELTA": "delta-beneficios.pdf",
    "CT-ESTRELA": "estrela-industria.pdf", "CT-FARO": "faro-servicos.pdf", "CT-CEDRO": "grupo-cedro.pdf",
}
INICIO = re.compile(r"^\s*(\d+\.\d+)\.\s+(.*)$")
TITULO = re.compile(r"^\s*CLÁUSULA\s+(\d+)\.\s+(.*)$")
RUIDO = re.compile(r"^\s*(Documento fictício|Contrato nº|Página \d+)")


def extrair(pdf: Path) -> dict:
    txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True, text=True).stdout
    numero = re.search(r"Contrato nº\s*(\S+)", txt).group(1)
    clausulas: dict[str, dict] = {}
    titulo, atual = None, None
    for linha in txt.splitlines():
        linha = re.sub(r"\s*(Documento fictício.*|Página \d+)$", "", linha)
        if not linha.strip() or RUIDO.match(linha):
            continue
        m = TITULO.match(linha)
        if m:
            titulo, atual = m.group(2).strip(), None
            continue
        m = INICIO.match(linha)
        if m:
            atual = m.group(1)
            clausulas[atual] = {"titulo": titulo, "texto": m.group(2).strip()}
            continue
        if atual:
            clausulas[atual]["texto"] += " " + " ".join(linha.split())
    return {"numero_contrato": numero, "arquivo": pdf.name, "clausulas": clausulas}


def main(destino: Path = APP / "contratos" / "clausulas") -> None:
    destino.mkdir(parents=True, exist_ok=True)
    for cid, arq in PDFS.items():
        d = {"contrato_id": cid, "versao": 1, **extrair(RAIZ / "input" / arq)}
        (destino / f"{cid.lower()}.yaml").write_text(
            yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=110), encoding="utf-8")
        print(cid, d["numero_contrato"], len(d["clausulas"]), "cláusulas", file=sys.stderr)


if __name__ == "__main__":
    main()
