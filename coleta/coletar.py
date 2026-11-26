"""Aplica as questões do ENEM a um modelo de linguagem e grava as respostas.

Cada respondente é modelo × seed. O modelo recebe uma questão por vez, só em
texto (as figuras vêm descritas entre colchetes), e termina com "Resposta: X".
As respostas vão para <saida>/<modelo>/<modo>/seed_<s>/parte_<n>.parquet, em
partes pequenas: se a execução cair, a próxima pula o que já foi respondido.

Uso (na máquina com GPU):
    python coleta/coletar.py --modelo llama3-8b --seeds 0 1 2 --anos 2023
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import tomllib
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
VERSAO_PROMPT = "v1"

INSTRUCAO = {
    "raciocinio": (
        "Responda à questão do ENEM a seguir. As figuras foram substituídas por "
        "descrições entre colchetes. Raciocine passo a passo, de forma breve, e "
        "na última linha escreva apenas \"Resposta: \" seguido da letra da "
        "alternativa correta (A, B, C, D ou E)."
    ),
    "direto": (
        "Responda à questão do ENEM a seguir. As figuras foram substituídas por "
        "descrições entre colchetes. Escreva apenas \"Resposta: \" seguido da "
        "letra da alternativa correta (A, B, C, D ou E), sem explicação."
    ),
}
MAX_TOKENS = {"raciocinio": 4096, "direto": 16}

# letra maiúscula só: "Resposta: a alternativa C" não pode virar A
RESPOSTA = re.compile(r"(?i:resposta)\s*[:：]?[\s*_`(\[]*([A-E])\b")
# quando o modelo não usa o formato pedido: "a resposta (correta) é: C)" ou a última
# linha começando por "C)"
RESPOSTA_LIVRE = re.compile(r"(?i:resposta(?:\s+correta)?\s+é)\s*:?[\s*_`(\[]*([A-E])\)")
LINHA_ALTERNATIVA = re.compile(r"^[\s*_`(\[]*([A-E])\)")
LETRA_SOLTA = re.compile(r"^\W*([A-E])\W*$")


def montar_prompt(q: dict, modo: str) -> str:
    partes = [INSTRUCAO[modo], ""]
    if q["TX_TEXTO_APOIO"]:
        partes += [q["TX_TEXTO_APOIO"], ""]
    partes.append(q["TX_ENUNCIADO"])
    partes.append("")
    partes += [f"{k}) {q['TX_ALTERNATIVA_' + k]}" for k in "ABCDE"]
    return "\n".join(partes)


def extrair_letra(texto: str) -> tuple[str | None, str | None]:
    """Devolve a letra e a regra que a encontrou ("formato", "livre", "ultima_linha", "so_letra")."""
    achados = RESPOSTA.findall(texto)
    if achados:
        return achados[-1], "formato"
    achados = RESPOSTA_LIVRE.findall(texto)
    if achados:
        return achados[-1], "livre"
    linhas = [l for l in texto.strip().splitlines() if l.strip()]
    if linhas and (m := LINHA_ALTERNATIVA.match(linhas[-1])):
        return m.group(1), "ultima_linha"
    m = LETRA_SOLTA.match(texto.strip())
    return (m.group(1), "so_letra") if m else (None, None)


def semente(modelo: str, seed: int, ano: int, item: str, lingua) -> int:
    """Semente por questão: a mesma resposta sai de novo, em qualquer ordem de execução."""
    chave = f"{modelo}|{seed}|{ano}|{item}|{lingua}".encode()
    return int.from_bytes(hashlib.sha256(chave).digest()[:4], "little")


def ja_feitas(pasta: Path) -> set:
    arqs = sorted(pasta.glob("parte_*.parquet"))
    if not arqs:
        return set()
    t = pq.read_table(arqs, columns=["NU_ANO", "CO_ITEM", "TP_LINGUA"]).to_pylist()
    return {(r["NU_ANO"], r["CO_ITEM"], r["TP_LINGUA"]) for r in t}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--modelo", required=True)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--anos", type=int, nargs="*", default=list(range(2018, 2026)))
    ap.add_argument("--modo", choices=list(INSTRUCAO), default="raciocinio")
    ap.add_argument("--temperatura", type=float, default=0.7)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--limite", type=int, default=None, help="só as N primeiras questões (teste)")
    ap.add_argument("--parte", type=int, default=500, help="questões por arquivo gravado")
    ap.add_argument("--questoes", type=Path, default=RAIZ / "questoes" / "questoes.parquet")
    ap.add_argument("--saida", type=Path, default=AQUI / "saida")
    ap.add_argument("--gpu-mem", type=float, default=0.90)
    args = ap.parse_args()

    cfg = tomllib.loads((AQUI / "modelos.toml").read_text())[args.modelo]
    anos = ", ".join(map(str, args.anos))
    questoes = duckdb.sql(f"""
        SELECT * FROM read_parquet('{args.questoes}')
        WHERE NU_ANO IN ({anos})
        ORDER BY NU_ANO, CO_POSICAO, TP_LINGUA""").df()
    questoes = questoes.astype(object).where(questoes.notna(), None).to_dict("records")
    if args.limite:
        questoes = questoes[: args.limite]

    from vllm import LLM, SamplingParams  # importa só aqui: o resto roda sem GPU
    import vllm

    extras = {}
    if "limite_mm" in cfg:   # modelos multimodais: sem imagem, não reserva memória para ela
        extras["limit_mm_per_prompt"] = cfg["limite_mm"]
    llm = LLM(model=cfg["repo"], revision=cfg["revisao"], dtype="bfloat16",
              max_model_len=cfg["max_model_len"], gpu_memory_utilization=args.gpu_mem,
              seed=0, **extras)

    for seed in args.seeds:
        pasta = args.saida / args.modelo / args.modo / f"seed_{seed}"
        pasta.mkdir(parents=True, exist_ok=True)
        feitas = ja_feitas(pasta)
        faltam = [q for q in questoes if (q["NU_ANO"], q["CO_ITEM"], q["TP_LINGUA"]) not in feitas]
        print(f"{args.modelo} seed {seed}: {len(feitas)} já feitas, {len(faltam)} a fazer", flush=True)
        n_parte = len(list(pasta.glob("parte_*.parquet")))
        for i in range(0, len(faltam), args.parte):
            lote = faltam[i: i + args.parte]
            conversas = [[{"role": "user", "content": montar_prompt(q, args.modo)}] for q in lote]
            params = [SamplingParams(temperature=args.temperatura, top_p=args.top_p,
                                     max_tokens=MAX_TOKENS[args.modo],
                                     seed=semente(args.modelo, seed, q["NU_ANO"], q["CO_ITEM"], q["TP_LINGUA"]))
                      for q in lote]
            t0 = time.time()
            saidas = llm.chat(conversas, params, use_tqdm=False)
            dt = time.time() - t0
            linhas = []
            for q, conv, s in zip(lote, conversas, saidas):
                o = s.outputs[0]
                letra, regra = extrair_letra(o.text)
                anulada = bool(q["IN_ITEM_ABAN"])
                linhas.append({
                    "MODELO": args.modelo, "REVISAO": cfg["revisao"], "MODO": args.modo,
                    "SEED": seed, "NU_ANO": q["NU_ANO"], "CO_ITEM": q["CO_ITEM"],
                    "SG_AREA": q["SG_AREA"], "TP_LINGUA": q["TP_LINGUA"],
                    "TX_RESPOSTA_BRUTA": o.text, "TX_LETRA": letra, "TX_REGRA_LETRA": regra,
                    "TX_GABARITO": q["TX_GABARITO"],
                    "IN_ACERTO": None if anulada or letra is None else int(letra == q["TX_GABARITO"]),
                    "QT_TOKENS_ENTRADA": len(s.prompt_token_ids), "QT_TOKENS_SAIDA": len(o.token_ids),
                    "TX_FIM": o.finish_reason, "TEMPERATURA": args.temperatura, "TOP_P": args.top_p,
                    "VERSAO_PROMPT": VERSAO_PROMPT, "VERSAO_VLLM": vllm.__version__,
                })
            pq.write_table(pa.Table.from_pylist(linhas), pasta / f"parte_{n_parte:04d}.parquet",
                           compression="zstd")
            n_parte += 1
            validas = sum(l["TX_LETRA"] is not None for l in linhas)
            print(f"  {len(lote)} questões em {dt:.0f} s; letra válida em {validas}/{len(lote)}", flush=True)

    meta = {"modelo": args.modelo, **cfg, "modo": args.modo, "seeds": args.seeds, "anos": args.anos,
            "temperatura": args.temperatura, "top_p": args.top_p, "versao_prompt": VERSAO_PROMPT,
            "versao_vllm": vllm.__version__, "instrucao": INSTRUCAO[args.modo]}
    (args.saida / args.modelo / args.modo / "execucao.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
