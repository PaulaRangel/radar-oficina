"""Testes de qualidade da SPEC, seção 6. O número no nome é o do item da seção.

O pipeline roda duas vezes sobre um banco temporário; o de data/ não é tocado.
Os valores esperados vêm do aceite.csv e da seção 5 da SPEC, nunca do pipeline.
"""

import csv
import sys
from collections import Counter
from pathlib import Path

import duckdb
import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import pipeline  # noqa: E402

ANOS = (2022, 2023, 2024, 2025, 2026)
CATEGORIAS = ("automovel", "comercial_leve")
RANKINGS = [(ano, categoria) for ano in ANOS for categoria in CATEGORIAS]
PRAZOS = {"3_anos": 3, "4_anos": 4, "5_anos": 5}
PADRAO = "por_modelo"


def ler_csv(caminho):
    with caminho.open(encoding="utf-8", newline="") as arquivo:
        return list(csv.DictReader(arquivo))


ACEITE = ler_csv(RAIZ / "tests" / "aceite.csv")


def fotografar(banco):
    """Devolve {tabela: [linhas como dicionário]}, na ordem gravada."""
    with duckdb.connect(str(banco), read_only=True) as con:
        tabelas = con.execute("""
            SELECT table_schema || '.' || table_name FROM information_schema.tables
            WHERE table_schema IN ('bronze', 'prata', 'ouro') ORDER BY 1
        """).fetchall()
        foto = {}
        for (tabela,) in tabelas:
            cursor = con.execute(f"SELECT * FROM {tabela}")
            colunas = [c[0] for c in cursor.description]
            foto[tabela] = [dict(zip(colunas, x)) for x in cursor.fetchall()]
        return foto


@pytest.fixture(scope="session")
def execucoes(tmp_path_factory):
    if not (RAIZ / "data" / "coleta.csv").exists():
        pytest.fail("Sem PDFs coletados: rode antes python src/coletar.py")
    banco = tmp_path_factory.mktemp("banco") / "teste.duckdb"
    fotos = []
    for _ in range(2):
        pipeline.executar(banco)
        fotos.append(fotografar(banco))
    return fotos


@pytest.fixture(scope="session")
def base(execucoes):
    return execucoes[0]


@pytest.fixture(scope="session")
def ranking(base):
    """{(ano, categoria): linhas da prata em ordem de posição}"""
    linhas = sorted(base["prata.emplacamento"], key=lambda x: x["posicao"])
    return {
        chave: [x for x in linhas if (x["ano_ref"], x["categoria"]) == chave]
        for chave in RANKINGS
    }


@pytest.fixture(scope="session")
def totais(base):
    return {
        (x["ano_ref"], x["categoria"]): x["total"]
        for x in base["prata.total_categoria"]
    }


@pytest.fixture(scope="session")
def saida(base):
    return {(x["cenario"], x["modelo"]): x for x in base["ouro.saida_garantia"]}


@pytest.fixture(scope="session")
def estoque(base):
    linhas = base["ouro.preparo_estoque"]
    assert len({x["modelo"] for x in linhas}) == len(linhas), "modelo repetido"
    return {x["modelo"]: x for x in linhas}


# ---------------------------------------------------------------- prata


@pytest.mark.parametrize("chave", RANKINGS)
def test_01_cinquenta_posicoes_sem_falha(ranking, chave):
    assert [x["posicao"] for x in ranking[chave]] == list(range(1, 51))


def test_01_nenhum_outro_relatorio_ou_categoria(base):
    encontrados = {(x["ano_ref"], x["categoria"]) for x in base["prata.emplacamento"]}
    assert encontrados == set(RANKINGS)


@pytest.mark.parametrize("chave", RANKINGS)
def test_02_quantidade_nunca_aumenta(ranking, chave):
    quantidades = [x["quantidade"] for x in ranking[chave]]
    assert quantidades == sorted(quantidades, reverse=True)


@pytest.mark.parametrize("chave", RANKINGS)
def test_03_soma_nao_ultrapassa_total(ranking, totais, chave):
    assert 0 < sum(x["quantidade"] for x in ranking[chave]) <= totais[chave]


@pytest.mark.parametrize(
    "linha", ACEITE, ids=lambda x: f"{x['ano_ref']}-{x['categoria']}-{x['posicao']}"
)
def test_04_aceite(ranking, totais, linha):
    chave = (int(linha["ano_ref"]), linha["categoria"])
    if linha["posicao"] == "total":
        assert totais[chave] == int(linha["quantidade"])
    else:
        lido = ranking[chave][int(linha["posicao"]) - 1]
        assert lido["modelo"] == linha["modelo"]
        assert lido["quantidade"] == int(linha["quantidade"])


# ---------------------------------------------------------------- ouro: garantia


