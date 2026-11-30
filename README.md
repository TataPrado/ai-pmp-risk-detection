# AI-PMP: detecção preditiva de gargalos em issues do Jira com LLMs

Código do Trabalho de Graduação de Tabata Paola do Prado Rodrigues (FEM/Unicamp), orientado pelo Prof. Dr. Rosley Anholon:
*Validação Empírica do Modelo AI-PMP para Detecção Preditiva de Gargalos via Modelos de Linguagem.*

> **Aviso:** este **não** é o repositório oficial do AI-PMP nem tem relação com os autores do artigo original. O AI-PMP foi proposto por [Meng (2025)](https://doi.org/10.63313/FE.9003) apenas em nível conceitual; este repositório é uma tentativa independente, feita em um trabalho de graduação, de colocar parte dessa proposta em prática e avaliá-la com dados reais. As escolhas de implementação (agentes, prompts, corte, desfechos e métricas) são deste trabalho e não do artigo.

O trabalho implementa um recorte do modelo conceitual AI-PMP, proposto por [Meng (2025)](https://doi.org/10.63313/FE.9003): o *Risk Agent* e o *Project Memory Agent*, em uma arquitetura de dois agentes com **LangGraph** e **RAG ingênuo**. Essa arquitetura é comparada a um **prompt único** e a referências sem LLM.

O objetivo de longo prazo é que este repositório se torne a base de um framework para detectar gargalos em issues de qualquer projeto no Jira. Nesta primeira versão, o código ainda é organizado como o pipeline do piloto (`scripts/`). Os resultados de cada aplicação ficam separados em `experiments/`.

## Pergunta

A issue está **ainda aberta**, no instante do seu 3º comentário humano (o corte). Lendo só o texto escrito até esse ponto, o sistema antecipa se ela vai virar **gargalo** nos 90 dias seguintes?

| Desfecho | Definição operacional |
|---|---|
| travamento | o tempo entre o corte e a resolução fica acima do percentil 75 das issues do mesmo tipo e prioridade (calculado só no período anterior ao teste) |
| escalonamento | a prioridade é aumentada |
| retrabalho | a issue é resolvida e depois reaberta |

## Arquitetura

```
            ┌───────────┐   ┌─────────────────────┐   ┌──────────────────────────┐
  issue ──▶ │ recuperar │──▶│ Agente 1            │──▶│ Agente 2                 │──▶ alerta, risco,
            │ FAISS k=5 │   │ extrator de sinais  │   │ coordenador de risco     │    tipos, evidências,
            └───────────┘   │ (3 categorias)      │   │ (sinais + precedentes)   │    justificativa
                            └─────────────────────┘   └──────────────────────────┘
  baseline: issue ──▶ prompt único ──▶ mesma saída
```

Categorias de sinal do AI-PMP: ambiguidade de escopo, sentimento negativo e discussão circular.

## Estrutura do repositório

```
scripts/                      pipeline, na ordem de execução (cada arquivo tem um cabeçalho explicativo)
  llm_utils.py                  chamada ao LLM (cota, retentativas, timeout, log de tokens), prompts-base
  jira_common.py                regras de comentário (HUMANO/PR/AUTO), eventos de status e prioridade, dias de lote
  00_test_llm.py                teste da chave e do modelo
  00b_compare_models.py         comparação rápida de LLMs no prompt único
  02b_project_survey.py         levantamento de todos os projetos do dataset, para escolher o projeto
  02c_diag_open_cut.py          diagnóstico do corte com a issue aberta (SPARK x FLINK)
  03_build_open.py              funil, rótulos, índice de precedentes e teste estratificado
  04_baseline.py                prompt único
  05_build_index.py             embeddings + FAISS; referências kNN e regressão estrutural
  06_agents.py                  grafo LangGraph de 2 agentes
  07_metrics.py                 métricas, IC bootstrap, McNemar, Fisher, recall por tipo, custo, evidências
  08_fig_arquitetura.py         figura da arquitetura
  09_demo_grafo.py              executa o grafo nó a nó para uma issue (demonstração)
  11_export_experiment.py       gera a versão publicável (sem texto) de um experimento em experiments/
  run_all.sh                    prompt único + agentes para um modelo, com retomada
  review/                       página de revisão manual das justificativas (gerador e template)
experiments/
  tg1_flink/                    piloto do TG1 (resultados do relatório): ver README próprio
  tg1_spark/                    primeiro recorte, não usado: ver README próprio
docker-compose.yml            MongoDB local para restaurar o dataset
requirements.txt
```

As pastas `data/` (amostras com o texto das issues) e `results/` (saídas brutas dos modelos, com evidências e justificativas) são criadas pelos scripts e **não são versionadas**. Elas contêm texto das issues em que a anonimização não cobre nomes e menções dentro dos comentários. A versão publicável, sem texto, é gerada em `experiments/` por `11_export_experiment.py`.

## Como reproduzir

1. **Dataset:** baixe o Public Jira Dataset (Montgomery et al., 2022) no Zenodo e restaure o dump no MongoDB com `docker compose up -d`. O banco é `JiraReposAnon`, coleção `Apache`.
2. **Ambiente:** `python -m venv .venv && .venv/bin/pip install -r requirements.txt`.
3. **`.env`** na raiz: `GOOGLE_API_KEY=...` e `LLM_MODEL=gemini-3.1-flash-lite`. Opcionais: `PROJECT` (padrão FLINK), `LLM_TRIES`, `LLM_MIN_INTERVAL` e `LLM_TIMEOUT`.
4. **Amostra:** `python scripts/03_build_open.py --project FLINK --D 2019-01-01`. Para conferir que é a mesma amostra do TG1, compare com `experiments/tg1_flink/sample/`.
5. **Índice e referências sem LLM:** `python scripts/05_build_index.py`.
6. **LLMs:** `sh scripts/run_all.sh gemini-3.1-flash-lite 250`. Os scripts retomam de onde pararam se a cota diária acabar.
7. **Métricas:** `python scripts/07_metrics.py --n 250`, que avalia todas as abordagens nas mesmas N primeiras issues do teste.
8. **Exportação:** `python scripts/11_export_experiment.py --name <experimento> --n 250`.

Todos os comandos rodam a partir da raiz do repositório. No nível gratuito da API do Gemini, a cota diária limita cada modelo a cerca de 150 a 250 issues por dia nos agentes.

## Referências

**Modelo AI-PMP (artigo que este trabalho tenta colocar em prática):**

> MENG, L. Y. From Reactive to Proactive: Integrating Agentic AI and Automated Workflows for Intelligent Project Management (AI-PMP). *Frontiers in Engineering*, v. 1, n. 1, p. 82–93, 2025. DOI: [10.63313/FE.9003](https://doi.org/10.63313/FE.9003).

**Dados (Public Jira Dataset):**

> MONTGOMERY, L.; LÜDERS, C.; MAALEJ, W. An Alternative Issue Tracking Dataset of Public Jira Repositories. In: *2022 IEEE/ACM 19th International Conference on Mining Software Repositories (MSR)*, 2022, p. 73-77. DOI: [10.1145/3524842.3528486](https://doi.org/10.1145/3524842.3528486).
>
> Dataset usado (versão 7, 2025): MONTGOMERY, L.; LÜDERS, C.; MAALEJ, W. *The Public Jira Dataset*. Zenodo, 2025. DOI: [10.5281/zenodo.15719919](https://doi.org/10.5281/zenodo.15719919).

## Licença

Código sob a licença MIT (ver [LICENSE](LICENSE)). O dataset segue a licença definida pelos seus autores no Zenodo.
