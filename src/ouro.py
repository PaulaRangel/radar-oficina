"""Lê a camada ouro do DuckDB local ou da cópia no Supabase (SPEC, seção 10)."""

import duckdb
import pandas as pd
import psycopg

SCHEMA_NUVEM = "radar_oficina"

# Colunas e tipos da SPEC, seção 4, na ordem do banco.
TABELAS = {
    "saida_garantia": {
        "cenario": "VARCHAR", "modelo": "VARCHAR", "categoria": "VARCHAR",
        "potencial_2027": "BIGINT", "potencial_2028": "BIGINT", "potencial": "BIGINT",
        "anos_listados": "VARCHAR", "situacao": "VARCHAR", "posicao": "INTEGER",
        "anos_garantia": "VARCHAR", "anos_ausentes": "VARCHAR",
    },
    "contraste": {
        "modelo": "VARCHAR", "posicao_novos_2026": "INTEGER",
        "posicao_oficina": "INTEGER", "tipo": "VARCHAR",
    },
    "preparo_estoque": {
        "modelo": "VARCHAR", "posicao_oficina": "INTEGER", "potencial": "BIGINT",
        "situacao": "VARCHAR", "kits_estoque": "BIGINT", "part_demanda": "DOUBLE",
        "part_estoque": "DOUBLE", "indice": "DOUBLE", "sinal": "VARCHAR",
        "ficticio": "BOOLEAN",
    },
    "fonte": {
        "ano_ref": "INTEGER", "mes_ref": "INTEGER", "parcial": "BOOLEAN",
        "url": "VARCHAR", "coletado_em": "VARCHAR",
    },
}


def ler_local(caminho) -> dict[str, pd.DataFrame]:
    """Lê do DuckDB e fecha a conexão, para não travar o pipeline."""
    with duckdb.connect(str(caminho), read_only=True) as con:
        return {t: con.execute(f"SELECT * FROM ouro.{t}").df() for t in TABELAS}


def ler_nuvem(credencial) -> dict[str, pd.DataFrame]:
    """Lê do Supabase, com os mesmos tipos e nulos da leitura local.

    As linhas passam por um DuckDB em memória: direto no pandas, uma coluna de
    inteiros com nulos viraria decimal.
    """
    quadros = {}
    with (
        psycopg.connect(**credencial, connect_timeout=15) as nuvem,
        duckdb.connect(":memory:") as memoria,
    ):
        for tabela, tipos in TABELAS.items():
            # Em texto, o servidor arredonda os decimais na 15ª casa; em binário, não.
            linhas = nuvem.execute(
                f"SELECT {', '.join(tipos)} FROM {SCHEMA_NUVEM}.{tabela} ORDER BY ordem",
                binary=True,
            ).fetchall()
            if not linhas:
                raise LookupError(f"Tabela vazia no Supabase: {tabela}")
            colunas = ", ".join(f"{c} {tipo}" for c, tipo in tipos.items())
            memoria.execute(f"CREATE TABLE {tabela} ({colunas})")
            marcas = ", ".join("?" * len(tipos))
            memoria.executemany(f"INSERT INTO {tabela} VALUES ({marcas})", linhas)
            quadros[tabela] = memoria.execute(f"SELECT * FROM {tabela}").df()
    return quadros
