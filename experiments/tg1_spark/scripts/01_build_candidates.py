# [LEGADO - 1º recorte, SPARK] 01_build_candidates.py — lê o Mongo e gera data/candidates.csv:
# issues resolvidas com corte na 1ª resolução, contagem de comentários e rótulo de reabertura em H dias.
import argparse
import os
import re
from collections import Counter
from datetime import datetime

import pandas as pd
from pymongo import MongoClient

PROJECTS = ["SPARK", "FLEX"]
RESOLVED = re.compile(r"^(resolved|closed|done)$", re.I)
REOPENED = re.compile(r"^reopen", re.I)


def ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%f%z")


def status_events(doc):
    events = []
    for h in doc.get("changelog", {}).get("histories", []):
        for it in h.get("items", []):
            if it.get("field") == "status":
                events.append((ts(h["created"]), it.get("toString") or ""))
    return sorted(events)


def analyse(doc):
    events = status_events(doc)
    cut = next((t for t, to in events if RESOLVED.match(to)), None)
    if cut is None:
        return None  # nunca resolvida/fechada
    reopen = next((t for t, to in events if REOPENED.match(to) and t > cut), None)
    comments = doc.get("fields", {}).get("comments", [])
    n_pre = sum(1 for c in comments if c.get("created") and ts(c["created"]) <= cut)
    return {
        "key": doc["key"],
        "project": doc["fields"]["project"]["key"],
        "cut": cut,
        "reopen_days": (reopen - cut).days if reopen else None,
        "n_comments_pre": n_pre,
    }


def main(limit):
    col = MongoClient("mongodb://localhost:27017")["JiraReposAnon"]["Apache"]
    proj = {
        "key": 1, "fields.project.key": 1, "fields.updated": 1,
        "fields.comments.created": 1,
        "changelog.histories.created": 1,
        "changelog.histories.items.field": 1,
        "changelog.histories.items.toString": 1,
    }
    cursor = col.find({"fields.project.key": {"$in": PROJECTS}}, proj)
    if limit:
        cursor = cursor.limit(limit)

    rows, status_to, last_update = [], Counter(), None
    for doc in cursor:
        upd = ts(doc["fields"]["updated"])
        last_update = max(last_update, upd) if last_update else upd
        for _, to in status_events(doc):
            status_to[to] += 1
        row = analyse(doc)
        if row:
            rows.append(row)

    df = pd.DataFrame(rows)
    df["obs_days"] = (last_update - df["cut"]).dt.days
    os.makedirs("data", exist_ok=True)
    df.to_csv("data/candidates.csv", index=False)

    print("Último update no subconjunto (fim do snapshot):", last_update)
    print("Status de destino mais comuns:", status_to.most_common(15))
    elig = df[df["n_comments_pre"] >= 3]
    print(f"\nIssues resolvidas: {len(df)} | com >= 3 comentários antes do corte: {len(elig)}")
    print("\nTempo até a reabertura (dias), só reabertas elegíveis:")
    print(elig["reopen_days"].describe(percentiles=[.5, .8, .9, .95]))

    for project in PROJECTS:
        rr = elig[
            (elig["project"] == project) &
            (elig["reopen_days"].notna())
        ]

        print(f"\nCobertura de reabertura — {project}:")
        for H in (30, 90, 180):
            print(
                f"Cobertura H={H}: "
                f"{(rr['reopen_days'] <= H).mean():.1%}"
            )

    for H in (30, 90, 180):
        pos = elig["reopen_days"] <= H
        neg = (~pos) & (elig["obs_days"] >= H)
        sub = elig[pos | neg].assign(label=pos[pos | neg].astype(int))
        sub = sub.assign(ano=sub["cut"].dt.year)
        print(f"\nH = {H} dias (linhas: projeto/ano do corte; colunas: label 0/1)")
        print(sub.groupby(["project", "ano", "label"]).size().unstack("label", fill_value=0))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    main(ap.parse_args().limit)
