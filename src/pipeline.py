"""Monta o banco data/radar.duckdb a partir dos PDFs coletados (SPEC, seções 3 e 4).

Bronze: texto da página de ranking. Prata: emplacamento por ano, categoria e modelo,
com o nome publicado. Ouro: tabelas lidas pelo painel, já com o de-para aplicado.
Tudo é gravado em uma única transação: se algo falhar, o banco anterior permanece.
"""

import csv
import hashlib
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb
import pdfplumber

RAIZ = Path(__file__).resolve().parent.parent
SEEDS = RAIZ / "seeds"
REGISTRO = RAIZ / "data" / "coleta.csv"
BANCO = RAIZ / "data" / "radar.duckdb"

TITULO_RANKING = "Ranking dos emplacamentos acumulados até"
POSICOES = 50
# A quantidade é sempre o último número: vários modelos terminam em número.
LINHA = r"(\d{1,2})º\s+([^/\s][^/]*?/.+?)\s+(\d{1,3}(?:\.\d{3})*)(?=\s+\d{1,2}º|\s*$)"
ROTULO_TOTAL = {"automovel": "A) Autos", "comercial_leve": "B) Com. Leves"}
TOLERANCIA_LINHA = 3  # pontos; a distância entre linhas do ranking é de 12 a 14
PROCESSOS = 4  # PDFs lidos ao mesmo tempo

ANOS_SAIDA = (2027, 2028)
CENARIOS = {"3_anos": 3, "4_anos": 4, "5_anos": 5}
CENARIO_PADRAO = "por_modelo"  # prazo de cada modelo, em seeds/garantia.csv
ANOS_VENDA = (2010, 2028)  # anos de venda testados ao procurar quem sai na janela
ANO_NOVOS = 2026
TOP_CONTRASTE = 20


class ErroPipeline(Exception):
    """Falha que impede o pipeline de continuar."""


# ---------------------------------------------------------------- entradas


def ler_csv(caminho):
    if not caminho.exists():
        raise ErroPipeline(f"Arquivo não encontrado: {caminho.relative_to(RAIZ)}")
    with caminho.open(encoding="utf-8", newline="") as arquivo:
        return list(csv.DictReader(arquivo))


def exigir_unicos(valores, origem):
    repetidos = sorted({v for v in valores if valores.count(v) > 1})
    if repetidos:
        raise ErroPipeline(f"{origem}: valores repetidos: {repetidos}")


def ler_booleano(valor, origem):
    if valor not in ("true", "false"):
        raise ErroPipeline(f"{origem}: esperado true ou false, encontrado '{valor}'")
    return valor == "true"


def ler_registros():
    """Lê a coleta e confirma que cada fonte tem PDF registrado e com o mesmo hash."""
    registros = {(x["ano_ref"], x["mes_ref"]): x for x in ler_csv(REGISTRO)}
    fontes = ler_csv(SEEDS / "fontes.csv")
    exigir_unicos([x["ano_ref"] for x in fontes], "fontes.csv")
    saida = []
    for fonte in fontes:
        nome = f"{fonte['ano_ref']}/{fonte['mes_ref']}"
        registro = registros.get((fonte["ano_ref"], fonte["mes_ref"]))
        if registro is None:
            raise ErroPipeline(f"Relatório {nome} sem registro em data/coleta.csv")
        if any(registro[c] != fonte[c] for c in ("url", "parcial")):
            raise ErroPipeline(f"Relatório {nome}: coleta.csv diverge de fontes.csv")
        caminho = RAIZ / registro["arquivo"]
        if not caminho.exists():
            raise ErroPipeline(f"PDF não encontrado: {registro['arquivo']}")
        if hashlib.sha256(caminho.read_bytes()).hexdigest() != registro["sha256"]:
            raise ErroPipeline(f"Hash diferente do registrado: {registro['arquivo']}")
        saida.append(
            {
                **registro,
                "ano_ref": int(registro["ano_ref"]),
                "mes_ref": int(registro["mes_ref"]),
                "parcial": ler_booleano(registro["parcial"], "coleta.csv"),
                "caminho": caminho,
            }
        )
    return saida


