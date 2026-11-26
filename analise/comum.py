"""Leitura dos dados comuns às análises H1–H3."""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
SAIDA = AQUI / "saida"
sys.path.insert(0, str(RAIZ / "tri"))
import escala  # noqa: E402,F401
import tri  # noqa: E402

CORTE_LZ = -1.645
JANELA_THETA = 0.15          # estudantes "de mesmo θ": |θ_estudante − θ_modelo| < 0,15
MIN_VIZINHOS = 50
# data de corte declarada (ano, mês); a prova do ENEM é em novembro
CORTE_TREINO = {"llama3-8b": (2023, 3), "gemma3-27b": (2024, 8), "gemma4-31b": (2025, 1),
                "olmo2-32b": (2023, 12), "llama2-13b": (2022, 9)}
NOMES = {"llama3-8b": "Llama 3 8B", "gemma3-27b": "Gemma 3 27B", "gemma4-31b": "Gemma 4 31B",
         "olmo2-32b": "OLMo 2 32B", "llama2-13b": "Llama 2 13B"}


def anterior_ao_corte(modelo: str, ano: int) -> bool:
    """A prova de novembro de `ano` saiu antes do corte de treino do modelo?"""
    return (ano, 11) < CORTE_TREINO[modelo]


@lru_cache
def respondentes_llm() -> pd.DataFrame:
    return pd.read_parquet(SAIDA / "llms.parquet")


@lru_cache
def estudantes(colunas: tuple[str, ...] | None = None) -> pd.DataFrame:
    return pd.read_parquet(SAIDA / "estudantes.parquet", columns=list(colunas) if colunas else None)


@lru_cache
def respostas_llm() -> pd.DataFrame:
    """Acerto por item: modelo, seed, ano, item, língua (−1 se não é de língua estrangeira)."""
    d = duckdb.sql(f"""SELECT MODELO, coalesce(MODO, 'raciocinio') AS MODO, SEED, NU_ANO, SG_AREA, CO_ITEM,
            coalesce(TP_LINGUA, -1)::INT AS TP_LINGUA, coalesce(TX_LETRA = TX_GABARITO, false)::INT AS U,
            TX_FIM
        FROM read_parquet('{RAIZ / 'coleta/saida'}/*/*/seed_*/*.parquet', union_by_name = true)""").df()
    return d


@lru_cache
def questoes() -> pd.DataFrame:
    q = pd.read_parquet(RAIZ / "questoes/questoes.parquet")
    q = q[q.NU_ANO >= 2018].copy()
    q["TP_LINGUA"] = q.TP_LINGUA.fillna(-1).astype(int)
    q["TAMANHO"] = (q.TX_ENUNCIADO.str.len() + q.TX_TEXTO_APOIO.fillna("").str.len()
                    + sum(q[f"TX_ALTERNATIVA_{k}"].str.len() for k in "ABCDE"))
    q["TEM_FORMULA"] = q.TX_ENUNCIADO.str.contains(r"\$|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻₀₁₂₃₄₅₆₇₈₉√π×÷≤≥]", regex=True).astype(int)
    q["TEM_TABELA"] = q.TX_ENUNCIADO.str.contains(r"\|---", regex=True).astype(int)
    return q


@lru_cache
def cadernos_azuis() -> dict[tuple[int, str], str]:
    linhas = duckdb.sql(f"""SELECT NU_ANO, SG_AREA, CO_PROVA FROM read_parquet('{RAIZ / 'enem_dados/provas/provas.parquet'}')
        WHERE TP_APLICACAO = 'regular' AND lower(TX_COR) LIKE 'azul%' AND QT_PARTICIPANTES > 100000
          AND NU_ANO >= 2018""").fetchall()
    return {(a, s): p for a, s, p in linhas}


@lru_cache
def prova(ano: int, co_prova: str) -> tri.Prova:
    return tri.itens_da_prova(ano, co_prova)


def matriz_estudantes(ano: int, area: str) -> tuple[pd.DataFrame, np.ndarray, list]:
    """Estudantes da área-edição e matriz de acertos com colunas = (CO_ITEM, língua) do caderno azul."""
    e = estudantes()
    e = e[(e.NU_ANO == ano) & (e.SG_AREA == area)].reset_index(drop=True)
    azul = prova(ano, cadernos_azuis()[(ano, area)])
    colunas = list(zip(azul.co_item, azul.lingua.astype(int)))
    idx = {k: j for j, k in enumerate(colunas)}
    M = np.full((len(e), len(colunas)), np.nan)
    for cod, g in e.groupby("CO_PROVA"):
        p = prova(ano, cod)
        ling = g.TP_LINGUA.where(g.TP_LINGUA.notna(), None).tolist() if area == "LC" else [None] * len(g)
        U = tri.corrigir(g.TX_RESPOSTAS.tolist(), ling, p)
        destino = [idx.get((it, int(l))) for it, l in zip(p.co_item, p.lingua)]
        for j_orig, j_dest in enumerate(destino):
            if j_dest is not None:
                M[g.index.values, j_dest] = U[:, j_orig]
    return e, M, colunas


def bootstrap_cluster(valores: pd.Series, clusters: pd.Series, n: int = 2000, semente: int = 1) -> tuple[float, float]:
    """IC 95% da média, reamostrando clusters inteiros."""
    rng = np.random.default_rng(semente)
    df = pd.DataFrame({"v": valores.values, "c": clusters.values})
    soma = df.groupby("c").v.sum()
    cont = df.groupby("c").v.size()
    ids = np.arange(len(soma))
    medias = []
    for _ in range(n):
        s = rng.choice(ids, len(ids))
        medias.append(soma.values[s].sum() / cont.values[s].sum())
    return float(np.quantile(medias, 0.025)), float(np.quantile(medias, 0.975))
