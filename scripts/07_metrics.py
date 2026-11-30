# scripts/07_metrics.py — métricas, IC, recall por tipo de gargalo, custo, evidências, sinais, tabelas LaTeX
# Lê todos os results/<PROJ>/<abordagem>__<modelo>.jsonl. Uso: python scripts/07_metrics.py [--n 150]
# --n N restringe a avaliação às N primeiras issues do teste (mesmo subconjunto para todas as abordagens).
import argparse
import csv
import random
import re
from collections import defaultdict

from scipy.stats import binomtest, fisher_exact

import llm_utils as U

CATS = ("ambiguidade_escopo", "sentimento_negativo", "discussao_circular")
NAMES = {"baseline": "Prompt único", "agentes": "2 agentes + RAG", "knn": "kNN precedentes",
         "estrutural": "Regressão estrutural"}


def norm(s):
    # ignora a marcação do Jira ({{código}}, [link], [texto|url], *negrito*, `crase`) dos dois lados da comparação
    s = re.sub(r"\{\{|\}\}|[\[\]`*|]", " ", str(s))
    return re.sub(r"\s+", " ", s).strip().lower()


def scores(rows):
    tp = sum(r["alerta"] and r["label"] == 1 for r in rows)
    fp = sum(r["alerta"] and r["label"] == 0 for r in rows)
    fn = sum((not r["alerta"]) and r["label"] == 1 for r in rows)
    tn = len(rows) - tp - fp - fn
    p = tp / (tp + fp) if tp + fp else 0.0
    rc = tp / (tp + fn) if tp + fn else 0.0
    return dict(n=len(rows), tp=tp, fp=fp, fn=fn, tn=tn, p=p, r=rc, f1=2 * p * rc / (p + rc) if p + rc else 0.0,
                acc=(tp + tn) / len(rows), esp=tn / (tn + fp) if tn + fp else 0.0)


def ci_f1(rows, B=1000):
    rnd = random.Random(0)
    v = sorted(scores([rnd.choice(rows) for _ in rows])["f1"] for _ in range(B))
    return v[int(.025 * B)], v[int(.975 * B)]


def evid(rows, texts, get):
    ok = tot = 0
    for r in rows:
        for e in get(r) or []:
            if norm(e):
                tot += 1
                ok += norm(e).strip('"\'“”…. ') in texts[r["key"]]
    return ok, tot