@pytest.mark.parametrize(
    "cenario, hb20", [("3_anos", 182108), (PADRAO, 185160)], ids=["3_anos", PADRAO]
)
def test_05_seis_primeiros(saida, cenario, hb20):
    """Só o HB20 muda: com 5 anos de garantia, valem as vendas de 2022 e 2023."""
    primeiros = sorted(
        (x["posicao"], x["modelo"], x["potencial"])
        for (c, _), x in saida.items()
        if c == cenario and x["posicao"] is not None and x["posicao"] <= 6
    )
    assert primeiros == [
        (1, "FIAT/STRADA", 287575),
        (2, "VW/POLO", 262849),
        (3, "FIAT/ARGO", 193769),
        (4, "HYUNDAI/HB20", hb20),
        (5, "GM/ONIX", 177389),
        (6, "VW/T CROSS", 176827),
    ]


@pytest.mark.parametrize("cenario, esperado", [("4_anos", 265284), ("5_anos", 233056)])
def test_05_strada_nos_outros_cenarios(saida, cenario, esperado):
    assert saida[cenario, "FIAT/STRADA"]["potencial"] == esperado


@pytest.mark.parametrize(
    "modelo, posicao, potencial, anos_listados, anos_garantia, situacao",
    [
        ("HYUNDAI/CRETA", 9, 128468, "2022, 2023", "5", "completo"),
        ("JEEP/COMPASS", 11, 122670, "2022, 2023", "5", "completo"),
        ("NISSAN/KICKS", 12, 118843, "2024, 2025", "3", "completo"),
        ("TOYOTA/HILUX", 20, 94806, "2022, 2023", "5", "completo"),
        # O prazo subiu de 3 para 5 anos: ninguém sai em 2027, só os de 2023 em 2028.
        ("MITSUBISHI/L200", 53, 12644, "2023", "5", "completo"),
        # Mudou só em 2025: os de 2024 ainda saem em 2027.
        ("VW/AMAROK", 60, 7328, "2024", "3", "completo"),
        ("VW/TERA", 29, 48139, "2025", "3", "parcial"),
        ("BYD/DOLPHIN", None, None, None, None, "na_garantia"),
        ("GM/S10", None, None, None, None, "na_garantia"),
        ("BMW/X1", None, None, "2025", "2", "sem_safra"),
        ("KIA/K2500", None, None, None, None, "sem_prazo"),
    ],
)
def test_05_prazo_de_cada_modelo(
    saida, modelo, posicao, potencial, anos_listados, anos_garantia, situacao
):
    x = saida[PADRAO, modelo]
    assert (x["posicao"], x["potencial"], x["situacao"]) == (posicao, potencial, situacao)
    assert (x["anos_listados"], x["anos_garantia"]) == (anos_listados, anos_garantia)


def test_05_modelo_com_prazo_antigo_vencido_fica_fora(saida):
    assert (PADRAO, "VW/GOL") not in saida


@pytest.mark.parametrize(
    "linhas, erro",
    [
        ("FIAT,,,,3,,2026-12-22,", "sem fonte"),
        ("FIAT,,,,0,url,2026-12-22,", "prazo inválido"),
        ("FIAT,VW/POLO,,,3,url,2026-12-22,", "não é da marca"),
        ("FIAT,,,2023,3,url,2026-12-22,\nFIAT,,2023,,5,url,2026-12-22,", "em conflito"),
    ],
)
def test_05_prazos_invalidos_param_o_pipeline(tmp_path, monkeypatch, linhas, erro):
    cabecalho = "marca,modelo,ano_de,ano_ate,anos,fonte_url,conferido_em,observacao\n"
    (tmp_path / "garantia.csv").write_text(cabecalho + linhas + "\n", encoding="utf-8")
    monkeypatch.setattr(pipeline, "SEEDS", tmp_path)
    with pytest.raises(pipeline.ErroPipeline, match=erro):
        pipeline.ler_garantia()


def test_06_relatorio_parcial_fora_da_garantia(base, saida):
    assert [x["ano_ref"] for x in base["bronze.relatorio"] if x["parcial"]] == [2026]
    assert not [x for x in saida.values() if "2026" in (x["anos_listados"] or "")]
    # VW/TERA vendeu em 2025 e 2026: só a safra de 2025 pode contar.
    for cenario in ("3_anos", PADRAO):
        assert saida[cenario, "VW/TERA"]["potencial_2027"] is None
        assert saida[cenario, "VW/TERA"]["anos_listados"] == "2025"


@pytest.mark.parametrize("cenario", PRAZOS)
def test_07_safra_ausente_nula_e_presente_igual_a_prata(base, saida, cenario):
    """Cada potencial anual é a quantidade publicada na safra, ou nulo se não houver."""
    de_para = {
        x["modelo_origem"]: x["modelo_padrao"]
        for x in ler_csv(RAIZ / "seeds" / "de_para_modelo.csv")
    }
    publicado = Counter()
    for x in base["prata.emplacamento"]:
        modelo = de_para.get(x["modelo"], x["modelo"])
        publicado[x["ano_ref"], modelo] += x["quantidade"]

    safras = {2027: 2027 - PRAZOS[cenario], 2028: 2028 - PRAZOS[cenario]}
    esperado = {
        modelo: tuple(publicado.get((safra, modelo)) for safra in safras.values())
        for ano, modelo in publicado
        if ano in safras.values()
    }
    obtido = {
        modelo: (x["potencial_2027"], x["potencial_2028"])
        for (c, modelo), x in saida.items()
        if c == cenario
    }
    assert obtido == esperado


