# Revisão das questões por imagem

Cada lote (`data/questoes_trabalho/lotes/<lote>.json`) traz questões do ENEM cujo
texto foi extraído do PDF por programa e precisa ser conferido contra a imagem
da questão. O resultado da revisão vai para `questoes/revisao/<lote>.jsonl`,
uma questão por linha.

## O que vem no lote

Para cada questão:

- `id`: identificador (ano_número, com `_ing` ou `_esp` nas de língua estrangeira).
- `imagem`: PNG só com aquela questão, recortada do caderno azul. É a fonte da verdade.
- `paginas`: PNG das páginas inteiras em que a questão aparece. Consulte quando o
  recorte parecer cortado, faltar um pedaço ou trouxer um pedaço de outra questão.
- `motivos`: por que a questão veio para revisão.
- `rascunho`: o texto extraído por programa (`enunciado`, `alternativas` e, se
  houver, `texto_apoio` com sua imagem). Em 2018 e 2021 o PDF tem texto cifrado:
  o rascunho pode trazer letras trocadas ou o caractere `�`. Em fórmulas, tabelas
  e figuras o rascunho costuma vir fora de ordem ou incompleto.

## O que fazer

Abra a imagem de **cada** questão (ferramenta Read) e produza o texto final,
fiel ao que está impresso. O rascunho serve para poupar digitação e para
conferir: onde ele estiver certo, mantenha; onde diferir da imagem, vale a imagem.

1. **Fidelidade.** Não corrija, não modernize, não resuma e não traduza. Textos em
   inglês e espanhol ficam na língua original. Mantenha títulos, epígrafes e a
   linha de referência da fonte ("Disponível em: ...", "AUTOR. Obra. Cidade: Editora, ano.").
2. **Ordem.** O `enunciado` segue a ordem de leitura da questão: textos de apoio,
   figuras, referência e, por fim, o comando da questão. Não inclua o cabeçalho
   "Questão N" nem rodapés do caderno.
3. **Parágrafos e versos.** Junte as linhas quebradas pela diagramação e desfaça
   a hifenização de fim de linha. Separe parágrafos com `\n`. Em poemas e letras
   de música, mantenha um verso por linha.
4. **Figuras.** No ponto em que a figura aparece, escreva
   `[Descrição da imagem: ...]`. Descreva como o ledor do ENEM faria: objetiva,
   completa e sem interpretar. Transcreva todo texto visível (títulos, legendas,
   falas de quadrinhos, rótulos), dê os valores de gráficos (eixos, unidades,
   pontos e barras legíveis), a estrutura de esquemas e mapas e as posições
   relativas que importam. Não diga qual é a resposta nem destaque o que leva a ela.
   Quando a alternativa é uma figura, o texto da alternativa é a descrição dela,
   no mesmo formato, detalhada o bastante para distingui-la das outras.
5. **Tabelas.** Use tabela em Markdown (`| a | b |` com a linha `|---|---|`).
6. **Fórmulas.** Use caracteres Unicode quando bastam: `CO₂`, `m²`, `10⁻³`, `×`, `÷`,
   `≤`, `π`, `°C`. Para frações, raízes, somatórios e expressões em mais de um
   nível, use LaTeX entre cifrões: `$\frac{a+b}{2}$`, `$\sqrt{x^2+1}$`.
   Estruturas químicas desenhadas contam como figura.
7. **Destaques.** Negrito, itálico e sublinhado só importam quando a questão se
   refere a eles ("o termo destacado", "a palavra sublinhada"): nesse caso use
   `**termo**`. Fora isso, texto corrido sem marcação.
8. **Linhas numeradas.** Se o texto tem as linhas numeradas na margem e alguma
   questão cita linhas, mantenha as quebras e ponha o número entre colchetes no
   início de cada linha: `[1] Estranhei muito...`. Caso contrário, tire os números.
9. **Texto de apoio compartilhado.** Se o rascunho traz `texto_apoio` (um texto
   usado por várias questões), confira-o contra `imagem_texto_apoio` e devolva-o
   no campo `texto_apoio`; ele não entra no `enunciado`.
10. **Alternativas.** Sempre as cinco, de A a E, sem a letra na frente.

## Formato da saída

Uma linha JSON por questão, nesta forma:

```json
{"id": "2021_137", "texto_apoio": null, "enunciado": "...", "alternativas": {"A": "...", "B": "...", "C": "...", "D": "...", "E": "..."}, "n_figuras": 2, "depende_de_figura": true, "observacao": ""}
```

- `n_figuras`: quantas figuras foram descritas (enunciado e alternativas).
- `depende_de_figura`: `true` quando não dá para responder sem ver a figura ou
  sua descrição; `false` quando a figura é só ilustração ou não há figura.
- `observacao`: vazio, salvo problema que não deu para resolver (recorte
  cortado mesmo olhando a página, trecho ilegível, dúvida de leitura).

Grave em blocos de umas dez questões, acrescentando ao arquivo, para não perder
trabalho. Ao terminar, rode o conferidor e corrija o que ele apontar:

```
.venv/bin/python -I questoes/scripts/conferir_revisao.py <lote>
```
