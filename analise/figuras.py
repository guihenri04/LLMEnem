"""Figuras das análises H1–H3 (analise/saida/fig_*.png)."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comum  # noqa: E402

CORES = {"llama3-8b": "#c0392b", "gemma3-27b": "#2471a3", "gemma4-31b": "#1e8449",
         "olmo2-32b": "#7d3c98", "llama2-13b": "#ca6f1e"}
ORDEM = ["llama3-8b", "gemma3-27b", "gemma4-31b", "olmo2-32b", "llama2-13b"]


def h1() -> None:
    c = pd.read_csv(comum.SAIDA / "h1_casos.csv")
    c = c[c.MODO == "raciocinio"]
    e = comum.estudantes(("SG_AREA", "THETA_EAP", "LZ_ESTRELA", "IN_SUSPEITA"))
    e = e[e.IN_SUSPEITA == 0]
    fig, eixos = plt.subplots(1, 4, figsize=(16, 4), sharey=True)
    for ax, area in zip(eixos, ["CH", "CN", "LC", "MT"]):
        h = e[e.SG_AREA == area]
        faixas = np.arange(-3, 4.01, 0.25)
        meio = (faixas[:-1] + faixas[1:]) / 2
        q = h.groupby(pd.cut(h.THETA_EAP, faixas), observed=False).LZ_ESTRELA
        lo, med, hi = q.quantile(0.05), q.median(), q.quantile(0.95)
        ok = q.size().values >= 50
        ax.fill_between(meio[ok], lo.values[ok], hi.values[ok], color="0.85", label="estudantes (5%–95%)")
        ax.plot(meio[ok], med.values[ok], color="0.5", lw=1)
        for m in ORDEM:
            g = c[(c.SG_AREA == area) & (c.MODELO == m)]
            if len(g):
                ax.scatter(g.THETA_EAP, g.LZ_ESTRELA, s=7, color=CORES[m], label=comum.NOMES[m], alpha=0.6)
        ax.axhline(comum.CORTE_LZ, color="k", ls="--", lw=0.8)
        ax.set_title(area)
        ax.set_xlabel("θ")
    eixos[0].set_ylabel("lz*")
    eixos[-1].legend(fontsize=7, loc="lower left")
    fig.suptitle("H1 — ajuste da pessoa: modelos (pontos; cada um é seed × edição) e estudantes de mesmo θ (faixa)")
    fig.tight_layout()
    fig.savefig(comum.SAIDA / "fig_h1_lz.png", dpi=130)

    r = pd.read_csv(comum.SAIDA / "h1_resumo.csv")
    r = r[r.modo == "raciocinio"]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    for i, (_, l) in enumerate(r.iterrows()):
        for k, (suf, rot, desl) in enumerate((("todas", "todas as questões", -0.12), ("sem_figura", "sem figura", 0.12))):
            lo, hi = ast.literal_eval(str(l[f"ic95_percentil_{suf}"]))
            v = l[f"percentil_medio_{suf}"]
            ax.errorbar(i + desl, v, yerr=[[v - lo], [hi - v]], fmt="o" if k == 0 else "s",
                        color="0.2" if k == 0 else "0.6", label=rot if i == 0 else None)
    ax.axhline(0.5, color="k", lw=0.8, ls="--")
    ax.set_xticks(range(len(r)), r.modelo)
    ax.set_ylabel("percentil do lz* entre\nestudantes de mesmo θ")
    ax.set_ylim(0, 1)
    ax.legend(fontsize=8)
    ax.set_title("H1a/H1b — 0,5 = igual a um estudante típico")
    fig.tight_layout()
    fig.savefig(comum.SAIDA / "fig_h1_percentil.png", dpi=130)


def h2() -> None:
    g = pd.read_csv(comum.SAIDA / "h2_grupos.csv")
    g = g[g.grupo.str.startswith("IN_DEPENDE_FIGURA") & (g.modo == "raciocinio")]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    modelos = [comum.NOMES[m] for m in ORDEM if comum.NOMES[m] in set(g.modelo)]
    for i, m in enumerate(modelos):
        cor = CORES[[k for k, v in comum.NOMES.items() if v == m][0]]
        for _, r in g[g.modelo == m].iterrows():
            nivel = int(r.grupo.split("=")[1])
            lo, hi = ast.literal_eval(str(r.ic95))
            x = nivel + (i - (len(modelos) - 1) / 2) * 0.1
            v = r.delta_com_pp / 100
            ax.errorbar(x, v, yerr=[[v - lo], [hi - v]], fmt="o", color=cor, label=m if nivel == 0 else None)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_xticks([0, 1], ["não depende de figura", "depende de figura"])
    ax.set_ylabel("acerto do modelo − humanos de mesmo θ")
    ax.legend(fontsize=8)
    ax.set_title("H2a — DIF por dependência de figura")
    fig.tight_layout()
    fig.savefig(comum.SAIDA / "fig_h2_figura.png", dpi=130)


def h3() -> None:
    p = pd.read_csv(comum.SAIDA / "h3_por_edicao.csv", index_col=0)
    fig, eixos = plt.subplots(1, 2, figsize=(13, 3.8))
    ax = eixos[0]
    for m, linha in p.iterrows():
        anos = [int(a) for a in linha.index]
        ax.plot(anos, linha.values, "o-", color=CORES.get(m, "k"), label=comum.NOMES.get(m, m))
        corte = comum.CORTE_TREINO[m]
        ax.axvline(corte[0] + (corte[1] - 11) / 12, color=CORES.get(m, "k"), ls=":", lw=1)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_xlabel("edição (linha pontilhada: corte de treino)")
    ax.set_ylabel("resíduo médio (acerto − P do 3PL)")
    ax.legend(fontsize=7)
    ax.set_title("H3a — resíduo por edição")
    ax = eixos[1]
    arq = comum.SAIDA / "h3_embaralhamento.csv"
    if arq.exists():
        e = pd.read_csv(arq)
        q = e.groupby(["MODELO", "NU_ANO"]).QUEDA.mean().unstack(0)
        for m in q.columns:
            ax.plot(q.index, q[m].values, "o-", color=CORES.get(m, "k"), label=comum.NOMES.get(m, m))
            corte = comum.CORTE_TREINO[m]
            ax.axvline(corte[0] + (corte[1] - 11) / 12, color=CORES.get(m, "k"), ls=":", lw=1)
        ax.axhline(0, color="k", lw=0.8)
        ax.set_xlabel("edição")
        ax.set_ylabel("acerto normal − embaralhado")
        ax.set_title("H3b — queda ao embaralhar as alternativas")
        ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(comum.SAIDA / "fig_h3.png", dpi=130)


if __name__ == "__main__":
    h1()
    h2()
    h3()
