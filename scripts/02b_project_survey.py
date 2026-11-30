# scripts/02b_project_survey.py — levantamento por projeto em TODAS as coleções (agregação no Mongo)
# Para escolher o(s) projeto(s) do piloto no escopo "gargalos" (travamento, escalonamento, retrabalho).
# Saída: data/project_survey.csv
import argparse

import pandas as pd
from pymongo import MongoClient

FMT = "%Y-%m-%dT%H:%M:%S.%L%z"


def d(path):
    return {"$dateFromString": {"dateString": path, "format": FMT, "onError": None, "onNull": None}}


def pipeline():
    items = {"$reduce": {"input": {"$ifNull": ["$changelog.histories", []]}, "initialValue": [],
                         "in": {"$concatArrays": ["$$value", {"$ifNull": ["$$this.items", []]}]}}}
    return [
        {"$project": {
            "p": "$fields.project.key",
            "ncom": {"$size": {"$ifNull": ["$fields.comments", []]}},
            "created": d("$fields.created"),
            "resolved": d("$fields.resolutiondate"),
            "items": items,
        }},
        {"$project": {
            "p": 1, "ncom": 1, "created": 1, "resolved": 1,
            "reopen": {"$anyElementTrue": [{"$map": {"input": "$items", "as": "i", "in": {"$and": [
                {"$eq": ["$$i.field", "status"]},
                {"$regexMatch": {"input": {"$ifNull": ["$$i.toString", ""]}, "regex": "^reopen", "options": "i"}}]}}}]},
            "escal": {"$anyElementTrue": [{"$map": {"input": "$items", "as": "i", "in": {"$and": [
                {"$eq": ["$$i.field", "priority"]},
                {"$lt": [{"$convert": {"input": "$$i.to", "to": "int", "onError": 99, "onNull": 99}},
                         {"$convert": {"input": "$$i.from", "to": "int", "onError": -1, "onNull": -1}}]}]}}}]},
            "days": {"$cond": [{"$and": ["$resolved", "$created"]},
                               {"$divide": [{"$subtract": ["$resolved", "$created"]}, 86400000]}, None]},
        }},
        {"$group": {
            "_id": "$p",
            "issues": {"$sum": 1},
            "com3": {"$sum": {"$cond": [{"$gte": ["$ncom", 3]}, 1, 0]}},
            "comentarios": {"$sum": "$ncom"},
            "resolvidas": {"$sum": {"$cond": ["$resolved", 1, 0]}},
            "reabertas": {"$sum": {"$cond": ["$reopen", 1, 0]}},
            "escaladas": {"$sum": {"$cond": ["$escal", 1, 0]}},
            "ano_min": {"$min": {"$year": "$created"}},
            "ano_max": {"$max": {"$year": "$created"}},
            "dias": {"$percentile": {"input": "$days", "p": [0.5, 0.75], "method": "approximate"}},
        }},
    ]


def main(a):
    db = MongoClient("mongodb://localhost:27017")["JiraReposAnon"]
    rows = []
    for col in sorted(db.list_collection_names()):
        print("...", col, flush=True)
        for r in db[col].aggregate(pipeline(), allowDiskUse=True):
            if r["issues"] < a.min_issues:
                continue
            p50, p75 = (r.pop("dias") or [None, None])
            rows.append({"colecao": col, "projeto": r.pop("_id"), **r, "dias_p50": p50, "dias_p75": p75})
    df = pd.DataFrame(rows)
    df["pct_reab"] = (100 * df["reabertas"] / df["issues"]).round(1)
    df["pct_escal"] = (100 * df["escaladas"] / df["issues"]).round(1)
    df["com_por_issue"] = (df["comentarios"] / df["issues"]).round(1)
    df = df.sort_values("com3", ascending=False)
    df.to_csv("data/project_survey.csv", index=False)
    cols = ["colecao", "projeto", "issues", "com3", "com_por_issue", "resolvidas", "reabertas", "pct_reab",
            "escaladas", "pct_escal", "dias_p50", "dias_p75", "ano_min", "ano_max"]
    with pd.option_context("display.width", 250, "display.max_rows", 60):
        print(df[cols].head(a.top).round(1).to_string(index=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-issues", type=int, default=3000)
    ap.add_argument("--top", type=int, default=40)
    main(ap.parse_args())
