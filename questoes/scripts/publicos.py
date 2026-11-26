"""Liga o texto dos datasets públicos de questões do ENEM aos itens do INEP.

- `maritaca-ai/enem`: 2022, 2023 e 2024, as 180 questões de cada edição (só a
  versão em inglês das questões de língua estrangeira), com as descrições de
  figura do caderno do ledor.
- `eduagarcia/enem_challenge`: 2009 a 2017 (e 2022–2023, que ficam de fora
  porque o maritaca cobre). Traz só as questões sem imagem, cerca de 115 por
  edição, com o texto de cada questão numa linha só.

Nenhum dos dois diz de qual caderno veio a numeração, e a posição que os
microdados dão ao item nem sempre é o número impresso (em 2016 e 2017 ela
segue outra ordem). Por isso a ligação é feita pelo gabarito: para cada bloco
de 45 questões do dataset, procura-se, entre os cadernos da aplicação regular,
o caderno e o deslocamento de numeração em que as respostas do dataset batem
com as do INEP. Com 5 letras e dezenas de questões por bloco, um encaixe por
acaso é impossível na prática.

Dois cuidados que a conferência com os PDFs mostrou serem necessários:
- O texto do maritaca é o do caderno do ledor (fórmulas por extenso, figuras
  descritas). Nesse caderno o INEP troca algumas questões por outras, que não
  estão na prova regular; o gabarito às vezes coincide. Por isso, no maritaca,
  o caderno do ledor tem preferência no empate, e a questão cujo item não está
  no caderno azul regular fica de fora (o item é outro).
- O "2015" do enem_challenge é a reaplicação (PPL) de 2015, não a prova
  regular: o texto das questões só aparece no caderno da reaplicação. Como só
  cadernos da aplicação regular são candidatos, essa edição fica de fora.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import duckdb

MINIMO_ACERTO = 0.9   # fração das respostas do bloco que tem de bater com o INEP

INGLES = set("the of and to is in that it for you are with on as be this was by not".split())
# só palavras que não existem em português, para o texto em volta não pesar
ESPANHOL = set("el la los las y en un una con es del su al lo más pero muy también está hay".split())


def _lingua(texto: str) -> int:
    palavras = re.findall(r"[a-záéíóúñ]+", texto.lower())
    ing = sum(p in INGLES for p in palavras)
    esp = sum(p in ESPANHOL for p in palavras)
    return 0 if ing >= esp else 1


def _maritaca(pasta: Path) -> list[dict]:
    questoes = []
    for arq in sorted(pasta.glob("20*.jsonl")):
        for linha in arq.read_text(encoding="utf-8").splitlines():
            q = json.loads(linha)
            descricoes = list(q.get("description") or [])
            texto = q["question"]
            # cada [[placeholder]] marca onde estava uma figura; entra a descrição do ledor
            partes = texto.split("[[placeholder]]")
            texto = partes[0]
            for i, resto in enumerate(partes[1:]):
                d = descricoes[i].strip() if i < len(descricoes) else "Descrição da imagem: (sem descrição no dataset)"
                texto += f"[{d}]" + resto
            sobra = descricoes[len(partes) - 1:]
            if sobra:
                texto = texto.rstrip() + "\n" + "\n".join(f"[{d.strip()}]" for d in sobra)
            texto = re.sub(r"^#+\s*", "", texto, flags=re.M)
            numero = int(q["id"].split("_")[1])
            questoes.append({
                "fonte": "maritaca-ai/enem", "id_fonte": f"{q['exam']}/{q['id']}", "ano": int(q["exam"]),
                "numero": numero, "enunciado": texto, "alternativas": list(q["alternatives"]),
                "gabarito": q["label"] if q["label"] in list("ABCDE") else None,
                "qt_figuras": len(q.get("figures") or []), "depende_figura": bool(q["IU"]),
                "lingua": _lingua(texto) if numero <= 5 else None,
            })
    return questoes


def _enem_challenge(arquivo: Path, anos_fora: set[int]) -> list[dict]:
    questoes = []
    for r in duckdb.sql(f"SELECT * FROM read_parquet('{arquivo}')").fetchall():
        id_, numero, exame, ano = r[0], r[1], r[2], int(r[3])
        if exame != str(ano) or ano in anos_fora:      # "2016_2" é a reaplicação
            continue
        texto, escolhas, gabarito = r[5], r[6], r[7]
        # um único caractere de controle no dataset (2011, questão 149, antes de um item de lista)
        texto = re.sub(r"[\x80-\x9f]", "", texto)
        questoes.append({
            "fonte": "eduagarcia/enem_challenge", "id_fonte": id_, "ano": ano, "numero": numero,
            "enunciado": texto, "alternativas": [t.strip() for t in escolhas["text"]],
            "gabarito": gabarito, "qt_figuras": 0, "depende_figura": False,
            "lingua": None,
        })
    return questoes


def anos_maritaca(pasta_hf: Path) -> set[int]:
    return {int(a.stem) for a in (pasta_hf / "maritaca").glob("20*.jsonl")}


def itens_regulares(itens: Path, provas: Path) -> dict[tuple[int, str], tuple]:
    """(ano, CO_ITEM) -> (área, CO_PROVA, posição, gabarito, anulado, habilidade) no caderno azul regular."""
    linhas = duckdb.connect().execute(f"""
        SELECT i.NU_ANO, i.CO_ITEM, i.SG_AREA, i.CO_PROVA, i.CO_POSICAO, i.TX_GABARITO, i.IN_ITEM_ABAN, i.CO_HABILIDADE
        FROM read_parquet('{itens}') i JOIN read_parquet('{provas}') p USING (NU_ANO, CO_PROVA)
        WHERE p.TP_APLICACAO = 'regular' AND lower(p.TX_COR) LIKE 'azul%' AND p.QT_PARTICIPANTES > 100000""").fetchall()
    return {(ano, item): tuple(resto) for ano, item, *resto in linhas}


def _itens(con, itens: Path, provas: Path, anos: list[int]):
    linhas = con.execute(f"""
        SELECT i.NU_ANO, i.CO_PROVA, i.SG_AREA, i.CO_POSICAO, i.TP_LINGUA, i.CO_ITEM, i.TX_GABARITO,
               p.TX_DESCRICAO_PROVA, p.QT_PARTICIPANTES
        FROM read_parquet('{itens}') i JOIN read_parquet('{provas}') p USING (NU_ANO, CO_PROVA)
        WHERE i.NU_ANO IN ({', '.join(map(str, anos))}) AND p.TP_APLICACAO = 'regular'""").fetchall()
    cadernos: dict[tuple, dict] = {}
    for ano, prova, area, pos, lingua, item, gab, desc, qt in linhas:
        c = cadernos.setdefault((ano, prova), {"area": area, "qt": qt or 0,
                                               "ledor": "ledor" in (desc or "").lower(), "pos": {}})
        c["pos"].setdefault(pos, []).append((lingua, item, gab))
    return cadernos


def ligar(pasta_hf: Path, itens: Path, provas: Path, anos_fora: set[int],
          regulares: set[tuple[int, str]]) -> tuple[list[dict], list[str]]:
    """Devolve as questões dos datasets com CO_ITEM e a lista de avisos.

    `regulares` traz os (ano, CO_ITEM) da prova regular; questão ligada a item
    fora desse conjunto (item trocado no caderno adaptado) fica de fora."""
    questoes = _maritaca(pasta_hf / "maritaca")
    anos_maritaca = {q["ano"] for q in questoes}
    questoes += _enem_challenge(pasta_hf / "enem_challenge" / "train.parquet", anos_fora | anos_maritaca)
    questoes = [q for q in questoes if q["ano"] not in anos_fora]
    anos = sorted({q["ano"] for q in questoes})
    con = duckdb.connect()
    cadernos = _itens(con, itens, provas, anos)
    avisos, ligadas = [], []

    blocos: dict[tuple, list[dict]] = {}
    for q in questoes:
        blocos.setdefault((q["fonte"], q["ano"], (q["numero"] - 1) // 45), []).append(q)
    for (fonte, ano, b), qs in sorted(blocos.items()):
        candidatos = []
        for (a, prova), c in cadernos.items():
            if a != ano:
                continue
            # deslocamentos possíveis: os que põem uma das 3 primeiras questões em alguma posição
            ks = {p - q["numero"] for q in qs[:3] for p in c["pos"]}
            for k in ks:
                ok = sum(any(g == q["gabarito"] for _, _, g in c["pos"].get(q["numero"] + k, []))
                         for q in qs if q["gabarito"])
                if ok:
                    prefere = c["ledor"] if fonte == "maritaca-ai/enem" else c["qt"] > 100000
                    candidatos.append((ok, prefere, c["qt"], prova, k))
        candidatos.sort(reverse=True)
        com_gabarito = sum(1 for q in qs if q["gabarito"])
        if not candidatos or candidatos[0][0] < MINIMO_ACERTO * com_gabarito:
            avisos.append(f"{fonte} {ano} bloco {b + 1}: nenhum caderno bate com o gabarito; {len(qs)} questões fora")
            continue
        ok, _, _, prova, k = candidatos[0]
        c = cadernos[(ano, prova)]
        for q in qs:
            opcoes = c["pos"].get(q["numero"] + k, [])
            if len(opcoes) > 1:
                # questão de língua estrangeira: inglês e espanhol dividem a posição.
                # Decide a língua do texto; o gabarito confirma quando os dois diferem.
                lingua = q["lingua"] if q["lingua"] is not None else _lingua(q["enunciado"])
                pelo_gabarito = [o for o in opcoes if o[2] == q["gabarito"]]
                if len(pelo_gabarito) == 1 and pelo_gabarito[0][0] != lingua:
                    avisos.append(f"{q['id_fonte']}: o texto parece da língua {lingua}, "
                                  f"mas o gabarito só bate com a {pelo_gabarito[0][0]}; fica o gabarito")
                    lingua = pelo_gabarito[0][0]
                opcoes = [o for o in opcoes if o[0] == lingua]
            if len(opcoes) != 1:
                avisos.append(f"{q['id_fonte']}: posição {q['numero'] + k} do caderno {prova} não define um item")
                continue
            lingua, item, gab = opcoes[0]
            if (ano, item) not in regulares:
                avisos.append(f"{q['id_fonte']}: o texto é do item {item}, que o caderno {prova} usa no lugar "
                              f"do item da prova regular; fica de fora")
                continue
            q = dict(q, co_item=item, lingua=lingua, prova_fonte=prova)
            if q["gabarito"] and gab and q["gabarito"] != gab and gab not in ("X", "*"):
                q["obs"] = f"gabarito do dataset ({q['gabarito']}) difere do INEP ({gab})"
                avisos.append(f"{q['id_fonte']}: {q['obs']}")
            ligadas.append(q)

    repetidos = [k for k, n in Counter((q["ano"], q["co_item"]) for q in ligadas).items() if n > 1]
    if repetidos:
        avisos.append(f"itens ligados a mais de uma questão: {repetidos[:5]}")
    return ligadas, avisos
