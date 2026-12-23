"""Painel da Quarta Revisão, a rede fictícia do Radar da Oficina (SPEC, seção 7).

Lê somente a camada ouro: de data/radar.duckdb ou, na nuvem, da cópia no Supabase.
As conclusões são montadas por template com valores do banco.
"""

import base64
from datetime import datetime
from html import escape
from pathlib import Path

import pandas as pd
import psycopg
import streamlit as st

import ouro as ouro_dados

RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "data" / "radar.duckdb"
LOGO = RAIZ / "assets" / "logo-negativo.svg"
SIMBOLO = RAIZ / "assets" / "simbolo.svg"

CENARIO_PADRAO = "por_modelo"
ROTULO_CENARIO = {
    "por_modelo": "Prazo de cada modelo",
    "3_anos": "3 anos",
    "4_anos": "4 anos",
    "5_anos": "5 anos",
}
TOP = 15
DESTAQUE = 5
LIMITE_REFORCAR = 0.7
LIMITE_REVER = 1.3

SELO = "Estoque fictício, criado para demonstração"
NAO_LISTADO = "não listado"
NA_GARANTIA = "na garantia até depois de 2028"
PRAZOS_URL = "https://github.com/PaulaRangel/radar-oficina/blob/main/seeds/garantia.csv"
MESES = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro"
).split()
GRUPOS_P2 = {
    "ambos": "Entre os 20 primeiros nas duas listas",
    "so_oficina": "Só entre os 20 que mais saem da garantia",
    "so_novos": "Só entre os 20 novos mais vendidos",
}

# sinal no banco: (etiqueta, símbolo, classe de cor, significado, o que fazer)
ETIQUETAS = {
    "reforçar": (
        "Reforçar", "▲", "reforcar",
        "A fatia de peças é bem menor que a fatia de carros a caminho.",
        "Olhar primeiro na próxima compra.",
    ),
    "nao_cadastrado": (
        "Fora do estoque", "+", "cinza",
        f"Está entre os {TOP} com mais carros a caminho, e a rede não tem nenhuma peça "
        "cadastrada.",
        "Avaliar se vale começar a comprar.",
    ),
    "manter": (
        "Manter", "●", "cinza",
        "A fatia de peças acompanha a fatia de carros.",
        "Seguir como está.",
    ),
    "rever": (
        "Rever", "▼", "rever",
        "A fatia de peças é maior que a fatia de carros a caminho.",
        "Segurar a compra e conferir o giro.",
    ),
    "inconclusivo": (
        "Falta informação", "?", "vazado",
        "O carro só aparece entre os mais vendidos em um dos anos da conta. O número real "
        "pode ser maior.",
        "Não decidir só por este painel.",
    ),
    "sem_dado_externo": (
        "Sem comparação", "–", "cinza",
        "Há peça na prateleira, mas o carro continua na garantia depois de 2028 ou não está "
        "entre os mais vendidos nos anos da conta.",
        "Decidir pelo histórico da oficina.",
    ),
}

# Seção 7 do PRD. O limite do ano parcial é montado em limites_do_dado.
LIMITES = (
    "Cada ranking lista só os 50 modelos mais vendidos de cada categoria.",
    "Não há recorte regional por modelo. A leitura é nacional.",
    "Emplacamento não considera perda total, exportação nem mudança de cidade.",
    "A Fenabrave revisa números já publicados. Vale o relatório mais recente de cada ano.",
)

