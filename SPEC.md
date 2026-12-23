# SPEC: Radar da Oficina

Versão 1.1, 22/12/2026. Implementa o `PRD.md`. A 1.1 troca o prazo único de 3 anos pelo prazo de cada modelo. Em caso de conflito, pare e pergunte à Ana Paula.

## 1. Fluxo

```
5 PDFs da Fenabrave ──► BRONZE (texto bruto da página de ranking)
                           │
                           ▼
                        PRATA  (emplacamento por ano, categoria e modelo)
                           │
seeds fictícios ───────────┤
                           ▼
                        OURO   (saída da garantia, contraste, preparo do estoque)
                           │
                           ▼
                        Streamlit (3 abas)
```

Python 3.12 e DuckDB em `data/radar.duckdb`. Coleta, extração e cálculo rodam localmente. Só a ouro é copiada para a nuvem, para abrir o painel sem terminal (seção 10).

## 2. Coleta (`src/coletar.py`)

O relatório de dezembro traz o acumulado do ano inteiro, então basta um PDF por ano.

| ano_ref | mes_ref | parcial | URL |
|---|---|---|---|
| 2022 | 12 | não | https://www.fenabrave.org.br/portal/files/2022_12_2.pdf |
| 2023 | 12 | não | https://www.fenabrave.org.br/portal/files/2023_12_2.pdf |
| 2024 | 12 | não | https://www.fenabrave.org.br/portal/files/2024_12_02.pdf |
| 2025 | 12 | não | https://www.fenabrave.org.br/portal/files/2025_12_02.pdf |
| 2026 | 11 | sim | https://www.fenabrave.org.br/portal/files/2026_11_02.pdf |

Regras:

- **Não gerar URL por padrão.** O nome muda entre anos (`_2` e `_02`) e há exceções, como outubro de 2026. Usar a lista acima, em `seeds/fontes.csv`.
- Salvar como `data/pdf/AAAA_MM.pdf`. Se o arquivo já existir, não baixar de novo.
- Intervalo de 2 segundos entre downloads, timeout de 60 segundos e 3 tentativas.
- Usar `truststore` para validar HTTPS com os certificados do sistema. Nunca desativar a verificação (`verify=False`).
- Validar que o conteúdo começa com `%PDF`. Se falhar, parar com mensagem clara.
- Registrar em `data/coleta.csv`: ano_ref, mes_ref, parcial, url, arquivo, sha256, coletado_em (ISO 8601).
- Se o PDF já existir e estiver registrado, manter a linha original, inclusive `coletado_em`.
- `pipeline.py` lê os metadados desse arquivo e recalcula o hash. Se faltar registro ou o hash divergir, parar com mensagem clara.

## 3. Extração (`src/pipeline.py`)

### 3.1 Achar a página

Procurar a página que contenha "Ranking dos emplacamentos acumulados até" **e** 50 posições de automóveis **e** 50 de comerciais leves. Nos cinco relatórios o rodapé indica página 7, mas não fixar esse número. O título também aparece em outras páginas, por isso ele sozinho não basta.

### 3.2 Separar as categorias

Automóveis e comerciais leves podem sair intercalados no texto. Separar pela posição horizontal das palavras (`extract_words` do pdfplumber), não pela ordem do texto.

### 3.3 Ler cada linha

Formato: posição, `MARCA/MODELO`, quantidade. **A quantidade é sempre o último número da linha.** Vários modelos terminam em número:

| Texto no PDF | Modelo | Quantidade |
|---|---|---|
| `1º VW/POLO 140.177` | VW/POLO | 140177 |
| `50º CAOA CHERY/TIGGO 8 10.676` | CAOA CHERY/TIGGO 8 | 10676 |
| `50º M.BENZ/SPRINTER 417 95` | M.BENZ/SPRINTER 417 | 95 |
| `50º IVECO/DAILY 35-180 180` | IVECO/DAILY 35-180 | 180 |
| `50º GMC/HUMMER EV EDITION 1 15` | GMC/HUMMER EV EDITION 1 | 15 |

