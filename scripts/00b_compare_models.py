# scripts/00b_compare_models.py — compara LLMs no prompt do baseline, nas mesmas N issues (N/2 pos, N/2 neg)
# Critérios: JSON válido, evidências literais, tokens, latência, concordância entre modelos.
# Uso: python scripts/00b_compare_models.py --models gemini-3.5-flash-lite gemma-4-31b-it --n 10
import argparse
import importlib.util
import re
from pathlib import Path

import llm_utils as U

spec = importlib.util.spec_from_file_location("baseline", Path(__file__).with_name("04_baseline.py"))
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)


def norm(s):
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def pick(n):
    return U.read_jsonl(U.DATA / "test.jsonl")[:n]  # ordem intercalada: já sai balanceado


def main(a):
    items = pick(a.n)
    texts = {t["key"]: norm(t["text"]) for t in items}
    alerts = {}
    for m in a.models:
        U.set_model(m)
        out = U.RESULTS / "modelcmp" / f"{U.slug()}.jsonl"
        out.parent.mkdir(parents=True, exist_ok=True)
        done = {r["key"] for r in U.read_jsonl(out)}
        print(f"\n== {m} (intervalo {U.MIN_INTERVAL}s) ==")
        for it in items:
            if it["key"] in done:
                continue
            txt, usage, secs = U.call_llm(B.make_prompt(it["text"]),
                                          tag="modelcmp", key=it["key"])
            j = U.parse_json(txt) or {}
            U.append_jsonl(out, {"key": it["key"], "label": it["label"], "tipos": it["tipos"], "model": m,
                                 "tipos_previstos": j.get("tipos_previstos", []),
                                 "alerta": U.to_bool(j.get("alerta", False)), "risco": j.get("risco"),
                                 "evidencias": j.get("evidencias", []), "justificativa": j.get("justificativa", ""),
                                 "parse_ok": bool(j), "raw": None if j else txt,
                                 "in": usage.get("input_tokens"), "out": usage.get("output_tokens"),
                                 "secs": round(secs, 2)})
            print(f"  {it['key']} label={it['label']} alerta={j.get('alerta')} risco={j.get('risco')} {secs:.1f}s")
        rows = [r for r in U.read_jsonl(out) if r["key"] in texts]
        ev = [norm(e).strip('"\'…. ') in texts[r["key"]] for r in rows for e in r["evidencias"] if norm(e)]
        alerts[m] = {r["key"]: r["alerta"] for r in rows}
        acc = sum(r["alerta"] == bool(r["label"]) for r in rows)
        print(f"  RESUMO: JSON ok {sum(r['parse_ok'] for r in rows)}/{len(rows)} | evidências literais "
              f"{sum(ev)}/{len(ev)} | tokens in/out médios {sum(r['in'] or 0 for r in rows) / len(rows):.0f}/"
              f"{sum(r['out'] or 0 for r in rows) / len(rows):.0f} | {sum(r['secs'] for r in rows) / len(rows):.1f}s/issue"
              f" | alertas {sum(r['alerta'] for r in rows)}/{len(rows)} | acertos {acc}/{len(rows)} (N pequeno: só indicativo)")
    ms = list(alerts)
    for i in range(len(ms)):
        for j in range(i + 1, len(ms)):
            common = alerts[ms[i]].keys() & alerts[ms[j]].keys()
            agree = sum(alerts[ms[i]][k] == alerts[ms[j]][k] for k in common)
            print(f"Concordância {ms[i]} x {ms[j]}: {agree}/{len(common)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--n", type=int, default=10)
    main(ap.parse_args())
