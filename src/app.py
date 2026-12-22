"""Painel do Radar da Oficina (SPEC, seção 7).

Lê somente a camada ouro de data/radar.duckdb, em modo somente leitura.
As conclusões são montadas por template com valores do banco.
"""

import re
from datetime import datetime
from pathlib import Path

import altair as alt
import duckdb
import pandas as pd
import streamlit as st

BANCO = Path(__file__).resolve().parent.parent / "data" / "radar.duckdb"
TABELAS = ("saida_garantia", "contraste", "preparo_estoque", "fonte")

CENARIO_PADRAO = "3_anos"
ROTULO_CENARIO = {
    "3_anos": "3 anos (padrão)",
    "4_anos": "4 anos",
    "5_anos": "5 anos",
    "por_marca": "Por marca",
}
TOP = 15
LIMITE_REFORCAR = 0.7
LIMITE_REVER = 1.3

SELO = "Estoque fictício, criado para demonstração"
NAO_LISTADO = "não listado"
SEM_CADASTRO = "sem cadastro no estoque"
MESES = "jan fev mar abr mai jun jul ago set out nov dez".split()
ROTULO_TIPO = {
    "ambos": "Nos\u00a0dois",
    "so_novos": "Só\u00a0novos",
    "so_oficina": "Só\u00a0oficina",
}

# Seção 7 do PRD.
LIMITES = (
    "Cada ranking lista só os 50 modelos mais vendidos de cada categoria.",
    "Não há recorte regional por modelo. A leitura é nacional.",
    "Emplacamento não considera perda total, exportação nem mudança de cidade.",
    "O acumulado de 2026 vai até novembro e não pode ser comparado com anos completos.",
    "A Fenabrave revisa números já publicados. Vale o relatório mais recente de cada ano.",
)


# --- Leitura -----------------------------------------------------------------


@st.cache_data(show_spinner=False)
def ler_ouro(caminho: str, _versao: float) -> dict[str, pd.DataFrame]:
    """Lê as tabelas da ouro e fecha a conexão, para não travar o pipeline."""
    with duckdb.connect(caminho, read_only=True) as con:
        return {t: con.execute(f"SELECT * FROM ouro.{t}").df() for t in TABELAS}


# --- Formatação --------------------------------------------------------------


def inteiro(valor) -> str:
    return f"{int(valor):,}".replace(",", ".")


def decimal(valor, casas: int = 3) -> str:
    return f"{valor:.{casas}f}".replace(".", ",")


def ou(valor, formato, ausente: str) -> str:
    """Formata o valor; nulo vira texto, nunca zero."""
    return ausente if pd.isna(valor) else formato(valor)


def ordinal(valor) -> str:
    return f"{int(valor)}º"


def texto(valor: str) -> str:
    """Neutraliza Markdown em nomes vindos dos PDFs."""
    return re.sub(r"([\\`*_\[\]<>$~:|#])", r"\\\1", valor)


def enumerar(itens) -> str:
    itens = list(itens)
    if len(itens) < 2:
        return "".join(itens)
    return f"{', '.join(itens[:-1])} e {itens[-1]}"


def nome_cenario(cenario: str) -> str:
    rotulo = ROTULO_CENARIO[cenario].lower()
    return f"cenário {rotulo}" if cenario == "por_marca" else f"cenário de {rotulo}"


def modelos(quantos: int) -> str:
    return "1 modelo" if quantos == 1 else f"{quantos} modelos"


# --- Safras e fontes ---------------------------------------------------------


def safras(saida: pd.DataFrame, cenario: str) -> list[int]:
    """Safras usadas no cenário, lidas do próprio banco."""
    listas = saida.loc[saida["cenario"] == cenario, "anos_listados"].dropna()
    return sorted({int(ano) for lista in listas for ano in lista.split(",")})


def meses_fonte(fonte: pd.DataFrame, anos) -> list[str]:
    linhas = fonte[fonte["ano_ref"].isin(list(anos))].sort_values("ano_ref")
    return [f"{MESES[f.mes_ref - 1]}/{f.ano_ref}" for f in linhas.itertuples()]


def mostrar_fonte(fonte: pd.DataFrame, anos, ficticio: bool = False) -> None:
    origem = f"Fonte: Fenabrave, {enumerar(meses_fonte(fonte, anos))}."
    if ficticio:
        origem += " Emplacamentos: Fenabrave (dado real). Estoque: fictício."
    st.caption(f"{origem} Elaboração própria.")


