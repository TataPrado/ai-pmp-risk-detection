# [LEGADO - 1º recorte, SPARK] 03_build_sample.py — funil e amostra do desenho 'reabertura no corte da resolução'
# (índice do RAG antes de D, teste 50/50 depois de D). Substituído por scripts/03_build_open.py.
import argparse
import json
import re
from collections import Counter
from datetime import datetime

import pandas as pd
from pymongo import MongoClient

PROJECT = "SPARK"
RESOLVED = re.compile(r"^(resolved|closed|done)$", re.I)
REOPENED = re.compile(r"^reopen", re.I)
AUTO = [
    re.compile(r"^User '[^']+' has created a pull request for this issue", re.I),
    re.compile(r"^Issue resolved by pull request", re.I),
    re.compile(r"^AmplabJenkins (commented|removed a comment)", re.I),
    re.compile(r"^Imported from Github issue", re.I),
]


def ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%f%z")


def is_auto(body):
    b = (body or "").strip()
    return any(p.match(b) for p in AUTO)


def status_events(doc):
    ev = []
    for h in doc.get("changelog", {}).get("histories", []):
        for it in h.get("items", []):
            if it.get("field") == "status":
                ev.append((ts(h["created"]), it.get("toString") or ""))
    return sorted(ev)


def process(doc):
    ev = status_events(doc)
    cut_i = next((i for i, e in enumerate(ev) if RESOLVED.match(e[1])), None)
    if cut_i is None:
        return None
    cut = ev[cut_i][0]
    f = doc.get("fields", {})
    comments = sorted(
        [(ts(c["created"]), (c.get("author") or {}).get("key"), c.get("body") or "")
         for c in f.get("comments", []) if c.get("created")],
        key=lambda c: c[0],
    )
    pre = [c for c in comments if c[0] <= cut]
    n_human = sum(1 for c in pre if not is_auto(c[2]))
    o = {
        "key": doc["key"], "cut": cut, "pre": pre,
        "n_human": n_human, "n_auto": len(pre) - n_human,
        "pr_created": any(AUTO[0].match(c[2].strip()) for c in pre),
        "resolved_by_pr": any(AUTO[1].match(c[2].strip()) for c in pre),
        "summary": f.get("summary") or "", "description": f.get("description") or "",
        "min_to_reopen": None, "min_to_reclose": None, "c_before": None, "c_between": None,
    }
    re_i = next((i for i in range(cut_i + 1, len(ev)) if REOPENED.match(ev[i][1])), None)
    if re_i is not None:
        re_t = ev[re_i][0]
        o["min_to_reopen"] = (re_t - cut).total_seconds() / 60
        o["c_before"] = sum(1 for c in comments if cut < c[0] <= re_t)
        close_i = next((i for i in range(re_i + 1, len(ev)) if RESOLVED.match(ev[i][1])), None)
        if close_i is not None:
            close_t = ev[close_i][0]
            o["min_to_reclose"] = (close_t - re_t).total_seconds() / 60
            o["c_between"] = sum(1 for c in comments if re_t < c[0] <= close_t)
    return o


def label(o, a, last_update):
    mr, mc = o["min_to_reopen"], o["min_to_reclose"]
    if mr is not None:
        quick_open = mr <= a.noise_min and o["c_before"] == 0
        quick_reclose = mc is not None and mc <= a.noise_min and o["c_between"] == 0
        if quick_open or quick_reclose:
            return "ruido"
        if mr / 1440 <= a.H:
            return "pos"
    if (last_update - o["cut"]).total_seconds() / 86400 >= a.H:
        return "neg"
    return "sem_janela"


def build_text(o, a):
    speakers, lines = {}, []
    for t, author, body in o["pre"]:
        sp = speakers.setdefault(author, f"P{len(speakers) + 1}") if author else "?"
        tag = "AUTO" if is_auto(body) else "HUMANO"
        lines.append(f"[{t:%Y-%m-%d}] {sp} ({tag}): {body.strip()[: a.comment_cap]}")
    head = (f"Título: {o['summary'].strip()}\n"
            f"Descrição: {o['description'].strip()[: a.desc_cap]}\n"
            "Comentários até o corte:\n")
    budget = a.cap - len(head)
    kept = []
    for ln in reversed(lines):  # mantém os mais recentes
        if len(ln) + 1 > budget:
            break
        kept.append(ln)
        budget -= len(ln) + 1
    return head + "\n".join(reversed(kept))


