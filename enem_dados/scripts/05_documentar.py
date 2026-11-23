#!/usr/bin/env python3
"""Etapa 5: gera a documentação do pacote a partir do que foi de fato gravado.

Escreve na raiz do pacote:
  dicionario.csv   uma linha por coluna de cada tabela: tipo, descrição, anos
                   em que existe e se a codificação muda de um ano para outro;
  categorias.csv   o significado de cada código de cada coluna categórica, ano
                   a ano, tirado dos dicionários do INEP;
  perguntas.csv    o enunciado de cada pergunta dos questionários, ano a ano;
  README.md        visão geral, avisos e instruções de uso.

(O correcoes.csv, com os valores alterados em relação ao INEP, é gravado pelo
02_padronizar.py.)

Nada aqui é digitado à mão além dos textos fixos do README: nomes, tipos e
anos saem do mapa de esquema e do registro da etapa 2, e as descrições saem
dos dicionários do INEP. Assim a documentação não fica desatualizada.
"""

from __future__ import annotations

import csv
import datetime
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comum import argumentos, ler_esquema, ler_manifesto, nome_questionario, pontuar  # noqa: E402
from dicionarios_inep import ler_dicionarios  # noqa: E402

TIPOS_LEGIVEIS = {
    "codigo": "texto (código)", "texto": "texto", "vetor": "texto (sequência)",
    "inteiro": "inteiro", "indicador": "inteiro (0 ou 1)", "decimal": "decimal",
}

# colunas das tabelas que o pacote monta (não vêm prontas do INEP)
DERIVADAS = {
    "provas": {
        "NU_ANO": "Ano da edição do ENEM.",
        "CO_PROVA": "Código do caderno de prova, como aparece em itens.CO_PROVA e em resultados.CO_PROVA_CN/CH/LC/MT.",
        "SG_AREA": "Área do caderno: CN, CH, LC ou MT.",
        "TX_COR": "Cor do caderno segundo o arquivo de itens. NULL quando o caderno não tem itens.",
        "TX_DESCRICAO_PROVA": "Rótulo que o dicionário do INEP dá ao caderno. NULL quando o dicionário do ano não lista o código.",
        "TP_APLICACAO": "Aplicação a que o caderno pertence: 'regular', 'reaplicacao' (reaplicação e PPL), 'digital' ou 'belem' (2025). NULL quando não foi possível determinar.",
        "TP_FONTE_APLICACAO": "De onde veio TP_APLICACAO: 'dicionario' ou 'inferida' (caderno sem rótulo que compartilha os itens com cadernos rotulados).",
        "QT_ITENS": "Número de linhas do caderno na tabela de itens. Zero quando o INEP não publicou itens sob este código.",
        "CO_PROVA_ITENS": "Código sob o qual os itens deste caderno estão na tabela de itens. Igual a CO_PROVA quando o caderno tem itens; quando não tem (ou quando os itens publicados sob o código não correspondem à prova, ver correcoes.csv), é o código de um caderno do mesmo ano e área com gabarito idêntico; NULL se não há nenhum.",
        "QT_PARTICIPANTES": "Número de linhas de resultados que trazem este código de prova.",
    },
    "itens_unicos": {
        "CO_ITEM": "Código do item. Chave da tabela.",
        "SG_AREA": "Área do item: CN, CH, LC ou MT.",
        "TP_LINGUA": "Língua estrangeira do item (0 inglês, 1 espanhol). NULL nos demais itens.",
        "TX_GABARITO": "Gabarito do item, já com as correções de correcoes.csv. 'X' quando o item foi anulado.",
        "CO_HABILIDADE": "Número da habilidade na matriz de referência. Quando um ano não informa a habilidade e outro informa, vale a informada.",
        "NU_PARAM_A": "Parâmetro de discriminação da TRI. NULL nos itens anulados.",
        "NU_PARAM_B": "Parâmetro de dificuldade da TRI. NULL nos itens anulados.",
        "NU_PARAM_C": "Parâmetro de acerto ao acaso da TRI. NULL nos itens anulados.",
        "IN_ITEM_ABAN": "1 se o item foi anulado (abandonado).",
        "TX_MOTIVO_ABAN": "Motivo da anulação, como escrito pelo INEP.",
        "IN_ITEM_ADAPTADO": "1 se o item aparece em algum caderno adaptado.",
        "IN_SOMENTE_ADAPTADO": "1 se o item aparece só em cadernos adaptados.",
        "IN_APLICACAO_REGULAR": "1 se o item aparece em algum caderno da aplicação regular.",
        "IN_APLICACAO_REAPLICACAO": "1 se o item aparece em algum caderno de reaplicação ou PPL.",
        "IN_APLICACAO_DIGITAL": "1 se o item aparece em algum caderno da prova digital.",
        "IN_APLICACAO_BELEM": "1 se o item aparece em algum caderno da aplicação de Belém, Ananindeua e Marituba (2025).",
        "IN_APLICACAO_DESCONHECIDA": "1 se o item aparece em algum caderno cuja aplicação não foi identificada.",
        "NU_ANO_PRIMEIRO": "Primeiro ano em que o item aparece.",
        "NU_ANO_ULTIMO": "Último ano em que o item aparece.",
        "TX_ANOS": "Anos em que o item aparece, separados por ponto e vírgula.",
        "QT_PROVAS": "Número de cadernos em que o item aparece.",
        "QT_VERSOES": "Número de combinações diferentes de área, língua, gabarito, habilidade, parâmetros e anulação com que o item aparece. O normal é 1.",
        "IN_DIVERGENTE": "1 se QT_VERSOES > 1. A linha traz a versão mais frequente; as outras estão em itens_divergentes.csv.",
    },
}
TIPOS_DERIVADAS = {
    "itens_unicos": {"CO_ITEM": "codigo", "SG_AREA": "codigo", "TX_GABARITO": "codigo",
                     "TX_MOTIVO_ABAN": "texto", "TX_ANOS": "texto", "NU_PARAM_A": "decimal",
                     "NU_PARAM_B": "decimal", "NU_PARAM_C": "decimal"},
}