def mostrar_rodape(fonte: pd.DataFrame) -> None:
    meses = meses_fonte(fonte, fonte["ano_ref"])
    st.divider()
    st.caption(
        f"Fonte: Fenabrave, relatórios de {meses[0]} a {meses[-1]}. Elaboração própria."
    )


def marca_parcial(situacao, anos_listados, anos_cenario) -> str:
    """Marca exigida nos modelos que aparecem em só uma das safras."""
    if situacao != "parcial":
        return ""
    listados = {int(ano) for ano in anos_listados.split(",")}
    ausentes = [str(ano) for ano in anos_cenario if ano not in listados]
    return f"potencial mínimo: fora do top 50 em {enumerar(ausentes)}"


def mostrar_tabela(tabela: pd.DataFrame) -> None:
    st.table(tabela, hide_index=True, border="horizontal")


def mostrar_selo() -> None:
    st.badge(SELO, icon=":material/science:", color="orange")


# --- Gráficos ----------------------------------------------------------------


def cores() -> dict[str, str]:
    escuro = st.context.theme.type == "dark"
    return {
        "tinta": "#efefef" if escuro else "#191919",
        "apoio": "#9c9c9c" if escuro else "#666666",
        "azul": "#338ced" if escuro else "#257de0",
        "vermelho": "#e5605e" if escuro else "#d03b3b",
        "neutro": "#8a8a8a",
    }


def eixo_modelos(ordem: list[str]) -> alt.Y:
    return alt.Y(
        "rotulo:N",
        sort=ordem,
        title=None,
        axis=alt.Axis(
            labelExpr="split(datum.label, '\\n')",
            labelLimit=0,
            labelOverlap=False,
            ticks=False,
            domain=False,
        ),
    )


def rotular(dados: pd.DataFrame) -> pd.Series:
    """Nome do modelo com a marca de parcial na linha de baixo."""
    return dados["modelo"] + dados["marca"].map(lambda m: f"\n{m}" if m else "")


def grafico_potencial(top: pd.DataFrame) -> alt.LayerChart:
    cor = cores()
    dados = top[["modelo", "marca", "potencial"]].copy()
    dados["rotulo"] = rotular(dados)
    dados["valor"] = top["potencial"].map(inteiro)
    dados["em_2027"] = top["potencial_2027"].map(lambda v: ou(v, inteiro, NAO_LISTADO))
    dados["em_2028"] = top["potencial_2028"].map(lambda v: ou(v, inteiro, NAO_LISTADO))
    base = alt.Chart(dados).encode(
        y=eixo_modelos(dados["rotulo"].tolist()),
        x=alt.X(
            "potencial:Q",
            axis=None,
            scale=alt.Scale(domain=[0, float(dados["potencial"].max()) * 1.12]),
        ),
        tooltip=[
            alt.Tooltip("modelo:N", title="Modelo"),
            alt.Tooltip("valor:N", title="Potencial em 2027 e 2028"),
            alt.Tooltip("em_2027:N", title="Sai da garantia em 2027"),
            alt.Tooltip("em_2028:N", title="Sai da garantia em 2028"),
        ],
    )
    barras = base.mark_bar(color=cor["azul"], size=18, cornerRadiusEnd=4)
    valores = base.mark_text(align="left", dx=6, fontSize=13, color=cor["tinta"]).encode(
        text="valor:N"
    )
    return (barras + valores).properties(height=30 * len(dados))