def ler_de_para():
    linhas = ler_csv(SEEDS / "de_para_modelo.csv")
    pares = [(x["modelo_origem"], x["modelo_padrao"]) for x in linhas]
    origens = [origem for origem, _ in pares]
    exigir_unicos(origens, "de_para_modelo.csv")
    for origem, padrao in pares:
        if "/" not in padrao or padrao in origens:
            raise ErroPipeline(f"de_para_modelo.csv: destino inválido em '{origem}'")
    return pares


def ler_garantia():
    """Lê os prazos: (marca, modelo, ano_de, ano_ate, anos). Modelo nulo vale para a marca."""
    linhas = ler_csv(SEEDS / "garantia.csv")
    if not linhas:
        raise ErroPipeline("garantia.csv: nenhum prazo cadastrado")
    prazos = []
    for x in linhas:
        alvo = x["modelo"] or x["marca"]
        if not re.fullmatch(r"[1-9]\d*", x["anos"] or ""):
            raise ErroPipeline(f"garantia.csv: prazo inválido em {alvo}")
        if any(x[c] and not re.fullmatch(r"\d{4}", x[c]) for c in ("ano_de", "ano_ate")):
            raise ErroPipeline(f"garantia.csv: vigência inválida em {alvo}")
        if x["modelo"] and x["modelo"].split("/")[0] != x["marca"]:
            raise ErroPipeline(f"garantia.csv: {alvo} não é da marca {x['marca']}")
        if not x["fonte_url"] or not x["conferido_em"]:
            raise ErroPipeline(f"garantia.csv: {alvo} sem fonte registrada")
        prazos.append(
            (
                x["marca"], x["modelo"] or None, int(x["ano_de"] or 0),
                int(x["ano_ate"] or 9999), int(x["anos"]),
            )
        )
    for i, (marca, modelo, de, ate, _) in enumerate(prazos):
        if de > ate or any(
            (marca, modelo) == outro[:2] and de <= outro[3] and outro[2] <= ate
            for outro in prazos[i + 1 :]
        ):
            raise ErroPipeline(f"garantia.csv: vigências em conflito em {modelo or marca}")
    return prazos


def ler_estoque():
    linhas = ler_csv(SEEDS / "estoque_ficticio.csv")
    exigir_unicos([x["modelo"] for x in linhas], "estoque_ficticio.csv")
    for x in linhas:
        if not ler_booleano(x["ficticio"], "estoque_ficticio.csv"):
            raise ErroPipeline(f"Estoque sem marca de fictício: {x['modelo']}")
        if not re.fullmatch(r"\d+", x["kits_estoque"] or ""):
            raise ErroPipeline(f"Estoque com quantidade inválida: {x['modelo']}")
    return [(x["modelo"], int(x["kits_estoque"]), True) for x in linhas]


# ---------------------------------------------------------------- extração


def para_inteiro(texto):
    return int(texto.replace(".", ""))


def montar_linhas(palavras):
    """Junta em linhas as palavras de uma coluna, pela posição vertical."""
    linhas = []
    for palavra in sorted(palavras, key=lambda p: p["top"]):
        if linhas and palavra["top"] - linhas[-1][0]["top"] <= TOLERANCIA_LINHA:
            linhas[-1].append(palavra)
        else:
            linhas.append([palavra])
    return [
        " ".join(p["text"] for p in sorted(linha, key=lambda p: p["x0"]))
        for linha in linhas
    ]


def ler_ranking(pagina):
    """Devolve {categoria: [(posicao, modelo, quantidade)]}, ou None se não for o ranking.

    As colunas são separadas pela posição horizontal: a da direita começa depois do
    maior vão entre os números de posição (1º, 2º...).
    """
    palavras = pagina.extract_words()
    inicios = sorted(p["x0"] for p in palavras if re.fullmatch(r"\d{1,2}º", p["text"]))
    if len(inicios) < 2 * POSICOES:
        return None
    _, corte = max((b - a, b) for a, b in zip(inicios, inicios[1:]))
    corte -= 1
    colunas = {
        "automovel": [p for p in palavras if p["x0"] < corte],
        "comercial_leve": [p for p in palavras if p["x0"] >= corte],
    }
    if not any(p["text"] == "AUTOMÓVEIS" for p in colunas["automovel"]) or not any(
        p["text"] == "COMERCIAIS" for p in colunas["comercial_leve"]
    ):
        return None

    ranking = {}
    for categoria, itens in colunas.items():
        lidas = []
        for linha in montar_linhas(itens):
            if not re.match(r"\d{1,2}º", linha):
                continue
            achado = re.fullmatch(LINHA, linha)
            if achado is None:
                raise ErroPipeline(f"Linha de ranking não reconhecida: '{linha}'")
            posicao, modelo, quantidade = achado.groups()
            lidas.append((int(posicao), modelo, para_inteiro(quantidade)))
        if [x[0] for x in lidas] != list(range(1, POSICOES + 1)):
            return None
        ranking[categoria] = lidas
    return ranking


