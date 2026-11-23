#!/usr/bin/env python3
"""Etapa 1: tira cada CSV de dentro dos zips do INEP e grava em Parquet "bruto".

Para cada CSV:
  1. lê o arquivo dentro do zip uma primeira vez só para medir: conta as linhas,
     calcula o SHA-256 e descobre a codificação (UTF-8 ou Windows-1252);
  2. lê de novo, agora gravando uma cópia em UTF-8 numa pasta temporária;
  3. converte essa cópia para Parquet com o DuckDB, todas as colunas como texto
     e com os nomes originais do INEP;
  4. apaga a cópia.

Nada é interpretado aqui: tipos e nomes padronizados ficam para a etapa 2. O
que foi medido vai para `manifesto.json`, que as etapas seguintes usam para
conferir se nenhuma linha se perdeu.

Também copia para a pasta de trabalho os dicionários de dados (.xlsx) de cada
zip e grava o `checksums.txt` do pacote.

Por padrão processa um CSV por vez, então o disco nunca guarda mais de um CSV
gigante. Com `--paralelo N` ficam até N ao mesmo tempo.
"""

from __future__ import annotations

import codecs
import contextlib
import hashlib
import json
import re
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comum import PARQUET_OPCOES, argumentos, aspas, conectar, literal  # noqa: E402

BLOCO = 16 * 1024 * 1024

# byte sem definição no Windows-1252 é lido como Latin-1, que aceita todos
codecs.register_error(
    "byte_latin1", lambda e: (e.object[e.start:e.end].decode("latin-1"), e.end))

# nome do CSV dentro do zip -> tabela bruta
PADROES = [
    (r"ITENS_PROVA_\d{4}", "itens"),
    (r"MICRODADOS_ENEM_\d{4}", "microdados"),
    (r"PARTICIPANTES_\d{4}", "participantes"),
    (r"RESULTADOS_\d{4}", "resultados"),
    (r"QUEST_HAB_ESTUDO", "habitos_estudo"),
    (r"COMPETENCIAS_REDACAO_\d{4}", "redacao"),
]


def classificar(membro: str) -> str:
    base = Path(membro).stem.upper()
    for padrao, tabela in PADROES:
        if re.fullmatch(padrao, base):
            return tabela
    raise SystemExit(
        f"CSV desconhecido dentro do zip: {membro}. "
        "Acrescente o padrão do nome em PADROES (01_extrair_converter.py)."
    )


def ano_do_zip(zip_path: Path) -> int:
    m = re.search(r"(\d{4})\.zip$", zip_path.name)
    if not m:
        raise SystemExit(f"Não consegui tirar o ano do nome {zip_path.name}")
    return int(m.group(1))


def listar_tarefas(pasta_zips: Path) -> list[dict]:
    tarefas = []
    for zip_path in sorted(pasta_zips.glob("*.zip")):
        ano = ano_do_zip(zip_path)
        with zipfile.ZipFile(zip_path) as z:
            for info in z.infolist():
                if re.search(r"(^|/)DADOS/[^/]+\.csv$", info.filename, flags=re.I):
                    tabela = classificar(info.filename)
                    tarefas.append({
                        "zip": zip_path.name,
                        "membro": info.filename,
                        "tabela": tabela,
                        "ano": ano,
                        "bytes_csv": info.file_size,
                        "nome": f"{tabela}_{ano}",
                    })
    return sorted(tarefas, key=lambda t: -t["bytes_csv"])