def faixas(anos) -> str:
    anos = sorted(set(anos))
    partes, inicio, anterior = [], None, None
    for ano in anos + [None]:
        if inicio is None:
            inicio = ano
        elif ano is None or ano != anterior + 1:
            partes.append(str(inicio) if inicio == anterior else f"{inicio}-{anterior}")
            inicio = ano
        anterior = ano
    return ", ".join(partes)


def normal(texto: str) -> str:
    sem = "".join(c for c in unicodedata.normalize("NFD", texto.lower())
                  if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", sem).strip()


def comparar_categorias(por_ano: dict[int, list]) -> str:
    """Diz se os códigos de uma coluna categórica querem dizer a mesma coisa em todos os anos."""
    versoes = {ano: tuple(sorted((c, normal(r)) for c, r in cats if c)) for ano, cats in por_ano.items()}
    versoes = {a: v for a, v in versoes.items() if v}
    if not versoes:
        return ""
    if len(set(versoes.values())) == 1:
        return "iguais em todos os anos"
    if len({tuple(c for c, _ in v) for v in versoes.values()}) == 1:
        return "mesmos códigos, rótulos com redação diferente"
    return "códigos diferentes entre anos"


def tamanho_legivel(pasta: Path) -> str:
    total = sum(f.stat().st_size for f in pasta.rglob("*") if f.is_file())
    for unidade in ("B", "KB", "MB", "GB"):
        if total < 1024 or unidade == "GB":
            if unidade in ("B", "KB"):
                return f"{total:.0f} {unidade}"
            return f"{total:.1f} {unidade}".replace(".", ",")
        total /= 1024


def main() -> None:
    args = argumentos(__doc__.split("\n")[0]).parse_args()
    esquema = ler_esquema()
    manifesto = ler_manifesto(args.trabalho)
    padronizacao = json.loads((args.trabalho / "padronizacao.json").read_text(encoding="utf-8"))
    validacao_caminho = args.trabalho / "validacao.json"
    validacao = json.loads(validacao_caminho.read_text(encoding="utf-8")) if validacao_caminho.exists() else None

    # dicionários do INEP: (ano, tabela bruta, variável) -> entrada
    inep = {}
    for v in ler_dicionarios(args.trabalho / "dicionarios"):
        inep[(v["ano"], v["tabela"], v["variavel"])] = v

    particoes = defaultdict(dict)   # tabela -> ano -> partição
    for t in padronizacao["particoes"].values():
        particoes[t["tabela"]][t["ano"]] = t

    def entrada_inep(tabela: str, ano: int, coluna: str):
        t = particoes[tabela][ano]
        bruta = manifesto[t["bruto"]]["tabela"]
        original = t["mapa"][coluna]
        achado = inep.get((ano, bruta, original))
        if achado is None and nome_questionario(original):
            # o dicionário às vezes escreve Q01 onde o CSV traz Q1
            for (a, b, variavel), v in inep.items():
                if a == ano and b == bruta and nome_questionario(variavel) == coluna:
                    return v
        return achado

    # valores que o pacote alterou em relação ao INEP (gravado pela etapa 2)
    with open(args.pacote / "correcoes.csv", encoding="utf-8", newline="") as f:
        correcoes = list(csv.DictReader(f))
    n_correcoes = len(correcoes)
    corrigidas = {(r["tabela"], r["coluna"]) for r in correcoes}

    derivadas_itens = esquema["tabelas"]["itens"].get("derivadas", {})
    linhas_dic, linhas_cat, linhas_perg = [], [], []
    sem_descricao, sem_enunciado = [], []

    for tabela, colunas in padronizacao["colunas"].items():
        if tabela == "provas":
            continue
        anos_tabela = sorted(particoes[tabela])
        for coluna, tipo in colunas:
            if coluna in derivadas_itens and tabela == "itens":
                linhas_dic.append([tabela, coluna, TIPOS_LEGIVEIS[tipo], derivadas_itens[coluna]["descricao"],
                                   faixas(anos_tabela), "calculada pelo pacote", "", "", ""])
                continue
            anos = [a for a in anos_tabela if coluna in particoes[tabela][a]["mapa"]]
            nomes = defaultdict(list)
            for a in anos:
                original = particoes[tabela][a]["mapa"][coluna]
                if original != coluna:
                    nomes[original].append(a)
            nomes_txt = "; ".join(f"{n} ({faixas(a)})" for n, a in sorted(nomes.items()))
            eh_pergunta = bool(nome_questionario(coluna)) and esquema["tabelas"][tabela].get("questionario")

            # os códigos de prova mudam todo ano por definição e já estão na tabela `provas`
            eh_prova = coluna.startswith("CO_PROVA")
            categorias = {}
            descricao = ""
            for a in anos:
                e = entrada_inep(tabela, a, coluna)
                if e is None:
                    if eh_pergunta:
                        sem_enunciado.append(f"{tabela}.{coluna} {a}")
                    continue
                descricao = e["descricao"] or descricao      # fica a do ano mais recente
                if not eh_prova:
                    categorias[a] = e["categorias"]
                    for codigo, rotulo in e["categorias"]:
                        linhas_cat.append([tabela, coluna, a, codigo, rotulo])
                if eh_pergunta:
                    linhas_perg.append([tabela, coluna, a, particoes[tabela][a]["mapa"][coluna], e["descricao"]])

            origem = "INEP"
            observacao = ""
            if not anos and coluna == "NU_ANO":
                anos = anos_tabela
                origem = "calculada pelo pacote"
                descricao = "Ano da edição do ENEM. O arquivo do INEP não traz a coluna; é preenchida com o ano do arquivo."
            if eh_pergunta:
                descricao = ("Pergunta do questionário. O enunciado e as alternativas mudam de um ano "
                             "para outro: ver perguntas.csv e categorias.csv.")
            if coluna in esquema.get("descricoes", {}):
                descricao = esquema["descricoes"][coluna]
            if not descricao:
                sem_descricao.append(f"{tabela}.{coluna}")
            if tipo == "vetor":
                observacao = "Sequência em que cada caractere corresponde a uma questão; os espaços são preservados."
            if eh_prova:
                observacao = "Os códigos mudam a cada ano. A descrição de cada caderno está na tabela provas."
            if (tabela, coluna) in corrigidas:
                observacao = (observacao + " " if observacao else "") + \
                    "Alguns valores foram corrigidos pelo pacote: ver correcoes.csv."
            linhas_dic.append([tabela, coluna, TIPOS_LEGIVEIS[tipo], descricao, faixas(anos), origem,
                               nomes_txt, "" if eh_pergunta else comparar_categorias(categorias), observacao])

    for tabela, descricoes in DERIVADAS.items():
        tipos = dict(map(tuple, padronizacao["colunas"].get(tabela, [])))
        for coluna, descricao in descricoes.items():
            tipo = tipos.get(coluna) or TIPOS_DERIVADAS.get(tabela, {}).get(coluna) \
                or ("indicador" if coluna.startswith("IN_") else "inteiro")
            linhas_dic.append([tabela, coluna, TIPOS_LEGIVEIS[tipo], descricao,
                               faixas(particoes["itens"]), "calculada pelo pacote", "", "", ""])

    def gravar(nome: str, cabecalho: list, linhas: list) -> None:
        with open(args.pacote / nome, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cabecalho)
            w.writerows(linhas)

    gravar("dicionario.csv",
           ["tabela", "coluna", "tipo", "descricao", "anos", "origem",
            "nome_no_inep_quando_diferente", "categorias_entre_anos", "observacao"], linhas_dic)
    gravar("categorias.csv", ["tabela", "coluna", "ano", "codigo", "rotulo"], linhas_cat)
    gravar("perguntas.csv", ["tabela", "coluna", "ano", "nome_no_inep", "enunciado"], linhas_perg)

    # --- README -------------------------------------------------------------
    linhas_tabela = defaultdict(int)
    for t in padronizacao["particoes"].values():
        linhas_tabela[t["tabela"]] += manifesto[t["bruto"]]["linhas_parquet"]
    resumo = []
    ordem = ["itens", "itens_unicos", "provas", "participantes", "resultados",
             "redacao_avaliadores", "habitos_estudo"]
    uma_linha_por = {
        "itens": "item em cada caderno", "itens_unicos": "código de item (CO_ITEM)",
        "provas": "caderno de prova", "participantes": "inscrito", "resultados": "inscrito",
        "redacao_avaliadores": "inscrito", "habitos_estudo": "inscrito",
    }
    conteudo = {
        "itens": "gabarito, habilidade, parâmetros da TRI e aplicação de cada item",
        "itens_unicos": "os mesmos atributos, sem repetir o item por caderno",
        "provas": "cor, aplicação e número de participantes de cada caderno",
        "participantes": "perfil e questionário socioeconômico",
        "resultados": "escola, presença, cadernos, notas, respostas e redação",
        "redacao_avaliadores": "notas da redação por avaliador",
        "habitos_estudo": "questionário de hábitos de estudo na pandemia",
    }
    import duckdb
    con = duckdb.connect()
    for tabela in ordem:
        pasta = args.pacote / tabela
        if not pasta.exists():
            continue
        n = con.execute(f"SELECT count(*) FROM read_parquet('{pasta}/**/*.parquet')").fetchone()[0]
        anos = sorted(particoes[tabela]) if tabela in particoes else sorted(particoes["itens"])
        resumo.append(f"| `{tabela}/` | {uma_linha_por[tabela]} | {conteudo[tabela]} | "
                      f"{faixas(anos)} | {pontuar(f'{n:,}')} | {tamanho_legivel(pasta)} |")
    n_colunas = {t: len(c) for t, c in padronizacao["colunas"].items()}

    if validacao:
        n_ok = sum(1 for c in validacao["checagens"] if c[1] == "OK")
        n_aviso = sum(1 for c in validacao["checagens"] if c[1] == "AVISO")
        n_falha = sum(1 for c in validacao["checagens"] if c[1] == "FALHA")
        situacao = (f"A última validação terminou com {n_ok} checagens OK, {n_aviso} com aviso e "
                    f"{n_falha} com falha. O detalhe está em `relatorio_validacao.md`.")
    else:
        situacao = "A validação ainda não foi rodada (`scripts/04_validar.py`)."

    anos_todos = sorted(particoes["itens"])
    modelo = (Path(__file__).resolve().parent / "README.modelo.md").read_text(encoding="utf-8")
    texto = (modelo
             .replace("{{ANO_INICIAL}}", str(anos_todos[0]))
             .replace("{{ANO_FINAL}}", str(anos_todos[-1]))
             .replace("{{TABELAS}}", "\n".join(resumo))
             .replace("{{VALIDACAO}}", situacao)
             .replace("{{N_CORRECOES}}", str(n_correcoes))
             .replace("{{N_COLUNAS_PARTICIPANTES}}", str(n_colunas["participantes"]))
             .replace("{{N_COLUNAS_RESULTADOS}}", str(n_colunas["resultados"]))
             .replace("{{DATA}}", datetime.date.today().isoformat()))
    faltou = re.findall(r"\{\{[A-Z_]+\}\}", texto)
    if faltou:
        raise SystemExit(f"README.modelo.md tem marcadores sem valor: {faltou}")
    (args.pacote / "README.md").write_text(texto, encoding="utf-8")

    print(f"ok dicionario.csv: {len(linhas_dic)} colunas documentadas")
    print(f"ok categorias.csv: {len(linhas_cat):,} códigos")
    print(f"ok perguntas.csv: {len(linhas_perg):,} perguntas (por ano)")
    if sem_descricao:
        print(f"AVISO: {len(sem_descricao)} colunas sem descrição no dicionário do INEP: "
              + ", ".join(sem_descricao[:20]))
    if sem_enunciado:
        print(f"AVISO: {len(sem_enunciado)} perguntas sem enunciado no dicionário do INEP: "
              + ", ".join(sem_enunciado[:20]))
    print("Etapa 5 concluída.")


if __name__ == "__main__":
    main()
