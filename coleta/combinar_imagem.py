"""Completa o modo "raciocinio_imagem" com as questões sem figura.

No modo com imagem só as questões com figura foram rodadas de novo; nas demais o
prompt é idêntico ao do modo texto ("raciocinio"). Para ter o respondente
inteiro (necessário para θ e lz*), este script copia, para cada seed rodada com
imagem, as respostas da mesma seed no modo texto nas questões sem figura,
gravando-as como parte_9999_sem_figura.parquet na pasta do modo com imagem.

Uso: python coleta/combinar_imagem.py
"""

from pathlib import Path

import duckdb
import pyarrow.parquet as pq

AQUI = Path(__file__).resolve().parent
SAIDA = AQUI / "saida"
QUESTOES = AQUI.parent / "questoes" / "questoes.parquet"

for pasta_img in sorted(SAIDA.glob("*/raciocinio_imagem")):
    modelo = pasta_img.parent.name
    for pasta_seed in sorted(pasta_img.glob("seed_*")):
        seed = int(pasta_seed.name.split("_")[1])
        texto = pasta_img.parent / "raciocinio" / f"seed_{seed}"
        destino = pasta_seed / "parte_9999_sem_figura.parquet"
        if not texto.exists():
            print(f"{modelo} seed {seed}: sem respostas do modo texto; pulando")
            continue
        t = duckdb.sql(f"""
            SELECT r.* REPLACE ('raciocinio_imagem' AS MODO)
            FROM read_parquet('{texto}/parte_*.parquet', union_by_name = true) r
            JOIN read_parquet('{QUESTOES}') q
              ON q.NU_ANO = r.NU_ANO AND q.CO_ITEM = r.CO_ITEM AND coalesce(q.TP_LINGUA, -1) = coalesce(r.TP_LINGUA, -1)
            WHERE coalesce(q.QT_FIGURAS, 0) = 0""").to_arrow_table()
        pq.write_table(t, destino, compression="zstd")
        print(f"{modelo} seed {seed}: {t.num_rows} respostas sem figura copiadas do modo texto")