def grafico_indice(dados: pd.DataFrame) -> alt.LayerChart:
    cor = cores()
    dados = dados[["modelo", "marca", "indice", "sinal"]].copy()
    dados["rotulo"] = rotular(dados)
    dados["valor"] = dados["indice"].map(decimal)
    maximo = max(float(dados["indice"].max()), LIMITE_REVER) * 1.15
    escala = alt.Scale(domain=[0, maximo])
    sinais = {
        "reforçar": cor["vermelho"],
        "manter": cor["neutro"],
        "rever": cor["azul"],
        "inconclusivo": "transparent",
    }
    base = alt.Chart(dados).encode(
        y=eixo_modelos(dados["rotulo"].tolist()),
        x=alt.X("indice:Q", axis=None, scale=escala),
        tooltip=[
            alt.Tooltip("modelo:N", title="Modelo"),
            alt.Tooltip("valor:N", title="Índice"),
            alt.Tooltip("sinal:N", title="Sinal"),
        ],
    )
    barras = base.mark_bar(
        size=16, cornerRadiusEnd=4, stroke=cor["neutro"], strokeWidth=1
    ).encode(
        color=alt.Color(
            "sinal:N",
            scale=alt.Scale(domain=list(sinais), range=list(sinais.values())),
            legend=alt.Legend(title="Sinal", orient="top", symbolStrokeWidth=1),
        )
    )
    # Valores em coluna à direita, para as linhas de 0,7 e 1,3 não os cortarem.
    valores = base.mark_text(align="right", fontSize=12, color=cor["tinta"]).encode(
        x=alt.value("width"), text="valor:N"
    )
    limites = pd.DataFrame(
        {
            "limite": [LIMITE_REFORCAR, LIMITE_REVER],
            "nome": [decimal(LIMITE_REFORCAR, 1), decimal(LIMITE_REVER, 1)],
        }
    )
    guia = alt.Chart(limites).encode(x=alt.X("limite:Q", axis=None, scale=escala))
    linhas = guia.mark_rule(color=cor["tinta"], strokeDash=[4, 3])
    nomes = guia.mark_text(baseline="bottom", dy=-4, fontSize=12, color=cor["tinta"]).encode(
        text="nome:N", y=alt.value(0)
    )
    # O selo vai dentro do gráfico, para continuar visível se a imagem for exportada.
    return (barras + linhas + valores + nomes).properties(
        height=40 * len(dados),
        title=alt.TitleParams(
            SELO, subtitle="Índice por modelo", anchor="start", subtitleColor=cor["apoio"]
        ),
    )


# --- Frases ------------------------------------------------------------------


def frase_p1(ranking: pd.DataFrame) -> str:
    primeiro, *demais = ranking.head(5).itertuples()
    minimo = "ao menos " if primeiro.situacao == "parcial" else ""
    return (
        f"{texto(primeiro.modelo)} lidera a saída da garantia em 2027 e 2028, com "
        f"{minimo}{inteiro(primeiro.potencial)} veículos. Em seguida vêm "
        f"{enumerar(texto(m.modelo) for m in demais)}."
    )


def frase_p2(contraste: pd.DataFrame, anos: list[int]) -> str:
    ambos = int((contraste["tipo"] == "ambos").sum())
    frase = (
        f"{modelos(ambos)} {'está' if ambos == 1 else 'estão'} nos dois top 20: "
        "o dos carros novos e o do potencial da oficina."
    )
    # Só modelos completos: nos parciais, a posição real na oficina pode ser melhor.
    # Sem uma das posições não há diferença a medir.
    dados = contraste[contraste["marca"] == ""]
    dados = dados.dropna(subset=["posicao_novos_2026", "posicao_oficina"]).copy()
    dados["diferenca"] = dados["posicao_oficina"] - dados["posicao_novos_2026"]
    dados = dados.sort_values("modelo")
    novos = dados[dados["diferenca"] > 0].nlargest(1, "diferenca")
    oficina = dados[dados["diferenca"] < 0].nsmallest(1, "diferenca")
    if len(novos) or len(oficina):
        frase += f" As diferenças a seguir consideram só modelos listados em {enumerar(map(str, anos))}."
    for linha, sentido in ((novos, "entre os novos"), (oficina, "na oficina")):
        for m in linha.itertuples():
            frase += (
                f" A maior diferença a favor da posição {sentido} é de {texto(m.modelo)}: "
                f"{ordinal(m.posicao_novos_2026)} entre os novos e "
                f"{ordinal(m.posicao_oficina)} no potencial da oficina."
            )
    return frase


def frase_p3(estoque: pd.DataFrame) -> str:
    reforcar = estoque[estoque["sinal"] == "reforçar"].sort_values(["indice", "modelo"])
    quantos = len(reforcar)
    if not quantos:
        return 'No estoque fictício, nenhum modelo tem sinal "reforçar".'
    menores = [f"{texto(m.modelo)} ({decimal(m.indice)})" for m in reforcar.head(3).itertuples()]
    verbo = "tem" if quantos == 1 else "têm"
    fim = (
        f"O de menor índice é {menores[0]}."
        if len(menores) == 1
        else f"Os {len(menores)} de menor índice são {enumerar(menores)}."
    )
    return f'No estoque fictício, {modelos(quantos)} {verbo} sinal "reforçar". {fim}'


