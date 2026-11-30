# scripts/11_export_experiment.py — gera a versão PUBLICÁVEL de um experimento em experiments/<nome>/
# Lê data/<PROJ>/ e results/<PROJ>/ (que ficam fora do git por conterem texto das issues, não totalmente
# anonimizado) e grava só informação SEM TEXTO:
#   sample/   chaves do teste e do índice com rótulos (permite conferir que a amostra recriada é a mesma)
#   results/  métricas (saída do 07), tabelas LaTeX, decisões por issue, custo por abordagem, revisão manual (s/n)
# Uso: python scripts/11_export_experiment.py --name tg1_flink --n 250
import argparse
import csv
import io
import subprocess
import sys
from collections import defaultdict
from contextlib import redirect_stdout
from pathlib import Path

import llm_utils as U

CATS = ("ambiguidade_escopo", "sentimento_negativo", "discussao_circular")


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def main(a):
    out = Path("experiments") / a.name
    (out / "sample").mkdir(parents=True, exist_ok=True)
    (out / "results").mkdir(parents=True, exist_ok=True)

    # 1) amostra: só chaves e rótulos
    test = U.read_jsonl(U.DATA / "test.jsonl")
    write_csv(out / "sample" / "test_keys.csv", ["ordem", "key", "label", "tipos", "estrato", "tipo", "prioridade_no_corte"],
              [[i + 1, t["key"], t["label"], ";".join(t["tipos"]), t["estrato"], t["tipo"], t["prio"]]
               for i, t in enumerate(test)])
    write_csv(out / "sample" / "index_keys.csv", ["key", "label", "tipos", "tipo", "prioridade_no_corte"],
              [[p["key"], p["label"], ";".join(p["tipos"]), p["tipo"], p["prio"]]
               for p in U.read_jsonl(U.DATA / "index_pool.jsonl")])
    (out / "sample" / "funnel.txt").write_text((U.DATA / "funnel.txt").read_text(encoding="utf-8"), encoding="utf-8")

    # 2) métricas: saída completa do 07 com --n
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("07_metrics.py")), "--n", str(a.n)],
                       capture_output=True, text=True, check=True)
    metrics = "\n".join(l for l in r.stdout.splitlines() if not l.startswith("Revisão manual"))
    (out / "results" / "metrics.txt").write_text(f"# python scripts/07_metrics.py --n {a.n}\n{metrics}\n", encoding="utf-8")
    (out / "results" / "tables.tex").write_text((U.RESULTS / "tables.tex").read_text(encoding="utf-8"), encoding="utf-8")

    # 3) decisões por issue, sem evidências nem justificativas
    keys = {t["key"] for t in test[:a.n]} if a.n else {t["key"] for t in test}
    for f in sorted(U.RESULTS.glob("*__*.jsonl")):
        rows = [x for x in U.read_jsonl(f) if x["key"] in keys]
        ap = f.stem.split("__")[0]
        header = ["key", "label", "tipos", "alerta", "risco"]
        if ap in ("baseline", "agentes"):
            header += ["tipos_previstos", "json_valido"]
        if ap == "agentes":
            header += [f"sinal_{c}" for c in CATS] + ["precedentes", "precedentes_citados"]
        data = []
        for x in rows:
            row = [x["key"], x["label"], ";".join(x["tipos"]), x["alerta"], x.get("risco")]
            if ap in ("baseline", "agentes"):
                row += [";".join(map(str, x.get("tipos_previstos") or [])), x.get("parse_ok", True)]
            if ap == "agentes":
                row += [x["sinais"][c]["presente"] for c in CATS]
                row += [";".join(p["key"] for p in x["precedentes"]), ";".join(map(str, x.get("precedentes_citados") or []))]
            data.append(row)
        write_csv(out / "results" / f"decisions_{f.stem}.csv", header, data)

    # 4) custo agregado (o log bruto fica fora do git)
    agg = defaultdict(lambda: [0, 0, 0.0, set(), 0])
    for l in U.read_jsonl(U.LOG):
        if l["tag"] in ("baseline", "agente1", "agente2") and l.get("key") in keys:
            g = agg[("baseline" if l["tag"] == "baseline" else "agentes", l.get("model"))]
            g[0] += l.get("input_tokens") or 0
            g[1] += l.get("output_tokens") or 0
            g[2] += l["secs"]
            g[3].add(l["key"])
            g[4] += 1
    write_csv(out / "results" / "cost.csv",
              ["abordagem", "modelo", "issues", "chamadas", "tokens_entrada_por_issue", "tokens_saida_por_issue", "segundos_por_issue"],
              [[ap, m, len(k), c, round(ti / len(k)), round(to / len(k)), round(s / len(k), 1)]
               for (ap, m), (ti, to, s, k, c) in sorted(agg.items())])

    # 5) revisão manual: só o veredito (as observações citam trechos das issues e ficam fora)
    rev = []
    for p in sorted(U.RESULTS.glob("review_*__*.csv")):
        ap, model = p.stem[len("review_"):].split("__", 1)
        for x in csv.DictReader(open(p, encoding="utf-8")):
            v = x.get("sustentada_pelo_texto(s/n)", "").strip()
            if v:
                rev.append([ap, model, x["key"], x["label"], v])
    write_csv(out / "results" / "review_manual.csv", ["abordagem", "modelo", "key", "label", "sustentada_pelo_texto"], rev)

    survey = Path("data") / "project_survey.csv"
    if survey.exists():
        (out / "results" / "project_survey.csv").write_text(survey.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Exportado em {out}/ (n={a.n or len(test)})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--n", type=int, default=0)
    main(ap.parse_args())
