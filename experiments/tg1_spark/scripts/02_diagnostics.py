# [LEGADO - 1º recorte, SPARK/FLEX] 02_diagnostics.py — diagnósticos de data/candidates.csv:
# 1) dias de lote (resoluções em massa); 2) reaberturas-ruído (reaberta/fechada em até 60 min, sem comentário);
# 3) comentários humanos x bots na amostra elegível. Base das regras de ruído do 1º recorte.
import argparse
import re
from collections import Counter
from datetime import datetime

import pandas as pd
from pymongo import MongoClient

PROJECT = "SPARK"
RESOLVED = re.compile(r"^(resolved|closed|done)$", re.I)
REOPENED = re.compile(r"^reopen", re.I)
BOT = re.compile(r"^User '[^']+' has created a pull request for this issue", re.I)


def ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%f%z")


def status_events(doc):
    out = []
    for h in doc.get("changelog", {}).get("histories", []):
        author = (h.get("author") or {}).get("key")
        for it in h.get("items", []):
            if it.get("field") == "status":
                out.append((ts(h["created"]), it.get("toString") or "", author))
    return sorted(out, key=lambda e: e[0])


def reopen_detail(doc):
    ev = status_events(doc)
    cut_i = next((i for i, e in enumerate(ev) if RESOLVED.match(e[1])), None)
    if cut_i is None:
        return None
    re_i = next((i for i in range(cut_i + 1, len(ev)) if REOPENED.match(ev[i][1])), None)
    if re_i is None:
        return None
    cut_t, re_t = ev[cut_i][0], ev[re_i][0]
    close_i = next((i for i in range(re_i + 1, len(ev)) if RESOLVED.match(ev[i][1])), None)
    close_t = ev[close_i][0] if close_i is not None else None
    cts = [ts(c["created"]) for c in doc.get("fields", {}).get("comments", []) if c.get("created")]
    return {
        "key": doc["key"],
        "min_to_reopen": (re_t - cut_t).total_seconds() / 60,
        "min_to_reclose": (close_t - re_t).total_seconds() / 60 if close_t else None,
        "comments_before_reopen": sum(1 for c in cts if cut_t < c <= re_t),
        "comments_after_reopen": sum(1 for c in cts if close_t and re_t < c <= close_t),
        "same_author": ev[cut_i][2] is not None and ev[cut_i][2] == ev[re_i][2],
    }


def pre_cut_stats(doc, cut, prefixes):
    f = doc.get("fields", {})
    n_total = n_bot = 0
    chars = len(f.get("summary") or "") + len(f.get("description") or "")
    for c in f.get("comments", []):
        if c.get("created") and ts(c["created"]) <= cut:
            body = c.get("body") or ""
            n_total += 1
            norm = re.sub(r"\d+", "#", re.sub(r"'[^']*'", "'X'", body.strip()))[:45]
            prefixes[norm] += 1
            if BOT.match(body):
                n_bot += 1
            else:
                chars += len(body)
    return n_total, n_bot, chars