def frase_lideres(saida: pd.DataFrame, cenarios: list[str]) -> str:
    lideres = saida[saida["posicao"] == 1].set_index("cenario")
    partes = [
        f"{texto(lideres.at[c, 'modelo'])} no {nome_cenario(c)}, "
        f"com {inteiro(lideres.at[c, 'potencial'])} veículos"
        for c in cenarios
    ]
    return f"Quem lidera o potencial: {'; '.join(partes)}."


def frase_mudancas(escolhido: pd.DataFrame, padrao: pd.DataFrame, cenario: str) -> str:
    if cenario == CENARIO_PADRAO:
        return (
            "Este é o cenário padrão, a referência da comparação: "
            f"nenhum modelo entra no top {TOP} nem sai dele."
        )
    rotulo = nome_cenario(cenario)
    atuais, antes = escolhido.head(TOP)["modelo"], padrao.head(TOP)["modelo"]
    entram = [texto(m) for m in atuais if m not in set(antes)]
    saem = [texto(m) for m in antes if m not in set(atuais)]
    if not entram and not saem:
        return f"No {rotulo}, o top {TOP} tem os mesmos modelos do padrão."
    return (
        f"No {rotulo}, {'entra' if len(entram) == 1 else 'entram'} no top {TOP} "
        f"{enumerar(entram)}; {'sai' if len(saem) == 1 else 'saem'} {enumerar(saem)}."
    )


# --- Abas --------------------------------------------------------------------


def aviso_cenario(anos: list[int]) -> None:
    st.caption(
        "Esta aba usa sempre a garantia de 3 anos: carros emplacados em "
        f"{enumerar(map(str, anos))}. Para testar outros prazos, veja Premissas e limites."
    )


def aba_resposta(ouro: dict, ranking: pd.DataFrame, anos: list[int]) -> None:
    fonte = ouro["fonte"]
    aviso_cenario(anos)

    st.subheader("Quais modelos mais devem sair da garantia em 2027 e 2028?")
    st.markdown(f"**{frase_p1(ranking)}**")
    st.altair_chart(
        grafico_potencial(ranking.head(TOP)),
        alt=f"Barras com o potencial dos {TOP} primeiros modelos em 2027 e 2028",
    )
    mostrar_fonte(fonte, anos)

    st.subheader("Em que essa lista difere dos carros novos mais vendidos hoje?")
    contraste = ouro["contraste"].merge(ranking[["modelo", "marca"]], on="modelo", how="left")
    contraste["marca"] = contraste["marca"].fillna("")
    contraste = contraste.sort_values(["posicao_oficina", "posicao_novos_2026"])
    st.markdown(f"**{frase_p2(contraste, anos)}**")
    parcial = fonte[fonte["parcial"]].iloc[0]
    periodo = f"jan a {MESES[parcial['mes_ref'] - 1]}/{parcial['ano_ref']}"
    mostrar_tabela(
        pd.DataFrame(
            {
                "Modelo": contraste["modelo"].map(texto),
                f"Posição entre os novos ({periodo})": contraste["posicao_novos_2026"].map(
                    lambda v: ou(v, ordinal, NAO_LISTADO)
                ),
                "Posição no potencial da oficina (2027 e 2028)": contraste[
                    "posicao_oficina"
                ].map(lambda v: ou(v, ordinal, NAO_LISTADO)),
                "Top 20": contraste["tipo"].map(ROTULO_TIPO),
                "Observação": contraste["marca"],
            }
        )
    )
    mostrar_fonte(fonte, [*anos, parcial["ano_ref"]])


def lista_estoque(
    titulo: str, frase: str, dados: pd.DataFrame, fonte: pd.DataFrame, anos: list[int],
    com_indice: bool = True,
) -> None:
    """Lista de um sinal, com selo, conclusão, tabela e fonte."""
    if dados.empty:
        return
    st.markdown(f"#### {titulo}")
    mostrar_selo()
    st.markdown(frase)
    colunas = {
        "Modelo": dados["modelo"].map(texto),
        "Sai da garantia em 2027": dados["potencial_2027"].map(
            lambda v: ou(v, inteiro, NAO_LISTADO)
        ),
        "Sai da garantia em 2028": dados["potencial_2028"].map(
            lambda v: ou(v, inteiro, NAO_LISTADO)
        ),
        "Kits em estoque (fictício)": dados["kits_estoque"].map(
            lambda v: ou(v, inteiro, SEM_CADASTRO)
        ),
    }
    if com_indice:
        colunas["Índice"] = dados["indice"].map(decimal)
    if dados["marca"].any():
        colunas["Observação"] = dados["marca"]
    mostrar_tabela(pd.DataFrame(colunas))
    mostrar_fonte(fonte, anos, ficticio=True)


