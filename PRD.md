# PRD: Radar da Oficina

Versão 1.1, 22/12/2026. Responsável: Ana Paula Rangel.

## 1. Em uma frase

Usar os emplacamentos já publicados pela Fenabrave para antecipar quais modelos vão procurar a oficina independente em 2027 e 2028, e comparar essa lista com o que a rede tem hoje em estoque.

## 2. Contexto

**Cenário fictício.** A Quarta Revisão, uma rede de oficinas e autopeças de médio porte, atuante em veículos leves. O nome vem da história do projeto: com 3 anos de garantia e uma revisão por ano, a quarta é a primeira que a oficina independente pode disputar. A rede, seu estoque e suas ordens de serviço são inventados. Os emplacamentos são reais.

**Problema.** A rede compra peças olhando o próprio histórico. Esse histórico mostra os carros que já chegaram, não os que vão chegar. Enquanto está na garantia, boa parte dos carros faz a manutenção na concessionária, portanto fora do radar da rede.

**Oportunidade.** O carro que sai da garantia em 2027 já foi emplacado. O dado existe, é acessível e está preso em relatórios PDF de dezenas de páginas.

**Usuário.** O gerente de compras, que precisa decidir o que reforçar, manter ou rever no estoque. Não é técnico e tem poucos minutos.

## 3. Perguntas de negócio

| # | Pergunta | Dados |
|---|---|---|
| P1 | Quais modelos mais devem sair da garantia em 2027 e 2028? | Externos |
| P2 | Em que essa lista difere do ranking de carros novos mais vendidos hoje? | Externos |
| P3 | Em quais modelos a participação no estoque está abaixo ou acima da participação na demanda potencial? | Externos + internos fictícios |
| P4 | A resposta muda se a garantia for igual para todos, de 3, 4 ou 5 anos? | Externos + premissa |

P2 sustenta o argumento do projeto: concessionária e oficina olham o mesmo dado e precisam de respostas diferentes.

## 4. Entregas

1. Coleta dos 5 relatórios da Fenabrave definidos na SPEC.
2. Banco DuckDB com camadas bronze, prata e ouro.
3. Testes de qualidade contra números conferidos no PDF.
4. Dashboard Streamlit com três abas:
   - **Os carros que vêm aí:** a história da rede, P1 e P2, com a conclusão escrita em frase antes de cada gráfico.
   - **O estoque está pronto?:** P3, com selo visível "estoque fictício".
   - **Como chegamos aqui:** P4, fontes, datas e o que o dado não permite afirmar.
5. README com o problema, a resposta, os limites e como executar.

## 5. Critérios de sucesso

- Todos os números de aceite da SPEC batem com o PDF.
- O gerente responde P1 em até 30 segundos, sem ler gráfico.
- Toda frase do painel é calculada a partir do banco, nunca escrita à mão nem gerada por IA na hora.
- Modelo ausente do relatório aparece como "não listado", nunca como zero.
- Dado real e dado fictício são distinguíveis em qualquer print do painel.

## 6. Premissas

- **Garantia de cada modelo**, no prazo que valia no ano da venda e contada do ano do emplacamento. O painel permite comparar com 3, 4 ou 5 anos iguais para todos.
- **Todo prazo tem fonte registrada** em `seeds/garantia.csv`. Modelo sem prazo confirmado fica fora do ranking.
- **Sair da garantia não significa ir para a oficina independente.** O indicador mede potencial, não previsão de demanda.

## 7. Limites do dado

- Cada ranking lista só os 50 modelos mais vendidos de cada categoria.
- Não há recorte regional por modelo. A leitura é nacional.
- Emplacamento não considera perda total, exportação nem mudança de cidade.
- O acumulado de 2026 vai até novembro e não pode ser comparado com anos completos.
- A Fenabrave revisa números já publicados. Vale o relatório mais recente de cada ano.

## 8. Fora do escopo

Login próprio, coleta ou processamento na nuvem, machine learning, preço de peças, veículos pesados, motos e cruzamento com o Radar de Expansão.

## 9. Uso da fonte

A Fenabrave é uma entidade privada, e o rodapé do site reserva todos os direitos. Por isso:

- citar "Fonte: Fenabrave" e o mês do relatório em toda visualização;
- não versionar PDFs nem a base extraída no GitHub. A exceção é `tests/aceite.csv`, com 60 números usados nos testes.

O painel também pode ser aberto pela internet, em um app privado, só para convidados. A nuvem recebe apenas as tabelas de resultado: os PDFs, o texto extraído e os rankings completos ficam no computador da Ana Paula.

Uso acadêmico, sem fim comercial, só com relatórios públicos. Não usar dados do DMP (Dados de Mercado Personalizado) nem de acesso restrito. Uso comercial exige autorização da Fenabrave.

## 10. O que pode ir para o LinkedIn

| Pode | Não pode |
|---|---|
| Resultado de P1, P2 e P4, com fonte e premissa | Resultado de P3 como se fosse descoberta: o estoque é inventado, e a diferença encontrada também |
| O método de validação e os erros reais que surgirem | Erro, cliente ou resultado que não tenha ocorrido |
| "Montei um cenário fictício para testar a pergunta" | "Uma rede de oficinas descobriu que..." |