Expressão já testada com esses casos:

```python
LINHA = r"(\d{1,2})º\s+([^/\s][^/]*?/.+?)\s+(\d{1,3}(?:\.\d{3})*)(?=\s+\d{1,2}º|\s*$)"
```

A marca é o texto antes da primeira barra. Não unificar nomes automaticamente: divergências entre anos vão para `seeds/de_para_modelo.csv`, após aprovação da Ana Paula.

Decisão da Ana Paula em 22/12/2026: as divergências encontradas nos cinco relatórios (como BYD/SONG, SONG PLUS e SONG PRO, ou MITSUBISHI/L200 e TRITON) são modelos distintos e ficam separadas. O de-para continua só com o cabeçalho.

O de-para é aplicado **somente na ouro**, antes de qualquer soma ou ranking. A prata mantém o nome publicado, e o aceite é testado nela. Se dois nomes do mesmo ano virarem um só, somar as quantidades. O estoque fictício também passa pelo de-para.

### 3.4 Ler os totais

Usar a primeira página que contenha "Resumo Mensal" e linhas iniciadas por `A) Autos` e `B) Com. Leves`. O total é o **terceiro número** da linha, o acumulado do ano. Exemplo: em `A) Autos 164.169 158.766 1.576.960 156.101 ...`, o total é 1576960.

Não usar o acumulado do ano anterior impresso no relatório seguinte: ele pode ter sido revisado. Se faltar uma das linhas, parar.

## 4. Modelo de dados (contrato entre os agentes)

### Bronze

`bronze.relatorio`: ano_ref, mes_ref, parcial, url, sha256, coletado_em, pagina, texto_bruto

`coletado_em` é texto ISO 8601 com fuso, igual ao de `data/coleta.csv`, também em `ouro.fonte`.

### Prata

`prata.emplacamento`: ano_ref, mes_ref, parcial, categoria (`automovel` ou `comercial_leve`), posicao, marca, modelo, quantidade. Chave: ano_ref + categoria + posicao.

`prata.total_categoria`: ano_ref, categoria, total. Valores da tabela resumo do relatório.

### Seeds

| Arquivo | Colunas | Natureza |
|---|---|---|
| `fontes.csv` | ano_ref, mes_ref, parcial, url | Real |
| `garantia.csv` | marca, modelo, ano_de, ano_ate, anos, fonte_url, conferido_em, observacao | Real; prazos com fonte |
| `de_para_modelo.csv` | modelo_origem, modelo_padrao | Real; começa só com o cabeçalho |
| `estoque_ficticio.csv` | modelo, kits_estoque, os_12m, ficticio | **Fictício** |

`estoque_ficticio.csv` é gerado por `src/gerar_ficticio.py`, com semente fixa (42) e 30 modelos em lista fixa no código, com nomes iguais aos dos relatórios:

- 24 listados em 2024 ou 2025, deixando 2 modelos do top 15 do cenário padrão fora de propósito, para demonstrar `nao_cadastrado`;
- 6 listados em 2022 ou 2023 e ausentes em 2024 e 2025: VW/GOL, VW/VOYAGE, RENAULT/SANDERO, RENAULT/LOGAN, FIAT/SIENA e GM/CRUZE SEDAN.

`kits_estoque` é um inteiro sorteado de 0 a 200, e `os_12m`, de 0 a 600, sem relação com o potencial. `os_12m` é só informativo. A coluna `ficticio` é sempre `true`.

### Ouro

**`ouro.saida_garantia`** (P1 e P4), para o prazo de cada modelo e para cenários de 3, 4 e 5 anos iguais para todos:

```
ano_saida = ano_ref + anos_garantia      -- só relatórios com parcial = false
potencial = soma de quantidade com ano_saida em (2027, 2028)
```