ESTILO = """
<style>
[data-testid="stMainBlockContainer"] {max-width: 2000px; padding: 3.4rem 2.2rem 2rem}
[role="tab"] p {font-size: 1.1rem; font-weight: 600}
[data-testid="stWidgetLabel"] p, [role="radiogroup"] p {font-size: 1rem}
.qr {font-size: 1rem; line-height: 1.5; --azul: #1d5fa8; --laranja: #c2410c; --cinza: #7b8794;
  --suave: color-mix(in srgb, var(--azul) 45%, transparent);
  --apoio: color-mix(in srgb, currentColor 75%, transparent);
  --linha: color-mix(in srgb, currentColor 18%, transparent);
  --borda: color-mix(in srgb, currentColor 32%, transparent);
  --fundo: color-mix(in srgb, var(--azul) 9%, transparent)}
.qr a {color: inherit}
.qr h1 {margin: 0; padding: 0; line-height: 1}
.qr h2 {font-size: 1.95rem; line-height: 1.2; margin: 0 0 .7rem; padding: 0; text-wrap: balance}
.qr h3 {font-size: 1.4rem; line-height: 1.25; margin: 0 0 .5rem; padding: 0}
.qr h4 {font-size: 1.15rem; margin: 0; padding: 0}
.qr p {margin: 0 0 .7rem; font-size: 1rem; max-width: 75ch}
.qr ul {margin: 0; padding-left: 1.2rem} .qr li {font-size: 1rem; margin-bottom: .35rem}
.qr .apoio {color: var(--apoio)}
.qr .fonte {color: var(--apoio); font-size: .9rem; margin: .7rem 0 0; max-width: none}
.qr .selo {display: inline-block; background: #ffe3cf; color: #7a2e06; border-radius: 6px;
  padding: .2rem .65rem; font-size: .9rem; font-weight: 600}
.qr .selo.real {background: #dcebf8; color: #123f6b; margin-right: .3rem}
.qr.topo {background: #16324f; border-radius: 10px; padding: 1.1rem 1.6rem; display: flex;
  flex-wrap: wrap; gap: .8rem; justify-content: space-between; align-items: center}
.qr.topo img {height: 72px; max-width: 100%; display: block}
.qr .duo {display: grid; gap: 1.8rem 2.4rem;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 480px), 1fr))}
.qr .duo > * {min-width: 0}
.qr .etiquetas {display: grid; gap: .9rem;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr))}
.qr .quadros {display: grid; gap: 1.6rem 2.4rem; grid-template-columns: minmax(0, 1fr)}
.qr .cartao {border: 1px solid var(--borda); border-top: 5px solid var(--cor, var(--azul));
  border-radius: 10px; overflow: hidden; display: flex; flex-direction: column; min-width: 0}
.qr .cartao > header {background: var(--fundo); border-bottom: 1px solid var(--borda);
  padding: .8rem 1.2rem}
.qr .cartao > header p {margin: .3rem 0 0; max-width: none}
.qr .cartao > header :is(h2, h3) {margin: .3rem 0 0}
.qr .cartao .corpo {padding: .5rem .6rem 0}
.qr .cartao.grafico .corpo {padding: 1rem 1.2rem 0}
.qr .coluna {display: flex; flex-direction: column; gap: 1.6rem}
.qr .coluna .quadro {flex: 1}
.qr summary {cursor: pointer; margin-top: .8rem; font-weight: 600}
.qr .cartao > .fonte {margin: auto 0 0; padding: .8rem 1.2rem}
.qr .cartao tr:last-child td {border-bottom: 0}
.qr .cartao > header .cabeca {margin: 0} .qr .cartao .cabeca .selo {margin-left: auto}
.qr .cartao > header .cabeca .apoio {margin: 0}
.qr .cartao.reforcar {--cor: var(--laranja)} .qr .cartao.rever {--cor: var(--azul)}
.qr .cartao.cinza, .qr .cartao.vazado {--cor: var(--cinza)}
@media (min-width: 1100px) {
  .qr .quadros {grid-template-columns: repeat(2, minmax(0, 1fr))}
  .qr .quadros.listas {grid-auto-flow: column; grid-template-rows: repeat(var(--linhas), auto)}
  .qr .listas .cartao {display: grid; grid-row: span 3; grid-template-rows: subgrid; row-gap: 0}
  .qr .etiquetas {grid-template-columns: repeat(3, minmax(0, 1fr))}
  .qr .quadros.contraste > :first-child {grid-row: span 2}
  .qr .cartao table {table-layout: fixed} .qr .cartao th:first-child {width: 34%}
}
@media (min-width: 1100px) {.qr .duo.larga {grid-template-columns: 1.7fr 1fr}}
.qr .quadro {background: var(--fundo); border-radius: 10px; padding: 1.2rem 1.4rem;
}
.qr .quadro > :last-child {margin-bottom: 0}
.qr .anos {display: grid; grid-template-columns: repeat(4, 1fr); gap: .5rem;
  text-align: center; align-self: center; line-height: 1.35; font-size: .95rem}
.qr .anos b {display: grid; place-items: center; width: 3.3rem; height: 3.3rem; color: #fff;
  border-radius: 50%; margin: 0 auto .5rem; background: #16324f; font-size: 1.35rem;
  border: 1px solid var(--linha)}
.qr .anos .quarta {font-weight: 600} .qr .anos .quarta b {background: #c2410c}
.qr .barra {display: grid; grid-template-columns: 12.5rem 1fr 4.6rem; gap: .7rem;
  align-items: center; padding: .24rem 0; line-height: 1.2}
.qr .barra .nome {text-align: right; overflow-wrap: anywhere}
.qr .barra .nome small, .qr td small {display: block; color: var(--apoio); font-size: .9rem}
.qr .barra b {font-weight: 600; font-variant-numeric: tabular-nums; text-align: right}
.qr .trilho {position: relative; display: grid; align-items: center; align-self: stretch;
  min-height: 1.15rem}
.qr .trilho i {display: block; height: 1.15rem; border-radius: 0 4px 4px 0; min-width: 2px;
  background: var(--suave)}
.qr .trilho i.azul, .qr .trilho i.rever {background: var(--azul)}
.qr .trilho i.reforcar {background: var(--laranja)}
.qr .trilho i.cinza {background: var(--cinza)}
.qr .trilho i.vazado {background: transparent; border: 2px dashed var(--cinza)}
.qr .limite {position: absolute; top: -.26rem; bottom: -.26rem; border-left: 2px dashed currentColor}
.qr .escala {height: 1.4rem} .qr .escala .limite {border: 0; top: 0; white-space: nowrap;
  font-size: .9rem; font-weight: 600}
.qr .escala .antes {transform: translateX(-100%); padding-right: .15rem}
.qr .escala .depois {padding-left: .15rem}
.qr .fatia {background: var(--linha); border-radius: 4px; overflow: hidden;
  margin: .2rem 0 .8rem}
.qr .etiqueta {border: 1px solid var(--linha); border-radius: 10px; padding: 1rem 1.2rem}
.qr .cabeca {display: flex; align-items: center; gap: .6rem; flex-wrap: wrap;
  margin-bottom: .5rem}
.qr .cabeca .apoio {margin-left: auto}
.qr .icone {display: inline-grid; place-items: center; width: 1.8rem; height: 1.8rem;
  border-radius: 50%; font-weight: 700; font-size: .9rem; color: #fff; background: #5d6975}
.qr .icone.reforcar {background: var(--laranja)} .qr .icone.rever {background: var(--azul)}
.qr .icone.vazado {background: transparent; color: inherit; border: 2px dashed var(--cinza)}
.qr .etiqueta p:last-child {margin: 0}
.qr .rolagem {overflow-x: auto}
.qr table {width: 100%; border-collapse: collapse; font-size: 1rem; margin: 0}
.qr th {text-align: right; font-weight: 600; color: var(--apoio); font-size: .95rem;
  line-height: 1.25; vertical-align: bottom}
.qr th, .qr td {padding: .42rem .6rem; border: 0; border-bottom: 1px solid var(--linha)}
.qr td {text-align: right; font-variant-numeric: tabular-nums}
.qr th.texto, .qr td.texto {text-align: left}
.qr hr {border: 0; border-top: 1px solid var(--linha); margin: 1rem 0}
@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"] {padding: 3.6rem 1rem 1.5rem}
  .qr h2 {font-size: 1.55rem} .qr.topo {padding: 1rem}
  .qr .barra {grid-template-columns: 1fr 4.1rem; gap: .1rem .5rem; padding: .35rem 0}
  .qr .barra .nome {grid-column: 1 / -1; text-align: left}
  .qr .barra > span:empty {display: none} .qr .limite {top: 0; bottom: 0}
  .qr .empilha table {font-size: .85rem} .qr .empilha th {font-size: .85rem}
  .qr .empilha tr {display: grid; grid-template-columns: repeat(var(--valores), minmax(0, 1fr));
    border-bottom: 1px solid var(--linha)}
  .qr .empilha :is(th, td) {border: 0; padding: .3rem .2rem}
  .qr .empilha :is(th, td):first-child {grid-column: 1 / -1; font-size: 1rem; font-weight: 600;
    padding-bottom: 0}
  .qr .empilha small {font-weight: 400}
  .qr .anos b {width: 2.6rem; height: 2.6rem} .qr th, .qr td {padding: .42rem .35rem}
}
</style>
"""


