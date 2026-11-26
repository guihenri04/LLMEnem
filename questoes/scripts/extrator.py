"""Lê um caderno de prova do ENEM em PDF e separa as questões.

Cada questão começa num cabeçalho "Questão N" e vai até o cabeçalho seguinte.
A maior parte das páginas tem duas colunas, mas há questões que ocupam a
largura toda, às vezes na mesma página de questões em coluna. Por isso cada
página é dividida em "caixas" na ordem de leitura: uma faixa larga vira uma
caixa, uma faixa de duas colunas vira duas (esquerda, depois direita). A
questão é o trecho entre o seu cabeçalho e o próximo, andando pelas caixas.

Para cada questão o módulo devolve o texto (enunciado e alternativas A–E), os
retângulos que ela ocupa nas páginas e contagens de figuras e traços, e sabe
gerar uma imagem só daquela questão.

As letras das alternativas vêm numa fonte própria (a letra dentro do círculo),
o que permite achá-las sem depender do texto.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

import pymupdf

RUIDO = re.compile(
    r"(ENEM ?20\d\d){3,}|ENEN20|^\*\w+\*$|\.indb|^\d{2}/\d{2}/\d{4}|\| *CADERNO|"
    r"^–.*CADERNO.*–$|DIA *• *CADERNO|^(LC|CH|CN|MT) *- *\d|^Página \d+$|"
    r"^Exame Nacional( do Ensino Médio)?$|^do Ensino Médio$", re.I)
CABECALHO = re.compile(r"^\s*QUEST[ÃA]O\s+(\d{1,3})\s*$", re.I)
# o que encerra uma questão sem ser outra questão: a redação e a abertura de uma área
PARADA = re.compile(r"INSTRUÇÕES PARA A REDAÇÃO|PROPOSTA DE REDAÇÃO|RASCUNHO DA REDAÇÃO|"
                    r"Transcreva a sua Redação|^Questões de \d+ a \d+|E SUAS TECNOLOGIAS$|"
                    r"^Textos? para as quest[õo]es", re.I)
# texto de apoio usado por várias questões ("Texto para as Questões de 06 a 10")
COMPARTILHADO = re.compile(r"^Textos? para as quest[õo]es (?:de )?(\d+) (?:a|e) (\d+)", re.I)
FONTE_ALTERNATIVA = "Bundesbahn"


@dataclass
class Linha:
    x0: float
    y0: float
    x1: float
    y1: float
    letra: str | None
    texto: str
    tamanho: float = 0.0       # tamanho da fonte
    caixa: int = -1


@dataclass
class Pagina:
    numero: int
    largura: float
    altura: float
    linhas: list[Linha] = field(default_factory=list)
    figuras: list[pymupdf.Rect] = field(default_factory=list)   # imagens e desenhos grandes
    tracos: list[pymupdf.Rect] = field(default_factory=list)    # linhas finas (tabelas, molduras)
    contornos: list[pymupdf.Rect] = field(default_factory=list) # formas preenchidas pequenas (texto desenhado)
    caixas: list[pymupdf.Rect] = field(default_factory=list)    # na ordem de leitura
    topo: float = 0.0
    base: float = 0.0
    esquerda: float = 0.0
    meio: float = 0.0
    direita: float = 0.0


@dataclass
class Questao:
    numero: int
    ocorrencia: int            # 1 ou 2: as questões 1–5 do primeiro dia aparecem em inglês e em espanhol
    segmentos: list[tuple[int, pymupdf.Rect]] = field(default_factory=list)   # (página, retângulo)
    enunciado: str = ""
    alternativas: dict[str, str] = field(default_factory=dict)
    n_imagens: int = 0
    n_tracos: int = 0
    n_contornos: int = 0       # texto que o PDF traz desenhado, fora da camada de texto
    avisos: list[str] = field(default_factory=list)
    compartilhado: tuple[int, int] | None = None   # texto de apoio das questões (de, até); numero = 0


def _eh_cabecalho(l: Linha) -> bool:
    return not l.letra and bool(CABECALHO.match(l.texto))


def _ler_pagina(pagina: pymupdf.Page, decod=None) -> Pagina:
    p = Pagina(pagina.number, pagina.rect.width, pagina.rect.height)
    faixa_topo, faixa_base = [], []
    bruto = []
    for bloco in pagina.get_text("dict")["blocks"]:
        if bloco["type"] != 0:
            continue
        if decod is not None:
            decod.corrigir_bloco(bloco)
        for linha in bloco["lines"]:
            if linha["dir"][0] < 0.9:          # texto girado (marca lateral)
                continue
            letra, partes = None, []
            for s in linha["spans"]:
                if s["font"].startswith(FONTE_ALTERNATIVA) and s["text"].strip() in tuple("ABCDE"):
                    letra = s["text"].strip()
                else:
                    partes.append(s["text"])
            texto = "".join(partes).replace("\xa0", " ").replace("\t", " ")
            texto = texto.replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ꞌ", "'").strip()
            tamanho = max((s["size"] for s in linha["spans"] if s["text"].strip()), default=0.0)
            x0, y0, x1, y1 = linha["bbox"]
            if not letra and RUIDO.search(texto):
                if y1 < p.altura * 0.15:
                    faixa_topo.append(y1)
                elif y0 > p.altura * 0.88:
                    faixa_base.append(y0)
                continue
            if not letra and (not texto or (re.fullmatch(r"\d{1,2}", texto) and y0 > p.altura * 0.9)):
                continue
            bruto.append(Linha(x0, y0, x1, y1, letra, texto, tamanho))
    p.topo = (max(faixa_topo) + 1) if faixa_topo else p.altura * 0.06
    p.base = (min(faixa_base) - 1) if faixa_base else p.altura * 0.95
    p.linhas = [l for l in bruto if p.topo - 2 <= l.y0 <= p.base]
    for info in pagina.get_image_info():
        r = pymupdf.Rect(info["bbox"])
        if r.width > 30 and r.height > 20 and r.width < p.largura * 0.95:
            p.figuras.append(r)
    try:
        desenhos = pagina.get_drawings()
    except Exception:
        desenhos = []
    for d in desenhos:
        r = pymupdf.Rect(d["rect"])
        if r.width > p.largura * 0.95 or r.height > p.altura * 0.8:
            continue                         # moldura da página
        if r.width > 40 and r.height > 25:
            p.figuras.append(r)
        elif r.width > 25 or r.height > 25:
            p.tracos.append(r)
        elif "f" in d["type"] and r.width > 1.5 and r.height > 1.5:
            p.contornos.append(r)
    return p


def _montar_caixas(p: Pagina) -> None:
    """Divide a página em faixas (larga ou de duas colunas) e numera as caixas."""
    def cruza(l: Linha) -> bool:
        return l.x0 < p.meio - 15 and l.x1 > p.meio + 15 and not PARADA.search(l.texto)

    cortes = sorted(l.y0 - 2 for l in p.linhas if _eh_cabecalho(l) and l.x0 < p.largura * 0.4)
    cortes = [p.topo] + [c for c in cortes if c > p.topo + 3] + [p.base]
    faixas: list[list] = []      # [y0, y1, larga]
    for y0, y1 in zip(cortes, cortes[1:]):
        zona = [l for l in p.linhas if y0 <= l.y0 < y1]
        atravessam = sum(1 for l in zona if cruza(l)) + sum(
            1 for f in p.figuras if y0 <= f.y0 < y1 and f.x0 < p.meio - 15 and f.x1 > p.meio + 15)
        larga = atravessam >= 2 and not any(
            _eh_cabecalho(l) and l.x0 > p.largura * 0.4 for l in zona)
        if faixas and faixas[-1][2] == larga and not larga:
            faixas[-1][1] = y1               # faixas de duas colunas vizinhas viram uma só
        else:
            faixas.append([y0, y1, larga])
    for y0, y1, larga in faixas:
        if larga:
            p.caixas.append(pymupdf.Rect(p.esquerda, y0, p.direita, y1))
        else:
            p.caixas.append(pymupdf.Rect(p.esquerda, y0, p.meio, y1))
            p.caixas.append(pymupdf.Rect(p.meio, y0, p.direita, y1))
    for l in p.linhas:
        for n, c in enumerate(p.caixas):
            if c.y0 <= l.y0 < c.y1 and c.x0 - 6 <= l.x0 < c.x1 - 4:
                l.caixa = n
                break


def ler_caderno(caminho, decod=None) -> tuple[pymupdf.Document, list[Pagina]]:
    """`decod` é um decodificacao.Decodificador, para os cadernos com texto cifrado."""
    doc = pymupdf.open(caminho)
    paginas = [_ler_pagina(pg, decod) for pg in doc]
    # limites das colunas: tirados da posição dos cabeçalhos, separando páginas pares e ímpares
    for paridade in (0, 1):
        do_lado = [p for p in paginas if p.numero % 2 == paridade]
        esq, dir_ = [], []
        for p in do_lado:
            for l in p.linhas:
                if _eh_cabecalho(l):
                    (esq if l.x0 < p.largura * 0.4 else dir_).append(l.x0)
        for p in do_lado:
            p.esquerda = (statistics.median(esq) - 8) if esq else p.largura * 0.04
            p.meio = (statistics.median(dir_) - 6) if dir_ else p.largura / 2
            p.direita = min(p.largura, p.meio + (p.meio - p.esquerda))
            _montar_caixas(p)
    return doc, paginas


def separar_questoes(paginas: list[Pagina]) -> list[Questao]:
    # todas as caixas do caderno, na ordem de leitura
    ordem = [(p.numero, n) for p in paginas for n in range(len(p.caixas))]
    indice = {c: i for i, c in enumerate(ordem)}
    por_numero = {p.numero: p for p in paginas}

    eventos = []     # (posição da caixa, y, número da questão ou None)
    for p in paginas:
        for l in p.linhas:
            if l.letra or l.caixa < 0:
                continue
            m = CABECALHO.match(l.texto)
            if m:
                eventos.append((indice[(p.numero, l.caixa)], l.y0, int(m.group(1))))
            elif PARADA.search(l.texto):
                c = COMPARTILHADO.match(l.texto)
                eventos.append((indice[(p.numero, l.caixa)], l.y0,
                                (int(c.group(1)), int(c.group(2))) if c else None))
    eventos.sort(key=lambda e: e[:2])
    eventos.append((len(ordem), 0.0, None))

    questoes, vistos = [], {}
    for i, (pos, y, numero) in enumerate(eventos[:-1]):
        if numero is None:
            continue
        if isinstance(numero, tuple):
            q = Questao(0, 0, compartilhado=numero)
        else:
            vistos[numero] = vistos.get(numero, 0) + 1
            q = Questao(numero, vistos[numero])
        fpos, fy, _ = eventos[i + 1]
        if fpos - pos > 3:
            q.avisos.append("a questão parece ocupar mais de 4 caixas; cortada")
            fpos, fy = pos + 3, None
        for k in range(pos, min(fpos, len(ordem) - 1) + 1):
            pn, n = ordem[k]
            caixa = por_numero[pn].caixas[n]
            y0 = (y - 2) if k == pos else caixa.y0
            y1 = (fy - 2) if (k == fpos and fy is not None) else caixa.y1
            if y1 - y0 > 4:
                q.segmentos.append((pn, n, pymupdf.Rect(caixa.x0, y0, caixa.x1, y1)))
        _montar(q, por_numero)
        questoes.append(q)
    return questoes


def _montar(q: Questao, paginas: dict[int, Pagina]) -> None:
    sequencia: list[list] = []       # [letra, texto]
    aparados = []
    for ns, (pn, n, seg) in enumerate(q.segmentos):
        p = paginas[pn]
        linhas = [l for l in p.linhas if l.caixa == n and seg.y0 - 1 <= l.y0 < seg.y1 - 1]

        def dentro(r: pymupdf.Rect) -> bool:
            cx = (r.x0 + r.x1) / 2
            return seg.y0 - 2 <= r.y0 < seg.y1 - 2 and seg.x0 - 2 <= cx < seg.x1 + 2

        figuras = [f for f in p.figuras if dentro(f)]
        topo_util = min((l.y1 for l in linhas), default=seg.y0) + 6 if ns == 0 else seg.y0
        tracos = [t for t in p.tracos if dentro(t) and t.y0 >= topo_util]   # sem a régua do cabeçalho
        q.n_imagens += len(figuras)
        q.n_tracos += len(tracos)
        q.n_contornos += sum(1 for c in p.contornos if dentro(c) and c.y0 >= topo_util)

        # junta os pedaços da mesma linha visual
        visuais: list[list] = []
        for l in sorted(linhas, key=lambda l: l.y0):
            if visuais and abs(visuais[-1][0] - l.y0) < 3:
                visuais[-1][1].append(l)
            else:
                visuais.append([l.y0, [l]])
        for nv, (_, grupo) in enumerate(visuais):
            grupo.sort(key=lambda l: l.x0)
            if ns == 0 and nv == 0 and any(_eh_cabecalho(l) for l in grupo):
                continue
            atual = None
            for l in grupo:
                if l.letra and (atual is None or atual[0] != l.letra):
                    atual = [l.letra, l.texto, None]    # alternativas lado a lado: uma entrada por letra
                    sequencia.append(atual)
                elif atual is None:
                    # posição da linha, para decidir depois onde há quebra de parágrafo
                    atual = [None, l.texto, [ns, l.x0, l.y0, l.x1, l.y1, l.tamanho]]
                    sequencia.append(atual)
                elif l.texto and l.texto != atual[1]:
                    atual[1] = (atual[1] + " " + l.texto).strip()
                    if atual[2]:
                        atual[2][3] = max(atual[2][3], l.x1)

        conteudo = [pymupdf.Rect(l.x0, l.y0, l.x1, l.y1) for l in linhas] + figuras + tracos
        if not conteudo:
            continue
        y0 = max(seg.y0, min(c.y0 for c in conteudo) - 4)
        y1 = min(seg.y1 + 2, max(c.y1 for c in conteudo) + 4)
        aparados.append((pn, n, pymupdf.Rect(seg.x0, y0, seg.x1, y1)))
    q.segmentos = aparados

    corpo, letra, alternativas = [], None, {}
    for l, texto, pos in sequencia:
        if l:
            letra = l
            alternativas[letra] = (alternativas.get(letra, "") + " " + texto).strip()
        elif letra:
            alternativas[letra] = (alternativas[letra] + " " + texto).strip()
        elif texto:
            corpo.append((texto, pos))
    q.alternativas = dict(sorted(alternativas.items()))
    q.enunciado = _paragrafos(corpo)
    if q.compartilhado:
        return
    if list(q.alternativas) != list("ABCDE"):
        q.avisos.append(f"alternativas encontradas: {''.join(q.alternativas) or 'nenhuma'}")
    elif not all(q.alternativas.values()):
        q.avisos.append("alternativa sem texto (figura ou fórmula)")
    if len(q.enunciado) < 30:
        q.avisos.append("enunciado curto ou vazio")


def _paragrafos(corpo: list) -> str:
    """Junta as linhas quebradas pela diagramação e mantém as quebras de parágrafo.

    Começa parágrafo novo a linha recuada (primeira linha, título centrado,
    referência alinhada à direita), a que vem depois de uma linha curta (fim de
    parágrafo ou verso) e a que vem depois de um espaço vertical maior.
    """
    if not corpo:
        return ""
    margem: dict[int, list[float]] = {}
    for _, (ns, x0, _, x1, _, _) in corpo:
        m = margem.setdefault(ns, [x0, x1])
        m[0], m[1] = min(m[0], x0), max(m[1], x1)
    normal = statistics.median(pos[5] for _, pos in corpo)      # tamanho da fonte do texto corrido
    paragrafos: list[str] = []
    anterior = None
    for texto, (ns, x0, y0, x1, y1, tam) in corpo:
        miuda = tam < normal - 0.8                               # referência da fonte ("Disponível em: ...")
        if anterior is None:
            novo = True
        elif abs(tam - anterior[5]) > 0.8:
            novo = True                                          # mudou o tamanho da letra
        elif miuda:
            novo = False                                         # referência em mais de uma linha
        elif x0 > margem[ns][0] + 6:
            novo = True                                          # linha recuada
        else:
            ans, _, _, ax1, ay1, _ = anterior
            novo = ax1 < margem[ans][1] - 30 or (ans == ns and (y0 - ay1) > 0.6 * (y1 - y0))
        if novo:
            paragrafos.append(texto)
        elif paragrafos[-1].endswith("-") and texto[:1].islower():
            paragrafos[-1] += texto                  # palavra composta partida no fim da linha
        else:
            paragrafos[-1] += " " + texto
        anterior = (ns, x0, y0, x1, y1, tam)
    return "\n".join(re.sub(r" {2,}", " ", p) for p in paragrafos)


def imagem_da_questao(doc: pymupdf.Document, q: Questao, destino, dpi: int = 130) -> None:
    """Grava um PNG com os pedaços da questão empilhados."""
    if not q.segmentos:
        return
    largura = max(r.width for _, _, r in q.segmentos)
    altura = sum(r.height for _, _, r in q.segmentos) + 6 * (len(q.segmentos) - 1)
    saida = pymupdf.open()
    folha = saida.new_page(width=largura, height=altura)
    y = 0.0
    for pn, _, r in q.segmentos:
        folha.show_pdf_page(pymupdf.Rect(0, y, r.width, y + r.height), doc, pn, clip=r)
        y += r.height + 6
    folha.get_pixmap(dpi=dpi, alpha=False).save(destino)
    saida.close()