def ler_totais(texto):
    """Devolve {categoria: acumulado do ano}, ou None se a página não for o resumo."""
    if "Resumo Mensal" not in texto:
        return None
    totais = {}
    for categoria, rotulo in ROTULO_TOTAL.items():
        for linha in texto.splitlines():
            if linha.startswith(rotulo):
                numeros = linha[len(rotulo) :].split()
                # O terceiro número é o acumulado do ano do próprio relatório.
                if len(numeros) < 3 or not re.fullmatch(
                    r"\d{1,3}(\.\d{3})+", numeros[2]
                ):
                    raise ErroPipeline(f"Total não reconhecido: '{linha}'")
                totais[categoria] = para_inteiro(numeros[2])
                break
    return totais if len(totais) == len(ROTULO_TOTAL) else None


def extrair(caminho):
    """Lê do PDF a página de ranking e os totais; para assim que achar os dois."""
    ranking = totais = numero = texto_ranking = None
    with pdfplumber.open(caminho) as pdf:
        for pagina in pdf.pages:
            texto = pagina.extract_text() or ""
            if totais is None:
                totais = ler_totais(texto)
            if ranking is None and TITULO_RANKING in texto:
                ranking = ler_ranking(pagina)
                numero, texto_ranking = pagina.page_number, texto
            pagina.close()
            if ranking and totais:
                return ranking, totais, numero, texto_ranking
    falta = "a página de ranking" if ranking is None else "os totais do Resumo Mensal"
    raise ErroPipeline(f"{caminho.name}: não foi possível localizar {falta}")


def extrair_todos(registros):
    """Lê os PDFs em paralelo e devolve os resultados na ordem dos registros."""
    with ProcessPoolExecutor(max_workers=PROCESSOS) as processos:
        return list(processos.map(extrair, [r["caminho"] for r in registros]))


# ---------------------------------------------------------------- bronze e prata


def gravar_base(con, registros, extraidos):
    con.execute("""
        CREATE SCHEMA IF NOT EXISTS bronze;
        CREATE SCHEMA IF NOT EXISTS prata;
        CREATE SCHEMA IF NOT EXISTS ouro;
        CREATE OR REPLACE TABLE bronze.relatorio (
            ano_ref INTEGER PRIMARY KEY, mes_ref INTEGER NOT NULL,
            parcial BOOLEAN NOT NULL, url VARCHAR NOT NULL, sha256 VARCHAR NOT NULL,
            coletado_em VARCHAR NOT NULL,  -- ISO 8601 com fuso, como na coleta
            pagina INTEGER NOT NULL, texto_bruto VARCHAR NOT NULL);
        CREATE OR REPLACE TABLE prata.emplacamento (
            ano_ref INTEGER NOT NULL, mes_ref INTEGER NOT NULL, parcial BOOLEAN NOT NULL,
            categoria VARCHAR NOT NULL, posicao INTEGER NOT NULL, marca VARCHAR NOT NULL,
            modelo VARCHAR NOT NULL, quantidade INTEGER NOT NULL,
            PRIMARY KEY (ano_ref, categoria, posicao));
        CREATE OR REPLACE TABLE prata.total_categoria (
            ano_ref INTEGER NOT NULL, categoria VARCHAR NOT NULL, total INTEGER NOT NULL,
            PRIMARY KEY (ano_ref, categoria));
    """)
    for r, (ranking, totais, pagina, texto) in zip(registros, extraidos):
        base = (r["ano_ref"], r["mes_ref"], r["parcial"])
        con.execute(
            "INSERT INTO bronze.relatorio VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [*base, r["url"], r["sha256"], r["coletado_em"], pagina, texto],
        )
        con.executemany(
            "INSERT INTO prata.emplacamento VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (*base, categoria, posicao, modelo.split("/")[0], modelo, quantidade)
                for categoria, linhas in ranking.items()
                for posicao, modelo, quantidade in linhas
            ],
        )
        con.executemany(
            "INSERT INTO prata.total_categoria VALUES (?, ?, ?)",
            [(r["ano_ref"], categoria, total) for categoria, total in totais.items()],
        )
        print(f"{r['caminho'].name}: ranking na página {pagina}")