# --- Leitura -----------------------------------------------------------------


@st.cache_data(show_spinner=False)
def ler_ouro_local(caminho: str, versao: float) -> dict[str, pd.DataFrame]:
    """versao é a data do banco e renova o cache quando ele muda. Não pode começar com
    sublinhado: o Streamlit ignoraria o argumento.
    """
    return ouro_dados.ler_local(caminho)


@st.cache_data(show_spinner="Carregando os dados...", ttl="1h")
def ler_ouro_nuvem() -> dict[str, pd.DataFrame]:
    return ouro_dados.ler_nuvem(dict(st.secrets["supabase_leitura"]))


def ler_ouro() -> dict[str, pd.DataFrame]:
    """Lê do DuckDB, se existir, ou da cópia no Supabase. Sem dados, avisa e para."""
    if BANCO.exists():
        return ler_ouro_local(str(BANCO), BANCO.stat().st_mtime)
    try:
        return ler_ouro_nuvem()
    except (FileNotFoundError, KeyError):  # sem credencial
        st.error("Banco não encontrado. Rode antes: python src/pipeline.py")
    except (psycopg.Error, LookupError) as erro:
        print(f"Falha ao ler o Supabase: {erro}")  # só no log do app
        st.error("Os dados não estão disponíveis agora. Tente de novo em alguns minutos.")
    st.stop()


# --- Formatação --------------------------------------------------------------


def inteiro(valor) -> str:
    return f"{int(valor):,}".replace(",", ".")


def decimal(valor, casas: int = 2) -> str:
    return f"{valor:.{casas}f}".replace(".", ",")


def ou(valor, formato, ausente: str) -> str:
    """Formata o valor; nulo vira texto, nunca zero."""
    return ausente if pd.isna(valor) else formato(valor)


def ordinal(valor) -> str:
    return f"{int(valor)}º"


def nome(modelo: str) -> str:
    """Nome para a tela: espaço no lugar da barra, seguro para HTML."""
    return escape(modelo.replace("/", " "))


def enumerar(itens) -> str:
    itens = list(itens)
    if len(itens) < 2:
        return "".join(itens)
    return f"{', '.join(itens[:-1])} e {itens[-1]}"


def modelos(quantos: int) -> str:
    if quantos == 0:
        return "nenhum modelo"
    return "1 modelo" if quantos == 1 else f"{quantos} modelos"


def de_cada_cem(parte: float) -> str:
    quantos = round(parte * 100)
    if parte < 0.01:
        return "<b>menos de 1</b> é"
    return f"<b>{quantos}</b> {'é' if quantos == 1 else 'são'}"


# --- Peças da tela -----------------------------------------------------------


def mostrar(conteudo: str, classe: str = "") -> None:
    st.html(f'<div class="qr {classe}" lang="pt-BR">{conteudo}</div>')


def selo_ficticio() -> str:
    return f'<p><span class="selo">{SELO}</span></p>'


def tabela(colunas: list[str], linhas: list[list], de_texto: tuple = (0,)) -> str:
    """Tabela em HTML. As células já chegam seguras; de_texto alinha à esquerda.

    Com mais de 3 colunas, no celular o modelo sobe para uma linha própria (classe empilha).
    Os papéis explícitos mantêm a leitura como tabela quando o CSS muda o display.
    """
    classe = [' class="texto"' if i in de_texto else "" for i in range(len(colunas))]
    cabeca = "".join(
        f'<th scope="col" role="columnheader"{c}>{t}</th>' for c, t in zip(classe, colunas)
    )
    corpo = "".join(
        '<tr role="row">'
        + "".join(f'<td role="cell"{c}>{v}</td>' for c, v in zip(classe, linha))
        + "</tr>"
        for linha in linhas
    )
    empilha = "empilha" if len(colunas) > 3 else ""
    return (
        f'<div class="rolagem {empilha}" style="--valores:{len(colunas) - 1}">'
        f'<table role="table"><thead role="rowgroup"><tr role="row">{cabeca}</tr></thead>'
        f'<tbody role="rowgroup">{corpo}</tbody></table></div>'
    )


def cartao(cabeca: str, corpo: str, fonte: str, classe: str = "") -> str:
    """Quadro com borda, cabeçalho destacado, conteúdo e fonte na base."""
    return (
        f'<section class="cartao {classe}"><header>{cabeca}</header>'
        f'<div class="corpo">{corpo}</div>{fonte}</section>'
    )


def com_marca(modelo: str, marca: str, aviso: str = "número mínimo") -> str:
    return nome(modelo) + (f"<small>{aviso}: {marca}</small>" if marca else "")


