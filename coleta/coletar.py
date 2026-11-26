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
import random
import re
import time
import tomllib
from pathlib import Path

import duckdb
import numpy as np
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


DESCRICAO = re.compile(r"\[Descri[çc][ãa]o[^\]]*\]")
INSTRUCAO_IMAGEM = (
    "Responda à questão do ENEM a seguir. A questão é mostrada como imagem, tal como impressa "
    "na prova (em uma ou mais partes, na ordem), e também em texto; no texto, as figuras aparecem "
    "como [figura na imagem]. Raciocine passo a passo, de forma breve, e na última linha escreva "
    "apenas \"Resposta: \" seguido da letra da alternativa correta (A, B, C, D ou E)."
)


def montar_prompt(q: dict, modo: str, imagem: bool = False) -> str:
    sem_desc = (lambda t: DESCRICAO.sub("[figura na imagem]", t)) if imagem else (lambda t: t)
    partes = [INSTRUCAO_IMAGEM if imagem else INSTRUCAO[modo], ""]
    if q["TX_TEXTO_APOIO"]:
        partes += [sem_desc(q["TX_TEXTO_APOIO"]), ""]
    partes.append(sem_desc(q["TX_ENUNCIADO"]))
    partes.append("")
    partes += [f"{k}) {sem_desc(q['TX_ALTERNATIVA_' + k])}" for k in "ABCDE"]
    return "\n".join(partes)


def imagem_da_questao(q: dict, pasta: Path) -> Path:
    """PNG da questão recortada do caderno azul (questoes/imagens, gerado por 02_extrair.py)."""
    suf = {0: "_ing", 1: "_esp"}.get(q["TP_LINGUA"], "")
    return pasta / str(q["NU_ANO"]) / f"{q['NU_ANO']}_{int(q['CO_POSICAO']):03d}{suf}.png"