Colunas: cenario, modelo, categoria, potencial_2027, potencial_2028, potencial, anos_listados, situacao, posicao, anos_garantia, anos_ausentes. O ranking junta automóveis e comerciais leves.

`cenario` é texto: `por_modelo` (padrão), `3_anos`, `4_anos` e `5_anos`.

**Prazo de cada modelo.** Vem de `garantia.csv`:

- Linha com `modelo` preenchido vale para o modelo; sem ele, para a marca toda. A do modelo tem prioridade.
- `ano_de` e `ano_ate` limitam os anos de venda em que o prazo valeu; vazios, não há limite. Duas vigências do mesmo alvo não podem se sobrepor.
- Vale o prazo do **ano da venda**, não o de hoje. A Honda, por exemplo, só passou a 6 anos nos carros produzidos em 2026.
- Se o prazo mudou no meio do ano, usar o que cobriu a maior parte dele. É uma aproximação: o relatório anual não separa os meses.
- O prazo é o de uso particular. Extensões que dependem de revisão na concessionária não entram. Exceção: Jeep de 2022 e 2023, com 5 anos, somando a garantia ampliada concedida pela marca em 2024.
- Sem fonte, não cadastrar. O modelo fica fora do ranking com `sem_prazo`.

`anos_listados` traz os anos de venda da conta em que o modelo aparece, e `anos_ausentes`, os que faltam. `anos_garantia` traz o prazo usado. Os três são texto em ordem crescente, como `2022, 2023`, ou nulo.

| Prazo | Anos de venda usados |
|---|---|
| 3 anos | 2024 e 2025 |
| 4 anos | 2023 e 2024 |
| 5 anos | 2022 e 2023 |

| situacao | Quando | No ranking |
|---|---|---|
| `completo` | Listado em todos os anos de venda que caem em 2027 e 2028 | sim |
| `parcial` | Falta em um desses anos | sim, com valor **mínimo** |
| `na_garantia` | Nenhum carro listado sai em 2027 ou 2028, e algum sai depois | não |
| `sem_prazo` | Algum ano listado não tem prazo com fonte | não |
| `sem_safra` | O prazo exige um ano não coletado. Ano parcial, como 2026, conta como não coletado | não |

As três últimas só existem em `por_modelo`, com potenciais e posição nulos. Modelo cujas garantias acabaram todas antes de 2027 não aparece. O pipeline lista na tela os `sem_prazo` e os `sem_safra`.

No ano ausente, `potencial_2027` ou `potencial_2028` é nulo, **nunca zero**. Um `completo` também pode ter um deles nulo se o prazo mudou e ninguém sai naquele ano (MITSUBISHI/L200 em 2027). Os parciais permanecem no ranking, e a posição real pode ser melhor.

A chave é cenario + modelo. Se um modelo aparecer em mais de uma categoria, no mesmo ano ou entre anos, parar e avisar a Ana Paula. Isso não ocorre nos cinco relatórios atuais. Empates no ranking são resolvidos pela ordem alfabética do modelo.

**`ouro.contraste`** (P2): modelo, posicao_novos_2026, posicao_oficina, tipo (`so_novos`, `so_oficina`, `ambos`). Compara o top 20 do acumulado de 2026 com o top 20 do cenário padrão, ambos juntando as categorias. Inclui os modelos presentes em pelo menos um dos dois top 20, e `tipo` indica em qual deles estão. As posições são as reais, mesmo fora do top 20; são nulas quando o modelo não está listado ou continua na garantia depois de 2028.

O acumulado de 2026 é parcial. Por isso, P2 compara **posições**, nunca volumes. O painel não mostra quantidades de 2026 e identifica a coluna como "Entre os novos (jan a nov/2026)".

**`ouro.preparo_estoque`** (P3), no cenário padrão, inclui todos os modelos presentes em pelo menos uma das bases. As participações e o índice são calculados só para os modelos presentes nas duas:

```
part_demanda = potencial / soma do potencial desses modelos
part_estoque = kits_estoque / soma dos kits desses modelos
indice       = part_estoque / part_demanda
```

| indice | sinal |
|---|---|
| menor que 0,7 | reforçar |
| de 0,7 a 1,3 | manter |
| maior que 1,3 | rever |

O índice compara participações, não quantidades. Ele mostra se o estoque está bem distribuído entre os modelos, não se o volume total é suficiente. O painel deve dizer isso na aba "O estoque está pronto?".

Colunas: modelo, posicao_oficina, potencial, situacao, kits_estoque, part_demanda, part_estoque, indice, sinal, ficticio.

| Caso | sinal | indice |
|---|---|---|
| Nas duas bases, inclusive com `kits_estoque = 0` | conforme a tabela de sinais | calculado |
| Com potencial, fora do arquivo de estoque | `nao_cadastrado` | nulo |
| No arquivo de estoque, sem potencial no cenário | `sem_dado_externo` | nulo |

Modelo fora do arquivo de estoque tem `kits_estoque` nulo, nunca zero.

`ficticio` é `true` em toda linha com registro de estoque e nulo nos modelos `nao_cadastrado`, que não têm registro.

Modelo `parcial` só recebe `reforçar`. Se o índice for 0,7 ou maior, o sinal é `inconclusivo`, porque a demanda está subestimada.

**`ouro.fonte`**: ano_ref, mes_ref, parcial, url, coletado_em. Copiada da bronze, para o painel mostrar fontes e datas lendo só a ouro.

## 5. Números de aceite

Estão em `tests/aceite.csv`. **Nenhum agente altera esse arquivo.** Se um número não bater, corrija a extração ou pare e avise.

Resultados esperados na camada ouro. Os do prazo de cada modelo foram apurados em 22/12/2026 por um cálculo separado do pipeline, a partir dos mesmos rankings:

| Verificação | Esperado |
|---|---|
| Prazo de cada modelo, 1º ao 6º | FIAT/STRADA 287.575; VW/POLO 262.849; FIAT/ARGO 193.769; HYUNDAI/HB20 185.160; GM/ONIX 177.389; VW/T CROSS 176.827 |
| 3 anos, 1º ao 6º | FIAT/STRADA 287.575; VW/POLO 262.849; FIAT/ARGO 193.769; HYUNDAI/HB20 182.108; GM/ONIX 177.389; VW/T CROSS 176.827 |
| 4 anos, FIAT/STRADA | 265.284 |
| 5 anos, FIAT/STRADA | 233.056 |

**P2:** 25 modelos, sendo 15 `ambos`, 5 `so_novos` e 5 `so_oficina`.

| Modelo | Novos 2026 | Oficina | tipo |
|---|---|---|---|
| FIAT/STRADA | 1 | 1 | ambos |
| VW/TERA | 3 | 29 | so_novos |
| BYD/DOLPHIN MINI | 7 | nulo (na garantia) | so_novos |
| NISSAN/KICKS | 34 | 12 | so_oficina |
| GM/ONIX PLUS | 21 | 14 | so_oficina |

**P3** (índice com tolerância de 0,001):

| Modelo | indice | sinal |
|---|---|---|
| VW/POLO | 0,035 | reforçar |
| FIAT/STRADA | 0,857 | manter |
| JEEP/COMPASS | 1,319 | rever |
| TOYOTA/YARIS HB | 0,333 | reforçar |
| VW/TERA (parcial) | 4,838 | inconclusivo |
| HYUNDAI/CRETA | nulo | nao_cadastrado |
| VW/GOL | nulo | sem_dado_externo |
| BYD/SONG (na garantia) | nulo | sem_dado_externo |

## 6. Testes (`tests/test_qualidade.py`)

