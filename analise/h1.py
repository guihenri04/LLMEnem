"""H1 — ajuste da pessoa: o padrão de acertos dos modelos é atípico para a TRI?

Cada caso é modelo × seed × edição × área (Linguagens com inglês). Para cada
caso compara-se o lz* do modelo com duas referências de mesmo θ:

1. Estudantes reais com |θ − θ_modelo| < 0,15 na mesma área-edição: proporção
   deles com lz* < −1,645 e o lz* médio.
2. Simulação: 2 mil respondentes que seguem exatamente o 3PL no θ do modelo,
   com os mesmos itens (proporção esperada sob o modelo).

O resumo por modelo traz a proporção de casos sinalizados, as proporções
esperadas pelas duas referências, a diferença de lz* em relação aos estudantes
e intervalos de 95% por bootstrap de área-edição (as 3 seeds de uma
área-edição não são independentes). Versões: principal (sem as duas
áreas-edição suspeitas), com elas e com espanhol no lugar de inglês.

Grava analise/saida/h1_casos.csv e h1_resumo.csv.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comum  # noqa: E402
from comum import CORTE_LZ, JANELA_THETA, MIN_VIZINHOS, tri  # noqa: E402


def referencia_simulada(ano, area, theta_map, rng, n=2000) -> float:
    p = comum.prova(ano, comum.cadernos_azuis()[(ano, area)]).selecionar(0)
    P = tri.prob(np.full(n, theta_map), p.a, p.b, p.c)
    U = (rng.random(P.shape) < P).astype(float)
    U[:, ~p.valido] = np.nan
    return float((tri.lz_estrela(U, p)[0] < CORTE_LZ).mean())


def casos() -> pd.DataFrame:
    rng = np.random.default_rng(11)
    llm = comum.respondentes_llm()
    est = comum.estudantes(("NU_ANO", "SG_AREA", "THETA_EAP", "LZ_ESTRELA"))
    grupos = {k: g for k, g in est.groupby(["NU_ANO", "SG_AREA"])}
    linhas = []
    for r in llm.itertuples():
        g = grupos[(r.NU_ANO, r.SG_AREA)]
        viz = g[(g.THETA_EAP - r.THETA_EAP).abs() < JANELA_THETA]
        ok = len(viz) >= MIN_VIZINHOS
        linhas.append({
            "MODELO": r.MODELO, "SEED": r.SEED, "NU_ANO": r.NU_ANO, "SG_AREA": r.SG_AREA,
            "TP_LINGUA": r.TP_LINGUA, "IN_SUSPEITA": r.IN_SUSPEITA,
            "THETA_EAP": r.THETA_EAP, "NOTA": r.NU_NOTA_RECALC, "LZ_ESTRELA": r.LZ_ESTRELA,
            "SINALIZADO": int(r.LZ_ESTRELA < CORTE_LZ),
            "N_VIZINHOS": len(viz),
            "P_HUMANOS": (viz.LZ_ESTRELA < CORTE_LZ).mean() if ok else np.nan,
            "LZ_HUMANOS": viz.LZ_ESTRELA.mean() if ok else np.nan,
            "P_SIMULADA": referencia_simulada(r.NU_ANO, r.SG_AREA, r.THETA_MAP, rng)
            if r.TP_LINGUA != 1 else np.nan,
            "ACIMA_DO_MAXIMO_HUMANO": int(r.THETA_EAP > g.THETA_EAP.max()),
        })
    return pd.DataFrame(linhas)


def resumo(c: pd.DataFrame, versao: str) -> list[dict]:
    out = []
    rng = np.random.default_rng(5)
    for modelo, g in c.groupby("MODELO"):
        cl = g.NU_ANO.astype(str) + g.SG_AREA
        com = g[g.P_HUMANOS.notna()]
        clc = com.NU_ANO.astype(str) + com.SG_AREA
        # p-valor: sob a referência humana, o número de sinalizados é soma de Bernoullis(p_i)
        sim = (rng.random((20000, len(com))) < com.P_HUMANOS.values[None, :]).sum(1)
        p_valor = float((sim >= com.SINALIZADO.sum()).mean())
        dif = com.LZ_ESTRELA - com.LZ_HUMANOS
        out.append({
            "versao": versao, "modelo": comum.NOMES[modelo], "casos": len(g),
            "sinalizados": round(g.SINALIZADO.mean(), 3),
            "ic95_sinalizados": [round(x, 3) for x in comum.bootstrap_cluster(g.SINALIZADO, cl)],
            "esperado_simulacao": round(g.P_SIMULADA.mean(), 3),
            "casos_com_humanos": len(com),
            "sinalizados_nesses_casos": round(com.SINALIZADO.mean(), 3),
            "esperado_humanos": round(com.P_HUMANOS.mean(), 3),
            "p_valor_vs_humanos": p_valor,
            "lz_modelo_menos_humanos": round(dif.mean(), 2),
            "ic95_diferenca_lz": [round(x, 2) for x in comum.bootstrap_cluster(dif, clc)],
            "acima_do_maximo_humano": int(g.ACIMA_DO_MAXIMO_HUMANO.sum()),
        })
    return out


def main() -> None:
    c = casos()
    c.to_csv(comum.SAIDA / "h1_casos.csv", index=False)
    ingles = c[c.TP_LINGUA != 1]
    linhas = (resumo(ingles[ingles.IN_SUSPEITA == 0], "principal")
              + resumo(ingles, "com áreas-edição suspeitas")
              + resumo(c[(c.TP_LINGUA != 0) & (c.IN_SUSPEITA == 0)].assign(
                  P_SIMULADA=lambda d: d.P_SIMULADA), "Linguagens em espanhol"))
    r = pd.DataFrame(linhas)
    r.to_csv(comum.SAIDA / "h1_resumo.csv", index=False)
    pd.set_option("display.width", 250)
    print(r.to_string(index=False))
    por_area = ingles[ingles.IN_SUSPEITA == 0].pivot_table(index="MODELO", columns="SG_AREA",
                                                           values=["SINALIZADO", "P_HUMANOS"], aggfunc="mean")
    print(por_area.round(2).to_string())
    por_area.round(3).to_csv(comum.SAIDA / "h1_por_area.csv")


if __name__ == "__main__":
    main()