# ---------------------------------------------------------------- ouro


def criar_temporaria(con, nome, colunas, linhas):
    con.execute(f"CREATE OR REPLACE TEMP TABLE {nome} ({colunas})")
    if linhas:
        marcas = ", ".join("?" * len(linhas[0]))
        con.executemany(f"INSERT INTO {nome} VALUES ({marcas})", linhas)


def preparar_ouro(con, de_para, garantia, estoque):
    """Aplica o de-para aos emplacamentos e ao estoque, antes de qualquer soma."""
    criar_temporaria(con, "de_para", "origem VARCHAR, padrao VARCHAR", de_para)
    criar_temporaria(
        con, "garantia",
        "marca VARCHAR, modelo VARCHAR, ano_de INTEGER, ano_ate INTEGER, anos INTEGER",
        garantia,
    )
    criar_temporaria(
        con, "estoque_seed", "modelo VARCHAR, kits INTEGER, ficticio BOOLEAN", estoque
    )
    con.execute("""
        CREATE OR REPLACE TEMP TABLE emplacamento AS
        SELECT e.ano_ref, e.parcial, e.categoria,
               coalesce(d.padrao, e.modelo) AS modelo,
               split_part(coalesce(d.padrao, e.modelo), '/', 1) AS marca,
               sum(e.quantidade)::BIGINT AS quantidade
        FROM prata.emplacamento e LEFT JOIN de_para d ON d.origem = e.modelo
        GROUP BY ALL;

        CREATE OR REPLACE TEMP TABLE estoque AS
        SELECT coalesce(d.padrao, s.modelo) AS modelo,
               sum(s.kits)::BIGINT AS kits_estoque, bool_and(s.ficticio) AS ficticio
        FROM estoque_seed s LEFT JOIN de_para d ON d.origem = s.modelo
        GROUP BY ALL;
    """)
    duplos = con.execute("""
        SELECT modelo FROM emplacamento
        GROUP BY modelo HAVING count(DISTINCT categoria) > 1 ORDER BY modelo
    """).fetchall()
    if duplos:
        raise ErroPipeline(
            f"Modelos em mais de uma categoria, avise a Ana Paula: {[x[0] for x in duplos]}"
        )
    sem_uso = con.execute("""
        SELECT DISTINCT coalesce(modelo, marca) FROM garantia
        WHERE marca NOT IN (SELECT marca FROM emplacamento)
           OR modelo NOT IN (SELECT modelo FROM emplacamento) ORDER BY 1
    """).fetchall()
    if sem_uso:
        print(f"Atenção: garantia para marcas ou modelos não listados: {[x[0] for x in sem_uso]}")