1. Cada relatório tem 50 automóveis e 50 comerciais leves, com posições de 1 a 50 sem falha nem repetição.
2. A quantidade nunca aumenta de uma posição para a seguinte.
3. A soma dos 50 não ultrapassa o total da categoria.
4. Todos os valores de `aceite.csv` batem exatamente.
5. Os resultados esperados da seção 5 batem exatamente.
6. O relatório parcial de 2026 não entra em `ouro.saida_garantia`.
7. Nenhuma safra ausente foi gravada como zero.
8. Todo registro de estoque tem `ficticio = true` (em `ouro.preparo_estoque`, as linhas com `kits_estoque` preenchido).
9. Rodar o pipeline duas vezes gera o mesmo resultado.
10. Todo modelo `parcial` tem `anos_ausentes` preenchido e exatamente um dos potenciais anuais nulo, e nenhum recebe `manter` ou `rever`.
11. Todo modelo `nao_cadastrado` tem `kits_estoque` e `indice` nulos.
12. Todo modelo com potencial no cenário padrão aparece em `ouro.preparo_estoque`.
13. Os resultados esperados de P2 e P3 batem.

## 7. Aplicativo (`src/app.py`)

**Leitor:** pessoa de negócio que não conhece o projeto. Sem termos de dados ou de TI: nada de "safra", "cenário padrão", "top 15" ou "índice" sem explicação.

### Identidade

- Rede fictícia **Quarta Revisão**, "oficinas e autopeças". Logo em `assets/`: uma roda em quatro partes, três para os anos de garantia e a quarta, em laranja, para a revisão que a oficina quer receber.
- Faixa no topo de todas as abas com a logo e o selo "Rede fictícia, criada para este estudo".
- Página em largura total, sempre no tema claro. Texto de 20 px; nada abaixo de 16 px. Deve funcionar também no celular.
- Cada tabela e cada gráfico fica em um quadro próprio, com borda, cabeçalho destacado e fonte na base. Quadros vizinhos têm a mesma altura e tabelas do mesmo bloco têm as mesmas colunas, com a mesma largura.
- Os nomes de modelo aparecem com espaço no lugar da barra (FIAT STRADA). É só apresentação: o banco mantém o nome publicado.

### Abas

- **Os carros que vêm aí:** a história da rede em dois parágrafos e a linha das quatro revisões; frase de P1 e os 15 primeiros em barras horizontais, ao lado de "Como ler", com o prazo de garantia sob cada nome e 2027 e 2028 separados em uma tabela recolhida; frase de P2 e as duas posições lado a lado, em uma tabela por grupo (nas duas listas, só na saída da garantia, só entre os novos). Usa sempre o prazo de cada modelo.
- **O estoque está pronto?:** selo "Estoque fictício, criado para demonstração" no topo, na explicação das etiquetas, no gráfico, no exemplo e em cada lista; exemplo em linguagem comum ("De cada 100 carros a caminho, contando só os 24 modelos comparados, 9 são VW POLO."; a frase dos kits traz a mesma ressalva), com o modelo de maior potencial entre os de sinal "reforçar"; significado de cada etiqueta; gráfico de barras com o índice por modelo e as linhas de 0,7 e 1,3; uma lista por etiqueta. Usa sempre o prazo de cada modelo.
- **Como chegamos aqui:** seletor do prazo de garantia, que muda **somente esta aba**. Mostra os 15 primeiros do prazo escolhido ao lado da posição com o prazo de cada modelo, quem lidera em cada prazo e quem entra ou sai dos 15 primeiros. Traz também as premissas, a seção 7 do PRD e as fontes com mês e data da coleta.

### Etiquetas

O painel traduz o `sinal` do banco e diz o que cada etiqueta significa e o que fazer. A ordem das listas é a da tabela.