def mes_curto(mes: int) -> str:
    return MESES[mes - 1][:3]


def meses_fonte(fonte: pd.DataFrame, anos) -> list[str]:
    linhas = fonte[fonte["ano_ref"].isin(list(anos))].sort_values("ano_ref")
    return [f"{mes_curto(f.mes_ref)}/{f.ano_ref}" for f in linhas.itertuples()]


def texto_fonte(fonte: pd.DataFrame, anos, ficticio: bool = False) -> str:
    origem = f"Fonte: Fenabrave, {enumerar(meses_fonte(fonte, anos))}."
    if ficticio:
        origem += " Carros: Fenabrave (dado real). Estoque: fictício."
    else:
        origem = f'<span class="selo real">Dado real</span> {origem}'
    return f'<p class="fonte">{origem} Elaboração própria.</p>'


def mostrar_rodape(fonte: pd.DataFrame) -> None:
    meses = meses_fonte(fonte, fonte["ano_ref"])
    mostrar(
        f'<hr><p class="fonte">Fonte: Fenabrave, relatórios de {meses[0]} a {meses[-1]}. '
        "Elaboração própria.</p>"
    )


# --- Safras ------------------------------------------------------------------


def safras(saida: pd.DataFrame, cenario: str) -> list[int]:
    """Anos de emplacamento usados no cenário, lidos do próprio banco."""
    listas = saida.loc[saida["cenario"] == cenario, "anos_listados"].dropna()
    return sorted({int(ano) for lista in listas for ano in lista.split(",")})


def marca_parcial(situacao, anos_ausentes) -> str:
    """Marca dos modelos com ano de venda fora da lista; com_marca põe o aviso antes."""
    if situacao != "parcial":
        return ""
    return f"fora dos 50 mais vendidos em {enumerar(anos_ausentes.split(', '))}"


def tempo(anos_garantia: str) -> str:
    """'5' vira '5 anos'; '3, 5' vira '3 e 5 anos'."""
    return f"{enumerar(anos_garantia.split(', '))} anos"


# --- Aba 1: os carros que vêm aí ---------------------------------------------


def historia(anos: list[int]) -> str:
    vendidos = enumerar(map(str, anos))
    return f"""
    <div class="duo"><div>
      <h2>Que carros podem chegar à oficina em 2027 e 2028?</h2>
      <p>A Quarta Revisão é uma rede de oficinas e autopeças. Ela compra peças olhando os
      carros que <b>já atendeu</b>. O problema é que esse histórico não mostra os carros que
      <b>ainda vão chegar</b>.</p>
      <p>Durante a garantia, muita gente faz a revisão na concessionária. Quando ela termina,
      o dono pode escolher outra oficina. E os carros que saem da garantia em 2027 e 2028 já
      foram vendidos, em {vendidos}.</p>
    </div>
    <div class="anos">
      <div><b>1</b>1º ano<br>na garantia</div>
      <div><b>2</b>2º ano<br>na garantia</div>
      <div><b>3</b>3º ano<br>fim da garantia</div>
      <div class="quarta"><b>4</b>A próxima revisão pode ser aqui</div>
      <p class="apoio" style="grid-column: 1 / -1; margin: .6rem auto 0">Exemplo com 3 anos de
      garantia. Com 5 anos, a primeira revisão fora dela é a sexta.</p>
    </div></div>"""


def frase_p1(ranking: pd.DataFrame) -> str:
    primeiro, *demais = ranking.head(DESTAQUE).itertuples()
    minimo = "ao menos " if primeiro.situacao == "parcial" else ""
    return (
        f"<h3>{nome(primeiro.modelo)} puxa a fila, com {minimo}"
        f"{inteiro(primeiro.potencial)} carros saindo da garantia</h3>"
        f"<p>Em seguida vêm {enumerar(nome(m.modelo) for m in demais)}.</p>"
    )


def barras_potencial(top: pd.DataFrame) -> str:
    maior = top["potencial"].max()
    linhas = []
    for i, m in enumerate(top.itertuples()):
        linhas.append(
            f'<div class="barra"><span class="nome">{com_marca(m.modelo, m.marca)}'
            f"<small>garantia de {tempo(m.anos_garantia)}</small></span>"
            f'<span class="trilho"><i class="{"azul" if i < DESTAQUE else ""}" '
            f'style="width:{m.potencial / maior * 100:.1f}%"></i></span>'
            f"<b>{inteiro(m.potencial)}</b></div>"
        )
    return "".join(linhas)


def tabela_por_ano(top: pd.DataFrame) -> str:
    """2027 e 2028 em texto, recolhidos para não carregar o gráfico."""
    linhas = [
        [
            com_marca(m.modelo, m.marca),
            tempo(m.anos_garantia),
            ou(m.potencial_2027, inteiro, NAO_LISTADO),
            ou(m.potencial_2028, inteiro, NAO_LISTADO),
            inteiro(m.potencial),
        ]
        for m in top.itertuples()
    ]
    return (
        "<details><summary>Ver 2027 e 2028 separados</summary>"
        + tabela(["Modelo", "Garantia", "Em 2027", "Em 2028", "Nos dois anos"], linhas)
        + "</details>"
    )


def maiores_diferencas(contraste: pd.DataFrame) -> list:
    """Modelos completos com a maior diferença: [melhor na oficina, melhor nos novos].

    Nos parciais a posição real na oficina pode ser melhor, por isso ficam de fora.
    """
    dados = contraste[contraste["marca"] == ""]
    dados = dados.dropna(subset=["posicao_novos_2026", "posicao_oficina"]).copy()
    dados["diferenca"] = dados["posicao_oficina"] - dados["posicao_novos_2026"]
    dados = dados.sort_values("modelo")
    oficina = dados[dados["diferenca"] < 0].nsmallest(1, "diferenca")
    novos = dados[dados["diferenca"] > 0].nlargest(1, "diferenca")
    return [*oficina.itertuples(), *novos.itertuples()]