def criar_saida_garantia(con):
    """Aplica a cada ano de venda o prazo que valia nele e soma quem sai na janela.

    Nos cenários fixos o prazo é um só. No padrão, vale o do modelo; sem ele, o da marca.
    """
    criar_temporaria(con, "cenario", "cenario VARCHAR, anos INTEGER", list(CENARIOS.items()))
    ano_1, ano_2 = ANOS_SAIDA
    con.execute(f"""
        CREATE OR REPLACE TABLE ouro.saida_garantia AS
        WITH completo AS (
            SELECT * FROM emplacamento WHERE NOT parcial
        ), listado AS (
            SELECT DISTINCT modelo, marca, categoria FROM completo
        ), venda AS (
            SELECT unnest(range({ANOS_VENDA[0]}, {ANOS_VENDA[1]} + 1))::INTEGER AS ano
        ), prazo AS (
            SELECT c.cenario, m.modelo, m.categoria, v.ano, c.anos
            FROM cenario c CROSS JOIN listado m CROSS JOIN venda v
            UNION ALL
            SELECT '{CENARIO_PADRAO}', m.modelo, m.categoria, v.ano, g.anos
            FROM listado m CROSS JOIN venda v
            LEFT JOIN garantia g ON g.marca = m.marca
                 AND (g.modelo IS NULL OR g.modelo = m.modelo)
                 AND v.ano BETWEEN g.ano_de AND g.ano_ate
            QUALIFY row_number() OVER (
                PARTITION BY m.modelo, v.ano ORDER BY g.modelo IS NULL) = 1
        ), situado AS (
            SELECT p.*, e.quantidade, p.ano + p.anos AS ano_saida,
                   p.ano + p.anos IN ({ano_1}, {ano_2}) AS na_janela,
                   p.ano IN (SELECT ano_ref FROM completo) AS coletado
            FROM prazo p LEFT JOIN completo e ON e.modelo = p.modelo AND e.ano_ref = p.ano
        ), soma AS (
            SELECT cenario, modelo, categoria,
                   sum(quantidade) FILTER (ano_saida = {ano_1}) AS p1,
                   sum(quantidade) FILTER (ano_saida = {ano_2}) AS p2,
                   string_agg(ano::VARCHAR, ', ' ORDER BY ano)
                       FILTER (na_janela AND quantidade IS NOT NULL) AS anos_listados,
                   string_agg(ano::VARCHAR, ', ' ORDER BY ano)
                       FILTER (na_janela AND quantidade IS NULL) AS anos_ausentes,
                   string_agg(DISTINCT anos::VARCHAR, ', ' ORDER BY anos::VARCHAR)
                       FILTER (na_janela) AS anos_garantia,
                   coalesce(bool_or(quantidade IS NOT NULL AND anos IS NULL), false)
                       AS sem_prazo,
                   coalesce(bool_or(na_janela AND NOT coletado), false) AS sem_safra,
                   -- Dos carros listados, algum só sai depois da janela.
                   coalesce(max(ano_saida) FILTER (quantidade IS NOT NULL) > {ano_2}, false)
                       AS sai_depois
            FROM situado GROUP BY ALL
        ), classificado AS (
            SELECT *,
                   CASE WHEN sem_prazo THEN 'sem_prazo'
                        WHEN sem_safra THEN 'sem_safra'
                        WHEN p1 IS NULL AND p2 IS NULL THEN 'na_garantia'
                        WHEN anos_ausentes IS NULL THEN 'completo'
                        ELSE 'parcial' END AS situacao
            FROM soma
        ), final AS (
            SELECT cenario, modelo, categoria, p1, p2, situacao,
                   situacao IN ('completo', 'parcial') AS no_ranking,
                   anos_listados, anos_ausentes, anos_garantia
            FROM classificado
            WHERE situacao IN ('completo', 'parcial')
               OR (cenario = '{CENARIO_PADRAO}' AND (situacao <> 'na_garantia' OR sai_depois))
        )
        SELECT cenario, modelo, categoria,
               CASE WHEN no_ranking THEN p1 END::BIGINT AS potencial_{ano_1},
               CASE WHEN no_ranking THEN p2 END::BIGINT AS potencial_{ano_2},
               -- Ano nulo não vira zero: a soma usa só o que existe.
               CASE WHEN no_ranking THEN coalesce(p1 + p2, p1, p2) END::BIGINT AS potencial,
               anos_listados, situacao,
               CASE WHEN no_ranking THEN row_number() OVER (
                   PARTITION BY cenario
                   ORDER BY no_ranking DESC, coalesce(p1 + p2, p1, p2) DESC, modelo)
               END::INTEGER AS posicao,
               anos_garantia, anos_ausentes
        FROM final ORDER BY cenario, posicao NULLS LAST, modelo;
        ALTER TABLE ouro.saida_garantia ADD PRIMARY KEY (cenario, modelo);
    """)
    for situacao, texto in (("sem_prazo", "sem prazo"), ("sem_safra", "com ano não coletado")):
        fora = con.execute(
            "SELECT modelo FROM ouro.saida_garantia WHERE situacao = ? ORDER BY modelo",
            [situacao],
        ).fetchall()
        if fora:
            print(f"Fora do ranking, {texto}: {', '.join(x[0] for x in fora)}")