| sinal | Etiqueta | Significado | O que fazer |
|---|---|---|---|
| `reforçar` | Reforçar | A fatia de peças é bem menor que a fatia de carros a caminho. | Olhar primeiro na próxima compra. |
| `nao_cadastrado` | Fora do estoque | Está entre os 15 com mais carros a caminho, e a rede não tem nenhuma peça cadastrada. | Avaliar se vale começar a comprar. |
| `manter` | Manter | A fatia de peças acompanha a fatia de carros. | Seguir como está. |
| `rever` | Rever | A fatia de peças é maior que a fatia de carros a caminho. | Segurar a compra e conferir o giro. |
| `inconclusivo` | Falta informação | O carro só aparece entre os mais vendidos em um dos anos da conta. O número real pode ser maior. | Não decidir só por este painel. |
| `sem_dado_externo` | Sem comparação | Há peça na prateleira, mas o carro continua na garantia depois de 2028 ou não está entre os mais vendidos nos anos da conta. | Decidir pelo histórico da oficina. |

- Em "Fora do estoque", listar os que estão entre os 15 primeiros e informar quantos outros também não têm cadastro, mesmo que a lista fique vazia.
- **Kit:** conjunto de peças para uma revisão daquele modelo.
- O índice aparece como "peças em relação aos carros": 1,0 quer dizer mesma proporção. O painel explica que ele mostra se o estoque está bem dividido, não se a quantidade total é suficiente.

### Frases

- Montadas por template com valores do banco. Toda visualização é precedida de uma frase de conclusão.
- **P1:** cita os 5 primeiros, com o potencial do 1º. Modelo: "FIAT STRADA puxa a fila, com 287.575 carros saindo da garantia. Em seguida vêm VW POLO, FIAT ARGO, HYUNDAI HB20 e GM ONIX."
- **P2:** cita quantos modelos estão nas duas listas de 20 e, entre os modelos completos, o de maior diferença de posição em cada sentido. Cita também o mais bem colocado entre os novos que continua na garantia depois de 2028. Uma nota avisa que as comparações de posição consideram só modelos completos.
- **P3:** cita quantos modelos têm a etiqueta "Reforçar" e os 3 de menor índice, começando por "No estoque fictício,".
- Nunca dizer "previsão" nem "demanda". O texto deixa claro que é o tamanho da oportunidade, não uma promessa.
- Modelo `parcial` recebe a marca "número mínimo: fora dos 50 mais vendidos em [ano]". Safra ausente aparece como "não listado". Nas tabelas de P2, que mostram posições, a marca é "a posição pode ser melhor: fora dos 50 mais vendidos em [ano]".

### Fontes e formato

- Todo gráfico e toda tabela trazem, logo abaixo, "Fonte: Fenabrave" e o mês dos relatórios usados naquela visualização, lidos de `ouro.fonte`. Exemplo em P1: "Dado real. Fonte: Fenabrave, dez/2022, dez/2023, dez/2024 e dez/2025. Elaboração própria."
- Na aba do estoque, a fonte separa as origens: "Carros: Fenabrave (dado real). Estoque: fictício."
- Rodapé em todas as abas: "Fonte: Fenabrave, relatórios de dez/2022 a nov/2026. Elaboração própria."
- Números no padrão brasileiro. No máximo dois gráficos por aba.
- O app só lê a camada ouro e nunca grava no banco. Se `data/radar.duckdb` existir, lê dele; se não, lê a cópia no Supabase (seção 10).

### Limitação conhecida

As fontes dos prazos são, em maioria, reportagens, não o manual de cada carro. Ao encontrar o documento da marca, trocar `fonte_url` e `conferido_em`.

## 8. Divisão do trabalho

**Agente A:** Claude Code. **Agente B:** Codex ou uma segunda sessão do Claude Code.

