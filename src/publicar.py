"""Copia a camada ouro para o Supabase e confere a cópia (SPEC, seção 10).

Rodar só quando os dados mudarem, depois do pipeline e dos testes.
"""

import sys
import tomllib
from pathlib import Path

import duckdb
import psycopg
from pandas.testing import assert_frame_equal

from ouro import SCHEMA_NUVEM, TABELAS, ler_local, ler_nuvem

RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "data" / "radar.duckdb"
SEGREDOS = RAIZ / ".streamlit" / "secrets.toml"


class ErroPublicacao(Exception):
    """Problema que impede a publicação, com mensagem pronta para a tela."""


def ler_credenciais():
    if not SEGREDOS.exists():
        raise ErroPublicacao(
            "Sem credenciais: crie .streamlit/secrets.toml a partir de secrets.toml.example"
        )
    segredos = tomllib.loads(SEGREDOS.read_text(encoding="utf-8"))
    try:
        return segredos["supabase_carga"], segredos["supabase_leitura"]
    except KeyError as erro:
        raise ErroPublicacao(f"Falta o bloco [{erro.args[0]}] em secrets.toml") from None


def ler_linhas():
    """Devolve {tabela: linhas}, na ordem gravada pelo pipeline."""
    with duckdb.connect(str(BANCO), read_only=True) as con:
        linhas = {
            t: con.execute(f"SELECT {', '.join(tipos)} FROM ouro.{t}").fetchall()
            for t, tipos in TABELAS.items()
        }
    vazias = [t for t, x in linhas.items() if not x]
    if vazias:
        raise ErroPublicacao(f"Tabelas vazias na ouro: {vazias}")
    return linhas


def enviar(credencial, linhas):
    """Troca as 4 tabelas em uma transação: ou entram todas, ou nada muda."""
    with (
        psycopg.connect(**credencial, connect_timeout=15) as con,
        con.cursor() as cursor,
    ):
        for tabela, tipos in TABELAS.items():
            destino = f"{SCHEMA_NUVEM}.{tabela}"
            cursor.execute(f"DELETE FROM {destino}")
            with cursor.copy(f"COPY {destino} (ordem, {', '.join(tipos)}) FROM STDIN") as copia:
                for ordem, linha in enumerate(linhas[tabela], start=1):
                    copia.write_row((ordem, *linha))


def conferir(credencial):
    local, nuvem = ler_local(BANCO), ler_nuvem(credencial)
    for tabela in TABELAS:
        try:
            assert_frame_equal(local[tabela], nuvem[tabela], check_exact=True)
        except AssertionError as erro:
            raise ErroPublicacao(f"A cópia de {tabela} difere do banco local: {erro}") from None
        print(f"{tabela}: {len(nuvem[tabela])} linhas, iguais ao banco local")


def publicar():
    if not BANCO.exists():
        raise ErroPublicacao("Banco não encontrado. Rode antes: python src/pipeline.py")
    carga, leitura = ler_credenciais()
    enviar(carga, ler_linhas())
    conferir(leitura)
    print("Concluído: ouro publicada no Supabase")


if __name__ == "__main__":
    # O terminal do Windows pode não usar UTF-8 por padrão.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        publicar()
    except (ErroPublicacao, LookupError, duckdb.Error, psycopg.Error) as erro:
        sys.exit(f"ERRO: {erro}")
