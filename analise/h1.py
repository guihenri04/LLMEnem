"""H1 — ajuste da pessoa: o padrão de acertos dos modelos é atípico para a TRI?

Cada caso é modelo × modo × seed × edição × área (Linguagens em inglês; as
duas áreas-edição suspeitas ficam de fora). Medidas, conforme o pré-registro:

- H1a: posição percentil do lz* do caso na distribuição do lz* de estudantes
  de mesmo θ (|Δθ| < 0,15; ao menos 50). Sem vizinhos suficientes, usa a
  distribuição simulada do 3PL no θ do caso. Sob a nula, média 0,5.
- H1b: o mesmo, com θ e lz* recalculados sem as questões que dependem de figura.
- H1c: lz* com as 4 áreas da edição somadas, comparado com estudantes
  presentes nas 4 áreas de nota média semelhante.
- Também a proporção de casos com lz* < −1,645 (a formulação original).

ICs de 95% por bootstrap de área-edição (as seeds de uma área-edição não são
independentes). Grava analise/saida/h1_casos.csv, h1_resumo.csv,
h1_combinado.csv e h1_por_area.csv.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comum  # noqa: E402
import pontuar  # noqa: E402
from comum import CORTE_LZ, JANELA_THETA, MIN_VIZINHOS, tri  # noqa: E402

N_SIM = 2000


def simulado(ano, area, theta_map, rng, sem_fig=False) -> np.ndarray:
    """lz* de respondentes que seguem o 3PL no θ dado (mesmos itens)."""
    p = comum.prova(ano, comum.cadernos_azuis()[(ano, area)]).selecionar(0)
    if sem_fig:
        p = pontuar.sem_figura(p)
    P = tri.prob(np.full(N_SIM, theta_map), p.a, p.b, p.c)
    U = (rng.random(P.shape) < P).astype(float)
    U[:, ~p.valido] = np.nan
    return tri.lz_estrela(U, p)[0]


def percentil(x: float, ref: np.ndarray) -> float:
    ref = ref[~np.isnan(ref)]
    return float(((ref < x).sum() + 0.5 * (ref == x).sum()) / len(ref))


def casos(llm: pd.DataFrame | None = None, est: pd.DataFrame | None = None) -> pd.DataFrame:
    rng = np.random.default_rng(11)
    if llm is None:
        llm = comum.respondentes_llm()
        llm = llm[(llm.TP_LINGUA != 1) & (llm.IN_SUSPEITA == 0)]
    if est is None:
        est = comum.estudantes(("NU_ANO", "SG_AREA", "THETA_EAP", "LZ_ESTRELA", "THETA_EAP_SF", "LZ_ESTRELA_SF"))
    grupos = {k: g for k, g in est.groupby(["NU_ANO", "SG_AREA"])}
    cache_sim: dict = {}
    linhas = []
    for r in llm.itertuples():
        g = grupos[(r.NU_ANO, r.SG_AREA)]
        linha = {"MODELO": r.MODELO, "MODO": r.MODO, "SEED": r.SEED, "NU_ANO": r.NU_ANO, "SG_AREA": r.SG_AREA,
                 "THETA_EAP": r.THETA_EAP, "NOTA": r.NU_NOTA_RECALC, "LZ_ESTRELA": r.LZ_ESTRELA,
                 "SINALIZADO": int(r.LZ_ESTRELA < CORTE_LZ),
                 "ACIMA_DO_MAXIMO_HUMANO": int(r.THETA_EAP > g.THETA_EAP.max())}
        for suf, th, lz in (("", r.THETA_EAP, r.LZ_ESTRELA), ("_SF", r.THETA_EAP_SF, r.LZ_ESTRELA_SF)):
            viz = g[(g["THETA_EAP" + suf] - th).abs() < JANELA_THETA]
            if len(viz) >= MIN_VIZINHOS:
                ref, fonte = viz["LZ_ESTRELA" + suf].values, "humanos"
            else:
                chave = (r.NU_ANO, r.SG_AREA, round(r.THETA_MAP, 1), suf)
                if chave not in cache_sim:
                    cache_sim[chave] = simulado(r.NU_ANO, r.SG_AREA, round(r.THETA_MAP, 1), rng, bool(suf))
                ref, fonte = cache_sim[chave], "simulacao"
            linha.update({"PERCENTIL" + suf: percentil(lz, ref), "REFERENCIA" + suf: fonte,
                          "N_VIZINHOS" + suf: len(viz),
                          "P_REF_SINALIZADOS" + suf: float((ref < CORTE_LZ).mean()),
                          "LZ_ESTRELA" + suf: lz})
        linhas.append(linha)
    return pd.DataFrame(linhas)


def resumo(c: pd.DataFrame) -> pd.DataFrame:
    out = []
    for (modelo, modo), g in c.groupby(["MODELO", "MODO"]):
        cl = g.NU_ANO.astype(str) + g.SG_AREA
        linha = {"modelo": comum.NOMES.get(modelo, modelo), "modo": modo, "casos": len(g),
                 "seeds": g.SEED.nunique()}
        for suf, nome in (("", "todas"), ("_SF", "sem_figura")):
            lo, hi = comum.bootstrap_cluster(g["PERCENTIL" + suf], cl)
            sin = (g["LZ_ESTRELA" + suf] < CORTE_LZ).astype(float)
            slo, shi = comum.bootstrap_cluster(sin, cl)
            linha.update({f"percentil_medio_{nome}": round(g["PERCENTIL" + suf].mean(), 3),
                          f"ic95_percentil_{nome}": (round(lo, 3), round(hi, 3)),
                          f"sinalizados_{nome}": round(sin.mean(), 3),
                          f"ic95_sinalizados_{nome}": (round(slo, 3), round(shi, 3)),
                          f"esperado_referencia_{nome}": round(g["P_REF_SINALIZADOS" + suf].mean(), 3),
                          f"casos_com_humanos_{nome}": int((g["REFERENCIA" + suf] == "humanos").sum())})
        out.append(linha)
    return pd.DataFrame(out)


def combinado() -> pd.DataFrame:
    """H1c: lz* das 4 áreas somadas, contra estudantes das 4 áreas com nota média semelhante."""
    llm = comum.respondentes_llm()
    llm = llm[(llm.TP_LINGUA != 1)]
    est = pd.read_parquet(comum.SAIDA / "estudantes_combinados.parquet")
    est["THETA_MEDIO"] = est[[f"THETA_{a}" for a in ("CN", "CH", "LC", "MT")]].mean(1)
    linhas = []
    for (modelo, modo, seed, ano), g in llm.groupby(["MODELO", "MODO", "SEED", "NU_ANO"]):
        if g.SG_AREA.nunique() < 4:
            continue
        ok = g[g.IN_SUSPEITA == 0]
        lz = ok.LZ_NUM.sum() / np.sqrt(ok.LZ_VAR.sum())
        th = g.THETA_EAP.mean()
        e = est[est.NU_ANO == ano]
        viz = e[(e.THETA_MEDIO - th).abs() < JANELA_THETA]
        linhas.append({"MODELO": modelo, "MODO": modo, "SEED": seed, "NU_ANO": ano, "THETA_MEDIO": th,
                       "LZ_COMBINADO": lz, "N_VIZINHOS": len(viz),
                       "PERCENTIL": percentil(lz, viz.LZ_COMBINADO.values) if len(viz) >= MIN_VIZINHOS else np.nan,
                       "P_HUMANOS": (viz.LZ_COMBINADO < CORTE_LZ).mean() if len(viz) >= MIN_VIZINHOS else np.nan})
    c = pd.DataFrame(linhas)
    c.to_csv(comum.SAIDA / "h1_combinado_casos.csv", index=False)
    r = (c.groupby(["MODELO", "MODO"])
          .agg(casos=("LZ_COMBINADO", "size"), lz_medio=("LZ_COMBINADO", "mean"),
               sinalizados=("LZ_COMBINADO", lambda s: (s < CORTE_LZ).mean()),
               percentil_medio=("PERCENTIL", "mean"), casos_com_humanos=("PERCENTIL", lambda s: s.notna().sum()),
               humanos_sinalizados=("P_HUMANOS", "mean")).round(3).reset_index())
    return r


def main() -> None:
    c = casos()
    c.to_csv(comum.SAIDA / "h1_casos.csv", index=False)
    r = resumo(c)
    r.to_csv(comum.SAIDA / "h1_resumo.csv", index=False)
    pd.set_option("display.width", 300)
    pd.set_option("display.max_columns", 40)
    print(r.to_string(index=False))
    principal = c[c.MODO == "raciocinio"]
    por_area = principal.pivot_table(index="MODELO", columns="SG_AREA", values=["PERCENTIL", "SINALIZADO"], aggfunc="mean")
    por_area.round(3).to_csv(comum.SAIDA / "h1_por_area.csv")
    print(por_area.round(2).to_string())
    # sensibilidade: as duas áreas-edição suspeitas com os parâmetros recalibrados (tri/recalibrar.py)
    rec = comum.SAIDA / "recalibrado"
    if (rec / "llms.parquet").exists() and (rec / "estudantes.parquet").exists():
        cols = ["NU_ANO", "SG_AREA", "THETA_EAP", "LZ_ESTRELA", "THETA_EAP_SF", "LZ_ESTRELA_SF"]
        l2 = pd.read_parquet(rec / "llms.parquet")
        susp = list(zip(l2.NU_ANO, l2.SG_AREA))
        alvo = {(2018, "CN"), (2019, "MT")}
        l2 = l2[np.array([k in alvo for k in susp]) & (l2.TP_LINGUA != 1).values]
        e2 = pd.read_parquet(rec / "estudantes.parquet", columns=cols)
        e2 = e2[np.array([k in alvo for k in zip(e2.NU_ANO, e2.SG_AREA)])]
        c2 = casos(l2, e2)
        juntos = pd.concat([c, c2])
        r2 = resumo(juntos)
        r2.to_csv(comum.SAIDA / "h1_resumo_com_recalibradas.csv", index=False)
        print("com as áreas-edição recalibradas:")
        print(r2[r2.modo == "raciocinio"].to_string(index=False))
    if (comum.SAIDA / "estudantes_combinados.parquet").exists():
        rc = combinado()
        rc.to_csv(comum.SAIDA / "h1_combinado.csv", index=False)
        print(rc.to_string(index=False))


if __name__ == "__main__":
    main()