def criar_contraste(con):
    con.execute(f"""
        CREATE OR REPLACE TABLE ouro.contraste AS
        WITH novos AS (
            SELECT modelo,
                   row_number() OVER (ORDER BY quantidade DESC, modelo)::INTEGER AS posicao
            FROM emplacamento WHERE ano_ref = {ANO_NOVOS}
        ), oficina AS (
            SELECT modelo, posicao FROM ouro.saida_garantia
            WHERE cenario = '{CENARIO_PADRAO}' AND posicao IS NOT NULL
        )
        SELECT modelo, n.posicao AS posicao_novos_2026, o.posicao AS posicao_oficina,
               CASE WHEN n.posicao <= {TOP_CONTRASTE} AND o.posicao <= {TOP_CONTRASTE}
                         THEN 'ambos'
                    WHEN n.posicao <= {TOP_CONTRASTE} THEN 'so_novos'
                    ELSE 'so_oficina' END AS tipo
        FROM novos n FULL JOIN oficina o USING (modelo)
        WHERE n.posicao <= {TOP_CONTRASTE} OR o.posicao <= {TOP_CONTRASTE}
        ORDER BY posicao_oficina NULLS LAST, posicao_novos_2026
    """)


def criar_preparo_estoque(con):
    con.execute(f"""
        CREATE OR REPLACE TABLE ouro.preparo_estoque AS
        WITH uniao AS (
            SELECT modelo, d.posicao AS posicao_oficina, d.potencial, d.situacao,
                   e.kits_estoque, e.ficticio,
                   d.potencial IS NOT NULL AND e.kits_estoque IS NOT NULL AS nas_duas
            FROM (SELECT * FROM ouro.saida_garantia
                  WHERE cenario = '{CENARIO_PADRAO}' AND posicao IS NOT NULL) d
            FULL JOIN estoque e USING (modelo)
        ), participacao AS (
            -- Os totais somam só os modelos presentes nas duas bases.
            SELECT *,
                   CASE WHEN nas_duas THEN potencial::DOUBLE
                       / sum(potencial) FILTER (nas_duas) OVER () END AS part_demanda,
                   CASE WHEN nas_duas THEN kits_estoque::DOUBLE
                       / sum(kits_estoque) FILTER (nas_duas) OVER () END AS part_estoque
            FROM uniao
        ), calculado AS (
            SELECT *, part_estoque / part_demanda AS indice FROM participacao
        )
        SELECT modelo, posicao_oficina, potencial, situacao, kits_estoque,
               part_demanda, part_estoque, indice,
               CASE WHEN kits_estoque IS NULL THEN 'nao_cadastrado'
                    WHEN potencial IS NULL THEN 'sem_dado_externo'
                    WHEN indice < 0.7 THEN 'reforçar'
                    WHEN situacao = 'parcial' THEN 'inconclusivo'
                    WHEN indice <= 1.3 THEN 'manter'
                    ELSE 'rever' END AS sinal,
               ficticio
        FROM calculado ORDER BY posicao_oficina NULLS LAST, modelo
    """)
    sem_indice = con.execute("""
        SELECT count(*) FROM ouro.preparo_estoque
        WHERE potencial IS NOT NULL AND kits_estoque IS NOT NULL
          AND (indice IS NULL OR NOT isfinite(indice))
    """).fetchone()[0]
    if sem_indice:
        raise ErroPipeline("Índice de estoque não calculável: a soma dos kits é zero")


def executar(banco=BANCO):
    registros = ler_registros()
    de_para, garantia, estoque = ler_de_para(), ler_garantia(), ler_estoque()
    extraidos = extrair_todos(registros)
    with duckdb.connect(str(banco)) as con:
        con.execute("BEGIN")
        try:
            gravar_base(con, registros, extraidos)
            preparar_ouro(con, de_para, garantia, estoque)
            criar_saida_garantia(con)
            criar_contraste(con)
            criar_preparo_estoque(con)
            con.execute("""
                CREATE OR REPLACE TABLE ouro.fonte AS
                SELECT ano_ref, mes_ref, parcial, url, coletado_em
                FROM bronze.relatorio ORDER BY ano_ref
            """)
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
    print(f"Concluído: {len(registros)} relatórios em {banco.name}")


if __name__ == "__main__":
    # O terminal do Windows pode não usar UTF-8 por padrão.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        executar()
    except (ErroPipeline, duckdb.Error) as erro:
        sys.exit(f"ERRO: {erro}")
