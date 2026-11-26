"""H3 — contaminação: os modelos se saem melhor nas provas que podem ter visto?

Conforme o pré-registro (Linguagens em inglês, sem as duas áreas-edição
suspeitas; "anterior" = prova de novembro anterior ao corte de treino):

- H3a: resíduo do 3PL (acerto − P, com um θ por modelo × seed × área para todas
  as edições), média das seeds do modo principal; regressão em "anterior", com
  efeito fixo de questão e de modelo × área; erros-padrão agrupados por questão.
- H3b: queda de acerto ao embaralhar as alternativas (acerto nas seeds com versão embaralhada — 0–2, ou 0–14 no Llama 2 — do
  modo normal − acerto nas mesmas seeds embaralhadas), mesma regressão.
- H3c: memorização nos modelos base (palavras iguais em sequência e ROUGE-L ao
  completar o enunciado), mesma regressão.
- H3d: no OLMo 2, resíduo e queda ao embaralhar contra "o texto da questão está
  nos dados de treino" (busca exata no infini-gram).
Hipóteses unilaterais (efeito > 0). Grava analise/saida/h3_*.csv.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comum  # noqa: E402
from comum import escala, tri  # noqa: E402

BASE = {"llama3-8b-base": "llama3-8b", "gemma3-27b-base": "gemma3-27b", "gemma4-31b-base": "gemma4-31b",
        "olmo2-32b-base": "olmo2-32b"}


def itens_area() -> pd.DataFrame:
    linhas = []
    for (ano, area), cod in comum.cadernos_azuis().items():
        if (ano, area) in escala.SUSPEITAS:
            continue
        p = comum.prova(ano, cod)
        for it, l, a, b, c, v in zip(p.co_item, p.lingua, p.a, p.b, p.c, p.valido):
            if v and l in (-1, 0):
                linhas.append({"NU_ANO": ano, "SG_AREA": area, "CO_ITEM": it, "TP_LINGUA": int(l), "A": a, "B": b, "C": c})
    return pd.DataFrame(linhas)


def residuos(modo: str = "raciocinio") -> pd.DataFrame:
    itens = itens_area()
    resp = comum.respostas_llm()
    resp = resp[(resp.MODO == modo) & (resp.TX_FIM != "prompt_longo")]
    d = resp.merge(itens, on=["NU_ANO", "SG_AREA", "CO_ITEM", "TP_LINGUA"])
    saida = []
    for (modelo, seed, area), g in d.groupby(["MODELO", "SEED", "SG_AREA"]):
        prova = tri.Prova(0, "", area, np.zeros(len(g)), np.full(len(g), -1), g.CO_ITEM.values,
                          np.array([""] * len(g)), g.A.values, g.B.values, g.C.values, np.ones(len(g), bool))
        th = tri.eap(g.U.values[None, :].astype(float), prova)[0][0]
        P = tri.prob(np.array([th]), prova.a, prova.b, prova.c)[0]
        saida.append(g.assign(THETA=th, P=P, RESIDUO=g.U.values - P))
    r = pd.concat(saida)
    r = (r.groupby(["MODELO", "NU_ANO", "SG_AREA", "CO_ITEM", "TP_LINGUA"])
          .agg(RESIDUO=("RESIDUO", "mean"), U=("U", "mean"), P=("P", "mean"), SEEDS=("SEED", "nunique"))
          .reset_index())
    return marcar(r)


def marcar(r: pd.DataFrame, coluna_modelo: str = "MODELO") -> pd.DataFrame:
    r["ANTERIOR"] = [int(comum.anterior_ao_corte(m, a)) for m, a in zip(r[coluna_modelo], r.NU_ANO)]
    r["ITEM"] = r.NU_ANO.astype(str) + "_" + r.CO_ITEM.astype(str) + "_" + r.TP_LINGUA.astype(str)
    return r


def regressao(d: pd.DataFrame, y: str, x: str = "ANTERIOR", efeitos: str = "C(MODELO):C(SG_AREA) + C(ITEM)") -> dict:
    """MQO com efeitos fixos e erro-padrão agrupado por questão.

    O efeito fixo de questão é absorvido por subtração da média dentro da questão
    (Frisch–Waugh–Lovell); os demais efeitos entram como variáveis indicadoras.
    Com o cluster aninhado no efeito fixo, não é preciso corrigir os graus de
    liberdade pelo efeito absorvido. Sem C(ITEM) nos efeitos, é MQO comum."""
    d = d.dropna(subset=[y, x]).copy()
    if "C(ITEM)" in efeitos:
        outros = [t.strip() for t in efeitos.split("+") if t.strip() != "C(ITEM)"]
        # um modelo de referência sai das indicadoras: a área já está no efeito fixo de questão
        ref = sorted(d.MODELO.unique())[0]
        if "C(MODELO):C(SG_AREA)" in outros:
            X = pd.get_dummies(d.MODELO.astype(str) + "|" + d.SG_AREA.astype(str), prefix="MA", dtype=float)
            X = X[[c for c in X.columns if not c.startswith(f"MA_{ref}|")]]
        else:
            X = pd.get_dummies(d.MODELO.astype(str), prefix="M", dtype=float)
            X = X[[c for c in X.columns if c != f"M_{ref}"]]
        X.insert(0, x, d[x].astype(float).values)
        X["_y"] = d[y].astype(float).values
        X = X - X.groupby(d.ITEM.values).transform("mean")
        Y = X.pop("_y")
        X = X.loc[:, X.abs().sum() > 1e-12]
        m = sm.OLS(Y.values, X.values).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(d.ITEM)[0]})
        j = list(X.columns).index(x)
        b, se = float(m.params[j]), float(m.bse[j])
        ic = (b - 1.96 * se, b + 1.96 * se)
        p_bi = float(m.pvalues[j])
        return {"efeito": round(b, 4), "ic95": (round(ic[0], 4), round(ic[1], 4)),
                "p_unilateral": round(p_bi / 2 if b > 0 else 1 - p_bi / 2, 4),
                "observacoes": int(m.nobs), "questoes": d.ITEM.nunique(), "modelos": d.MODELO.nunique()}
    m = smf.ols(f"{y} ~ {x} + {efeitos}", data=d).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(d.ITEM)[0]})
    b, se = float(m.params[x]), float(m.bse[x])
    ic = m.conf_int().loc[x]
    p_bi = float(m.pvalues[x])
    return {"efeito": round(b, 4), "ic95": (round(float(ic[0]), 4), round(float(ic[1]), 4)),
            "p_unilateral": round(p_bi / 2 if b > 0 else 1 - p_bi / 2, 4),
            "observacoes": int(m.nobs), "questoes": d.ITEM.nunique(), "modelos": d.MODELO.nunique()}


def main() -> None:
    linhas = []
    pd.set_option("display.width", 250)

    # ---------------- H3a
    r = residuos()
    r.to_csv(comum.SAIDA / "h3_residuos.csv", index=False)
    linhas.append({"hipotese": "H3a", "medida": "resíduo do 3PL (todos os modelos)", **regressao(r, "RESIDUO")})
    principais = r[r.MODELO.isin(["llama3-8b", "gemma3-27b", "gemma4-31b"])]
    linhas.append({"hipotese": "H3a", "medida": "resíduo do 3PL (3 modelos principais)", **regressao(principais, "RESIDUO")})
    por_ano = r.pivot_table(index="MODELO", columns="NU_ANO", values="RESIDUO", aggfunc="mean").round(3)
    por_ano.to_csv(comum.SAIDA / "h3_por_edicao.csv")

    # ---------------- H3b
    resp = comum.respostas_llm()
    resp = resp[(resp.TX_FIM != "prompt_longo") & (resp.TP_LINGUA != 1)]
    # mesmas seeds nos dois modos: 0–2 em geral; 0–14 no Llama 2 (confirmação)
    emb = resp[resp.MODO == "raciocinio_embaralhado"].groupby("MODELO").SEED.unique().to_dict()
    resp = resp[[s in emb.get(m, ()) for m, s in zip(resp.MODELO, resp.SEED)]]
    acc = resp[resp.MODO.isin(["raciocinio", "raciocinio_embaralhado"])].pivot_table(
        index=["MODELO", "NU_ANO", "SG_AREA", "CO_ITEM", "TP_LINGUA"], columns="MODO", values="U", aggfunc="mean").dropna()
    if "raciocinio_embaralhado" in acc.columns:
        acc = acc.reset_index()
        acc = acc[~acc.apply(lambda x: (x.NU_ANO, x.SG_AREA) in escala.SUSPEITAS, axis=1)]
        acc["QUEDA"] = acc.raciocinio - acc.raciocinio_embaralhado
        acc = marcar(acc)
        acc.to_csv(comum.SAIDA / "h3_embaralhamento.csv", index=False)
        linhas.append({"hipotese": "H3b", "medida": "queda de acerto ao embaralhar", **regressao(acc, "QUEDA")})
        print(acc.groupby(["MODELO", "ANTERIOR"]).QUEDA.agg(["mean", "size"]).round(3).to_string())

    # ---------------- H3c
    mem_arqs = sorted((comum.RAIZ / "coleta/saida/memorizacao").glob("*.parquet"))
    if mem_arqs:
        mem = pd.concat(pd.read_parquet(a) for a in mem_arqs)
        mem["MODELO_BASE"] = mem.MODELO
        mem["MODELO"] = mem.MODELO.map(BASE)
        mem["TP_LINGUA"] = mem.TP_LINGUA.fillna(-1).astype(int)
        mem = mem[(mem.TP_LINGUA != 1)]
        mem = mem[~mem.apply(lambda x: (x.NU_ANO, x.SG_AREA) in escala.SUSPEITAS, axis=1)]
        mem = marcar(mem)
        mem.to_csv(comum.SAIDA / "h3_memorizacao.csv", index=False)
        for y in ("QT_PALAVRAS_IGUAIS", "ROUGE_L"):
            linhas.append({"hipotese": "H3c", "medida": f"memorização: {y}",
                           **regressao(mem, y, efeitos="C(MODELO) + C(ITEM)")})
        print(mem.groupby(["MODELO", "ANTERIOR"])[["QT_PALAVRAS_IGUAIS", "ROUGE_L"]].mean().round(3).to_string())

    # ---------------- H3d
    arq_ig = comum.RAIZ / "coleta/saida/olmo_infinigram.parquet"
    if arq_ig.exists():
        ig = pd.read_parquet(arq_ig)
        ig["TP_LINGUA"] = ig.TP_LINGUA.fillna(-1).astype(int)
        ig = ig[["NU_ANO", "CO_ITEM", "TP_LINGUA", "IN_NO_TREINO"]]
        o = r[r.MODELO == "olmo2-32b"].merge(ig, on=["NU_ANO", "CO_ITEM", "TP_LINGUA"])
        if len(o):
            linhas.append({"hipotese": "H3d", "medida": "OLMo: resíduo × texto no treino",
                           **regressao(o, "RESIDUO", x="IN_NO_TREINO", efeitos="C(SG_AREA) + C(NU_ANO)")})
        if "raciocinio_embaralhado" in acc.columns:
            ob = acc[acc.MODELO == "olmo2-32b"].merge(ig, on=["NU_ANO", "CO_ITEM", "TP_LINGUA"])
            if len(ob):
                linhas.append({"hipotese": "H3d", "medida": "OLMo: queda ao embaralhar × texto no treino",
                               **regressao(ob, "QUEDA", x="IN_NO_TREINO", efeitos="C(SG_AREA) + C(NU_ANO)")})
        # exploratório: questão presente nos dados públicos do OLMo como indicador de "questão na web"
        todos = r.merge(ig, on=["NU_ANO", "CO_ITEM", "TP_LINGUA"])
        linhas.append({"hipotese": "H3d (exploratória)", "medida": "todos os modelos: resíduo × questão nos dados do OLMo",
                       **regressao(todos, "RESIDUO", x="IN_NO_TREINO", efeitos="C(MODELO):C(SG_AREA) + C(NU_ANO)")})
        print(ig.groupby("NU_ANO").IN_NO_TREINO.mean().round(3).to_string())

    # robustez: tirando um modelo de cada vez (H3a e H3b)
    for m in sorted(r.MODELO.unique()):
        linhas.append({"hipotese": "H3a (sem um modelo)", "medida": f"sem {comum.NOMES.get(m, m)}",
                       **regressao(r[r.MODELO != m], "RESIDUO")})
        if "raciocinio_embaralhado" in acc.columns:
            linhas.append({"hipotese": "H3b (sem um modelo)", "medida": f"sem {comum.NOMES.get(m, m)}",
                           **regressao(acc[acc.MODELO != m], "QUEDA")})
    if "raciocinio_embaralhado" in acc.columns:
        principais_b = acc[acc.MODELO.isin(["llama3-8b", "gemma3-27b", "gemma4-31b"])]
        linhas.append({"hipotese": "H3b", "medida": "queda ao embaralhar (3 modelos principais)",
                       **regressao(principais_b, "QUEDA")})
        print(acc.pivot_table(index="MODELO", columns="NU_ANO", values="QUEDA", aggfunc="mean").round(3).to_string())
    res = pd.DataFrame(linhas)
    res.to_csv(comum.SAIDA / "h3_resumo.csv", index=False)
    print(res.to_string(index=False))
    print(por_ano.to_string())


if __name__ == "__main__":
    main()
