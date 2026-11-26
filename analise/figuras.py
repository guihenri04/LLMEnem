"""Figuras das análises H1–H3 (analise/saida/fig_*.png)."""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comum  # noqa: E402

CORES = {"llama3-8b": "#c0392b", "gemma3-27b": "#2471a3", "gemma4-31b": "#1e8449"}


def h1() -> None:
    c = pd.read_csv(comum.SAIDA / "h1_casos.csv")
    c = c[(c.TP_LINGUA != 1) & (c.IN_SUSPEITA == 0)]
    e = comum.estudantes(("SG_AREA", "THETA_EAP", "LZ_ESTRELA", "IN_SUSPEITA", "ESTRATO"))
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
        for m, g in c[c.SG_AREA == area].groupby("MODELO"):
            ax.scatter(g.THETA_EAP, g.LZ_ESTRELA, s=14, color=CORES[m], label=comum.NOMES[m], alpha=0.8)
        ax.axhline(comum.CORTE_LZ, color="k", ls="--", lw=0.8)
        ax.set_title(area)
        ax.set_xlabel("θ")
    eixos[0].set_ylabel("lz*")
    eixos[-1].legend(fontsize=8, loc="lower left")
    fig.suptitle("H1 — ajuste da pessoa: modelos (pontos) e estudantes de mesmo θ (faixa)")
    fig.tight_layout()
    fig.savefig(comum.SAIDA / "fig_h1_lz.png", dpi=130)


def h2() -> None:
    g = pd.read_csv(comum.SAIDA / "h2_grupos.csv")
    g = g[g.grupo == "depende de figura"]
    fig, ax = plt.subplots(figsize=(6, 3.5))
    for i, (m, d) in enumerate(g.groupby("modelo")):
        for _, r in d.iterrows():
            lo, hi = eval(r.ic95)
            x = int(r.nivel) + (i - 1) * 0.12
            ax.errorbar(x, r.std_p_dif, yerr=[[r.std_p_dif - lo], [hi - r.std_p_dif]], fmt="o",
                        color=list(CORES.values())[["Llama 3 8B", "Gemma 3 27B", "Gemma 4 31B"].index(m)],
                        label=m if str(r.nivel) == "0" else None)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_xticks([0, 1], ["não depende de figura", "depende de figura"])
    ax.set_ylabel("acerto do modelo − humanos de mesmo θ")
    ax.legend(fontsize=8)
    ax.set_title("H2 — DIF por grupo de questões")
    fig.tight_layout()
    fig.savefig(comum.SAIDA / "fig_h2_figura.png", dpi=130)


def h3() -> None:
    p = pd.read_csv(comum.SAIDA / "h3_por_edicao.csv", index_col=0)
    fig, ax = plt.subplots(figsize=(7, 3.8))
    for m, linha in p.iterrows():
        anos = [int(a) for a in linha.index]
        ax.plot(anos, linha.values, "o-", color=CORES[m], label=comum.NOMES[m])
        corte = comum.CORTE_TREINO[m]
        ax.axvline(corte[0] + (corte[1] - 11) / 12, color=CORES[m], ls=":", lw=1)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_xlabel("edição do ENEM (linha pontilhada: corte de treino do modelo)")
    ax.set_ylabel("resíduo médio (acerto − P do 3PL)")
    ax.legend(fontsize=8)
    ax.set_title("H3 — resíduo por edição")
    fig.tight_layout()
    fig.savefig(comum.SAIDA / "fig_h3_residuo.png", dpi=130)


if __name__ == "__main__":
    h1()
    h2()
    h3()
