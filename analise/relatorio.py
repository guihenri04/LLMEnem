"""Gera a página-resumo do projeto (analise/saida/relatorio.html) a partir dos CSVs das análises.

Os números da página vêm todos dos arquivos em analise/saida/ e coleta/saida/;
rodar de novo depois de refazer as análises atualiza a página.
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import duckdb
import pandas as pd

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
S = AQUI / "saida"
sys.path.insert(0, str(AQUI))
import comum  # noqa: E402

ORDEM = ["llama2-13b", "llama3-8b", "olmo2-32b", "gemma3-27b", "gemma4-31b"]
CORTE_TXT = {"llama2-13b": "set/2022", "llama3-8b": "mar/2023", "olmo2-32b": "dez/2023",
             "gemma3-27b": "ago/2024", "gemma4-31b": "jan/2025"}


def tup(x):
    return [float(v) for v in ast.literal_eval(str(x))]


def dados() -> dict:
    nomes = comum.NOMES
    inv = {v: k for k, v in nomes.items()}
    acc = duckdb.sql(f"""SELECT MODELO, count(DISTINCT SEED) seeds, avg(IN_ACERTO) acc
        FROM read_parquet('{RAIZ}/coleta/saida/*/raciocinio/seed_*/*.parquet', union_by_name=true)
        GROUP BY 1""").df().set_index("MODELO")
    llm = pd.read_parquet(S / "llms.parquet")
    llm = llm[(llm.MODO == "raciocinio") & (llm.TP_LINGUA != 1) & (llm.IN_SUSPEITA == 0)]
    notas = llm.groupby(["MODELO", "SG_AREA"]).NU_NOTA_RECALC.mean().unstack()
    modelos = [{"id": m, "nome": nomes[m], "corte": CORTE_TXT[m], "seeds": int(acc.loc[m, "seeds"]),
                "acerto": round(float(acc.loc[m, "acc"]), 3),
                "notas": {a: round(float(notas.loc[m, a])) for a in ("CH", "CN", "LC", "MT")}} for m in ORDEM]

    h1 = pd.read_csv(S / "h1_resumo.csv")
    h1 = h1[h1.modo == "raciocinio"]
    H1 = []
    for _, r in h1.iterrows():
        H1.append({"id": inv[r.modelo], "p": r.percentil_medio_todas, "ic": tup(r.ic95_percentil_todas),
                   "p_sf": r.percentil_medio_sem_figura, "ic_sf": tup(r.ic95_percentil_sem_figura),
                   "sin": r.sinalizados_todas, "esp": r.esperado_referencia_todas, "casos": int(r.casos)})
    comb = pd.read_csv(S / "h1_combinado.csv")
    comb = comb[comb.MODO == "raciocinio"].set_index("MODELO")
    for h in H1:
        c = comb.loc[h["id"]]
        h["comb_sin"] = float(c.sinalizados)
        h["comb_hum"] = None if pd.isna(c.humanos_sinalizados) else float(c.humanos_sinalizados)

    h2 = pd.read_csv(S / "h2_resumo.csv")
    if "modo" not in h2.columns:
        h2["modo"] = "raciocinio"
    h2_img = h2[h2.modo == "raciocinio_imagem"].set_index("modelo")
    h2 = h2[h2.modo == "raciocinio"].set_index("modelo")
    gr_todos = pd.read_csv(S / "h2_grupos.csv")
    if "modo" not in gr_todos.columns:
        gr_todos["modo"] = "raciocinio"
    gr = gr_todos[gr_todos.modo == "raciocinio"]
    H2 = []
    for m in ORDEM:
        n = nomes[m]
        g = gr[(gr.modelo == n) & gr.grupo.str.startswith("IN_DEPENDE")].set_index("grupo")
        r = h2.loc[n]
        H2.append({"id": m, "sem": g.loc["IN_DEPENDE_FIGURA=0", "delta_com_pp"] / 100,
                   "sem_ic": tup(g.loc["IN_DEPENDE_FIGURA=0", "ic95"]),
                   "com": g.loc["IN_DEPENDE_FIGURA=1", "delta_com_pp"] / 100,
                   "com_ic": tup(g.loc["IN_DEPENDE_FIGURA=1", "ic95"]),
                   "logodds": r.H2a_log_odds_figura, "p": r.H2a_p_unilateral, "dif_pp": r.H2a_diferenca_pp,
                   "difC": r.dif_C, "seeds": int(r.seeds), "p_inter": r.H2c_p_interacao,
                   "fig_modelo": r.delta_figura_descricao_modelo_pp, "fig_oficial": r.delta_figura_descricao_oficial_pp})

    # modelos com visão: mesma prova com a figura em imagem, no lugar da descrição
    VISAO = []
    h1_todos = pd.read_csv(S / "h1_resumo.csv").set_index(["modelo", "modo"])
    acc_fig = duckdb.sql(f"""SELECT r.MODELO, coalesce(r.MODO, 'raciocinio') MODO, avg(r.IN_ACERTO) acc
        FROM read_parquet('{RAIZ}/coleta/saida/*/*/seed_*/*.parquet', union_by_name=true) r
        JOIN read_parquet('{RAIZ}/questoes/questoes.parquet') q
          ON q.NU_ANO = r.NU_ANO AND q.CO_ITEM = r.CO_ITEM AND coalesce(q.TP_LINGUA, -1) = coalesce(r.TP_LINGUA, -1)
        WHERE q.QT_FIGURAS > 0 AND coalesce(r.MODO, 'raciocinio') IN ('raciocinio', 'raciocinio_imagem')
        GROUP BY 1, 2""").df().set_index(["MODELO", "MODO"])
    for m in ("gemma3-27b", "gemma4-31b"):
        n = nomes[m]
        if n not in h2_img.index:
            continue
        linha = {"id": m}
        for modo, suf in (("raciocinio", "txt"), ("raciocinio_imagem", "img")):
            h2m = h2_img.loc[n] if modo == "raciocinio_imagem" else h2.loc[n]
            gm = gr_todos[(gr_todos.modelo == n) & (gr_todos.modo == modo) & gr_todos.grupo.str.startswith("IN_DEPENDE")].set_index("grupo")
            h1m = h1_todos.loc[(n, modo)]
            linha.update({f"acc_fig_{suf}": float(acc_fig.loc[(m, modo), "acc"]),
                          f"fig_{suf}": gm.loc["IN_DEPENDE_FIGURA=1", "delta_com_pp"] / 100,
                          f"fig_ic_{suf}": tup(gm.loc["IN_DEPENDE_FIGURA=1", "ic95"]),
                          f"efeito_{suf}": float(h2m.H2a_diferenca_pp), f"p_{suf}": float(h2m.H2a_p_unilateral),
                          f"h1_{suf}": float(h1m.percentil_medio_todas), f"h1_ic_{suf}": tup(h1m.ic95_percentil_todas)})
        VISAO.append(linha)

    h3 = pd.read_csv(S / "h3_resumo.csv")
    H3 = [{"hip": r.hipotese, "medida": r.medida, "ef": r.efeito, "ic": tup(r.ic95), "p": r.p_unilateral,
           "q": int(r.questoes), "m": int(r.modelos)} for _, r in h3.iterrows()]
    pe = pd.read_csv(S / "h3_por_edicao.csv", index_col=0)
    emb = pd.read_csv(S / "h3_embaralhamento.csv", dtype={"CO_ITEM": str})
    pe2 = emb.groupby(["MODELO", "NU_ANO"]).QUEDA.mean().unstack()
    anos = [int(a) for a in pe.columns]
    serie = lambda t: {m: [round(float(t.loc[m, a if a in t.columns else str(a)]), 4) for a in anos] for m in ORDEM if m in t.index}
    cortes = {m: comum.CORTE_TREINO[m][0] + (comum.CORTE_TREINO[m][1] - 11) / 12 for m in ORDEM}
    val = pd.read_csv(RAIZ / "tri/validacao_escala.csv")
    boa = val[~val.suspeita]
    return {"modelos": modelos, "H1": H1, "H2": H2, "H3": H3, "VISAO": VISAO, "anos": anos,
            "residuo": serie(pe), "queda": serie(pe2), "cortes": cortes,
            "validacao": {"n": int(len(boa)), "erro_max": float(boa.erro_medio.max())}}


def main() -> None:
    d = dados()
    html = (AQUI / "relatorio_modelo.html").read_text(encoding="utf-8")
    html = html.replace("/*__DADOS__*/null", json.dumps(d, ensure_ascii=False))
    (S / "relatorio.html").write_text(html, encoding="utf-8")
    print("ok", S / "relatorio.html")


if __name__ == "__main__":
    main()
