"""H3 — contaminação: os modelos acertam mais do que deveriam nas provas
anteriores ao seu corte de treino?

O θ de cada modelo × seed × área é estimado uma vez, com as questões de todas
as edições juntas (os parâmetros do INEP estão numa escala comum entre anos).
O resíduo de cada questão é acerto − P(acerto | θ). Se a prova estava nos dados
de treino, o resíduo deve ser maior nas edições anteriores ao corte.

Estimativa principal: regressão do resíduo (média das 3 seeds) em
"anterior ao corte", com efeito fixo de questão e de modelo × área. O efeito
fixo de questão absorve tudo que é próprio da questão (dificuldade mal
calibrada, texto ambíguo, figura); o efeito vem de a mesma questão ser
anterior ao corte para um modelo e posterior para outro (2023 e 2024 dividem
os modelos). Erros-padrão agrupados por questão.

Verificações: a mesma regressão com o STD P-DIF da H2 (comparação com
humanos de mesmo θ, por edição) e o resíduo médio por modelo e edição.
Linguagens em inglês; sem as duas áreas-edição suspeitas.
Grava analise/saida/h3_residuos.csv, h3_resumo.csv e h3_por_edicao.csv.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comum  # noqa: E402
from comum import escala, tri  # noqa: E402


def itens_area() -> pd.DataFrame:
    """Parâmetros de todos os itens do caderno azul 2018–2025, por área (inglês em LC)."""
    linhas = []
    for (ano, area), cod in comum.cadernos_azuis().items():
        if (ano, area) in escala.SUSPEITAS:
            continue
        p = comum.prova(ano, cod)
        for it, l, a, b, c, v in zip(p.co_item, p.lingua, p.a, p.b, p.c, p.valido):
            if v and l in (-1, 0):
                linhas.append({"NU_ANO": ano, "SG_AREA": area, "CO_ITEM": it, "TP_LINGUA": int(l), "A": a, "B": b, "C": c})
    return pd.DataFrame(linhas)


def residuos() -> pd.DataFrame:
    itens = itens_area()
    resp = comum.respostas_llm()
    d = resp.merge(itens, on=["NU_ANO", "SG_AREA", "CO_ITEM", "TP_LINGUA"])
    saida = []
    for (modelo, seed, area), g in d.groupby(["MODELO", "SEED", "SG_AREA"]):
        prova = tri.Prova(0, "", area, np.zeros(len(g)), np.full(len(g), -1), g.CO_ITEM.values, np.array([""] * len(g)),
                          g.A.values, g.B.values, g.C.values, np.ones(len(g), bool))
        U = g.U.values[None, :].astype(float)
        th = tri.eap(U, prova)[0][0]
        P = tri.prob(np.array([th]), prova.a, prova.b, prova.c)[0]
        saida.append(g.assign(THETA=th, P=P, RESIDUO=g.U.values - P))
    r = pd.concat(saida)
    r = (r.groupby(["MODELO", "NU_ANO", "SG_AREA", "CO_ITEM", "TP_LINGUA"])
          .agg(RESIDUO=("RESIDUO", "mean"), U=("U", "mean"), P=("P", "mean"), THETA=("THETA", "mean")).reset_index())
    r["ANTERIOR"] = [int(comum.anterior_ao_corte(m, a)) for m, a in zip(r.MODELO, r.NU_ANO)]
    r["ITEM"] = r.NU_ANO.astype(str) + "_" + r.CO_ITEM + "_" + r.TP_LINGUA.astype(str)
    return r


def regressao(d: pd.DataFrame, y: str) -> dict:
    m = smf.ols(f"{y} ~ ANTERIOR + C(MODELO):C(SG_AREA) + C(ITEM)", data=d).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(d.ITEM)[0]})
    ic = m.conf_int().loc["ANTERIOR"]
    return {"efeito_anterior_ao_corte": round(float(m.params["ANTERIOR"]), 4),
            "ic95": (round(float(ic[0]), 4), round(float(ic[1]), 4)), "p_valor": round(float(m.pvalues["ANTERIOR"]), 4),
            "observacoes": int(m.nobs), "questoes": d.ITEM.nunique()}


def main() -> None:
    r = residuos()
    r.to_csv(comum.SAIDA / "h3_residuos.csv", index=False)
    linhas = []
    linhas.append({"medida": "resíduo do 3PL (θ comum a todas as edições)", **regressao(r, "RESIDUO")})
    # por modelo (sem efeito fixo de questão, que pede variação entre modelos): só descritivo
    h2 = pd.read_csv(comum.SAIDA / "h2_questoes.csv", dtype={"CO_ITEM": str})
    h2["ANTERIOR"] = [int(comum.anterior_ao_corte(m, a)) for m, a in zip(h2.MODELO, h2.NU_ANO)]
    h2["ITEM"] = h2.NU_ANO.astype(str) + "_" + h2.CO_ITEM + "_" + h2.TP_LINGUA.astype(str)
    linhas.append({"medida": "STD P-DIF contra humanos de mesmo θ (H2)", **regressao(h2, "STD_P_DIF")})
    # sem o Gemma 4 (só 2025 é posterior ao corte dele e ele acerta 97%)
    sem4 = r[r.MODELO != "gemma4-31b"]
    linhas.append({"medida": "resíduo do 3PL, sem o Gemma 4", **regressao(sem4, "RESIDUO")})
    res = pd.DataFrame(linhas)
    res.to_csv(comum.SAIDA / "h3_resumo.csv", index=False)
    pd.set_option("display.width", 250)
    print(res.to_string(index=False))

    por_ano = r.pivot_table(index="MODELO", columns="NU_ANO", values="RESIDUO", aggfunc="mean").round(3)
    por_ano.to_csv(comum.SAIDA / "h3_por_edicao.csv")
    print(por_ano.to_string())
    desc = r.groupby(["MODELO", "ANTERIOR"]).RESIDUO.agg(["mean", "size"]).round(3)
    print(desc.to_string())


if __name__ == "__main__":
    main()
