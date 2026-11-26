"""H2 — funcionamento diferencial: em que questões os modelos destoam dos humanos?

Para cada modelo × área-edição e cada seed do modo principal ("raciocinio"),
toma-se os estudantes de mesmo θ (|Δθ| < 0,15) e calcula-se a proporção de
acerto deles em cada questão; p_humano é a média dessas proporções nas seeds.
O modelo acerta k de n seeds. DIF da questão: Δ = k/n − p_humano (STD P-DIF).

Conforme o pré-registro:
- H2a: regressão logística binomial (k de n) com offset logit(p_humano) e
  indicador "depende de figura", por modelo; erros-padrão robustos; unilateral
  (figura < 0). Também a diferença de Δ médio entre os grupos, em p.p.
- H2b: questões com DIF C (|Δ| ≥ 0,10 e significativo com FDR de 5%,
  Benjamini–Hochberg, teste binomial exato por questão) e B (0,05 ≤ |Δ| < 0,10).
- H2c: o efeito de figura nas edições com descrição oficial do INEP
  (2022–2024) contra as com descrição escrita por modelo (2018–2021, 2025).
- Grupos secundários (fórmula, tabela, tamanho do texto) com correção de Holm.

Também o modo "raciocinio_imagem" (Gemma 3 e 4 vendo a figura em vez da
descrição), para separar modalidade de construto. Linguagens em inglês; sem
as duas áreas-edição suspeitas. Grava
analise/saida/h2_questoes.csv, h2_resumo.csv e h2_grupos.csv.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import binomtest
from statsmodels.stats.multitest import multipletests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comum  # noqa: E402
from comum import JANELA_THETA, MIN_VIZINHOS, escala  # noqa: E402

MODOS = ("raciocinio", "raciocinio_imagem")   # imagem: Gemma 3 e 4 vendo a figura
ANOS_LEDOR = {2022, 2023, 2024}


def dif_por_questao() -> pd.DataFrame:
    llm = comum.respondentes_llm()
    llm = llm[(llm.TP_LINGUA != 1) & (llm.MODO.isin(MODOS))]
    resp = comum.respostas_llm()
    resp = resp[resp.MODO.isin(MODOS)]
    linhas = []
    for (ano, area), _ in sorted(comum.cadernos_azuis().items()):
        if (ano, area) in escala.SUSPEITAS:
            continue
        est, M, colunas = comum.matriz_estudantes(ano, area)
        th = est.THETA_EAP.values
        alvo = [j for j, (_, l) in enumerate(colunas) if l in (-1, 0)]
        for (modelo, modo), g in llm[(llm.NU_ANO == ano) & (llm.SG_AREA == area)].groupby(["MODELO", "MODO"]):
            r = resp[(resp.MODELO == modelo) & (resp.MODO == modo) & (resp.NU_ANO == ano)]
            k = r.groupby(["CO_ITEM", "TP_LINGUA"]).U.agg(["sum", "count"])
            ps = []
            for s in g.itertuples():
                viz = np.abs(th - s.THETA_EAP) < JANELA_THETA
                if viz.sum() >= MIN_VIZINHOS:
                    ps.append(np.nanmean(M[viz], 0))
            if not ps:
                continue
            p_h = np.nanmean(np.array(ps), 0)
            for j in alvo:
                chave = colunas[j]
                if chave not in k.index or np.isnan(p_h[j]):
                    continue
                linhas.append({"MODELO": modelo, "MODO": modo, "NU_ANO": ano, "SG_AREA": area, "CO_ITEM": chave[0],
                               "TP_LINGUA": chave[1], "K": int(k.loc[chave, "sum"]), "N": int(k.loc[chave, "count"]),
                               "P_HUMANOS": float(p_h[j]), "SEEDS_COM_VIZINHOS": len(ps)})
        print(f"{ano} {area}: ok", flush=True)
    d = pd.DataFrame(linhas)
    d["P_MODELO"] = d.K / d.N
    d["DELTA"] = d.P_MODELO - d.P_HUMANOS
    p = d.P_HUMANOS.clip(1e-4, 1 - 1e-4)
    d["P_VALOR"] = [binomtest(int(k), int(n), float(pp)).pvalue for k, n, pp in zip(d.K, d.N, p)]
    d["P_FDR"] = np.nan
    for m, idx in d.groupby(["MODELO", "MODO"]).groups.items():
        d.loc[idx, "P_FDR"] = multipletests(d.loc[idx, "P_VALOR"], method="fdr_bh")[1]
    sig = d.P_FDR <= 0.05
    d["CATEGORIA"] = np.where(sig & (d.DELTA.abs() >= 0.10), "C",
                              np.where(sig & (d.DELTA.abs() >= 0.05), "B", "A"))
    q = comum.questoes()[["NU_ANO", "CO_ITEM", "TP_LINGUA", "IN_DEPENDE_FIGURA", "QT_FIGURAS", "TEM_FORMULA",
                          "TEM_TABELA", "TAMANHO", "CO_HABILIDADE", "TP_ORIGEM_TEXTO"]]
    d = d.merge(q, on=["NU_ANO", "CO_ITEM", "TP_LINGUA"], how="left")
    d["DESCRICAO_OFICIAL"] = d.NU_ANO.isin(ANOS_LEDOR).astype(int)
    terco = d.groupby(["MODELO", "MODO"]).TAMANHO.transform(lambda s: pd.qcut(s, 3, labels=False))
    d["TEXTO_LONGO"] = (terco == 2).astype(int)
    d["TEXTO_CURTO"] = (terco == 0).astype(int)
    return d


def glm(d: pd.DataFrame, termos: list[str]) -> sm.regression.linear_model.RegressionResultsWrapper:
    X = sm.add_constant(d[termos].astype(float))
    off = np.log(d.P_HUMANOS.clip(1e-3, 1 - 1e-3) / (1 - d.P_HUMANOS.clip(1e-3, 1 - 1e-3)))
    y = np.column_stack([d.K, d.N - d.K])
    return sm.GLM(y, X, family=sm.families.Binomial(), offset=off).fit(cov_type="HC0")


def ic_media(v: pd.Series, n=2000, semente=3):
    rng = np.random.default_rng(semente)
    v = v.values
    m = [v[rng.integers(0, len(v), len(v))].mean() for _ in range(n)]
    return round(float(np.quantile(m, 0.025)), 3), round(float(np.quantile(m, 0.975)), 3)


def main() -> None:
    d = dif_por_questao()
    d.to_csv(comum.SAIDA / "h2_questoes.csv", index=False)
    resumo, grupos = [], []
    for (modelo, modo), g in d.groupby(["MODELO", "MODO"]):
        nome = comum.NOMES.get(modelo, modelo)
        f = glm(g, ["IN_DEPENDE_FIGURA"])
        b, se = f.params["IN_DEPENDE_FIGURA"], f.bse["IN_DEPENDE_FIGURA"]
        dif_pp = g[g.IN_DEPENDE_FIGURA == 1].DELTA.mean() - g[g.IN_DEPENDE_FIGURA == 0].DELTA.mean()
        g2 = g.assign(FIG_X_OFICIAL=g.IN_DEPENDE_FIGURA * g.DESCRICAO_OFICIAL)
        fc = glm(g2, ["IN_DEPENDE_FIGURA", "DESCRICAO_OFICIAL", "FIG_X_OFICIAL"])
        resumo.append({
            "modelo": nome, "modo": modo, "questoes": len(g), "seeds": int(g.N.median()),
            "dif_C": round((g.CATEGORIA == "C").mean(), 3), "dif_B": round((g.CATEGORIA == "B").mean(), 3),
            "dif_C_acerta_menos": round(((g.CATEGORIA == "C") & (g.DELTA < 0)).mean(), 3),
            "dif_C_acerta_mais": round(((g.CATEGORIA == "C") & (g.DELTA > 0)).mean(), 3),
            "H2a_log_odds_figura": round(b, 3), "H2a_ep": round(se, 3),
            "H2a_p_unilateral": float(f.pvalues["IN_DEPENDE_FIGURA"] / 2 if b < 0 else 1 - f.pvalues["IN_DEPENDE_FIGURA"] / 2),
            "H2a_diferenca_pp": round(100 * dif_pp, 1),
            "H2c_figura_descricao_modelo": round(fc.params["IN_DEPENDE_FIGURA"], 3),
            "H2c_interacao_oficial": round(fc.params["FIG_X_OFICIAL"], 3),
            "H2c_p_interacao": round(float(fc.pvalues["FIG_X_OFICIAL"]), 4),
            "delta_figura_descricao_modelo_pp": round(100 * g[(g.IN_DEPENDE_FIGURA == 1) & (g.DESCRICAO_OFICIAL == 0)].DELTA.mean(), 1),
            "delta_figura_descricao_oficial_pp": round(100 * g[(g.IN_DEPENDE_FIGURA == 1) & (g.DESCRICAO_OFICIAL == 1)].DELTA.mean(), 1),
        })
        # grupos secundários: um modelo por indicador, Holm entre eles
        sec = ["TEM_FORMULA", "TEM_TABELA", "TEXTO_LONGO", "TEXTO_CURTO"]
        ps, linhas = [], []
        for v in sec:
            fs = glm(g, [v])
            ps.append(fs.pvalues[v])
            linhas.append({"modelo": nome, "modo": modo, "grupo": v, "log_odds": round(fs.params[v], 3), "ep": round(fs.bse[v], 3),
                           "delta_com_pp": round(100 * g[g[v] == 1].DELTA.mean(), 1),
                           "delta_sem_pp": round(100 * g[g[v] == 0].DELTA.mean(), 1)})
        holm = multipletests(ps, method="holm")[1]
        for l, ph in zip(linhas, holm):
            l["p_holm"] = round(float(ph), 4)
        grupos += linhas
        for nivel, h in g.groupby("IN_DEPENDE_FIGURA"):
            grupos.append({"modelo": nome, "modo": modo, "grupo": f"IN_DEPENDE_FIGURA={nivel}",
                           "delta_com_pp": round(100 * h.DELTA.mean(), 1), "ic95": ic_media(h.DELTA)})
    r = pd.DataFrame(resumo)
    r.to_csv(comum.SAIDA / "h2_resumo.csv", index=False)
    gr = pd.DataFrame(grupos)
    gr.to_csv(comum.SAIDA / "h2_grupos.csv", index=False)
    pd.set_option("display.width", 300)
    pd.set_option("display.max_columns", 40)
    print(r.to_string(index=False))
    print(gr.to_string(index=False))


if __name__ == "__main__":
    main()