| Onda | Agente A | Agente B | Termina quando |
|---|---|---|---|
| 1 | `coletar.py`, seeds e `gerar_ficticio.py` | `pipeline.py`, usando as linhas da seção 3.3 até os PDFs chegarem | Os 5 PDFs são processados de ponta a ponta |
| 2 | `test_qualidade.py` | `app.py` | Os testes passam e o app abre |
| 3 | README | Correções apontadas na revisão | Ana Paula aprova |

- Cada agente trabalha em sua própria worktree e só edita os arquivos da sua coluna. O contrato é a seção 4.
- `data/` não passa pelo Git. Quando a coleta terminar, copiar `data/pdf/` e `data/coleta.csv` da worktree do Agente A para a do Agente B. O Agente B não baixa os PDFs de novo, para que os dois usem os mesmos arquivos e hashes.
- Na onda 2, a pedido da Ana Paula, o Agente A reescreveu o `app.py`. Na onda 3, o Agente B o revisou e aplicou as correções aprovadas por ela.
- No fim de cada onda há merge na `main`. A onda seguinte parte da `main` atualizada.
- Quem escreve os testes não é quem escreveu o pipeline. Se um teste falhar, A descreve a falha e B corrige.

**Paradas obrigatórias para a Ana Paula:**

1. Antes da onda 1: conferir `aceite.csv` abrindo os PDFs.
2. Depois da onda 1: revisar divergências de nome de modelo.
3. Depois da onda 2: validar o painel.
4. Antes de publicar qualquer coisa no GitHub.

## 9. Prompts de partida

Agente A:

> Leia AGENTS.md, PRD.md e SPEC.md. Você é o Agente A. Execute apenas a sua parte da onda 1 e pare. Liste o que fez, o que não conseguiu verificar e as dúvidas.

Agente B:

> Leia AGENTS.md, PRD.md e SPEC.md. Você é o Agente B. Execute apenas a sua parte da onda 1 e pare. Liste o que fez, o que não conseguiu verificar e as dúvidas.

## 10. Publicação na nuvem

Aprovada pela Ana Paula em 22/12/2026.

```
data/radar.duckdb (ouro) ──► src/publicar.py ──► Supabase (radar_oficina) ──► Streamlit Community Cloud
```

- **Supabase:** projeto `radar-expansao`, schema `radar_oficina`, separado das tabelas do Radar de Expansão e fora da API pública. A estrutura está em `sql/radar_oficina.sql`. Em banco criado antes da versão 1.1, rodar uma vez `sql/2026-12-22_garantia_por_modelo.sql` antes de publicar.
- **Tabelas:** as 4 da ouro, com as colunas e os tipos da seção 4, mais `ordem`, que guarda a ordem das linhas e não chega ao painel. Bronze e prata nunca saem do computador.
- **Usuários:** `radar_oficina_leitura` só lê as 4 tabelas e é o único usado pelo painel. `radar_oficina_carga` lê, insere e apaga linhas nelas e só é usado por `publicar.py`.
- **Credenciais:** em `.streamlit/secrets.toml`, fora do Git, no modelo de `.streamlit/secrets.toml.example`. No Streamlit Cloud entra **somente** o bloco `[supabase_leitura]`.
- **`src/ouro.py`:** lê a ouro do DuckDB ou do Supabase. As linhas do Supabase passam por um DuckDB em memória com os mesmos tipos, para que nulos e tipos cheguem iguais ao painel.
- **`src/publicar.py`:** substitui as 4 tabelas em uma única transação, lê de volta com o usuário de leitura e compara com o DuckDB. Se houver diferença, termina com erro. Rodar só quando os dados mudarem, depois dos testes.
- **Cache:** na nuvem, o painel relê os dados a cada hora.
- **App:** privado, só para convidados, com Python 3.12 e arquivo `src/app.py`.
- **Pausas:** o Streamlit hiberna o app após 12 horas sem visitas. O plano gratuito do Supabase pausa projetos com pouco uso em 7 dias; para voltar, reative o projeto no painel do Supabase. Enquanto isso, o app avisa que os dados não estão disponíveis.