def test_07_nenhum_zero_gravado(base):
    colunas = ("quantidade", "potencial_2027", "potencial_2028", "potencial")
    zeros = [
        (tabela, x["modelo"], coluna)
        for tabela in ("prata.emplacamento", *[t for t in base if t.startswith("ouro.")])
        for x in base[tabela]
        for coluna in colunas
        if x.get(coluna) == 0
    ]
    assert zeros == []


# ---------------------------------------------------------------- estoque e repetição


def test_08_estoque_sempre_ficticio(estoque):
    arquivo = ler_csv(RAIZ / "seeds" / "estoque_ficticio.csv")
    assert len(arquivo) == 30
    assert {x["ficticio"] for x in arquivo} == {"true"}
    com_estoque = [x for x in estoque.values() if x["kits_estoque"] is not None]
    assert com_estoque
    assert all(x["ficticio"] is True for x in com_estoque)


def test_09_duas_execucoes_iguais(execucoes):
    primeira, segunda = execucoes
    assert primeira.keys() == segunda.keys()
    diferentes = [t for t in primeira if primeira[t] != segunda[t]]
    assert diferentes == []


def test_10_parciais(saida, estoque):
    parciais = [x for x in saida.values() if x["situacao"] == "parcial"]
    assert parciais
    for x in parciais:
        anuais = [x["potencial_2027"], x["potencial_2028"]]
        assert anuais.count(None) == 1, x["modelo"]
        assert x["anos_ausentes"], x["modelo"]
        assert x["potencial"] == next(v for v in anuais if v is not None), x["modelo"]
    sinais = {x["sinal"] for x in estoque.values() if x["situacao"] == "parcial"}
    assert not sinais & {"manter", "rever"}


def test_10_completos_somam_os_anos_da_conta(saida):
    """Com um prazo só, são dois anos. Se o prazo mudou, pode sair alguém em um só."""
    completos = [x for x in saida.values() if x["situacao"] == "completo"]
    assert completos
    for x in completos:
        anuais = [v for v in (x["potencial_2027"], x["potencial_2028"]) if v is not None]
        assert x["potencial"] == sum(anuais), x["modelo"]
        assert x["anos_ausentes"] is None, x["modelo"]
        if x["cenario"] in PRAZOS:
            assert len(anuais) == 2, x["modelo"]


def test_11_nao_cadastrado_sem_estoque_nem_indice(estoque):
    linhas = [x for x in estoque.values() if x["sinal"] == "nao_cadastrado"]
    assert linhas
    assert all(x["kits_estoque"] is None and x["indice"] is None for x in linhas)


def test_12_todo_potencial_padrao_no_preparo(saida, estoque):
    com_potencial = {
        modelo
        for (cenario, modelo), x in saida.items()
        if cenario == PADRAO and x["potencial"] is not None
    }
    assert com_potencial
    assert com_potencial <= estoque.keys()


# ---------------------------------------------------------------- P2 e P3


def test_13_contraste_contagem(base):
    tipos = Counter(x["tipo"] for x in base["ouro.contraste"])
    assert tipos == {"ambos": 15, "so_novos": 5, "so_oficina": 5}


@pytest.mark.parametrize(
    "modelo, novos, oficina, tipo",
    [
        ("FIAT/STRADA", 1, 1, "ambos"),
        ("VW/TERA", 3, 29, "so_novos"),
        ("BYD/DOLPHIN MINI", 7, None, "so_novos"),
        ("NISSAN/KICKS", 34, 12, "so_oficina"),
        ("GM/ONIX PLUS", 21, 14, "so_oficina"),
    ],
)
def test_13_contraste_posicoes(base, modelo, novos, oficina, tipo):
    linhas = [
        (x["posicao_novos_2026"], x["posicao_oficina"], x["tipo"])
        for x in base["ouro.contraste"]
        if x["modelo"] == modelo
    ]
    assert linhas == [(novos, oficina, tipo)]


@pytest.mark.parametrize(
    "modelo, indice, sinal",
    [
        ("VW/POLO", 0.035, "reforçar"),
        ("FIAT/STRADA", 0.857, "manter"),
        ("JEEP/COMPASS", 1.319, "rever"),
        ("TOYOTA/YARIS HB", 0.333, "reforçar"),
        ("VW/TERA", 4.838, "inconclusivo"),
        ("HYUNDAI/CRETA", None, "nao_cadastrado"),
        ("VW/GOL", None, "sem_dado_externo"),
        ("BYD/SONG", None, "sem_dado_externo"),
    ],
)
def test_13_preparo_estoque(estoque, modelo, indice, sinal):
    linha = estoque[modelo]
    assert linha["sinal"] == sinal
    if indice is None:
        assert linha["indice"] is None
    else:
        assert linha["indice"] == pytest.approx(indice, abs=0.001)