def main(n=0):
    test = U.read_jsonl(U.DATA / "test.jsonl")
    if n:
        test = test[:n]
    texts = {t["key"]: norm(t["text"]) for t in test}
    res = {}
    for f in sorted(U.RESULTS.glob("*__*.jsonl")):
        ap, model = f.stem.split("__", 1)
        rows = [r for r in U.read_jsonl(f) if r["key"] in texts]
        if rows:
            res[(ap, model)] = rows
    tex = [r"\begin{tabular}{llrrrrrrl}", r"\toprule",
           r"Abordagem & Modelo & n & Prec. & Recall & F1 & Acur. & Espec. & IC95\% F1 \\", r"\midrule"]

    print(f"== Desempenho ({U.PROJECT}; alerta vs. gargalo em 90 dias) ==")
    for (ap, model), rows in res.items():
        s, (lo, hi) = scores(rows), ci_f1(rows)
        print(f"{NAMES.get(ap, ap):22s} {model:24s} n={s['n']:3d} VP={s['tp']} FP={s['fp']} FN={s['fn']} VN={s['tn']} "
              f"P={s['p']:.2f} R={s['r']:.2f} F1={s['f1']:.2f} [{lo:.2f}-{hi:.2f}] Acc={s['acc']:.2f} Esp={s['esp']:.2f}")
        tex.append(f"{NAMES.get(ap, ap)} & {model} & {s['n']} & {s['p']:.2f} & {s['r']:.2f} & {s['f1']:.2f} & "
                   f"{s['acc']:.2f} & {s['esp']:.2f} & [{lo:.2f}; {hi:.2f}] \\\\")
    ref = scores([{"alerta": True, "label": t["label"]} for t in test])
    print(f"{'Sempre alertar':22s} {'-':24s} n={ref['n']} P={ref['p']:.2f} R=1.00 F1={ref['f1']:.2f} Acc={ref['acc']:.2f}")
    tex += [f"Sempre alertar & -- & {ref['n']} & {ref['p']:.2f} & 1.00 & {ref['f1']:.2f} & {ref['acc']:.2f} & 0.00 & -- \\\\",
            r"\bottomrule", r"\end{tabular}", ""]

    print("\n== Recall por tipo de gargalo (fração dos casos daquele tipo que receberam alerta) ==")
    tex += [r"\begin{tabular}{ll" + "r" * len(U.TYPES) + "}", r"\toprule",
            "Abordagem & Modelo & " + " & ".join(U.TYPES) + r" \\", r"\midrule"]
    for (ap, model), rows in res.items():
        vals = []
        for t in U.TYPES:
            pos = [r for r in rows if t in r["tipos"]]
            vals.append(sum(r["alerta"] for r in pos) / len(pos) if pos else float("nan"))
        print(f"{NAMES.get(ap, ap):22s} {model:24s} " + " ".join(f"{t}={v:.2f}" for t, v in zip(U.TYPES, vals)))
        tex.append(f"{NAMES.get(ap, ap)} & {model} & " + " & ".join(f"{v:.2f}" for v in vals) + r" \\")
    tex += [r"\bottomrule", r"\end{tabular}", ""]

    print("\n== McNemar: prompt único x agentes (mesmo modelo, issues em comum) ==")
    for model in sorted({m for _, m in res}):
        if ("baseline", model) in res and ("agentes", model) in res:
            b = {r["key"]: r["alerta"] == bool(r["label"]) for r in res[("baseline", model)]}
            g = {r["key"]: r["alerta"] == bool(r["label"]) for r in res[("agentes", model)]}
            c = b.keys() & g.keys()
            n01, n10 = sum(b[k] and not g[k] for k in c), sum(g[k] and not b[k] for k in c)
            p = binomtest(n01, n01 + n10, .5).pvalue if n01 + n10 else 1.0
            print(f"{model}: n={len(c)} só prompt único acerta={n01}, só agentes acertam={n10}, p={p:.3f}")

    print("\n== Custo por issue (data/llm_log.jsonl) ==")
    agg = defaultdict(lambda: [0, 0, 0.0, set()])
    for l in U.read_jsonl(U.LOG):
        if l["tag"] in ("baseline", "agente1", "agente2") and l.get("key") in texts:
            k = ("baseline" if l["tag"] == "baseline" else "agentes", l.get("model"))
            a = agg[k]
            a[0] += l.get("input_tokens") or 0
            a[1] += l.get("output_tokens") or 0
            a[2] += l["secs"]
            a[3].add(l["key"])
    for (ap, model), (ti, to, sec, keys) in sorted(agg.items()):
        n = max(len(keys), 1)
        print(f"{NAMES[ap]:22s} {model:24s} issues={len(keys)} tokens in/out por issue={ti / n:.0f}/{to / n:.0f} "
              f"latência={sec / n:.1f}s")

    print("\n== Evidências literais (substring, após normalizar espaços e caixa) ==")
    for (ap, model), rows in res.items():
        if ap in ("baseline", "agentes"):
            ok, tot = evid(rows, texts, lambda r: r.get("evidencias"))
            print(f"{NAMES[ap]:22s} {model:24s} {ok}/{tot} = {ok / max(tot, 1):.0%}")
            if ap == "agentes":
                ok, tot = evid(rows, texts, lambda r: [e for c in CATS for e in r["sinais"][c]["trechos"]])
                print(f"{'  Agente 1 (trechos)':22s} {model:24s} {ok}/{tot} = {ok / max(tot, 1):.0%}")

    for (ap, model), rows in res.items():
        if ap != "agentes":
            continue
        print(f"\n== Sinais do Agente 1 x desfecho ({model}): % das issues com o sinal ==")
        tex += [r"\begin{tabular}{lrrrrr}", r"\toprule",
                r"Sinal & Sem gargalo & Com gargalo & " + " & ".join(U.TYPES) + r" \\", r"\midrule"]
        for c in CATS:
            def rate(sub):
                return sum(r["sinais"][c]["presente"] for r in sub) / len(sub) if sub else float("nan")
            neg = [r for r in rows if r["label"] == 0]
            pos = [r for r in rows if r["label"] == 1]
            per = [[r for r in rows if t in r["tipos"]] for t in U.TYPES]
            a_, b_ = sum(r["sinais"][c]["presente"] for r in pos), sum(r["sinais"][c]["presente"] for r in neg)
            _, p = fisher_exact([[a_, len(pos) - a_], [b_, len(neg) - b_]])
            print(f"{c:22s} sem={rate(neg):.0%} com={rate(pos):.0%} (p={p:.3f}) | " +
                  " ".join(f"{t}={rate(s):.0%}" for t, s in zip(U.TYPES, per)))
            tex.append(f"{c.replace('_', ' ')} & {rate(neg):.0%} & {rate(pos):.0%} ($p$={p:.3f}) & " +
                       " & ".join(f"{rate(s):.0%}" for s in per).replace("%", r"\%") + r" \\")
        tex += [r"\bottomrule", r"\end{tabular}", ""]

    for (ap, model), rows in res.items():
        if ap in ("baseline", "agentes"):
            print(f"JSON inválido {ap}/{model}: {sum(not r.get('parse_ok', True) for r in rows)}")

    U.RESULTS.mkdir(parents=True, exist_ok=True)
    (U.RESULTS / "tables.tex").write_text("\n".join(tex).replace("_", r"\_"), encoding="utf-8")
    print(f"\nTabelas LaTeX: {U.RESULTS}/tables.tex")
    rnd = random.Random(0)
    for (ap, model), rows in res.items():
        if ap not in ("baseline", "agentes"):
            continue
        path = U.RESULTS / f"review_{ap}__{model}.csv"
        if path.exists():  # não sobrescreve: a revisão manual pode estar em andamento
            print(f"Revisão manual (mantida): {path}")
            continue
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["key", "label", "tipos", "alerta", "risco", "evidencias", "justificativa",
                        "sustentada_pelo_texto(s/n)", "observacao"])
            for r in rnd.sample(rows, min(20, len(rows))):
                w.writerow([r["key"], r["label"], ",".join(r["tipos"]), r["alerta"], r["risco"],
                            " || ".join(map(str, r["evidencias"])), r["justificativa"], "", ""])
        print(f"Revisão manual: {path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=0)
    main(ap.parse_args().n)
