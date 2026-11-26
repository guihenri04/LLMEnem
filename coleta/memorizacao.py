"""Teste de memorização: o modelo base completa o enunciado original da questão?

Para cada questão com texto suficiente, dá ao modelo base (sem ajuste para
conversa) a primeira metade do texto e gera, de forma determinística, a
continuação. Mede quanto a continuação reproduz o texto verdadeiro: número de
palavras iguais em sequência desde o início e ROUGE-L das 32 palavras
seguintes. Um modelo que viu a prova no treino tende a reproduzir mais; a
comparação de interesse é entre provas anteriores e posteriores ao corte.

As descrições de figura (entre colchetes) são retiradas, porque não fazem parte
do texto impresso.

Uso: python coleta/memorizacao.py --modelo llama3-8b-base
Grava coleta/saida/memorizacao/<modelo>.parquet.
"""

from __future__ import annotations

import argparse
import re
import tomllib
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
MIN_PALAVRAS = 60
ALVO = 32


def texto_da_questao(q: dict) -> str:
    t = ((q["TX_TEXTO_APOIO"] or "") + "\n" + (q["TX_ENUNCIADO"] or "")).strip()
    t = re.sub(r"\[Descri[çc][ãa]o[^\]]*\]", " ", t)
    return re.sub(r"[ \t]+", " ", t).strip()


def normal(palavras):
    return [re.sub(r"[^\wà-ú]", "", w.lower()) for w in palavras]


def prefixo_igual(gerado: list[str], verdade: list[str]) -> int:
    n = 0
    for a, b in zip(normal(gerado), normal(verdade)):
        if a != b:
            break
        n += 1
    return n


def rouge_l(a: list[str], b: list[str]) -> float:
    a, b = normal(a), normal(b)
    if not a or not b:
        return 0.0
    m = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a)):
        for j in range(len(b)):
            m[i + 1][j + 1] = m[i][j] + 1 if a[i] == b[j] else max(m[i][j + 1], m[i + 1][j])
    lcs = m[-1][-1]
    p, r = lcs / len(a), lcs / len(b)
    return 0.0 if lcs == 0 else 2 * p * r / (p + r)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--modelo", required=True)
    ap.add_argument("--questoes", type=Path, default=RAIZ / "questoes" / "questoes.parquet")
    ap.add_argument("--saida", type=Path, default=AQUI / "saida" / "memorizacao")
    ap.add_argument("--gpu-mem", type=float, default=0.90)
    args = ap.parse_args()
    cfg = tomllib.loads((AQUI / "modelos.toml").read_text())[args.modelo]
    qs = duckdb.sql(f"SELECT * FROM read_parquet('{args.questoes}') WHERE NU_ANO >= 2018").df()
    qs = qs.astype(object).where(qs.notna(), None).to_dict("records")
    casos = []
    for q in qs:
        palavras = texto_da_questao(q).split()
        if len(palavras) < MIN_PALAVRAS:
            continue
        corte = min(len(palavras) // 2, 250)
        casos.append((q, " ".join(palavras[:corte]), palavras[corte: corte + ALVO]))

    from vllm import LLM, SamplingParams
    extras = {"limit_mm_per_prompt": cfg["limite_mm"]} if "limite_mm" in cfg else {}
    llm = LLM(model=cfg["repo"], revision=cfg["revisao"], dtype="bfloat16", max_model_len=cfg["max_model_len"],
              gpu_memory_utilization=args.gpu_mem, seed=0, **extras)
    params = SamplingParams(temperature=0.0, max_tokens=64)
    saidas = llm.generate([c[1] for c in casos], params, use_tqdm=False)
    linhas = []
    for (q, prefixo, verdade), s in zip(casos, saidas):
        gerado = s.outputs[0].text.split()[:ALVO]
        linhas.append({"MODELO": args.modelo, "REVISAO": cfg["revisao"], "NU_ANO": q["NU_ANO"],
                       "CO_ITEM": q["CO_ITEM"], "TP_LINGUA": q["TP_LINGUA"], "SG_AREA": q["SG_AREA"],
                       "TX_ORIGEM": q["TP_ORIGEM_TEXTO"], "QT_PALAVRAS_PREFIXO": len(prefixo.split()),
                       "TX_CONTINUACAO": s.outputs[0].text, "TX_VERDADE": " ".join(verdade),
                       "QT_PALAVRAS_IGUAIS": prefixo_igual(gerado, verdade),
                       "ROUGE_L": round(rouge_l(gerado, verdade), 4)})
    args.saida.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(linhas), args.saida / f"{args.modelo}.parquet", compression="zstd")
    t = pa.Table.from_pylist(linhas).to_pandas()
    print(args.modelo, len(t), t.groupby("NU_ANO")[["QT_PALAVRAS_IGUAIS", "ROUGE_L"]].mean().round(3).to_string())


if __name__ == "__main__":
    main()
