"""Desfaz o texto cifrado de alguns PDFs do ENEM.

Em 2018 e 2021, parte das fontes dos cadernos não traz a tabela que liga cada
glifo ao seu caractere. A página aparece certa na tela, mas o texto extraído
sai trocado letra por letra ("VWH DUWLJR" em vez de "ste artigo"). A troca é
fixa dentro de uma edição, então dá para aprendê-la: o mesmo item aparece em
dois cadernos, e muitas vezes um trecho está cifrado num e limpo no outro.

O aprendizado compara, palavra por palavra, o texto do mesmo item nos dois
cadernos. Um vocabulário tirado das edições sem o problema diz qual dos dois
lados é o texto de verdade. Na extração, cada trecho de fonte é decodificado
se, depois da troca, tiver mais palavras conhecidas do que antes.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

SUSPEITO = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")
DESCONHECIDO = "�"


def _chave(palavra: str) -> str:
    return re.sub(r"^\W+|\W+$", "", palavra).lower()


def vocabulario(textos) -> set[str]:
    v = set()
    for t in textos:
        for w in t.split():
            k = _chave(w)
            if len(k) >= 3 and k.isalpha():
                v.add(k)
    return v


class Decodificador:
    def __init__(self, vocab: set[str], mapa: dict[str, str]):
        self.vocab = vocab
        self.mapa = mapa          # caractere cifrado -> caractere de verdade (inclui os que não mudam)
        self.trechos = 0          # trechos decodificados
        self.sem_mapa = Counter() # caracteres cifrados que a tabela não cobre

    # ------------------------------------------------------------------ aprendizado
    @classmethod
    def aprender(cls, pares: list[tuple[str, str]], vocab: set[str]) -> "Decodificador":
        """`pares` traz o texto do mesmo item em dois cadernos."""
        votos: dict[str, Counter] = defaultdict(Counter)
        alinhados = []
        for a, b in pares:
            wa, wb = a.replace("\x03", " ").split(), b.replace("\x03", " ").split()
            if len(wa) == len(wb):
                alinhados.append((wa, wb))
        # 1ª passada: palavras do vocabulário dizem qual lado é o texto de verdade
        for wa, wb in alinhados:
            for x, y in zip(wa, wb):
                if x == y or len(x) != len(y):
                    continue
                kx, ky = _chave(x), _chave(y)
                if ky in vocab and kx not in vocab:
                    cifrada, limpa = x, y
                elif kx in vocab and ky not in vocab:
                    cifrada, limpa = y, x
                else:
                    continue
                for c, l in zip(cifrada, limpa):
                    votos[c][l] += 1
        mapa = {c: v.most_common(1)[0][0] for c, v in votos.items()}
        # 2ª passada: números e sinais, que não estão no vocabulário. Vale o lado
        # cifrado da palavra vizinha, desde que a troca conhecida confirme.
        extras: dict[str, Counter] = defaultdict(Counter)
        for wa, wb in alinhados:
            lado = None
            for x, y in zip(wa, wb):
                if x == y or len(x) != len(y):
                    continue
                kx, ky = _chave(x), _chave(y)
                if ky in vocab and kx not in vocab:
                    lado = 0
                elif kx in vocab and ky not in vocab:
                    lado = 1
                if lado is None:
                    continue
                cifrada, limpa = (x, y) if lado == 0 else (y, x)
                if any(mapa.get(c, l) != l for c, l in zip(cifrada, limpa)):
                    continue
                for c, l in zip(cifrada, limpa):
                    if c not in mapa:
                        extras[c][l] += 1
        for c, v in extras.items():
            melhor, n = v.most_common(1)[0]
            if n >= 2 and n >= 0.8 * sum(v.values()):
                mapa[c] = melhor
        # cifra por deslocamento (2018): o código é o número do glifo na fonte, que
        # segue a ordem padrão do Macintosh. Completa o que não foi visto.
        ascii_ = [(c, l) for c, l in mapa.items() if 3 <= ord(c) <= 97 and ord(l) < 127]
        if len(ascii_) >= 20 and sum(ord(l) - ord(c) == 29 for c, l in ascii_) >= 0.9 * len(ascii_):
            for g in range(3, 98):
                mapa.setdefault(chr(g), chr(g + 29))
            resto = [b for b in range(0x80, 0x100) if b != 0xCA]
            for i, b in enumerate(resto):
                mapa.setdefault(chr(98 + i), bytes([b]).decode("mac_roman"))
        return cls(vocab, mapa)

    # ------------------------------------------------------------------ uso
    def _acertos(self, texto: str) -> int:
        return sum(1 for w in texto.split() if _chave(w) in self.vocab)

    def decodificar(self, texto: str) -> str:
        saida = []
        for c in texto:
            if c.isspace():
                saida.append(c)       # espaço posto pelo leitor do PDF entre palavras, não é glifo
            elif c in self.mapa:
                saida.append(self.mapa[c])
            else:
                self.sem_mapa[c] += 1
                saida.append(DESCONHECIDO)
        return "".join(saida)

    def cifrado(self, texto: str) -> bool:
        """O trecho fica com mais palavras conhecidas depois da troca?"""
        if not texto.strip():
            return False
        antes = self._acertos(texto.replace("\x03", " "))
        depois = self._acertos("".join(c if c.isspace() else self.mapa.get(c, c) for c in texto))
        if depois != antes:
            return depois > antes
        return bool(SUSPEITO.search(texto))

    def corrigir_bloco(self, bloco: dict) -> None:
        """Decodifica, no lugar, os trechos cifrados de um bloco de texto do PyMuPDF."""
        for linha in bloco.get("lines", []):
            for s in linha["spans"]:
                if self.cifrado(s["text"]):
                    s["text"] = self.decodificar(s["text"])
                    self.trechos += 1
