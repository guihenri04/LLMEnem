"""Confere o arquivo de revisão de um lote: formato, cobertura e desvios do rascunho.

Uso:  conferir_revisao.py <lote> [<lote> ...]     (sem argumento: todos os lotes)
"""

from __future__ import annotations

import difflib
import json
import re
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
LOTES = RAIZ / "data" / "questoes_trabalho" / "lotes"
REVISAO = AQUI.parent / "revisao"
RUIM = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f�]")


def ler_revisao(lote: str) -> tuple[dict, list[str]]:
    erros, feitas = [], {}
    arq = REVISAO / f"{lote}.jsonl"
    if not arq.exists():
        return {}, [f"não existe {arq}"]
    for n, linha in enumerate(arq.read_text(encoding="utf-8").splitlines(), 1):
        if not linha.strip():
            continue
        try:
            r = json.loads(linha)
        except json.JSONDecodeError as e:
            erros.append(f"linha {n}: JSON inválido ({e})")
            continue
        feitas[r.get("id")] = r          # se a questão aparece duas vezes, vale a última
    return feitas, erros


def conferir(lote: str) -> int:
    pedido = json.loads((LOTES / f"{lote}.json").read_text(encoding="utf-8"))
    feitas, erros = ler_revisao(lote)
    avisos = []
    ids = {q["id"] for q in pedido}
    for extra in sorted(set(feitas) - ids):
        erros.append(f"{extra}: id que não está no lote")
    for q in pedido:
        r = feitas.get(q["id"])
        if r is None:
            erros.append(f"{q['id']}: falta")
            continue
        alt = r.get("alternativas")
        if not isinstance(alt, dict) or list(alt) != list("ABCDE"):
            erros.append(f"{q['id']}: alternativas devem ser A, B, C, D, E nesta ordem")
            continue
        if any(not isinstance(v, str) or not v.strip() for v in alt.values()):
            erros.append(f"{q['id']}: alternativa vazia")
        if not isinstance(r.get("enunciado"), str) or len(r["enunciado"].strip()) < 15:
            erros.append(f"{q['id']}: enunciado vazio ou curto demais")
            continue
        for campo in ("n_figuras", "depende_de_figura", "observacao"):
            if campo not in r:
                erros.append(f"{q['id']}: falta o campo {campo}")
        tudo = r["enunciado"] + " ".join(alt.values()) + (r.get("texto_apoio") or "")
        if RUIM.search(tudo):
            erros.append(f"{q['id']}: sobrou caractere inválido (� ou de controle)")
        if re.match(r"\s*quest[ãa]o\s+\d+", r["enunciado"], re.I):
            erros.append(f"{q['id']}: o enunciado começa com o cabeçalho 'Questão N'")
        if q["rascunho"]["texto_apoio"] and not r.get("texto_apoio"):
            erros.append(f"{q['id']}: falta o texto_apoio")
        if any(re.match(r"^[A-E][\s).]", v) and len(v) > 3 for v in alt.values()) and \
                [v[0] for v in alt.values()] == list("ABCDE"):
            erros.append(f"{q['id']}: as alternativas trazem a letra na frente")
        if r.get("n_figuras", 0) != tudo.count("[Descrição da imagem"):
            avisos.append(f"{q['id']}: n_figuras = {r.get('n_figuras')}, mas há "
                          f"{tudo.count('[Descrição da imagem')} descrições no texto")
        ras = q["rascunho"]["enunciado"]
        if not RUIM.search(ras) and "[Descrição" not in r["enunciado"] and len(ras) > 200:
            a, b = (re.sub(r"\W+", "", t).lower() for t in (ras, r["enunciado"]))
            s = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
            if s < 0.85:
                avisos.append(f"{q['id']}: enunciado bem diferente do rascunho (semelhança {s:.2f}); confira")
    print(f"{lote}: {len(pedido)} pedidas, {len(ids & set(feitas))} feitas, {len(erros)} erros, {len(avisos)} avisos")
    for e in erros:
        print(f"  ERRO  {e}")
    for a in avisos:
        print(f"  aviso {a}")
    return len(erros)


if __name__ == "__main__":
    lotes = sys.argv[1:] or sorted(p.stem for p in LOTES.glob("*.json"))
    sys.exit(1 if sum(conferir(l) for l in lotes) else 0)