def frase_p2(contraste: pd.DataFrame, ano_novos: int) -> str:
    ambos = int((contraste["tipo"] == "ambos").sum())
    frase = (
        f"<h3>As duas listas não são iguais: {modelos(ambos)} de 20 "
        f"{'aparece' if ambos == 1 else 'aparecem'} nas duas</h3>"
    )
    exemplos = [
        f"O {nome(m.modelo)} é o <b>{ordinal(m.posicao_novos_2026)}</b> entre os carros "
        f"novos de {ano_novos} e o <b>{ordinal(m.posicao_oficina)}</b> entre os que saem "
        "da garantia."
        for m in maiores_diferencas(contraste)
    ]
    presos = contraste[contraste["na_garantia"]].nsmallest(1, "posicao_novos_2026")
    exemplos += [
        f"O {nome(m.modelo)}, <b>{ordinal(m.posicao_novos_2026)}</b> entre os novos, nem "
        "aparece na segunda lista: a garantia dele vai além de 2028."
        for m in presos.itertuples()
    ]
    return frase + (f"<p>{' '.join(exemplos)}</p>" if exemplos else "")


def aba_carros(ouro: dict, ranking: pd.DataFrame, anos: list[int]) -> None:
    fonte = ouro["fonte"]
    vendidos = enumerar(map(str, anos))
    top = ranking.head(TOP)
    mostrar(historia(anos) + "<hr>")
    mostrar(f"""
    <div class="duo larga">
    {cartao(frase_p1(ranking), barras_potencial(top) + tabela_por_ano(top),
            texto_fonte(fonte, anos), "grafico")}
    <div class="quadro"><h3>Como ler</h3>
      <p>Cada barra mostra quantos carros daquele modelo saem da garantia em 2027 e 2028, no
      Brasil todo. São os {TOP} modelos com mais carros. Os {DESTAQUE} primeiros, citados na
      frase, estão em azul mais forte.</p>
      <p>É o tamanho da oportunidade, não uma promessa: nem todo dono troca a concessionária
      pela oficina.</p>
      <h3>Cada modelo com o seu prazo</h3>
      <p>Quem tem 3 anos de garantia e sai dela em 2027 foi vendido em 2024. Quem tem 5 anos foi
      vendido em 2022. Por isso a conta usa o prazo que valia para cada modelo no ano da venda.
      Em <b>Como chegamos aqui</b> dá para ver o que mudaria com um prazo igual para todos.</p></div>
    </div><hr>""")

    contraste = ouro["contraste"].merge(ranking[["modelo", "marca"]], on="modelo", how="left")
    contraste["marca"] = contraste["marca"].fillna("")
    saida = ouro["saida_garantia"]
    presos = saida[(saida["cenario"] == CENARIO_PADRAO) & (saida["situacao"] == "na_garantia")]
    contraste["na_garantia"] = contraste["modelo"].isin(presos["modelo"])
    contraste = contraste.sort_values(["posicao_oficina", "posicao_novos_2026"])
    recente = fonte.sort_values("ano_ref").iloc[-1]
    ano_novos = int(recente["ano_ref"])
    if recente["parcial"]:
        periodo = f"jan a {mes_curto(recente['mes_ref'])}/{ano_novos}"
        motivo = f"{ano_novos} ainda não fechou"
    else:
        periodo = str(ano_novos)
        motivo = f"a primeira lista cobre só {ano_novos} e a segunda soma {vendidos}"
    colunas = ["Modelo", f"Entre os novos ({periodo})", "Na saída da garantia (2027 e 2028)"]

    def grupo(tipo: str) -> str:
        linhas = [
            [
                com_marca(m.modelo, m.marca, "a posição pode ser melhor"),
                ou(m.posicao_novos_2026, ordinal, NAO_LISTADO),
                ou(m.posicao_oficina, ordinal, NA_GARANTIA if m.na_garantia else NAO_LISTADO),
            ]
            for m in contraste[contraste["tipo"] == tipo].itertuples()
        ]
        if not linhas:
            return ""
        return cartao(
            f'<div class="cabeca"><h4>{GRUPOS_P2[tipo]}</h4>'
            f'<span class="apoio">{modelos(len(linhas))}</span></div>',
            tabela(colunas, linhas),
            texto_fonte(fonte, [*anos, ano_novos]),
        )

    mostrar(f"""
    <h2>Por que não olhar só os carros mais vendidos de hoje?</h2>
    <div class="duo"><div>{frase_p2(contraste, ano_novos)}</div>
    <div><p>Quem vende carro novo olha a primeira lista. Quem conserta precisa olhar a segunda:
      ela mostra os carros vendidos em {vendidos}, que agora se aproximam do fim da garantia.</p>
      <p class="apoio">Nas comparações de posição, os exemplos usam só modelos listados em todos
      os anos da conta. Comparamos
      posições, não quantidades, porque {motivo}.</p></div></div><br>
    <div class="quadros contraste">
    {grupo("ambos")}{grupo("so_oficina")}{grupo("so_novos")}</div>""")


# --- Aba 2: o estoque está pronto? -------------------------------------------


