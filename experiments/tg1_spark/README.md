# TG1, primeiro recorte (não usado): SPARK, reabertura no corte da resolução

Primeira versão do desenho experimental, **não usada nos resultados do TG1**. Foi substituída pelo experimento [`tg1_flink`](../tg1_flink/): corte com a issue ainda aberta e três desfechos de gargalo. Está guardada para documentar a evolução do método.

**Desenho antigo:**
- **Corte:** na primeira transição para Resolved/Closed/Done.
- **Pergunta:** a issue será reaberta em até 90 dias?
- **Projeto:** SPARK. O FLEX foi descartado porque 94,5% das suas resoluções caem em 25–29/01/2012, o que parece uma migração.

**Por que foi substituído:** a reabertura sozinha mede retrabalho e não gargalo, e com o corte na resolução a issue já está encerrada, ou seja, tarde demais para um alerta preditivo.

| Arquivo | Conteúdo |
|---|---|
| `scripts/01_build_candidates.py` | Mongo → `data/candidates.csv` (issues resolvidas, rótulo de reabertura) |
| `scripts/02_diagnostics.py` | dias de lote, reaberturas-ruído, humanos × bots |
| `scripts/03_build_sample.py` | funil e amostra (índice antes de D = 2019-01-01, teste 50/50 depois) |
| `data/`, `results/` | saídas desses scripts (mantidas só localmente, não versionadas) |
| `resumo_escopo_antigo.txt` | nota de escopo da época |

Os scripts usam caminhos relativos (`data/...`) e `pandas`. Para executá-los, rode-os a partir desta pasta com o Mongo ativo. Eles não são necessários para reproduzir os resultados atuais.
