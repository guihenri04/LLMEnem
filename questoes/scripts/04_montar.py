"""Monta a tabela final de questões: uma linha por item, com texto e alternativas.

Junta três fontes e grava questoes.parquet e questoes.jsonl:
- `maritaca-ai/enem` (2022–2024) e `eduagarcia/enem_challenge` (2009–2017),
  ligados ao CO_ITEM pelo gabarito (ver publicos.py);
- as questões extraídas do PDF: as edições 2018–2021 e 2025 inteiras e, em
  2022–2024, só os itens que o maritaca não traz. Entram as aceitas direto da
  extração automática e as revisadas por imagem (questoes/revisao/*.jsonl).

Antes de gravar, confere: nas edições com PDF, todo item do caderno azul
regular está presente; em todas, cada item aparece uma única vez, com
enunciado e cinco alternativas, sem caracteres inválidos.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import duckdb

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
sys.path.insert(0, str(AQUI))

from publicos import anos_maritaca, itens_regulares, ligar  # noqa: E402

RUIM = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f�]")
LINGUA = {"ingles": 0, "espanhol": 1, None: None}

COLUNAS = [
    ("NU_ANO", "INTEGER"), ("CO_ITEM", "VARCHAR"), ("SG_AREA", "VARCHAR"), ("TP_LINGUA", "INTEGER"),
    ("CO_PROVA", "VARCHAR"), ("CO_POSICAO", "INTEGER"), ("TX_GABARITO", "VARCHAR"),
    ("IN_ITEM_ABAN", "TINYINT"), ("CO_HABILIDADE", "INTEGER"),
    ("TX_TEXTO_APOIO", "VARCHAR"), ("TX_ENUNCIADO", "VARCHAR"),
    ("TX_ALTERNATIVA_A", "VARCHAR"), ("TX_ALTERNATIVA_B", "VARCHAR"), ("TX_ALTERNATIVA_C", "VARCHAR"),
    ("TX_ALTERNATIVA_D", "VARCHAR"), ("TX_ALTERNATIVA_E", "VARCHAR"),
    ("QT_FIGURAS", "INTEGER"), ("IN_DEPENDE_FIGURA", "TINYINT"), ("TP_ORIGEM_TEXTO", "VARCHAR"),
    ("TX_OBSERVACAO", "VARCHAR"), ("TX_ARQUIVO_IMAGEM", "VARCHAR"), ("TX_ID_FONTE", "VARCHAR"),
]


def limpo(texto: str | None) -> str | None:
    if texto is None:
        return None
    texto = unicodedata.normalize("NFC", texto)
    texto = "\n".join(re.sub(r"[ \t]+", " ", l).strip() for l in texto.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", texto).strip() or None


def identificador(q: dict) -> str:
    return f"{q['ano']}_{q['numero']:03d}" + (f"_{q['lingua'][:3]}" if q["lingua"] else "")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--trabalho", type=Path, default=RAIZ / "data" / "questoes_trabalho")
    ap.add_argument("--questoes", type=Path, default=AQUI.parent)
    ap.add_argument("--hf", type=Path, default=RAIZ / "data" / "questoes_hf",
                    help="pasta com maritaca/ e enem_challenge/ baixados do Hugging Face")
    ap.add_argument("--dados", type=Path, default=RAIZ / "enem_dados")
    args = ap.parse_args()
    itens_pq = args.dados / "itens" / "itens.parquet"
    provas_pq = args.dados / "provas" / "provas.parquet"

    base = {}
    for arq in sorted((args.trabalho / "extraido").glob("*_azul.json")):
        for q in json.loads(arq.read_text(encoding="utf-8")):
            base[identificador(q)] = q
    anos_pdf = {q["ano"] for q in base.values()}
    azul = itens_regulares(itens_pq, provas_pq)

    # datasets públicos: o maritaca entra antes e o PDF só completa o que falta
    publicas, avisos = ligar(args.hf, itens_pq, provas_pq, anos_fora=anos_pdf - anos_maritaca(args.hf),
                             regulares=set(azul))
    for a in avisos:
        print("aviso:", a)
    cobertos = {(q["ano"], q["co_item"]) for q in publicas}
    base = {i: q for i, q in base.items() if (q["ano"], q["co_item"]) not in cobertos}
    automaticas = {q["id"] for q in json.loads((args.trabalho / "automaticas.json").read_text(encoding="utf-8"))}
    revisadas = {}
    for arq in sorted((args.questoes / "revisao").glob("*.jsonl")):
        for linha in arq.read_text(encoding="utf-8").splitlines():
            if linha.strip():
                r = json.loads(linha)
                revisadas[r["id"]] = r

    problemas, linhas = [], []
    for i, q in sorted(base.items()):
        r = revisadas.get(i)
        if r is not None:
            origem, enunciado, alts = "revisada", r["enunciado"], r["alternativas"]
            apoio = r.get("texto_apoio")
            figuras, depende, obs = int(r.get("n_figuras") or 0), bool(r.get("depende_de_figura")), r.get("observacao")
        elif i in automaticas:
            origem, enunciado, alts = "automatica", q["enunciado"], q["alternativas"]
            apoio, figuras, depende, obs = None, 0, False, None
        else:
            problemas.append(f"{i}: sem revisão e fora da lista de automáticas")
            continue
        alts = {k: limpo(v) for k, v in alts.items()}
        enunciado, apoio = limpo(enunciado), limpo(apoio)
        if list(alts) != list("ABCDE") or not all(alts.values()):
            problemas.append(f"{i}: alternativas incompletas")
        if not enunciado or len(enunciado) < 15:
            problemas.append(f"{i}: enunciado vazio")
        if RUIM.search((enunciado or "") + " ".join(v or "" for v in alts.values()) + (apoio or "")):
            problemas.append(f"{i}: caractere inválido no texto")
        linhas.append([q["ano"], q["co_item"], q["area"], LINGUA[q["lingua"]], q["co_prova"], q["numero"],
                       q["gabarito"], int(q["anulada"]), q["habilidade"], apoio, enunciado,
                       *(alts.get(k) for k in "ABCDE"), figuras, int(depende), origem, limpo(obs), q["imagem"],
                       i])

    # ----------------------------------------------------------- datasets públicos
    for q in publicas:
        i = f"{q['id_fonte']}"
        if (q["ano"], q["co_item"]) not in azul:
            problemas.append(f"{i}: item {q['co_item']} não está no caderno azul regular")
            continue
        area, prova, pos, gab, aban, hab = azul[(q["ano"], q["co_item"])]
        alts = [limpo(a) for a in q["alternativas"]]
        enunciado = limpo(q["enunciado"])
        if len(alts) != 5 or not all(alts):
            problemas.append(f"{i}: alternativas incompletas")
        if not enunciado or len(enunciado) < 15:
            problemas.append(f"{i}: enunciado vazio")
        if RUIM.search((enunciado or "") + " ".join(a or "" for a in alts)):
            problemas.append(f"{i}: caractere inválido no texto")
        linhas.append([q["ano"], q["co_item"], area, q["lingua"], prova, pos, gab, int(aban or 0), hab,
                       None, enunciado, *alts, q["qt_figuras"], int(q["depende_figura"]), q["fonte"],
                       q.get("obs"), None, q["id_fonte"]])

    chaves = Counter((l[0], l[1]) for l in linhas)
    for chave, n in chaves.items():
        if n > 1:
            problemas.append(f"item {chave} aparece {n} vezes")
    sobra = sorted(set(revisadas) - set(base))
    if sobra:
        problemas.append(f"revisões sem questão correspondente: {sobra[:5]}")

    esperado = sorted(Counter(ano for ano, _ in azul if ano in anos_pdf).items())
    por_ano = Counter(l[0] for l in linhas)
    for ano, n in esperado:
        if por_ano[ano] != n:
            problemas.append(f"{ano}: {por_ano[ano]} questões, mas o caderno azul tem {n} itens")
    nulos = [l for l in linhas if l[2] is None or l[4] is None]
    if nulos:
        problemas.append(f"{len(nulos)} questões sem área ou caderno")

    if problemas:
        raise SystemExit("Não gravei a tabela:\n  " + "\n  ".join(problemas))

    con = duckdb.connect()
    con.execute("CREATE TABLE questoes (" + ", ".join(f"{n} {t}" for n, t in COLUNAS) + ")")
    con.executemany("INSERT INTO questoes VALUES (" + ", ".join("?" * len(COLUNAS)) + ")", linhas)
    destino = args.questoes / "questoes.parquet"
    con.execute(f"COPY (SELECT * FROM questoes ORDER BY NU_ANO, CO_POSICAO, TP_LINGUA) "
                f"TO '{destino}' (FORMAT parquet, COMPRESSION zstd)")
    nomes = [n for n, _ in COLUNAS]
    with open(args.questoes / "questoes.jsonl", "w", encoding="utf-8") as f:
        for l in sorted(linhas, key=lambda l: (l[0], l[5], l[3] if l[3] is not None else -1)):
            f.write(json.dumps(dict(zip(nomes, l)), ensure_ascii=False) + "\n")

    print(f"{len(linhas)} questões gravadas em {destino}")
    print(con.execute("""
        SELECT NU_ANO ano, count(*) questoes,
               count(*) FILTER (WHERE TP_ORIGEM_TEXTO LIKE '%/%') de_dataset,
               count(*) FILTER (WHERE TP_ORIGEM_TEXTO = 'revisada') revisadas,
               count(*) FILTER (WHERE QT_FIGURAS > 0) com_figura,
               count(*) FILTER (WHERE IN_DEPENDE_FIGURA = 1) dependem_da_figura,
               count(*) FILTER (WHERE IN_ITEM_ABAN = 1) anuladas,
               count(*) FILTER (WHERE TX_OBSERVACAO IS NOT NULL) com_observacao
        FROM questoes GROUP BY 1 ORDER BY 1""").df().to_string(index=False))


if __name__ == "__main__":
    main()