def exemplo_reforcar(reforcar: pd.DataFrame, comparados: int, origem: str) -> str:
    """Explica a conta com o modelo de maior potencial entre os de sinal reforçar."""
    if reforcar.empty:
        return ""
    m = reforcar.nlargest(1, "potencial").iloc[0]
    modelo = nome(m["modelo"])
    fatias = "".join(
        f'{frase}<div class="fatia"><span class="trilho"><i class="{cor}" '
        f'style="width:{parte * 100:.1f}%"></i></span></div>'
        for frase, parte, cor in (
            (
                f"De cada 100 carros a caminho, contando só os {comparados} modelos comparados, "
                f"{de_cada_cem(m['part_demanda'])} {modelo}.",
                m["part_demanda"], "azul",
            ),
            (
                f"De cada 100 kits na prateleira, contando só os {comparados} modelos comparados, "
                f"{de_cada_cem(m['part_estoque'])} para {modelo}.",
                m["part_estoque"], "reforcar",
            ),
        )
    )
    conclusao = (
        f"<p>Peças em relação aos carros: <b>{decimal(m['indice'])}</b>. Como fica abaixo de "
        f"{decimal(LIMITE_REFORCAR, 1)}, a etiqueta é <b>Reforçar</b>.</p>"
    )
    return cartao(
        f"{selo_ficticio()}<h3>Exemplo: {modelo}</h3>", fatias + conclusao, origem, "grafico"
    )


def cabeca_etiqueta(sinal: str, quantos: int, selo: str = "") -> str:
    rotulo, simbolo, classe, *_ = ETIQUETAS[sinal]
    return (
        f'<div class="cabeca"><span class="icone {classe}">{simbolo}</span>'
        f'<h4>{rotulo}</h4><span class="apoio">{modelos(quantos)}</span>'
        + (f'<span class="selo">{selo}</span>' if selo else "")
        + "</div>"
    )


def cartoes(grupos: dict[str, pd.DataFrame]) -> str:
    itens = "".join(
        f'<div class="etiqueta">{cabeca_etiqueta(sinal, len(grupo))}'
        f"<p>{ETIQUETAS[sinal][3]}</p>"
        f"<p><b>O que fazer:</b> {ETIQUETAS[sinal][4]}</p></div>"
        for sinal, grupo in grupos.items()
    )
    return f'<div class="etiquetas">{itens}</div>'


def frase_p3(reforcar: pd.DataFrame) -> str:
    quantos = len(reforcar)
    if not quantos:
        return "<h3>No estoque fictício, nenhum modelo precisa de reforço</h3>"
    menores = [nome(m) for m in reforcar.sort_values(["indice", "modelo"])["modelo"].head(3)]
    inicio = "O caso mais forte é" if len(menores) == 1 else "Os casos mais fortes são"
    return (
        f"<h3>No estoque fictício, {modelos(quantos)} "
        f"{'pede' if quantos == 1 else 'pedem'} reforço</h3>"
        f"<p>{inicio} {enumerar(menores)}.</p>"
    )


def barras_indice(dados: pd.DataFrame) -> str:
    maior = max(float(dados["indice"].max()), LIMITE_REVER) * 1.02
    em = {limite: limite / maior * 100 for limite in (LIMITE_REFORCAR, LIMITE_REVER)}
    escala = (
        '<div class="barra"><span></span><span class="trilho escala">'
        f'<span class="limite antes" style="left:{em[LIMITE_REFORCAR]:.1f}%">'
        f"{decimal(LIMITE_REFORCAR, 1)}</span>"
        f'<span class="limite depois" style="left:{em[LIMITE_REVER]:.1f}%">'
        f"{decimal(LIMITE_REVER, 1)}</span></span><b></b></div>"
    )
    riscos = "".join(f'<span class="limite" style="left:{x:.1f}%"></span>' for x in em.values())
    linhas = "".join(
        f'<div class="barra" title="{nome(m.modelo)}: {ETIQUETAS[m.sinal][0]}">'
        f'<span class="nome">{com_marca(m.modelo, m.marca)}</span>'
        f'<span class="trilho"><i class="{ETIQUETAS[m.sinal][2]}" '
        f'style="width:{m.indice / maior * 100:.1f}%"></i>{riscos}</span>'
        f"<b>{decimal(m.indice)}</b></div>"
        for m in dados.itertuples()
    )
    return escala + linhas


def lista_estoque(
    sinal: str, grupo: pd.DataFrame, fonte: pd.DataFrame, anos: list[int], extra: str
) -> str:
    """Lista de uma etiqueta, com selo, explicação, tabela e fonte."""
    colunas = [
        "Modelo", "Carros em 2027", "Carros em 2028", "Kits (fictício)",
        "Peças em relação aos carros",
    ]
    linhas = [
        [
            com_marca(m.modelo, m.marca),
            ou(m.potencial_2027, inteiro, NAO_LISTADO),
            ou(m.potencial_2028, inteiro, NAO_LISTADO),
            ou(m.kits_estoque, inteiro, "sem cadastro"),
            ou(m.indice, decimal, "não se aplica"),
        ]
        for m in grupo.itertuples()
    ]
    corpo = tabela(colunas, linhas) if linhas else "<p>Nenhum modelo nesta lista.</p>"
    return cartao(
        f"{cabeca_etiqueta(sinal, len(grupo), SELO)}<p>{ETIQUETAS[sinal][3]}{extra}</p>",
        corpo,
        texto_fonte(fonte, anos, ficticio=True),
        ETIQUETAS[sinal][2],
    )