def partes_da_imagem(arq: Path, max_razao: float = 1.4, max_partes: int = 4) -> list[str]:
    """Imagem em data URIs; recortes altos são divididos em faixas (com 10% de sobreposição),
    porque o modelo redimensiona cada imagem para um quadrado e o texto ficaria ilegível."""
    import base64
    import io
    from PIL import Image
    im = Image.open(arq).convert("RGB")
    w, h = im.size
    n = min(max_partes, max(1, int(np.ceil(h / (w * max_razao)))))
    alt = int(np.ceil(h / n))
    sobra = int(alt * 0.1)
    uris = []
    for i in range(n):
        y0, y1 = max(0, i * alt - sobra), min(h, (i + 1) * alt + sobra)
        buf = io.BytesIO()
        im.crop((0, y0, w, y1)).save(buf, format="PNG")
        uris.append("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode())
    return uris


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


def embaralhamento(modelo: str, seed: int, q: dict) -> str:
    """Ordem das alternativas mostrada ao modelo: a letra mostrada k exibe a alternativa original ordem[k].

    Sorteia até a alternativa correta mudar de letra, para o teste não confundir
    memória da letra com acerto."""
    rng = random.Random(semente("emb|" + modelo, seed, q["NU_ANO"], q["CO_ITEM"], q["TP_LINGUA"]))
    letras = list("ABCDE")
    while True:
        rng.shuffle(letras)
        ordem = "".join(letras)
        if not q["TX_GABARITO"] or q["TX_GABARITO"] not in "ABCDE" or ordem["ABCDE".index(q["TX_GABARITO"])] != q["TX_GABARITO"]:
            return ordem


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
    ap.add_argument("--parte", type=int, default=3000, help="respostas por lote (todas as seeds juntas)")
    ap.add_argument("--imagem", action="store_true",
                    help="modelos com visão: questões com figura mostradas como imagem, sem a descrição")
    ap.add_argument("--imagens", type=Path, default=RAIZ / "questoes" / "imagens")
    ap.add_argument("--embaralhar", action="store_true",
                    help="embaralha a ordem das alternativas (teste de memorização da letra)")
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
    if args.imagem:
        # só as questões com figura: nas demais o prompt seria igual ao do modo texto
        questoes = [q for q in questoes if (q["QT_FIGURAS"] or 0) > 0]
        for q in questoes:
            q["TP_LINGUA"] = None if q["TP_LINGUA"] is None else int(q["TP_LINGUA"])
    if args.limite:
        questoes = questoes[: args.limite]

    from vllm import LLM, SamplingParams  # importa só aqui: o resto roda sem GPU
    import vllm

    extras = {}
    if "limite_mm" in cfg:   # modelos multimodais: sem imagem, não reserva memória para ela
        extras["limit_mm_per_prompt"] = dict(cfg["limite_mm"])
    if args.imagem:
        if "limite_mm" not in cfg:
            raise SystemExit(f"{args.modelo} não aceita imagem")
        extras["limit_mm_per_prompt"]["image"] = 4
    llm = LLM(model=cfg["repo"], revision=cfg["revisao"], dtype="bfloat16",
              max_model_len=cfg["max_model_len"], gpu_memory_utilization=args.gpu_mem,
              seed=0, **extras)

    pasta_modo = args.saida / args.modelo / (args.modo + ("_embaralhado" if args.embaralhar else "")
                                             + ("_imagem" if args.imagem else ""))
    tarefas, n_parte, feitas_total = [], {}, 0
    for seed in args.seeds:
        pasta = pasta_modo / f"seed_{seed}"
        pasta.mkdir(parents=True, exist_ok=True)
        feitas = ja_feitas(pasta)
        feitas_total += len(feitas)
        n_parte[seed] = len(list(pasta.glob("parte_*.parquet")))
        tarefas += [(seed, q) for q in questoes if (q["NU_ANO"], q["CO_ITEM"], q["TP_LINGUA"]) not in feitas]
    print(f"{args.modelo} {pasta_modo.name} seeds {args.seeds}: {feitas_total} já feitas, "
          f"{len(tarefas)} a fazer", flush=True)
    # as seeds vão juntas no mesmo lote: o vLLM aproveita o prefixo comum e enche a GPU
    for i in range(0, len(tarefas), args.parte):
        lote = tarefas[i: i + args.parte]
        mostradas, ordens = [], []
        for seed, q in lote:
            ordem = embaralhamento(args.modelo, seed, q) if args.embaralhar else "ABCDE"
            ordens.append(ordem)
            mostradas.append({**q, **{f"TX_ALTERNATIVA_{k}": q[f"TX_ALTERNATIVA_{o}"] for k, o in zip("ABCDE", ordem)}})
        if args.imagem:
            conversas = [[{"role": "user", "content": [
                *({"type": "image_url", "image_url": {"url": u}} for u in partes_da_imagem(imagem_da_questao(q, args.imagens))),
                {"type": "text", "text": montar_prompt(q, args.modo, imagem=True)}]}] for q in mostradas]
        else:
            conversas = [[{"role": "user", "content": montar_prompt(q, args.modo)}] for q in mostradas]
        limite = [min(MAX_TOKENS[args.modo], cfg.get("max_tokens", 10 ** 6))] * len(lote)
        if "max_tokens" in cfg:
            # contexto curto (4096): a resposta cabe no que sobra; prompt longo demais fica sem resposta
            tok = llm.get_tokenizer()
            for k, conv in enumerate(conversas):
                n = len(tok.apply_chat_template(conv, tokenize=True, add_generation_prompt=True))
                limite[k] = min(limite[k], cfg["max_model_len"] - n - 1)
        validos = [k for k in range(len(lote)) if limite[k] >= 16]
        params = [SamplingParams(temperature=args.temperatura, top_p=args.top_p, max_tokens=limite[k],
                                 seed=semente(args.modelo + ("|emb" if args.embaralhar else "") + ("|img" if args.imagem else ""), lote[k][0],
                                              lote[k][1]["NU_ANO"], lote[k][1]["CO_ITEM"], lote[k][1]["TP_LINGUA"]))
                  for k in validos]
        t0 = time.time()
        geradas = llm.chat([conversas[k] for k in validos], params, use_tqdm=False)
        saidas = [None] * len(lote)
        for k, g in zip(validos, geradas):
            saidas[k] = g
        dt = time.time() - t0
        por_seed: dict[int, list] = {}
        for (seed, q), ordem, s in zip(lote, ordens, saidas):
            if s is None:       # prompt maior que o contexto do modelo
                por_seed.setdefault(seed, []).append({
                    "MODELO": args.modelo, "REVISAO": cfg["revisao"], "MODO": pasta_modo.name, "SEED": seed,
                    "NU_ANO": q["NU_ANO"], "CO_ITEM": q["CO_ITEM"], "SG_AREA": q["SG_AREA"],
                    "TP_LINGUA": q["TP_LINGUA"], "TX_RESPOSTA_BRUTA": "", "TX_LETRA_MOSTRADA": None,
                    "TX_ORDEM": ordem, "TX_LETRA": None, "TX_REGRA_LETRA": None, "TX_GABARITO": q["TX_GABARITO"],
                    "IN_ACERTO": None, "QT_TOKENS_ENTRADA": None, "QT_TOKENS_SAIDA": 0, "TX_FIM": "prompt_longo",
                    "TEMPERATURA": args.temperatura, "TOP_P": args.top_p,
                    "VERSAO_PROMPT": VERSAO_PROMPT, "VERSAO_VLLM": vllm.__version__})
                continue
            o = s.outputs[0]
            mostrada, regra = extrair_letra(o.text)
            # letra mostrada -> letra original da prova
            letra = ordem["ABCDE".index(mostrada)] if mostrada else None
            anulada = bool(q["IN_ITEM_ABAN"])
            por_seed.setdefault(seed, []).append({
                "MODELO": args.modelo, "REVISAO": cfg["revisao"], "MODO": pasta_modo.name,
                "SEED": seed, "NU_ANO": q["NU_ANO"], "CO_ITEM": q["CO_ITEM"],
                "SG_AREA": q["SG_AREA"], "TP_LINGUA": q["TP_LINGUA"],
                "TX_RESPOSTA_BRUTA": o.text, "TX_LETRA_MOSTRADA": mostrada, "TX_ORDEM": ordem,
                "TX_LETRA": letra, "TX_REGRA_LETRA": regra,
                "TX_GABARITO": q["TX_GABARITO"],
                "IN_ACERTO": None if anulada or letra is None else int(letra == q["TX_GABARITO"]),
                "QT_TOKENS_ENTRADA": len(s.prompt_token_ids), "QT_TOKENS_SAIDA": len(o.token_ids),
                "TX_FIM": o.finish_reason, "TEMPERATURA": args.temperatura, "TOP_P": args.top_p,
                "VERSAO_PROMPT": VERSAO_PROMPT, "VERSAO_VLLM": vllm.__version__,
            })
        for seed, linhas in por_seed.items():
            pq.write_table(pa.Table.from_pylist(linhas),
                           pasta_modo / f"seed_{seed}" / f"parte_{n_parte[seed]:04d}.parquet", compression="zstd")
            n_parte[seed] += 1
        validas = sum(l["TX_LETRA"] is not None for ls in por_seed.values() for l in ls)
        print(f"  {len(lote)} respostas em {dt:.0f} s; letra válida em {validas}/{len(lote)}", flush=True)

    arq_meta = pasta_modo / "execucao.json"
    anteriores = json.loads(arq_meta.read_text()).get("seeds", []) if arq_meta.exists() else []
    meta = {"modelo": args.modelo, **cfg, "modo": pasta_modo.name, "embaralhar": args.embaralhar,
            "seeds": sorted(set(anteriores) | set(args.seeds)), "anos": args.anos,
            "temperatura": args.temperatura, "top_p": args.top_p, "versao_prompt": VERSAO_PROMPT,
            "versao_vllm": vllm.__version__, "instrucao": INSTRUCAO[args.modo]}
    arq_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
