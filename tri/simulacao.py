"""Confere, por simulação, a distribuição nula do lz* com os itens do ENEM.

Para um caderno real, gera respondentes que seguem exatamente o modelo 3PL com
os parâmetros publicados, em vários níveis de θ, e calcula o lz* de cada um.
Se a estatística está calibrada, a média é ≈ 0, o desvio ≈ 1 e cerca de 5% dos
respondentes ficam abaixo de −1,645. O resultado (proporção sinalizada por
faixa de θ) é o ponto de comparação de H1, além da referência humana.

Grava tri/simulacao_lz.csv.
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

CORTE = -1.645


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cadernos", nargs="*", default=["2023:1211", "2023:1221", "2023:1191", "2023:1201"],
                    help="ano:CO_PROVA (padrão: os quatro cadernos azuis de 2023)")
    ap.add_argument("--thetas", type=float, nargs="*", default=[-2, -1, 0, 1, 2, 3])
    ap.add_argument("--n", type=int, default=4000)
    args = ap.parse_args()
    rng = np.random.default_rng(20261126)
    con = duckdb.connect()
    linhas = []
    for cad in args.cadernos:
        ano, cod = cad.split(":")
        prova = tri.itens_da_prova(int(ano), cod, con).selecionar(0)
        ok = prova.valido
        for th in args.thetas:
            P = tri.prob(np.full(args.n, th), prova.a, prova.b, prova.c)
            U = (rng.random(P.shape) < P).astype(float)
            U[:, ~ok] = np.nan
            lzs, th_map = tri.lz_estrela(U, prova)
            th_eap, _ = tri.eap(U, prova)
            lz_eap = tri.lz(U, th_eap, prova)
            linha = {"ano": ano, "caderno": cod, "area": prova.area, "theta": th, "n": args.n,
                     "lzstar_media": round(float(lzs.mean()), 3), "lzstar_dp": round(float(lzs.std()), 3),
                     "lzstar_abaixo_corte": round(float((lzs < CORTE).mean()), 4),
                     "lz_eap_abaixo_corte": round(float((lz_eap < CORTE).mean()), 4)}
            linhas.append(linha)
            print(linha, flush=True)
    with open(AQUI / "simulacao_lz.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]))
        w.writeheader()
        w.writerows(linhas)


if __name__ == "__main__":
    main()
