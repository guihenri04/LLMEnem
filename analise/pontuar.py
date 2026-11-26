"""Dá θ, nota e lz* a estudantes (referência humana) e aos respondentes LLM.

Tudo é calculado com o mesmo código (`tri/`) e com os itens do caderno azul
regular de cada edição, que é o caderno de onde vem o texto das questões que
os modelos responderam. Cada respondente é avaliado por área e edição.

- Estudantes: amostra aleatória de participantes presentes do caderno azul
  (padrão: 20 mil por área-edição), com a língua estrangeira que escolheram,
  mais um estrato "alto": todos os participantes dos quatro cadernos regulares
  de cor com nota acima do percentil 99 da área-edição. Sem esse estrato, quase
  não há estudantes com o θ dos modelos mais fortes para comparar.
- LLMs: cada modelo × seed; em Linguagens, uma linha para inglês (principal) e
  outra para espanhol (verificação). Resposta sem letra válida conta como erro,
  como um estudante que deixa em branco.

Grava analise/saida/estudantes.parquet e analise/saida/llms.parquet.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(RAIZ / "tri"))
import escala  # noqa: E402
import tri  # noqa: E402

AREAS = ("CN", "CH", "LC", "MT")


def cadernos_azuis(con, anos) -> dict[tuple[int, str], str]:
    linhas = con.execute(f"""
        SELECT NU_ANO, SG_AREA, CO_PROVA FROM read_parquet('{RAIZ / 'enem_dados/provas/provas.parquet'}')
        WHERE TP_APLICACAO = 'regular' AND lower(TX_COR) LIKE 'azul%' AND QT_PARTICIPANTES > 100000
          AND NU_ANO IN ({', '.join(map(str, anos))})""").fetchall()
    return {(a, s): p for a, s, p in linhas}


_FIGURA = None


def com_figura() -> set:
    """(ano, CO_ITEM, língua) das questões que dependem de figura."""
    global _FIGURA
    if _FIGURA is None:
        q = pd.read_parquet(RAIZ / "questoes/questoes.parquet",
                            columns=["NU_ANO", "CO_ITEM", "TP_LINGUA", "IN_DEPENDE_FIGURA"])
        q = q[q.IN_DEPENDE_FIGURA == 1]
        _FIGURA = {(a, i, int(l) if pd.notna(l) else -1) for a, i, l in zip(q.NU_ANO, q.CO_ITEM, q.TP_LINGUA)}
    return _FIGURA


def sem_figura(prova: tri.Prova) -> tri.Prova:
    fig = com_figura()
    v = prova.valido & ~np.array([(prova.ano, it, int(l)) in fig for it, l in zip(prova.co_item, prova.lingua)])
    return tri.Prova(**{**prova.__dict__, "valido": v})


def medidas(U: np.ndarray, prova: tri.Prova, area: str) -> dict[str, np.ndarray]:
    th, dp = tri.eap(U, prova)
    num, var, th_map = tri.lz_estrela_partes(U, prova)
    feito = ~np.isnan(U[:, prova.valido])
    m = {"THETA_EAP": th, "THETA_EAP_DP": dp, "NU_NOTA_RECALC": escala.nota(th, area),
         "THETA_MAP": th_map, "LZ_ESTRELA": num / np.sqrt(var), "LZ_NUM": num, "LZ_VAR": var,
         "QT_ACERTOS": np.nansum(U[:, prova.valido], 1).astype(int), "QT_ITENS": feito.sum(1)}
    # H1b: as mesmas medidas sem as questões que dependem de figura
    psf = sem_figura(prova)
    th2, _ = tri.eap(U, psf)
    lz2, _ = tri.lz_estrela(U, psf)
    m.update({"THETA_EAP_SF": th2, "LZ_ESTRELA_SF": lz2, "QT_ITENS_SF": (~np.isnan(U[:, psf.valido])).sum(1)})
    return m


def _pontuar(con, ano, area, cod, r: pd.DataFrame, estrato: str) -> pd.DataFrame:
    prova = tri.itens_da_prova(ano, cod, con)
    linguas = r.TP_LINGUA.where(r.TP_LINGUA.notna(), None).tolist() if area == "LC" else [None] * len(r)
    U = tri.corrigir(r.TX_RESPOSTAS.tolist(), linguas, prova)
    m = medidas(U, prova, area)
    return pd.DataFrame({"NU_ANO": ano, "SG_AREA": area, "CO_PROVA": cod, "ESTRATO": estrato,
                         "NU_INSCRICAO": r.NU_INSCRICAO.values,
                         "TP_LINGUA": r.TP_LINGUA.values if area == "LC" else pd.NA,
                         "NU_NOTA": r.NU_NOTA.values, **m, "TX_RESPOSTAS": r.TX_RESPOSTAS.values,
                         "IN_SUSPEITA": int((ano, area) in escala.SUSPEITAS)})


def estudantes(con, cadernos, amostra: int, resultados: Path) -> pd.DataFrame:
    partes = []
    for (ano, area), cod in sorted(cadernos.items()):
        fonte = f"read_parquet('{resultados}/ano={ano}/*.parquet')"
        colunas = f"NU_INSCRICAO, TP_LINGUA, NU_NOTA_{area} AS NU_NOTA, TX_RESPOSTAS_{area} AS TX_RESPOSTAS"
        r = con.execute(f"""SELECT * FROM (
                SELECT {colunas} FROM {fonte}
                WHERE CO_PROVA_{area} = '{cod}' AND TP_PRESENCA_{area} = 1 AND NU_NOTA_{area} > 0)
            USING SAMPLE reservoir({amostra} ROWS) REPEATABLE ({ano})""").df()
        df = _pontuar(con, ano, area, cod, r, "aleatorio")
        # estrato alto: nota acima do percentil 99, nos quatro cadernos regulares de cor
        corte = con.execute(f"""SELECT quantile_cont(NU_NOTA_{area}, 0.99) FROM {fonte}
            WHERE TP_PRESENCA_{area} = 1 AND NU_NOTA_{area} > 0""").fetchone()[0]
        cores = [p for (p,) in con.execute(f"""SELECT CO_PROVA FROM read_parquet('{RAIZ / 'enem_dados/provas/provas.parquet'}')
            WHERE NU_ANO = {ano} AND SG_AREA = '{area}' AND TP_APLICACAO = 'regular' AND QT_PARTICIPANTES > 100000""").fetchall()]
        altos = [df]
        for p in cores:
            r = con.execute(f"""SELECT {colunas} FROM {fonte}
                WHERE CO_PROVA_{area} = '{p}' AND TP_PRESENCA_{area} = 1 AND NU_NOTA_{area} >= {corte}""").df()
            altos.append(_pontuar(con, ano, area, p, r, "alto"))
        df = pd.concat(altos, ignore_index=True)
        partes.append(df)
        a = df[df.ESTRATO == "aleatorio"]
        print(f"estudantes {ano} {area}: {len(a)} aleatórios + {len(df) - len(a)} acima de {corte:.0f}; "
              f"erro médio da nota recalculada {np.abs(df.NU_NOTA - df.NU_NOTA_RECALC).mean():.2f}; "
              f"lz* < −1,645 em {(a.LZ_ESTRELA < -1.645).mean():.1%} dos aleatórios", flush=True)
    return pd.concat(partes, ignore_index=True)


def llms(con, cadernos, respostas: Path) -> pd.DataFrame:
    resp = con.execute(f"""SELECT MODELO, MODO, SEED, NU_ANO, CO_ITEM, coalesce(TP_LINGUA, -1) AS L, TX_LETRA, TX_GABARITO
        FROM read_parquet('{respostas}/*/*/seed_*/*.parquet', union_by_name = true)""").df()
    resp["MODO"] = resp.MODO.fillna("raciocinio")
    linhas = []
    for (ano, area), cod in sorted(cadernos.items()):
        prova = tri.itens_da_prova(ano, cod, con)
        chave = {(it, int(l)): j for j, (it, l) in enumerate(zip(prova.co_item, prova.lingua))}
        sub = resp[resp.NU_ANO == ano]
        for (modelo, modo, seed), g in sub.groupby(["MODELO", "MODO", "SEED"]):
            acerto = {(it, int(l)): (letra == gab) for it, l, letra, gab in zip(g.CO_ITEM, g.L, g.TX_LETRA, g.TX_GABARITO)}
            sem_letra = {(it, int(l)) for it, l, letra in zip(g.CO_ITEM, g.L, g.TX_LETRA) if letra is None}
            for lingua in ((0, 1) if area == "LC" else (None,)):
                U = np.full((1, len(prova.co_item)), np.nan)
                for k, j in chave.items():
                    if k[1] == -1 or k[1] == lingua:
                        if k in acerto:
                            U[0, j] = float(acerto[k])
                U[:, ~prova.valido] = np.nan
                m = medidas(U, prova, area)
                faltam = sum(1 for k in chave if (k[1] == -1 or k[1] == lingua) and k not in acerto)
                linhas.append({"MODELO": modelo, "MODO": modo, "SEED": int(seed), "NU_ANO": ano, "SG_AREA": area,
                               "CO_PROVA": cod, "TP_LINGUA": lingua,
                               **{k: float(v[0]) for k, v in m.items()},
                               "QT_SEM_LETRA": sum(1 for k in sem_letra if k in chave and (k[1] == -1 or k[1] == lingua)),
                               "QT_SEM_RESPOSTA": faltam,
                               "IN_SUSPEITA": int((ano, area) in escala.SUSPEITAS)})
    df = pd.DataFrame(linhas)
    for c in ("QT_ACERTOS", "QT_ITENS"):
        df[c] = df[c].astype(int)
    return df


def combinados(con, anos, amostra: int, resultados: Path) -> pd.DataFrame:
    """H1c: estudantes presentes nas 4 áreas, com o lz* das 4 provas somadas.

    lz*_combinado = Σ numerador / √Σ variância, com o θ de cada área estimado na
    sua própria prova (as áreas são traços diferentes). Áreas-edição suspeitas
    ficam de fora da soma. Amostra dos quatro cadernos regulares de cor.
    """
    partes = []
    for ano in anos:
        fonte = f"read_parquet('{resultados}/ano={ano}/*.parquet')"
        regulares = {(s, p) for s, p in con.execute(f"""SELECT SG_AREA, CO_PROVA FROM read_parquet('{RAIZ / 'enem_dados/provas/provas.parquet'}')
            WHERE NU_ANO = {ano} AND TP_APLICACAO = 'regular' AND QT_PARTICIPANTES > 100000""").fetchall()}
        cols = ", ".join(f"CO_PROVA_{a}, NU_NOTA_{a}, TX_RESPOSTAS_{a}" for a in AREAS)
        filtro = " AND ".join(f"TP_PRESENCA_{a} = 1 AND NU_NOTA_{a} > 0" for a in AREAS)
        r = con.execute(f"""SELECT * FROM (SELECT NU_INSCRICAO, TP_LINGUA, {cols} FROM {fonte} WHERE {filtro})
            USING SAMPLE reservoir({amostra} ROWS) REPEATABLE ({ano})""").df()
        num = np.zeros(len(r)); var = np.zeros(len(r)); thetas = {}
        for area in AREAS:
            th_area = np.full(len(r), np.nan)
            for cod, g in r.groupby(f"CO_PROVA_{area}"):
                if (area, cod) not in regulares:
                    continue
                prova = tri.itens_da_prova(ano, cod, con)
                ling = g.TP_LINGUA.where(g.TP_LINGUA.notna(), None).tolist() if area == "LC" else [None] * len(g)
                U = tri.corrigir(g[f"TX_RESPOSTAS_{area}"].tolist(), ling, prova)
                n_, v_, _ = tri.lz_estrela_partes(U, prova)
                th_area[g.index.values] = tri.eap(U, prova)[0]
                if (ano, area) not in escala.SUSPEITAS:
                    num[g.index.values] += n_
                    var[g.index.values] += v_
            thetas[f"THETA_{area}"] = th_area
        df = pd.DataFrame({"NU_ANO": ano, "NU_INSCRICAO": r.NU_INSCRICAO, **thetas,
                           "LZ_COMBINADO": num / np.sqrt(var)})
        df = df.dropna(subset=[*thetas, "LZ_COMBINADO"])   # NU_INSCRICAO vem vazio em 2025
        partes.append(df)
        print(f"combinados {ano}: {len(df)}; lz* < −1,645 em {(df.LZ_COMBINADO < -1.645).mean():.1%}", flush=True)
    return pd.concat(partes, ignore_index=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--anos", type=int, nargs="*", default=list(range(2018, 2026)))
    ap.add_argument("--amostra", type=int, default=20000)
    ap.add_argument("--resultados", type=Path, default=RAIZ / "enem_dados" / "resultados")
    ap.add_argument("--respostas", type=Path, default=RAIZ / "coleta" / "saida")
    ap.add_argument("--so", choices=["estudantes", "llms", "combinados"], default=None)
    ap.add_argument("--recalibrado", action="store_true",
                    help="sensibilidade: parâmetros recalibrados de 2018 CN e 2019 MT; grava em saida/recalibrado/")
    args = ap.parse_args()
    saida = AQUI / "saida"
    if args.recalibrado:
        tri.USAR_RECALIBRADOS = True
        saida = saida / "recalibrado"
        escala.SUSPEITAS.clear()
    saida.mkdir(exist_ok=True)
    con = duckdb.connect()
    cadernos = cadernos_azuis(con, args.anos)
    if args.so in (None, "llms"):
        df = llms(con, cadernos, args.respostas)
        df.to_parquet(saida / "llms.parquet", index=False)
        print(df.groupby(["MODELO", "MODO", "SG_AREA"]).NU_NOTA_RECALC.mean().round(0).unstack().to_string())
    if args.so in (None, "combinados"):
        df = combinados(con, args.anos, args.amostra, args.resultados)
        df.to_parquet(saida / "estudantes_combinados.parquet", index=False, compression="zstd")
    if args.so in (None, "estudantes"):
        df = estudantes(con, cadernos, args.amostra, args.resultados)
        df.to_parquet(saida / "estudantes.parquet", index=False, compression="zstd")


if __name__ == "__main__":
    main()