def main(a):
    col = MongoClient("mongodb://localhost:27017")["JiraReposAnon"]["Apache"]
    cand = pd.read_csv("data/candidates.csv")
    cand["cut"] = pd.to_datetime(cand["cut"], utc=True, format="mixed")
    cand = cand[cand["project"] == PROJECT].copy()
    cand["date"] = cand["cut"].dt.date
    per_day = cand["date"].value_counts()
    bulk_days = set(per_day[per_day > a.bulk].index)

    funnel = [("Issues resolvidas", len(cand))]
    cand = cand[cand["n_comments_pre"] >= 3]
    funnel.append(("Com >= 3 comentários de qualquer tipo antes do corte", len(cand)))
    cand = cand[~cand["date"].isin(bulk_days)]
    funnel.append((f"Fora dos dias de lote (> {a.bulk} resoluções/dia)", len(cand)))
    keys = set(cand["key"])

    proj = {
        "key": 1, "fields.updated": 1, "fields.summary": 1, "fields.description": 1,
        "fields.comments.created": 1, "fields.comments.body": 1,
        "fields.comments.author.key": 1,
        "changelog.histories.created": 1,
        "changelog.histories.items.field": 1,
        "changelog.histories.items.toString": 1,
    }
    rows, last_update = [], None
    for doc in col.find({"fields.project.key": PROJECT}, proj):
        u = ts(doc["fields"]["updated"])
        last_update = max(last_update, u) if last_update else u
        if doc["key"] in keys:
            o = process(doc)
            if o:
                rows.append(o)
    rows = [o for o in rows if o["n_human"] >= a.min_human and o["description"].strip()]
    funnel.append((f">= {a.min_human} comentários humanos e descrição não vazia", len(rows)))
    for o in rows:
        o["label"] = label(o, a, last_update)

    print("== Funil ==")
    for name, n in funnel:
        print(f"{n:7d}  {name}")
    print("Rótulos:", dict(Counter(o["label"] for o in rows)))

    df = pd.DataFrame([{"key": o["key"], "cut": o["cut"], "label": o["label"]} for o in rows])
    df = df[df["label"].isin(["pos", "neg"])].copy()
    print("\n== Contagens por D (índice: corte + H <= D | teste: corte >= D) ==")
    for d in ("2018-01-01", "2019-01-01", "2020-01-01"):
        D = pd.Timestamp(d, tz="UTC")
        idx = df[df["cut"] + pd.Timedelta(days=a.H) <= D]
        tst = df[df["cut"] >= D]
        print(f"D={d} | índice pos={(idx['label'] == 'pos').sum()} neg={(idx['label'] == 'neg').sum()} "
              f"| teste pos={(tst['label'] == 'pos').sum()} neg={(tst['label'] == 'neg').sum()}")
    if not a.D:
        return

    D = pd.Timestamp(a.D, tz="UTC")
    by_key = {o["key"]: o for o in rows}
    idx = df[df["cut"] + pd.Timedelta(days=a.H) <= D]
    idx_pos = idx[idx["label"] == "pos"]
    idx_neg_all = idx[idx["label"] == "neg"]
    idx_neg = idx_neg_all.sample(min(len(idx_pos), len(idx_neg_all)), random_state=0)
    tst = df[df["cut"] >= D]
    tp, tn = tst[tst["label"] == "pos"], tst[tst["label"] == "neg"]
    half = min(a.n // 2, len(tp), len(tn))
    test = pd.concat([tp.sample(half, random_state=0), tn.sample(half, random_state=0)])

    def dump(part, path):
        with open(path, "w", encoding="utf-8") as fh:
            for _, r in part.iterrows():
                o = by_key[r["key"]]
                fh.write(json.dumps({
                    "key": o["key"], "label": int(r["label"] == "pos"),
                    "cut": o["cut"].isoformat(),
                    "n_human": o["n_human"], "n_auto": o["n_auto"],
                    "pr_created": o["pr_created"], "resolved_by_pr": o["resolved_by_pr"],
                    "text": build_text(o, a),
                }, ensure_ascii=False) + "\n")

    dump(pd.concat([idx_pos, idx_neg]), "data/index_pool.jsonl")
    dump(test, "data/sample_test.jsonl")
    print(f"\nÍndice: {len(idx_pos) + len(idx_neg)} issues ({len(idx_pos)} pos / {len(idx_neg)} neg)")
    print(f"Teste:  {len(test)} issues ({half} pos / {half} neg)")
    if half < a.n // 2:
        print("ATENÇÃO: faltam issues no teste; reduza --n ou antecipe --D.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bulk", type=int, default=100)
    ap.add_argument("--noise-min", type=int, default=60)
    ap.add_argument("--min-human", type=int, default=3)
    ap.add_argument("--H", type=int, default=90)
    ap.add_argument("--cap", type=int, default=12000)
    ap.add_argument("--desc-cap", type=int, default=4000)
    ap.add_argument("--comment-cap", type=int, default=1500)
    ap.add_argument("--D", default=None)
    ap.add_argument("--n", type=int, default=100)
    main(ap.parse_args())