def aba_estoque(ouro: dict, ranking: pd.DataFrame, anos: list[int]) -> None:
    fonte = ouro["fonte"]
    estoque = ouro["preparo_estoque"].merge(
        ranking[["modelo", "marca", "potencial_2027", "potencial_2028"]],
        on="modelo",
        how="left",
    )
    estoque["marca"] = estoque["marca"].fillna("")
    estoque = estoque.sort_values(["indice", "posicao_oficina", "modelo"])
    grupos = {s: estoque[estoque["sinal"] == s] for s in ETIQUETAS}
    fora = grupos["nao_cadastrado"]
    grupos["nao_cadastrado"] = fora[fora["posicao_oficina"] <= TOP]
    outros = len(fora) - len(grupos["nao_cadastrado"])
    # "Fora do estoque" continua na tela se só houver modelos fora dos primeiros.
    grupos = {
        s: g for s, g in grupos.items() if len(g) or (s == "nao_cadastrado" and outros)
    }
    reforcar = estoque[estoque["sinal"] == "reforçar"]

    mostrar(f"""{selo_ficticio()}
    <h2>A prateleira combina com os carros que vêm aí?</h2>
    <div class="duo"><div>
      <p>Comparamos duas fatias: quanto cada modelo pesa entre os carros que saem da garantia
      e quanto pesa entre os kits de peças da rede. <b>Kit</b> é o conjunto de peças para uma
      revisão daquele modelo.</p></div>
    <div><p>A conta mostra se o estoque está <b>bem dividido</b>, não se a quantidade total é
      suficiente. Ela usa só os modelos que aparecem nos dois lados.</p></div></div><hr>""")

    com_indice = estoque.dropna(subset=["indice"])
    baixo, alto = decimal(LIMITE_REFORCAR, 1), decimal(LIMITE_REVER, 1)
    origem = texto_fonte(fonte, anos, ficticio=True)
    mostrar(f"""{cartao(selo_ficticio() + "<h2>O que cada etiqueta quer dizer</h2>",
                        cartoes(grupos), origem, "grafico")}<br>
    <div class="duo larga">
    {cartao(selo_ficticio() + frase_p3(reforcar), barras_indice(com_indice),
            origem, "grafico")}
    <div class="coluna"><div class="quadro"><h3>Como ler</h3>
      <p>O número mostra as <b>peças em relação aos carros</b>.</p>
      <ul><li><b>1,0:</b> o modelo tem a mesma fatia nos dois lados.</li>
      <li><b>0,5:</b> tem metade das peças que a proporção pediria.</li>
      <li><b>2,0:</b> tem o dobro.</li></ul><br>
      <h3>As linhas tracejadas</h3>
      <p>Antes de {baixo}, a etiqueta é <b>Reforçar</b>. Entre {baixo} e {alto}, é
      <b>Manter</b>. Depois de {alto}, é <b>Rever</b>.</p>
      <p>Barra tracejada quer dizer <b>Falta informação</b>.</p></div>
    {exemplo_reforcar(reforcar, len(com_indice), origem)}</div></div><hr>""")

    mais = (
        f" Fora dos {TOP} primeiros, há {'mais ' if len(grupos['nao_cadastrado']) else ''}"
        f"{modelos(outros)} sem cadastro."
        if outros
        else ""
    )
    listas = "".join(
        lista_estoque(s, g, fonte, anos, mais if s == "nao_cadastrado" else "")
        for s, g in grupos.items()
    )
    mostrar(
        "<h2>Os modelos de cada etiqueta</h2>"
        f'<div class="quadros listas" style="--linhas:{(len(grupos) + 1) // 2 * 3}">{listas}</div>'
    )


# --- Aba 3: como chegamos aqui -----------------------------------------------


def prazo(cenario: str) -> str:
    if cenario == CENARIO_PADRAO:
        return "o prazo de cada modelo"
    return ROTULO_CENARIO[cenario]


def limites_do_dado(fonte: pd.DataFrame) -> list[str]:
    """Seção 7 do PRD. O limite do ano parcial só aparece se o relatório for parcial."""
    parciais = [
        f"O acumulado de {f.ano_ref} vai até {MESES[f.mes_ref - 1]} e não pode ser comparado "
        "com anos completos."
        for f in fonte[fonte["parcial"]].itertuples()
    ]
    return [*LIMITES[:-1], *parciais, LIMITES[-1]]


def frase_lideres(saida: pd.DataFrame, cenarios: list[str]) -> str:
    lideres = saida[saida["posicao"] == 1].set_index("cenario")
    nomes = {lideres.at[c, "modelo"] for c in cenarios}
    partes = []
    for c in cenarios:
        carros = f"{inteiro(lideres.at[c, 'potencial'])} carros"
        if len(nomes) == 1:
            partes.append(f"{carros} com {prazo(c)}")
        else:
            partes.append(f"{nome(lideres.at[c, 'modelo'])} com {prazo(c)} ({carros})")
    inicio = (
        f"{nome(nomes.pop())} lidera em todos os prazos"
        if len(nomes) == 1
        else "O líder muda conforme o prazo"
    )
    return f"<h3>{inicio}</h3><p>{enumerar(partes)}.</p>"


def frase_mudancas(escolhido: pd.DataFrame, padrao: pd.DataFrame, cenario: str) -> str:
    if cenario == CENARIO_PADRAO:
        return (
            "<p>É a conta usada nas outras abas. Escolha 3, 4 ou 5 anos para ver o que mudaria "
            "com um prazo igual para todos.</p>"
        )
    atuais, antes = escolhido.head(TOP)["modelo"], padrao.head(TOP)["modelo"]
    entram = [nome(m) for m in atuais if m not in set(antes)]
    saem = [nome(m) for m in antes if m not in set(atuais)]
    if not entram and not saem:
        return f"<p>Com {prazo(cenario)}, os {TOP} primeiros são os mesmos.</p>"
    return (
        f"<p>Com {prazo(cenario)}, {'entra' if len(entram) == 1 else 'entram'} entre os "
        f"{TOP} primeiros {enumerar(entram)}; {'sai' if len(saem) == 1 else 'saem'} "
        f"{enumerar(saem)}.</p>"
    )


