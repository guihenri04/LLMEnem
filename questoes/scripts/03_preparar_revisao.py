"""Decide quais questões vão para revisão por imagem e monta os lotes.

Uma questão é aceita direto da extração automática quando é de Linguagens ou
Humanas, não tem figura, tabela, texto de apoio nem aviso, vem de um PDF sem
texto cifrado e o texto extraído é idêntico nos dois cadernos (a questão está
em posições e vizinhanças diferentes em cada um, então um erro de recorte não
se repete). Todas as outras vão para revisão: um revisor compara o rascunho
com a imagem da questão, corrige e descreve as figuras.

Nas edições que o `maritaca-ai/enem` cobre (2022–2024), só entram os itens
que ele não traz (as questões de espanhol e as trocadas no caderno do ledor).

Grava em <trabalho>/lotes um JSON por lote e, em <trabalho>/automaticas.json,
as questões aceitas sem revisão.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
TAMANHO_LOTE = 50
sys.path.insert(0, str(AQUI))

from publicos import anos_maritaca, itens_regulares, ligar  # noqa: E402


def normal(q: dict) -> str:
    t = q["enunciado"] + " || " + " | ".join(f"{k}) {v}" for k, v in q["alternativas"].items())
    return re.sub(r"\s+", " ", t).strip()


def identificador(q: dict) -> str:
    return f"{q['ano']}_{q['numero']:03d}" + (f"_{q['lingua'][:3]}" if q["lingua"] else "")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--trabalho", type=Path, default=RAIZ / "data" / "questoes_trabalho")
    ap.add_argument("--questoes", type=Path, default=AQUI.parent)
    ap.add_argument("--hf", type=Path, default=RAIZ / "data" / "questoes_hf")
    ap.add_argument("--dados", type=Path, default=RAIZ / "enem_dados")
    args = ap.parse_args()

    azul, outro = {}, {}
    for arq in sorted((args.trabalho / "extraido").glob("*.json")):
        for q in json.loads(arq.read_text(encoding="utf-8")):
            (azul if q["cor"] == "azul" else outro)[(q["ano"], q["co_item"])] = q
    # edições em que o PDF traz texto cifrado: muitas questões com caracteres sem decodificar
    sujas = Counter(ano for (ano, _), q in azul.items() if "texto com caracteres não decodificados" in q["avisos"])
    cifrados = {ano for ano, n in sujas.items() if n >= 30}

    # itens que o maritaca já traz não precisam do PDF
    itens_pq, provas_pq = args.dados / "itens" / "itens.parquet", args.dados / "provas" / "provas.parquet"
    anos_pdf = {ano for ano, _ in azul}
    publicas, _ = ligar(args.hf, itens_pq, provas_pq, anos_fora=anos_pdf - anos_maritaca(args.hf),
                        regulares=set(itens_regulares(itens_pq, provas_pq)))
    cobertos = {(q["ano"], q["co_item"]) for q in publicas if q["ano"] in anos_pdf}
    azul = {k: q for k, q in azul.items() if k not in cobertos}
    print(f"{len(cobertos)} itens cobertos pelo maritaca ficam fora da extração.")

    lotes, automaticas, motivos = defaultdict(list), [], Counter()
    for chave, q in sorted(azul.items(), key=lambda kv: (kv[1]["ano"], kv[1]["numero"], kv[1]["lingua"] or "")):
        par = outro.get(chave)
        porque = []
        if q["area"] in ("CN", "MT"):
            porque.append("área com fórmulas")
        if q["ano"] in cifrados:
            porque.append("PDF com texto cifrado")
        if q["n_imagens"]:
            porque.append("tem figura")
        if q["n_tracos"] >= 3:
            porque.append("tem tabela ou moldura")
        if q["texto_apoio"]:
            porque.append("usa texto de apoio compartilhado")
        porque += q["avisos"]
        if par is None or normal(q) != normal(par):
            porque.append("texto difere do segundo caderno")
        q["id"] = identificador(q)
        if not porque:
            automaticas.append(q)
            continue
        for p in porque:
            motivos[p] += 1
        lotes[(q["ano"], q["area"])].append({
            "id": q["id"], "numero": q["numero"], "lingua": q["lingua"], "area": q["area"],
            "imagem": str((args.questoes / q["imagem"]).resolve()),
            "paginas": [str((args.questoes / "imagens" / "paginas" /
                             f"{q['ano']}_D{q['dia']}_azul_p{p:02d}.png").resolve()) for p in q["paginas"]],
            "motivos": porque,
            "rascunho": {"enunciado": q["enunciado"], "alternativas": q["alternativas"],
                         "texto_apoio": (q["texto_apoio"] or {}).get("texto"),
                         "imagem_texto_apoio": str((args.questoes / q["texto_apoio"]["imagem"]).resolve())
                         if q["texto_apoio"] else None},
        })

    # junta Linguagens e Humanas do mesmo ano quando cabem num lote só
    for ano in sorted({a for a, _ in lotes}):
        lc, ch = lotes.get((ano, "LC"), []), lotes.get((ano, "CH"), [])
        if lc and ch and len(lc) + len(ch) <= TAMANHO_LOTE:
            lotes[(ano, "LC+CH")] = lc + ch
            del lotes[(ano, "LC")], lotes[(ano, "CH")]

    pasta = args.trabalho / "lotes"
    pasta.mkdir(parents=True, exist_ok=True)
    for velho in pasta.glob("*.json"):
        velho.unlink()
    for (ano, area), qs in sorted(lotes.items()):
        nome = f"{ano}_{area.replace('+', '_')}"
        (pasta / f"{nome}.json").write_text(json.dumps(qs, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"lote {nome}: {len(qs)} questões")
    (args.trabalho / "automaticas.json").write_text(
        json.dumps(automaticas, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(len(v) for v in lotes.values())
    print(f"\n{total} questões para revisão em {len(lotes)} lotes; {len(automaticas)} aceitas direto.")
    for m, n in motivos.most_common():
        print(f"  {n:4d}  {m}")


if __name__ == "__main__":
    main()