def aba_estoque(ouro: dict, ranking: pd.DataFrame, anos: list[int]) -> None:
    fonte = ouro["fonte"]
    mostrar_selo()
    aviso_cenario(anos)

    estoque = ouro["preparo_estoque"].merge(
        ranking[["modelo", "marca", "potencial_2027", "potencial_2028"]],
        on="modelo",
        how="left",
    )
    estoque["marca"] = estoque["marca"].fillna("")

    st.subheader("O estoque está bem distribuído entre os modelos?")
    st.markdown(f"**{frase_p3(estoque)}**")
    st.markdown(
        "O índice divide a participação do modelo no estoque pela participação dele no "
        "potencial. Ele compara participações, não quantidades: mostra se o estoque está "
        "bem distribuído entre os modelos, não se o volume total é suficiente."
    )
    com_indice = estoque.dropna(subset=["indice"]).sort_values(["indice", "modelo"])
    st.altair_chart(
        grafico_indice(com_indice),
        alt=f"{SELO}. Barras com o índice por modelo e linhas em 0,7 e 1,3",
    )
    mostrar_fonte(fonte, anos, ficticio=True)

    def do_sinal(sinal: str) -> pd.DataFrame:
        return com_indice[com_indice["sinal"] == sinal]

    baixo, alto = decimal(LIMITE_REFORCAR, 1), decimal(LIMITE_REVER, 1)
    grupo = do_sinal("reforçar")
    lista_estoque(
        "Reforçar",
        f"{modelos(len(grupo))} com índice menor que {baixo}: a participação no estoque "
        "fictício está abaixo da participação no potencial.",
        grupo, fonte, anos,
    )
    sem_cadastro = estoque[estoque["sinal"] == "nao_cadastrado"]
    grupo = sem_cadastro[sem_cadastro["posicao_oficina"] <= TOP].sort_values("posicao_oficina")
    restantes = len(sem_cadastro) - len(grupo)
    resto = (
        f" Fora do top {TOP}, há mais {modelos(restantes)} com potencial e {SEM_CADASTRO}."
        if restantes
        else ""
    )
    lista_estoque(
        "Sem cadastro no estoque",
        f"{modelos(len(grupo))} do top {TOP} de potencial {SEM_CADASTRO}: "
        f"{enumerar(texto(m) for m in grupo['modelo'])}.{resto}",
        grupo, fonte, anos, com_indice=False,
    )
    grupo = do_sinal("manter")
    lista_estoque(
        "Manter",
        f"{modelos(len(grupo))} com índice de {baixo} a {alto}: a participação no estoque "
        "fictício acompanha a participação no potencial.",
        grupo, fonte, anos,
    )
    grupo = do_sinal("rever")
    lista_estoque(
        "Rever",
        f"{modelos(len(grupo))} com índice maior que {alto}: a participação no estoque "
        "fictício está acima da participação no potencial.",
        grupo, fonte, anos,
    )
    grupo = do_sinal("inconclusivo")
    lista_estoque(
        "Inconclusivo",
        f"{modelos(len(grupo))} sem conclusão: o potencial conhecido é um mínimo, "
        "portanto o índice real pode ser menor.",
        grupo, fonte, anos,
    )
    grupo = estoque[estoque["sinal"] == "sem_dado_externo"].sort_values("modelo")
    lista_estoque(
        "Sem dado externo",
        f"{modelos(len(grupo))} do estoque fictício fora do top 50 em "
        f"{enumerar(map(str, anos))}: sem potencial calculado e sem recomendação.",
        grupo, fonte, anos, com_indice=False,
    )


