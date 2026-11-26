"""H2 — funcionamento diferencial: em que questões os modelos destoam dos humanos?

Para cada modelo × seed × área-edição, toma-se os estudantes de mesmo θ
(|Δθ| < 0,15) e calcula-se, em cada questão, a proporção de acerto deles
(p_humano). A diferença padronizada (STD P-DIF, Dorans e Kulick) da questão é
acerto_do_modelo − p_humano, na média das 3 seeds.

Com só 3 respostas por modelo, o DIF de uma questão isolada é ruidoso; por
isso H2 é testada de duas formas:

1. **Questões com DIF forte**: a questão é sinalizada quando as 3 seeds dão um
   resultado improvável para 3 estudantes de mesmo θ (teste binomial exato,
   bilateral, α = 0,05, com p_humano). Compara-se a proporção sinalizada com a
   esperada se o modelo se comportasse como um estudante de mesmo θ.
2. **DIF por grupo de questões**: média do STD P-DIF por área, dependência de
   figura, fórmula, tabela, tamanho do texto e edição, com IC 95% por
   bootstrap de questões.

Linguagens em inglês; sem as duas áreas-edição suspeitas.
Grava analise/saida/h2_questoes.csv, h2_resumo.csv e h2_grupos.csv.
"""

from __future__ import annotations

import sys
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comum  # noqa: E402
from comum import JANELA_THETA, MIN_VIZINHOS, escala  # noqa: E402

ALFA = 0.05


def binom_pmf(k, n, p):
    return comb(n, k) * p ** k * (1 - p) ** (n - k)


def p_bilateral(k: int, n: int, p: float) -> float:
    """Teste binomial exato bilateral (soma das probabilidades ≤ a observada)."""
    pk = binom_pmf(k, n, p)
    return min(1.0, sum(binom_pmf(i, n, p) for i in range(n + 1) if binom_pmf(i, n, p) <= pk * (1 + 1e-9)))


def rejeicao_nula(n: int, p: float) -> float:
    """Probabilidade de sinalizar sob a nula (o teste é discreto e conservador)."""
    return sum(binom_pmf(k, n, p) for k in range(n + 1) if p_bilateral(k, n, p) <= ALFA)


def dif_por_questao() -> pd.DataFrame:
    llm = comum.respondentes_llm()
    llm = llm[(llm.TP_LINGUA != 1)]
    resp = comum.respostas_llm()
    linhas = []
    for (ano, area), _ in sorted(comum.cadernos_azuis().items()):
        if (ano, area) in escala.SUSPEITAS:
            continue
        est, M, colunas = comum.matriz_estudantes(ano, area)
        alvo = [j for j, (_, l) in enumerate(colunas) if l in (-1, 0)]
        th = est.THETA_EAP.values
        for modelo, g in llm[(llm.NU_ANO == ano) & (llm.SG_AREA == area)].groupby("MODELO"):
            r = resp[(resp.MODELO == modelo) & (resp.NU_ANO == ano)]
            u = r.pivot_table(index=["CO_ITEM", "TP_LINGUA"], columns="SEED", values="U")
            p_h, n_h = [], []
            for s in g.itertuples():
                viz = np.abs(th - s.THETA_EAP) < JANELA_THETA
                p_h.append(np.nanmean(M[viz], 0) if viz.sum() >= MIN_VIZINHOS else np.full(M.shape[1], np.nan))
                n_h.append(int(viz.sum()))
            p_h = np.nanmean(np.array(p_h), 0) if any(n >= MIN_VIZINHOS for n in n_h) else np.full(M.shape[1], np.nan)
            for j in alvo:
                item, lng = colunas[j]
                if (item, lng) not in u.index:
                    continue
                us = u.loc[(item, lng)].values
                linhas.append({"MODELO": modelo, "NU_ANO": ano, "SG_AREA": area, "CO_ITEM": item,
                               "TP_LINGUA": lng, "ACERTOS_SEEDS": int(np.nansum(us)), "N_SEEDS": int(np.sum(~np.isnan(us))),
                               "P_HUMANOS": p_h[j], "N_VIZINHOS_MIN": min(n_h)})
        print(f"{ano} {area}: ok", flush=True)
    d = pd.DataFrame(linhas)
    d = d[d.P_HUMANOS.notna()].copy()
    d["STD_P_DIF"] = d.ACERTOS_SEEDS / d.N_SEEDS - d.P_HUMANOS
    d["P_VALOR"] = [p_bilateral(k, n, min(max(p, 1e-6), 1 - 1e-6)) for k, n, p in zip(d.ACERTOS_SEEDS, d.N_SEEDS, d.P_HUMANOS)]
    d["SINALIZADA"] = (d.P_VALOR <= ALFA).astype(int)
    d["ESPERADO_NULA"] = [rejeicao_nula(n, min(max(p, 1e-6), 1 - 1e-6)) for n, p in zip(d.N_SEEDS, d.P_HUMANOS)]
    d["DIRECAO"] = np.where(d.STD_P_DIF > 0, "modelo acerta mais", "modelo acerta menos")
    q = comum.questoes()[["NU_ANO", "CO_ITEM", "TP_LINGUA", "IN_DEPENDE_FIGURA", "QT_FIGURAS", "TEM_FORMULA",
                          "TEM_TABELA", "TAMANHO", "CO_HABILIDADE", "TP_ORIGEM_TEXTO"]]
    return d.merge(q, on=["NU_ANO", "CO_ITEM", "TP_LINGUA"], how="left")


