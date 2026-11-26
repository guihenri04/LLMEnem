"""Extrai as questões de cada caderno em PDF e liga cada uma ao item do INEP.

Para cada caderno listado em provas.tsv grava, na pasta de trabalho, um JSON
com as questões (texto, alternativas, CO_ITEM, gabarito). Para o caderno azul,
que é o de referência, grava também a imagem de cada questão e de cada página.

A ligação com o item é feita pela posição: o arquivo de itens do INEP diz qual
CO_ITEM está em cada posição de cada caderno. O gabarito em PDF do caderno
azul é lido e comparado com o do arquivo de itens, para garantir que o PDF e
os microdados falam do mesmo caderno.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import duckdb
import pymupdf

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

from decodificacao import DESCONHECIDO, SUSPEITO, Decodificador, vocabulario  # noqa: E402
from extrator import imagem_da_questao, ler_caderno, separar_questoes  # noqa: E402

RAIZ = AQUI.parent.parent
AREAS_DO_DIA = {1: ("LC", "CH"), 2: ("CN", "MT")}
LINGUAS = {0: "ingles", 1: "espanhol"}


def itens_do_caderno(con, itens, provas, ano: int, dia: int, cor: str) -> dict:
    """(posição, língua) -> item, para o caderno regular daquela cor."""
    linhas = con.execute(f"""
        SELECT i.CO_POSICAO, i.TP_LINGUA, i.CO_ITEM, i.SG_AREA, i.TX_GABARITO, i.IN_ITEM_ABAN, i.CO_PROVA, i.CO_HABILIDADE
        FROM read_parquet('{itens}') i
        JOIN read_parquet('{provas}') p USING (NU_ANO, CO_PROVA)
        WHERE i.NU_ANO = {ano} AND p.TP_APLICACAO = 'regular' AND p.QT_PARTICIPANTES > 100000
          AND lower(p.TX_COR) LIKE '{cor[:5]}%' AND i.SG_AREA IN {AREAS_DO_DIA[dia]}
        ORDER BY 1, 2""").fetchall()
    return {(pos, lingua): {"co_item": item, "area": area, "gabarito": gab, "anulada": bool(aban),
                            "co_prova": prova, "habilidade": hab}
            for pos, lingua, item, area, gab, aban, prova, hab in linhas}


def gabarito_do_pdf(caminho: Path) -> dict:
    """(posição, língua) -> letra, lido do PDF de gabarito."""
    texto = "\n".join(pg.get_text() for pg in pymupdf.open(caminho))
    fichas = re.findall(r"\b(\d{1,3}|[A-E]|Anulad[oa])\b", texto, re.I)
    gab, i = {}, 0
    while i < len(fichas):
        if fichas[i].isdigit():
            n, letras, j = int(fichas[i]), [], i + 1
            while j < len(fichas) and not fichas[j].isdigit():
                letras.append("X" if fichas[j].lower().startswith("anulad") else fichas[j].upper())
                j += 1
            if 1 <= n <= 180 and letras:
                if n <= 5 and len(letras) >= 2:
                    gab[(n, 0)], gab[(n, 1)] = letras[0], letras[1]
                else:
                    gab[(n, None)] = letras[0]
            i = j
        else:
            i += 1
    return gab


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pdfs", type=Path, default=RAIZ / "data" / "provas_enem")
    ap.add_argument("--trabalho", type=Path, default=RAIZ / "data" / "questoes_trabalho")
    ap.add_argument("--imagens", type=Path, default=AQUI.parent / "imagens")
    ap.add_argument("--dados", type=Path, default=RAIZ / "enem_dados")
    args = ap.parse_args()

    itens = args.dados / "itens" / "itens.parquet"
    provas = args.dados / "provas" / "provas.parquet"
    con = duckdb.connect()
    (args.trabalho / "extraido").mkdir(parents=True, exist_ok=True)
    cadernos = [l for l in csv.DictReader(open(AQUI / "provas.tsv", encoding="utf-8"), delimiter="\t")
                if l["tipo"] == "prova"]
    falhas = 0

    # 1ª passada, só texto: serve para aprender a troca de caracteres dos PDFs cifrados
    def texto(q) -> str:
        return q.enunciado + " " + " ".join(q.alternativas.values())

    bruto = {}       # (ano, cor) -> {co_item: texto}
    for c in cadernos:
        ano, dia, cor = int(c["ano"]), int(c["dia"]), c["cor"]
        _, paginas = ler_caderno(args.pdfs / f"{ano}_D{dia}_{cor}_prova.pdf")
        mapa = itens_do_caderno(con, itens, provas, ano, dia, cor)
        for q in separar_questoes(paginas):
            item = mapa.get((q.numero, (q.ocorrencia - 1) if (dia == 1 and q.numero <= 5) else None))
            if item and not q.compartilhado:
                bruto.setdefault((ano, cor == "azul"), {})[item["co_item"]] = texto(q)
    anos = sorted({a for a, _ in bruto})
    sujeira = {a: sum(bool(SUSPEITO.search(t)) for ref in (True, False) for t in bruto[(a, ref)].values())
               for a in anos}
    vocab = vocabulario(t for a in anos if sujeira[a] < 20 for ref in (True, False) for t in bruto[(a, ref)].values())
    decodificadores = {}
    for a in anos:
        if sujeira[a] < 20:
            continue
        pares = [(t, bruto[(a, False)][k]) for k, t in bruto[(a, True)].items() if k in bruto[(a, False)]]
        decodificadores[a] = Decodificador.aprender(pares, vocab)
        print(f"{a}: texto cifrado em {sujeira[a]} questões; tabela de troca com {len(decodificadores[a].mapa)} caracteres")

    for c in cadernos:
        ano, dia, cor = int(c["ano"]), int(c["dia"]), c["cor"]
        referencia = cor == "azul"
        nome = f"{ano}_D{dia}_{cor}"
        decod = decodificadores.get(ano)
        doc, paginas = ler_caderno(args.pdfs / f"{nome}_prova.pdf", decod)
        questoes = separar_questoes(paginas)
        mapa = itens_do_caderno(con, itens, provas, ano, dia, cor)
        avisos = []

        if referencia:
            oficial = gabarito_do_pdf(args.pdfs / f"{nome}_gabarito.pdf")
            difere = [k for k, v in mapa.items() if oficial.get(k) not in (v["gabarito"], None)
                      and not v["anulada"]]
            faltam = [k for k in mapa if k not in oficial]
            if difere or len(faltam) > 3:
                avisos.append(f"gabarito do PDF difere dos microdados em {len(difere)} posições "
                              f"{difere[:8]} e não traz {len(faltam)}")
            pasta = args.imagens / str(ano)
            pasta.mkdir(parents=True, exist_ok=True)
            pasta_pag = args.imagens / "paginas"
            pasta_pag.mkdir(parents=True, exist_ok=True)
            for pg in doc:
                pg.get_pixmap(dpi=100, alpha=False).save(pasta_pag / f"{nome}_p{pg.number + 1:02d}.png")

        saida, usados = [], set()
        apoio = {}      # número da questão -> texto de apoio compartilhado
        for q in questoes:
            if q.compartilhado:
                de, ate = q.compartilhado
                reg = {"de": de, "ate": ate, "texto": q.enunciado,
                       "paginas": sorted({pn + 1 for pn, _, _ in q.segmentos})}
                if referencia:
                    arq = args.imagens / str(ano) / f"{ano}_apoio_{de:03d}_{ate:03d}.png"
                    imagem_da_questao(doc, q, arq)
                    reg["imagem"] = str(arq.relative_to(args.imagens.parent))
                for n in range(de, ate + 1):
                    apoio[n] = reg
        for q in questoes:
            if q.compartilhado:
                continue
            lingua = (q.ocorrencia - 1) if (dia == 1 and q.numero <= 5) else None
            chave = (q.numero, lingua)
            item = mapa.get(chave)
            if item is None or chave in usados:
                avisos.append(f"questão {q.numero} (ocorrência {q.ocorrencia}) sem item correspondente")
                continue
            usados.add(chave)
            if DESCONHECIDO in texto(q) or SUSPEITO.search(texto(q)):
                q.avisos.append("texto com caracteres não decodificados")
            reg = {"ano": ano, "dia": dia, "cor": cor, "numero": q.numero,
                   "lingua": LINGUAS.get(lingua), **item,
                   "texto_apoio": apoio.get(q.numero),
                   "enunciado": q.enunciado, "alternativas": q.alternativas,
                   "paginas": sorted({pn + 1 for pn, _, _ in q.segmentos}),
                   "n_imagens": q.n_imagens, "n_tracos": q.n_tracos,
                   "n_contornos": q.n_contornos, "avisos": q.avisos}
            if referencia:
                sufixo = f"_{LINGUAS[lingua][:3]}" if lingua is not None else ""
                arq = args.imagens / str(ano) / f"{ano}_{q.numero:03d}{sufixo}.png"
                imagem_da_questao(doc, q, arq)
                reg["imagem"] = str(arq.relative_to(args.imagens.parent))
            saida.append(reg)
        sem_questao = sorted(k[0] for k in mapa if k not in usados)
        if sem_questao:
            avisos.append(f"itens sem questão no PDF: posições {sem_questao}")
        if avisos:
            falhas += 1
        with open(args.trabalho / "extraido" / f"{nome}.json", "w", encoding="utf-8") as f:
            json.dump(saida, f, ensure_ascii=False, indent=1)
        completas = sum(1 for r in saida if not r["avisos"])
        print(f"{nome}: {len(saida)} questões ligadas a itens ({len(mapa)} itens no caderno), "
              f"{completas} sem aviso" + ("".join(f"\n    AVISO: {a}" for a in avisos)))

    if falhas:
        raise SystemExit(f"{falhas} cadernos com aviso de ligação.")


if __name__ == "__main__":
    main()