def aba_premissas(ouro: dict, padrao: pd.DataFrame) -> None:
    fonte, saida = ouro["fonte"], ouro["saida_garantia"]
    existentes = set(saida["cenario"])
    cenarios = [c for c in ROTULO_CENARIO if c in existentes]

    st.subheader("A resposta muda se a garantia for de 3, 4 ou 5 anos?")
    cenario = st.radio(
        "Prazo de garantia (muda somente esta aba)",
        cenarios,
        format_func=ROTULO_CENARIO.get,
        horizontal=True,
    )
    escolhido = saida[(saida["cenario"] == cenario) & saida["posicao"].notna()]
    escolhido = escolhido.sort_values("posicao")
    st.markdown(f"**{frase_lideres(saida, cenarios)}**")
    st.markdown(f"**{frase_mudancas(escolhido, padrao, cenario)}**")

    top = escolhido.head(TOP)
    posicoes = padrao.set_index("modelo")["posicao"]
    anos = safras(saida, cenario)
    marcas = [marca_parcial(m.situacao, m.anos_listados, anos) for m in top.itertuples()]
    tabela = pd.DataFrame(
        {
            f"Posição no {nome_cenario(cenario)}": top["posicao"].map(ordinal),
            "Modelo": top["modelo"].map(texto),
            "Potencial em 2027 e 2028": top["potencial"].map(inteiro),
            "Posição no padrão (garantia de 3 anos)": top["modelo"]
            .map(posicoes)
            .map(lambda v: ou(v, ordinal, NAO_LISTADO)),
        }
    )
    if any(marcas):
        tabela["Observação"] = marcas
    mostrar_tabela(tabela)
    todas = {ano for c in cenarios for ano in safras(saida, c)}
    st.caption(
        f"Safras deste cenário: {enumerar(map(str, anos))}. "
        "A frase sobre quem lidera usa todas as safras citadas na fonte."
    )
    mostrar_fonte(fonte, todas)

    st.subheader("Premissas")
    st.markdown(
        "- A garantia é contada do ano do emplacamento. É uma simplificação: "
        "o prazo varia por marca e modelo.\n"
        "- Sair da garantia não significa ir para a oficina independente. "
        "O indicador mede potencial."
    )
    st.subheader("O que o dado não permite afirmar")
    st.markdown("\n".join(f"- {limite}" for limite in LIMITES))

    st.subheader("Fontes")
    relatorios = fonte.sort_values("ano_ref")
    datas = relatorios["coletado_em"].map(
        lambda v: datetime.fromisoformat(v).strftime("%d/%m/%Y")
    )
    meses = meses_fonte(fonte, relatorios["ano_ref"])
    st.markdown(
        f"O painel usa {len(relatorios)} relatórios da Fenabrave, de {meses[0]} a "
        f"{meses[-1]}, coletados em {enumerar(dict.fromkeys(datas))}."
    )
    mostrar_tabela(
        pd.DataFrame(
            {
                "Relatório": meses,
                "Período": [
                    f"Parcial, jan a {MESES[f.mes_ref - 1]}" if f.parcial else "Ano completo"
                    for f in relatorios.itertuples()
                ],
                "Coletado em": datas.tolist(),
                "Endereço": relatorios["url"].tolist(),
            }
        )
    )
    mostrar_fonte(fonte, fonte["ano_ref"])


def main() -> None:
    st.set_page_config(page_title="Radar da Oficina")
    st.title("Radar da Oficina")
    if not BANCO.exists():
        st.error("Banco não encontrado. Rode antes: python src/pipeline.py")
        st.stop()
    ouro = ler_ouro(str(BANCO), BANCO.stat().st_mtime)

    saida = ouro["saida_garantia"]
    anos = safras(saida, CENARIO_PADRAO)
    padrao = saida[(saida["cenario"] == CENARIO_PADRAO) & saida["posicao"].notna()]
    padrao = padrao.sort_values("posicao").reset_index(drop=True)
    padrao["marca"] = [
        marca_parcial(m.situacao, m.anos_listados, anos) for m in padrao.itertuples()
    ]

    resposta, estoque, premissas = st.tabs(["Resposta", "Estoque", "Premissas e limites"])
    with resposta:
        aba_resposta(ouro, padrao, anos)
        mostrar_rodape(ouro["fonte"])
    with estoque:
        aba_estoque(ouro, padrao, anos)
        mostrar_rodape(ouro["fonte"])
    with premissas:
        aba_premissas(ouro, padrao)
        mostrar_rodape(ouro["fonte"])


main()