def ic_media(v: pd.Series, n=2000, semente=3):
    rng = np.random.default_rng(semente)
    v = v.values
    m = [v[rng.integers(0, len(v), len(v))].mean() for _ in range(n)]
    return round(float(np.quantile(m, 0.025)), 3), round(float(np.quantile(m, 0.975)), 3)


def main() -> None:
    d = dif_por_questao()
    d.to_csv(comum.SAIDA / "h2_questoes.csv", index=False)
    resumo = []
    for modelo, g in d.groupby("MODELO"):
        resumo.append({"modelo": comum.NOMES[modelo], "questoes": len(g),
                       "sinalizadas": round(g.SINALIZADA.mean(), 3),
                       "esperado_se_humano": round(g.ESPERADO_NULA.mean(), 3),
                       "sinalizadas_acerta_menos": round(((g.SINALIZADA == 1) & (g.STD_P_DIF < 0)).mean(), 3),
                       "sinalizadas_acerta_mais": round(((g.SINALIZADA == 1) & (g.STD_P_DIF > 0)).mean(), 3),
                       "std_p_dif_medio": round(g.STD_P_DIF.mean(), 3), "ic95": ic_media(g.STD_P_DIF)})
    r = pd.DataFrame(resumo)
    r.to_csv(comum.SAIDA / "h2_resumo.csv", index=False)
    pd.set_option("display.width", 250)
    print(r.to_string(index=False))

    d["TERCO_TAMANHO"] = pd.qcut(d.TAMANHO, 3, labels=["curto", "médio", "longo"]).astype(str)
    grupos = {"área": "SG_AREA", "depende de figura": "IN_DEPENDE_FIGURA", "tem fórmula": "TEM_FORMULA",
              "tem tabela": "TEM_TABELA", "tamanho do texto": "TERCO_TAMANHO", "edição": "NU_ANO"}
    linhas = []
    for nome, col in grupos.items():
        for (modelo, nivel), g in d.groupby(["MODELO", col]):
            linhas.append({"grupo": nome, "nivel": nivel, "modelo": comum.NOMES[modelo], "questoes": len(g),
                           "std_p_dif": round(g.STD_P_DIF.mean(), 3), "ic95": ic_media(g.STD_P_DIF),
                           "sinalizadas": round(g.SINALIZADA.mean(), 3)})
    gr = pd.DataFrame(linhas)
    gr.to_csv(comum.SAIDA / "h2_grupos.csv", index=False)
    print(gr[gr.grupo != "edição"].to_string(index=False))


if __name__ == "__main__":
    main()
