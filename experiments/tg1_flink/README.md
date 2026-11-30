# TG1: piloto no Apache Flink

Resultados usados no relatório do TG1. Todos os arquivos desta pasta foram gerados por `scripts/11_export_experiment.py --name tg1_flink --n 250` e **não contêm texto de issues**: só chaves, rótulos, decisões e números.

## Protocolo

| Item | Valor |
|---|---|
| Dataset | Public Jira Dataset (Montgomery et al., 2022), coleção Apache, projeto FLINK |
| Corte | 3º comentário humano (Jira ou revisão de PR espelhada), com a issue ainda aberta |
| Entrada dos modelos | título, tipo, prioridade no corte, descrição (até 4.000 caracteres) e comentários até o corte (até 1.500 cada, 12.000 no total); autores anonimizados (P1, P2...) |
| Gargalo (gabarito) | em até 90 dias após o corte: travamento (tempo até a resolução acima do percentil 75 do tipo × prioridade), escalonamento (prioridade aumentada) ou retrabalho (reabertura) |
| Exclusões | eventos em dias com mais de 15 escalonamentos ou reaberturas (operações em lote); issues observadas por menos de 90 dias; travamento indefinido |
| Divisão temporal | D = 2019-01-01. Índice do RAG: corte + 90 dias ≤ D (5.634 issues, 1.689 com gargalo). Teste: corte ≥ D |
| Teste | 300 issues estratificadas (50 retrabalho, 50 escalonamento, 50 travamento, 150 sem gargalo), em ordem intercalada: qualquer prefixo é balanceado |
| RAG | `all-MiniLM-L6-v2` + FAISS (cosseno), k = 5 |
| Modelos | Gemini 3.1 Flash Lite (principal, temperatura 0), Gemini 3.5 Flash Lite e Gemma 4 31B (verificação) |
| Issues avaliadas | 250 no modelo principal; 150 no Gemini 3.5; 50 no Gemma (limite diário da API e lentidão do Gemma) |

## Resultados principais (Gemini 3.1 Flash Lite, 250 issues, 125 com gargalo)

| Abordagem | Precisão | Recall | F1 [IC 95%] | Acurácia | Especificidade |
|---|---|---|---|---|---|
| Prompt único | 0,60 | 0,87 | 0,71 [0,65; 0,76] | 0,65 | 0,42 |
| 2 agentes + RAG | 0,54 | 0,98 | 0,70 [0,64; 0,74] | 0,57 | 0,17 |
| kNN dos precedentes (sem LLM) | 0,51 | 0,58 | 0,54 | 0,51 | 0,44 |
| Regressão estrutural (sem LLM) | 0,49 | 0,93 | 0,64 | 0,48 | 0,02 |
| Sempre alertar | 0,50 | 1,00 | 0,67 | 0,50 | 0,00 |

- **McNemar (prompt único × agentes):** 38 issues acertadas só pelo prompt único contra 19 só pelos agentes, p = 0,016. Nos modelos de verificação houve empate (Gemini 3.5: 28 × 26; Gemma: 8 × 8).
- **Revisão manual (20 justificativas por abordagem, às cegas):** 19/20 sustentadas pelo texto no prompt único e 12/20 nos agentes (Fisher, p = 0,02).
- **Custo:** os agentes usam cerca do dobro de tokens (≈ 2.970 de entrada e 375 de saída por issue, contra 1.460 e 180).

Saída completa em [`results/metrics.txt`](results/metrics.txt).

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `sample/test_keys.csv` | as 300 issues de teste em ordem (chave, rótulo, tipos de gargalo, estrato, tipo, prioridade) |
| `sample/index_keys.csv` | as 5.634 issues do índice de precedentes (chave, rótulo, tipos) |
| `sample/funnel.txt` | funil de seleção e limites de travamento por tipo × prioridade |
| `results/metrics.txt` | saída de `07_metrics.py --n 250` |
| `results/tables.tex` | tabelas LaTeX geradas |
| `results/decisions_<abordagem>__<modelo>.csv` | por issue: gabarito, alerta, risco, tipos previstos; nos agentes, também os sinais marcados pelo Agente 1 e as chaves dos precedentes recuperados e citados |
| `results/cost.csv` | chamadas, tokens e segundos por issue, por abordagem e modelo |
| `results/review_manual.csv` | veredito da revisão manual (s = sustentada pelo texto, n = não sustentada) |
| `results/project_survey.csv` | levantamento de todos os projetos com 3.000 ou mais issues, usado na escolha do projeto |

As observações escritas durante a revisão manual não são publicadas, porque algumas citam trechos de comentários das issues. Os padrões encontrados estão descritos no relatório.

## Limitações conhecidas

- O desfecho é medido no nível da issue, não do projeto.
- O piloto usa um único projeto.
- O teste balanceado não reflete a prevalência real.
- A anonimização não cobre menções dentro dos comentários.
- Em algumas issues, o texto até o corte já indica a correção.
- Há um único revisor humano.
- O RAG recupera precedentes pelo assunto, não pela dinâmica da conversa.
