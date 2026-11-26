"""Constantes da escala do ENEM e validação contra a nota oficial.

A nota do INEP é nota = escala·θ_EAP + centro, com θ estimado por EAP (prior
N(0,1)) a partir dos a, b, c publicados. As constantes não são 100 e 500: cada
área tem as suas, estáveis de 2018 a 2025 (estimadas aqui por regressão da nota
oficial no θ recalculado).

Rodar este arquivo refaz a validação: para cada edição e área, recalcula o θ
de uma amostra de participantes do maior caderno e compara com a nota oficial.
Grava tri/validacao_escala.csv.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import duckdb
import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import tri  # noqa: E402

# nota = ESCALA·θ + CENTRO (regressão sobre 2018–2025; erro médio de 0,03 ponto)
ESCALA = {"CN": 113.09, "CH": 112.30, "LC": 108.08, "MT": 129.63}
CENTRO = {"CN": 501.15, "CH": 501.49, "LC": 499.98, "MT": 500.03}

# Áreas-edição em que os parâmetros publicados não reproduzem a nota oficial
# (r ≈ 0,98 e 0,95 em todos os cadernos). Os parâmetros brutos do INEP são
# iguais aos do pacote; o padrão de ajuste sugere parâmetros associados aos
# itens errados. Ver tri/README.md.
SUSPEITAS = {(2018, "CN"), (2019, "MT")}


def nota(theta, area: str):
    return ESCALA[area] * np.asarray(theta) + CENTRO[area]


def theta_da_nota(n, area: str):
    return (np.asarray(n) - CENTRO[area]) / ESCALA[area]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--anos", type=int, nargs="*", default=list(range(2018, 2026)))
    ap.add_argument("--amostra", type=int, default=5000)
    ap.add_argument("--resultados", type=Path, default=tri.RAIZ / "enem_dados" / "resultados")
    args = ap.parse_args()
    con = duckdb.connect()
    linhas = []
    for ano in args.anos:
        fonte = f"read_parquet('{args.resultados}/ano={ano}/*.parquet')"
        for area in ("CN", "CH", "LC", "MT"):
            prova_cod = con.execute(f"""SELECT CO_PROVA_{area}, count(*) n FROM {fonte}
                WHERE NU_NOTA_{area} > 0 GROUP BY 1 ORDER BY n DESC LIMIT 1""").fetchone()[0]
            prova = tri.itens_da_prova(ano, prova_cod, con)
            # a amostra vem depois do filtro (na subconsulta); com USING SAMPLE junto do
            # WHERE, o DuckDB amostra antes de filtrar e devolve bem menos linhas
            r = con.execute(f"""SELECT * FROM (
                SELECT TX_RESPOSTAS_{area}, TP_LINGUA, NU_NOTA_{area} FROM {fonte}
                WHERE CO_PROVA_{area} = '{prova_cod}' AND NU_NOTA_{area} > 0)
                USING SAMPLE reservoir({args.amostra} ROWS) REPEATABLE (1)""").fetchall()
            U = tri.corrigir([x[0] for x in r], [x[1] for x in r], prova)
            th, _ = tri.eap(U, prova)
            oficial = np.array([x[2] for x in r])
            erro = np.abs(oficial - nota(th, area))
            linhas.append({"ano": ano, "area": area, "caderno": prova_cod, "n": len(r),
                           "r": round(float(np.corrcoef(th, oficial)[0, 1]), 5),
                           "erro_medio": round(float(erro.mean()), 2),
                           "erro_p99": round(float(np.quantile(erro, 0.99)), 2),
                           "suspeita": (ano, area) in SUSPEITAS})
            print(linhas[-1], flush=True)
    with open(AQUI / "validacao_escala.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]))
        w.writeheader()
        w.writerows(linhas)


if __name__ == "__main__":
    main()