def aba_premissas(ouro: dict, padrao: pd.DataFrame) -> None:
    fonte, saida = ouro["fonte"], ouro["saida_garantia"]
    existentes = set(saida["cenario"])
    cenarios = [c for c in ROTULO_CENARIO if c in existentes]

    todas = {ano for c in cenarios for ano in safras(saida, c)}
    mostrar(
        "<h2>E se a garantia fosse igual para todos?</h2>"
        + frase_lideres(saida, cenarios)
        + texto_fonte(fonte, todas)
    )
    cenario = st.radio(
        "Prazo de garantia (muda somente esta aba)",
        cenarios,
        format_func=ROTULO_CENARIO.get,
        horizontal=True,
    )
    escolhido = saida[(saida["cenario"] == cenario) & saida["posicao"].notna()]
    escolhido = escolhido.sort_values("posicao")
    posicoes = padrao.set_index("modelo")["posicao"]
    anos = safras(saida, cenario)
    linhas = [
        [
            com_marca(m.modelo, marca_parcial(m.situacao, m.anos_ausentes)),
            tempo(m.anos_garantia),
            inteiro(m.potencial),
            ordinal(m.posicao),
            *([] if cenario == CENARIO_PADRAO
              else [ou(posicoes.get(m.modelo), ordinal, NAO_LISTADO)]),
        ]
        for m in escolhido.head(TOP).itertuples()
    ]
    colunas = [
        "Modelo",
        "Garantia",
        "Carros que saem da garantia em 2027 e 2028",
        f"Posição com {prazo(cenario)}",
    ]
    if cenario != CENARIO_PADRAO:
        colunas.append("Posição com o prazo de cada modelo")
    limites = "".join(f"<li>{limite}</li>" for limite in limites_do_dado(fonte))
    garantia = "" if cenario == CENARIO_PADRAO else " de garantia"
    titulo = f"<h3>Os {TOP} primeiros com {prazo(cenario)}{garantia}</h3>"
    mostrar(f"""<div class="duo">
    {cartao(titulo + frase_mudancas(escolhido, padrao, cenario), tabela(colunas, linhas),
            texto_fonte(fonte, anos))}
    <div class="quadro"><h3>O que fizemos</h3><ul>
        <li>Lemos os relatórios públicos da Fenabrave, a federação das concessionárias, com os
        carros emplacados em cada ano.</li>
        <li>Pesquisamos o prazo de garantia de cada modelo e o ano em que ele mudou. A
        <a href="{PRAZOS_URL}" target="_blank" rel="noopener">lista, com as fontes</a>, é
        pública.</li>
        <li>Somamos esse prazo ao ano do emplacamento. Carro de 2024 com 3 anos de garantia sai
        dela em 2027.</li>
        <li>Comparamos o resultado com o estoque de uma rede inventada para este estudo.</li></ul>
      <hr><h3>O que assumimos</h3><ul>
        <li>A garantia é contada do ano do emplacamento. Quando o prazo mudou no meio do ano, vale
        o que cobriu a maior parte dele.</li>
        <li>O prazo é o de uso particular. Para empresas, táxi e aplicativo, ele pode ser menor ou
        ter limite de quilometragem.</li>
        <li>Extensões que dependem de revisão na concessionária, como a da Toyota, não entram. A
        exceção é a Jeep: os carros de 2022 e 2023 contam com 5 anos, somando a garantia ampliada
        que a marca concedeu.</li>
        <li>Modelo sem prazo confirmado, como vans e caminhões leves, fica fora da lista.</li>
        <li>Sair da garantia não significa ir para a oficina independente. O número mede a
        oportunidade.</li>
        <li>A linha das quatro revisões supõe uma revisão por ano.</li></ul>
      <hr><h3>O que o dado não permite afirmar</h3><ul>{limites}</ul></div></div><hr>""")

    relatorios = fonte.sort_values("ano_ref")
    datas = [datetime.fromisoformat(v).strftime("%d/%m/%Y") for v in relatorios["coletado_em"]]
    meses = meses_fonte(fonte, relatorios["ano_ref"])
    linhas = [
        [
            mes,
            f"Parcial, jan a {mes_curto(f.mes_ref)}" if f.parcial else "Ano completo",
            data,
            f'<a href="{escape(f.url)}" target="_blank" rel="noopener">Abrir o PDF</a>',
        ]
        for mes, data, f in zip(meses, datas, relatorios.itertuples())
    ]
    cabeca = (
        f"<h3>De onde vêm os números</h3><p>São {len(relatorios)} relatórios da Fenabrave, de "
        f"{meses[0]} a {meses[-1]}, coletados em {enumerar(dict.fromkeys(datas))}.</p>"
    )
    colunas = ["Relatório", "Período", "Coletado em", "Endereço"]
    corpo = tabela(colunas, linhas, (0, 1, 2, 3))
    mostrar(cartao(cabeca, corpo, texto_fonte(fonte, fonte["ano_ref"])))


def main() -> None:
    st.set_page_config(
        page_title="Quarta Revisão | Radar da Oficina", page_icon=str(SIMBOLO), layout="wide"
    )
    st.html(ESTILO)
    logo = base64.b64encode(LOGO.read_bytes()).decode()
    mostrar(
        f'<h1><img src="data:image/svg+xml;base64,{logo}" '
        'alt="Quarta Revisão, oficinas e autopeças"></h1>'
        '<span class="selo">Rede fictícia, criada para este estudo</span>',
        "topo",
    )
    ouro = ler_ouro()

    saida = ouro["saida_garantia"]
    anos = safras(saida, CENARIO_PADRAO)
    padrao = saida[(saida["cenario"] == CENARIO_PADRAO) & saida["posicao"].notna()]
    padrao = padrao.sort_values("posicao").reset_index(drop=True)
    padrao["marca"] = [
        marca_parcial(m.situacao, m.anos_ausentes) for m in padrao.itertuples()
    ]

    carros, estoque, premissas = st.tabs(
        ["Os carros que vêm aí", "O estoque está pronto?", "Como chegamos aqui"]
    )
    with carros:
        aba_carros(ouro, padrao, anos)
        mostrar_rodape(ouro["fonte"])
    with estoque:
        aba_estoque(ouro, padrao, anos)
        mostrar_rodape(ouro["fonte"])
    with premissas:
        aba_premissas(ouro, padrao)
        mostrar_rodape(ouro["fonte"])


main()
