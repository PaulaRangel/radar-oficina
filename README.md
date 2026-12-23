<img src="assets/logo.svg" alt="Quarta Revisão, oficinas e autopeças" height="90">

# Radar da Oficina

Usa os emplacamentos publicados pela Fenabrave para antecipar quais carros saem da garantia em 2027 e 2028, e compara essa lista com o estoque de uma rede fictícia de oficinas.

> **O que é real e o que é fictício.** Os emplacamentos são reais. A rede Quarta Revisão, seu estoque e suas ordens de serviço são inventados para este estudo.

## O problema

Uma rede de oficinas compra peças olhando os carros que já atendeu. Esse histórico não mostra os carros que ainda vão chegar.

Durante a garantia, boa parte dos carros faz a revisão na concessionária. Quando ela termina, o dono pode escolher outra oficina. Com 3 anos de garantia e uma revisão por ano, a quarta revisão é a primeira que a oficina independente pode disputar. Daí o nome da rede.

E o carro que sai da garantia em 2027 já foi vendido, em 2024.

## A resposta

Com 3 anos de garantia, estes são os modelos com mais carros saindo dela em 2027 e 2028:

| Posição | Modelo | Carros |
|---|---|---|
| 1º | FIAT STRADA | 287.575 |
| 2º | VW POLO | 262.849 |
| 3º | FIAT ARGO | 193.769 |
| 4º | HYUNDAI HB20 | 182.108 |
| 5º | GM ONIX | 177.389 |

Fonte: Fenabrave, dez/2024 e dez/2025. Elaboração própria.

- **A lista não é a mesma dos carros novos.** Dos 20 primeiros, 15 aparecem nas duas. O NISSAN KICKS é o 34º entre os novos de 2026 e o 11º na saída da garantia. O BYD DOLPHIN é o 20º entre os novos e o 47º na saída. São as maiores diferenças entre os modelos listados em 2024 e 2025. Fonte: Fenabrave, dez/2024, dez/2025 e nov/2026.
- **O prazo da garantia muda a ordem, mas não o líder.** O FIAT STRADA é o primeiro com 3, 4 ou 5 anos. Fonte: Fenabrave, dez/2022 a dez/2025.
- **O estoque é uma demonstração.** O painel compara a fatia de cada modelo entre os carros com a fatia dele entre as peças. Como o estoque é inventado, a diferença encontrada também é.

## O painel

| Aba | O que responde |
|---|---|
| Os carros que vêm aí | Quais modelos saem da garantia e por que não basta olhar os mais vendidos de hoje |
| O estoque está pronto? | Onde reforçar, manter ou rever as peças (estoque fictício) |
| Como chegamos aqui | O que muda com 4 ou 5 anos de garantia, as premissas e as fontes |

![Aba Os carros que vêm aí: ranking dos 15 modelos que mais saem da garantia em 2027 e 2028, com o FIAT STRADA em primeiro](assets/capturas/1-os-carros-que-vem-ai.png)

<details>
<summary><b>Ver a aba O estoque está pronto? (estoque fictício)</b></summary>

![Aba O estoque está pronto?: significado das etiquetas e gráfico das peças em relação aos carros, com estoque fictício](assets/capturas/2-o-estoque-esta-pronto.png)

</details>

<details>
<summary><b>Ver a aba Como chegamos aqui</b></summary>

![Aba Como chegamos aqui: escolha do prazo de garantia, premissas e limites do dado](assets/capturas/3-como-chegamos-aqui.png)

</details>

As capturas mostram a parte de cima de cada aba.

## Limites

- O número mede a oportunidade, não prevê atendimentos. Nem todo dono troca a concessionária pela oficina.
- O prazo de 3 anos vale para todos os modelos. É uma simplificação: na prática, ele varia por marca e modelo.
- Cada ranking lista só os 50 modelos mais vendidos de cada categoria. Modelo ausente aparece como "não listado", nunca como zero.
- Não há recorte regional por modelo. A leitura é nacional.
- Emplacamento não considera perda total, exportação nem mudança de cidade.
- O acumulado de 2026 vai até novembro e não pode ser comparado com anos completos.
- A Fenabrave revisa números já publicados. Vale o relatório mais recente de cada ano.

## Como executar

Precisa de Python 3.12 e de internet na instalação e na primeira coleta. No PowerShell, na pasta do projeto:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python src/coletar.py
python src/pipeline.py
pytest tests
streamlit run src/app.py
```

O painel abre em `http://localhost:8501`.

- `coletar.py` baixa os 5 relatórios da Fenabrave, com pausa entre os downloads. Os que já foram coletados não são baixados de novo.
- `pipeline.py` lê os PDFs e monta o banco `data/radar.duckdb`.
- O estoque fictício já vem em `seeds/`. Para gerá-lo de novo, rode `python src/gerar_ficticio.py`: o resultado é sempre o mesmo.

Se o PowerShell bloquear a ativação do ambiente, pule essa linha e chame o Python dele direto:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe src/coletar.py
.venv\Scripts\python.exe src/pipeline.py
.venv\Scripts\python.exe -m pytest tests
.venv\Scripts\python.exe -m streamlit run src/app.py
```

## Painel na nuvem

O painel também roda no Streamlit Community Cloud, em um app privado, só para convidados. Ele lê uma cópia das tabelas de resultado no Supabase, com um usuário que só tem permissão de leitura. Os PDFs e a base completa não saem do computador.

Quando os dados mudarem, rode os testes e atualize a cópia:

```powershell
python src/publicar.py
```

As credenciais ficam em `.streamlit/secrets.toml`, fora do Git. O modelo está em `.streamlit/secrets.toml.example`, e os detalhes, na seção 10 da SPEC.

## Como o número é conferido

Os números de `tests/aceite.csv` foram conferidos por uma pessoa, abrindo os PDFs. Os testes comparam o banco com esses valores e checam a leitura dos rankings, as contas e a marcação do que é fictício.

## Estrutura

```
PRD.md       o que o projeto entrega e para quem
SPEC.md      como cada parte funciona
AGENTS.md    regras para os agentes de IA que trabalham no projeto
assets/      logo da Quarta Revisão e capturas do painel
.streamlit/  aparência do painel e modelo das credenciais
seeds/       fontes, garantia, de-para e estoque fictício
src/         coleta, estoque fictício, pipeline, publicação e painel
sql/         estrutura das tabelas no Supabase
tests/       números de aceite e testes de qualidade
data/        PDFs e banco (gerados na sua máquina, fora do Git)
```

## Uso da fonte

Os dados de emplacamento são da Fenabrave, publicados em [fenabrave.org.br](https://www.fenabrave.org.br). Este projeto tem finalidade acadêmica, sem fim comercial.

Os PDFs e a base completa não estão aqui: o script de coleta baixa os relatórios da fonte oficial. O repositório traz só alguns resultados, citados nos documentos, e uma amostra de 60 números, usada nos testes. Ao usar qualquer número, cite "Fonte: Fenabrave" e o mês do relatório.

---

Projeto acadêmico de Ana Paula Rangel. Pós Tech em Engenharia de Dados e IA, Xperiun e Unifatec: atividade da última aula do semestre.