def main(bulk, sample):
    col = MongoClient("mongodb://localhost:27017")["JiraReposAnon"]["Apache"]
    cand = pd.read_csv("data/candidates.csv")
    cand["cut"] = pd.to_datetime(cand["cut"], utc=True, format="mixed")
    cand = cand[cand["project"] == PROJECT].copy()
    cand["date"] = cand["cut"].dt.date
    elig = cand[cand["n_comments_pre"] >= 3].copy()

    # 1) dias com muitas resoluções no mesmo dia
    per_day = cand["date"].value_counts()
    bulk_days = per_day[per_day > bulk]
    print(f"== 1) Dias com mais de {bulk} resoluções ({PROJECT}) ==")
    print(bulk_days.sort_index().to_string())
    in_bulk = elig["date"].isin(bulk_days.index)
    print(f"\nElegíveis: {len(elig)} | em dias de lote: {in_bulk.sum()} "
          f"| reabertas entre elas: {(in_bulk & elig['reopen_days'].notna()).sum()}")

    def resolutions(keys):
        c = Counter()
        q = {"fields.project.key": PROJECT, "key": {"$in": keys}}
        for d in col.find(q, {"fields.resolution.name": 1}):
            c[((d.get("fields") or {}).get("resolution") or {}).get("name")] += 1
        return c.most_common(6)

    if len(bulk_days):
        sb = cand[cand["date"].isin(bulk_days.index)]
        sn = cand[~cand["date"].isin(bulk_days.index)]
        print("Resolução registrada, dias de lote:",
              resolutions(sb.sample(min(300, len(sb)), random_state=0)["key"].tolist()))
        print("Resolução registrada, demais dias: ",
              resolutions(sn.sample(min(300, len(sn)), random_state=0)["key"].tolist()))

    # 2) reaberturas: quão rápidas e quão suspeitas
    keys = elig.loc[elig["reopen_days"].notna(), "key"].tolist()
    proj = {
        "key": 1, "fields.comments.created": 1,
        "changelog.histories.created": 1,
        "changelog.histories.author.key": 1,
        "changelog.histories.items.field": 1,
        "changelog.histories.items.toString": 1,
    }
    rows = []
    for doc in col.find({"fields.project.key": PROJECT, "key": {"$in": keys}}, proj):
        d = reopen_detail(doc)
        if d:
            rows.append(d)
    r = pd.DataFrame(rows)
    print(f"\n== 2) Reabertas elegíveis analisadas: {len(r)} ==")
    print("Minutos entre o corte e a reabertura:")
    print(r["min_to_reopen"].describe(percentiles=[.1, .25, .5, .75, .9]).round(1).to_string())
    quick = r["min_to_reclose"].le(60)
    print(f"\nReaberta em até 60 min do corte:             {(r['min_to_reopen'] <= 60).sum()}")
    print(f"Reaberta em até 24 h do corte:               {(r['min_to_reopen'] <= 1440).sum()}")
    print(f"Fechada de novo em até 60 min:               {quick.sum()}")
    print(f"... e sem comentário entre reabrir e fechar: {(quick & (r['comments_after_reopen'] == 0)).sum()}")
    print(f"Mesma pessoa fechou e reabriu:               {r['same_author'].sum()}")
    print(f"... e reabriu em até 60 min:                 {(r['same_author'] & (r['min_to_reopen'] <= 60)).sum()}")
    print(f"Sem comentário entre o corte e a reabertura: {(r['comments_before_reopen'] == 0).sum()}")

    # 3) comentários automáticos e tamanho do texto útil até o corte
    s = elig.sample(min(sample, len(elig)), random_state=0)
    cuts = dict(zip(s["key"], s["cut"]))
    prefixes, stats = Counter(), []
    q = {"fields.project.key": PROJECT, "key": {"$in": list(cuts)}}
    p3 = {"key": 1, "fields.summary": 1, "fields.description": 1,
          "fields.comments.created": 1, "fields.comments.body": 1}
    for doc in col.find(q, p3):
        stats.append(pre_cut_stats(doc, cuts[doc["key"]], prefixes))
    t = pd.DataFrame(stats, columns=["n_total", "n_bot", "chars"])
    t["n_humanos"] = t["n_total"] - t["n_bot"]
    print(f"\n== 3) Amostra de {len(t)} issues elegíveis ==")
    print(f"Comentários automáticos de PR: {t['n_bot'].sum()} de {t['n_total'].sum()} "
          f"({t['n_bot'].sum() / t['n_total'].sum():.1%})")
    print(f"Issues com >= 3 comentários não automáticos: {(t['n_humanos'] >= 3).mean():.1%}")
    print("Caracteres de texto útil até o corte:")
    print(t["chars"].describe(percentiles=[.5, .75, .9, .95, .99]).round(0).to_string())
    print("\nMensagens de comentário mais comuns (nomes e números normalizados):")
    for p, n in prefixes.most_common(12):
        print(f"{n:6d}  {p!r}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bulk", type=int, default=100)
    ap.add_argument("--sample", type=int, default=2000)
    a = ap.parse_args()
    main(a.bulk, a.sample)