@contextlib.contextmanager
def abrir_membro(zip_path: Path, membro: str):
    """Abre um arquivo de dentro do zip para leitura em blocos.

    O zip de 2025 usa Deflate64, que o módulo zipfile do Python não lê. Nesse
    caso a leitura passa pelo programa `unzip`, que precisa estar instalado.
    """
    with zipfile.ZipFile(zip_path) as z:
        metodo = z.getinfo(membro).compress_type
        if metodo in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            with z.open(membro) as f:
                yield f
            return
    if shutil.which("unzip") is None:
        raise SystemExit(f"{zip_path.name} usa um método de compressão ({metodo}) que o Python "
                         "não lê. Instale o programa `unzip` e rode de novo.")
    # no unzip, [ ] * ? e \ no nome do arquivo são curingas: precisam de escape
    padrao = re.sub(r"([\[\]*?\\])", r"\\\1", membro)
    proc = subprocess.Popen(["unzip", "-p", str(zip_path), padrao],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        yield proc.stdout
        erro = proc.stderr.read().decode(errors="replace")
        if proc.wait() != 0:
            raise RuntimeError(f"unzip falhou em {zip_path.name}:{membro}: {erro.strip()}")
    finally:
        proc.stdout.close()
        proc.stderr.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def medir(zip_path: Path, membro: str) -> dict:
    """Primeira passada: linhas, hash, cabeçalho e codificação."""
    sha = hashlib.sha256()
    utf8 = codecs.getincrementaldecoder("utf-8")()
    utf8_ok = True
    tem_acento = False
    quebras = 0
    total = 0
    ultimo = b""
    inicio = b""
    with abrir_membro(zip_path, membro) as f:
        while bloco := f.read(BLOCO):
            sha.update(bloco)
            quebras += bloco.count(b"\n")
            total += len(bloco)
            ultimo = bloco[-1:]
            if len(inicio) < 1024 * 1024:
                inicio += bloco[: 1024 * 1024]
            if not bloco.isascii():
                tem_acento = True
                if utf8_ok:
                    try:
                        utf8.decode(bloco)
                    except UnicodeDecodeError:
                        utf8_ok = False
        if utf8_ok:
            try:
                utf8.decode(b"", final=True)
            except UnicodeDecodeError:
                utf8_ok = False
    linhas = quebras + (1 if total and ultimo != b"\n" else 0)
    codificacao = "utf-8" if (utf8_ok or not tem_acento) else "cp1252"
    if inicio.startswith(codecs.BOM_UTF8):
        inicio = inicio[3:]
    cabecalho = inicio.split(b"\n", 1)[0].rstrip(b"\r").decode(codificacao)
    return {
        "bytes_lidos": total,
        "sha256_csv": sha.hexdigest(),
        "linhas_csv": linhas - 1,  # sem o cabeçalho
        "codificacao": codificacao,
        "colunas": cabecalho.split(";"),
    }


def transcrever(zip_path: Path, membro: str, codificacao: str, destino: Path) -> None:
    """Segunda passada: grava o CSV em UTF-8."""
    with abrir_membro(zip_path, membro) as f, open(destino, "wb") as saida:
        if codificacao == "utf-8":
            primeiro = True
            while bloco := f.read(BLOCO):
                if primeiro and bloco.startswith(codecs.BOM_UTF8):
                    bloco = bloco[3:]
                primeiro = False
                saida.write(bloco)
            return
        while bloco := f.read(BLOCO):
            saida.write(bloco.decode("cp1252", errors="byte_latin1").encode("utf-8"))


def processar(tarefa: dict, args) -> dict:
    zip_path = args.zips / tarefa["zip"]
    bruto = args.trabalho / "bruto"
    tmp = args.trabalho / "tmp_csv"
    bruto.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(parents=True, exist_ok=True)
    parquet = bruto / f"{tarefa['nome']}.parquet"
    csv_tmp = tmp / f"{tarefa['nome']}.csv"

    info = medir(zip_path, tarefa["membro"])
    if info.pop("bytes_lidos") != tarefa["bytes_csv"]:
        raise RuntimeError(f"{tarefa['nome']}: li menos bytes do que o zip declara")
    colunas = info["colunas"]
    vazias = [i for i, c in enumerate(colunas) if not c.strip()]
    if vazias:
        # cabeçalho terminando em ";" cria uma coluna sem nome: recebe um nome
        # provisório e a etapa 2 confere que está vazia antes de descartar
        colunas = [c if c.strip() else f"_SEM_NOME_{i + 1}" for i, c in enumerate(colunas)]
    if len(set(colunas)) != len(colunas):
        raise SystemExit(f"{tarefa['nome']}: nomes de coluna repetidos no cabeçalho")

    try:
        transcrever(zip_path, tarefa["membro"], info["codificacao"], csv_tmp)
        con = conectar(args)
        tipos = "{" + ", ".join(f"{literal(c)}: 'VARCHAR'" for c in colunas) + "}"
        parquet_tmp = parquet.with_suffix(".parquet.parcial")
        con.execute(f"""
            COPY (
                SELECT {", ".join(aspas(c) for c in colunas)}
                FROM read_csv({literal(str(csv_tmp))},
                    delim = ';', header = true, auto_detect = false,
                    columns = {tipos}, quote = '"', escape = '"',
                    nullstr = '', encoding = 'utf-8', strict_mode = true,
                    max_line_size = 20000000)
            ) TO {literal(str(parquet_tmp))} ({PARQUET_OPCOES})
        """)
        linhas_parquet = con.execute(
            f"SELECT count(*) FROM read_parquet({literal(str(parquet_tmp))})"
        ).fetchone()[0]
        con.close()
        parquet_tmp.replace(parquet)
    finally:
        csv_tmp.unlink(missing_ok=True)

    return {
        **tarefa, **info, "colunas": colunas,
        "linhas_parquet": linhas_parquet,
        "parquet": str(parquet.relative_to(args.trabalho)),
    }


def sha256_arquivo(caminho: Path) -> str:
    sha = hashlib.sha256()
    with open(caminho, "rb") as f:
        while bloco := f.read(BLOCO):
            sha.update(bloco)
    return sha.hexdigest()


def extrair_dicionarios(args) -> None:
    """Copia o dicionário .xlsx de cada zip para trabalho/dicionarios/<zip>.xlsx."""
    destino = args.trabalho / "dicionarios"
    destino.mkdir(parents=True, exist_ok=True)
    for zip_path in sorted(args.zips.glob("*.zip")):
        with zipfile.ZipFile(zip_path) as z:
            achados = [i for i in z.infolist()
                       if i.filename.lower().endswith(".xlsx")
                       and "~$" not in i.filename
                       and Path(i.filename).name.lower().startswith("dicion")]
            if len(achados) != 1:
                raise SystemExit(f"{zip_path.name}: esperava 1 dicionário .xlsx, achei {len(achados)}")
            (destino / f"{zip_path.stem}.xlsx").write_bytes(z.read(achados[0]))


def main() -> None:
    p = argumentos(__doc__.split("\n")[0])
    p.add_argument("--paralelo", type=int, default=1, help="quantos CSVs processar ao mesmo tempo")
    p.add_argument("--refazer", action="store_true", help="reprocessa mesmo o que já está pronto")
    p.add_argument("--so", default=None, help="processa só as tarefas cujo nome contém este texto")
    args = p.parse_args()

    args.trabalho.mkdir(parents=True, exist_ok=True)
    caminho_manifesto = args.trabalho / "manifesto.json"
    manifesto = {}
    if caminho_manifesto.exists() and not args.refazer:
        manifesto = json.loads(caminho_manifesto.read_text(encoding="utf-8"))

    tarefas = listar_tarefas(args.zips)
    if not tarefas:
        raise SystemExit(f"Nenhum zip com CSV em {args.zips}")
    pendentes = [
        t for t in tarefas
        if (args.so is None or args.so in t["nome"])
        and not (t["nome"] in manifesto
                 and (args.trabalho / manifesto[t["nome"]]["parquet"]).exists())
    ]
    print(f"{len(tarefas)} CSVs nos zips, {len(pendentes)} a processar")

    def salvar() -> None:
        caminho_manifesto.write_text(
            json.dumps(dict(sorted(manifesto.items())), ensure_ascii=False, indent=1),
            encoding="utf-8")

    falhas = []
    with ProcessPoolExecutor(max_workers=args.paralelo) as pool:
        futuros = {pool.submit(processar, t, args): t for t in pendentes}
        for futuro in as_completed(futuros):
            t = futuros[futuro]
            try:
                r = futuro.result()
            except Exception as erro:  # noqa: BLE001 - relata e segue com os outros
                falhas.append(t["nome"])
                print(f"FALHOU {t['nome']}: {erro}", flush=True)
                continue
            manifesto[r["nome"]] = r
            salvar()
            sinal = "ok" if r["linhas_csv"] == r["linhas_parquet"] else "LINHAS DIFERENTES"
            print(f"{sinal} {r['nome']}: {r['linhas_parquet']:,} linhas, "
                  f"{len(r['colunas'])} colunas, {r['codificacao']}", flush=True)

    extrair_dicionarios(args)

    linhas = [f"{sha256_arquivo(z)}  {z.name}" for z in sorted(args.zips.glob("*.zip"))]
    args.pacote.mkdir(parents=True, exist_ok=True)
    (args.pacote / "checksums.txt").write_text(
        "# SHA-256 dos zips originais baixados de https://download.inep.gov.br/microdados/\n"
        + "\n".join(linhas) + "\n", encoding="utf-8")

    diferentes = [n for n, r in manifesto.items() if r["linhas_csv"] != r["linhas_parquet"]]
    if falhas or diferentes:
        raise SystemExit(f"Falhas: {falhas}; contagem de linhas diferente: {diferentes}")
    print("Etapa 1 concluída.")


if __name__ == "__main__":
    main()
