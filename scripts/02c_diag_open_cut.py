# scripts/02c_diag_open_cut.py — diagnóstico do novo desenho (corte com a issue ABERTA)
# Corte: instante do 3º comentário humano, se a issue ainda não foi resolvida.
# Desfechos em até H dias após o corte:
#   escal  = prioridade aumentada (id do Jira menor = mais alta)
#   reab   = reaberta (após uma resolução posterior ao corte)
#   trava  = tempo corte->resolução acima do p75 do grupo tipo x prioridade (ou não resolvida e observada)
# Uso: python scripts/02c_diag_open_cut.py --projects SPARK FLINK
import argparse
import re
from collections import Counter, defaultdict
from datetime import datetime

import pandas as pd
from pymongo import MongoClient

RESOLVED = re.compile(r"^(resolved|closed|done)$", re.I)
REOPENED = re.compile(r"^reopen", re.I)
AUTO_BODY = [re.compile(p, re.I) for p in (
    r"^User '[^']+' has created a pull request for this issue", r"^Issue resolved by pull request",
    r"^AmplabJenkins (commented|removed a comment)", r"^Imported from Github issue",
)]


def ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%f%z")


def prefix(body):
    return re.sub(r"[\d#]+", "0", (body or "").strip().lower())[:30]


def detect_templates(docs, min_n=100):
    """Perfilamento simples: comentário cujo início (30 chars) se repete >= min_n vezes no projeto
    é texto-modelo (bot, script de merge, CI). Detecção por comentário, não por autor."""
    cnt = Counter(prefix(c.get("body")) for d in docs for c in d["fields"].get("comments", []))
    return {p: n for p, n in cnt.items() if len(p) == 30 and n >= min_n}


def analyse(col, project, a):
    proj = {"key": 1, "fields.updated": 1, "fields.created": 1, "fields.issuetype.name": 1,
            "fields.priority.name": 1, "fields.comments.created": 1, "fields.comments.body": 1,
            "fields.comments.author.key": 1, "fields.description": 1,
            "changelog.histories.created": 1, "changelog.histories.items": 1}
    docs = list(col.find({"fields.project.key": project}, proj))
    tpl = detect_templates(docs)
    print(f"\n######## {project}: {len(docs)} issues | textos-modelo detectados: {len(tpl)}")
    for t, n in sorted(tpl.items(), key=lambda x: -x[1])[:10]:
        print(f"   {n:6d}x {t!r}")
    last_update = max(ts(d["fields"]["updated"]) for d in docs)

    rows, funnel = [], Counter()
    for d in docs:
        f = d["fields"]
        funnel["issues"] += 1
        ev_status, ev_prio = [], []
        for h in d.get("changelog", {}).get("histories", []):
            t = ts(h["created"])
            for it in h.get("items", []):
                if it.get("field") == "status":
                    ev_status.append((t, it.get("toString") or ""))
                elif it.get("field") == "priority":
                    try:
                        ev_prio.append((t, int(it.get("from")), int(it.get("to"))))
                    except (TypeError, ValueError):
                        pass
        ev_status.sort()
        human = sorted(ts(c["created"]) for c in f.get("comments", [])
                       if c.get("created") and prefix(c.get("body")) not in tpl
                       and not any(p.match((c.get("body") or "").strip()) for p in AUTO_BODY))
        if len(human) < 3:
            continue
        funnel[">=3 humanos"] += 1
        cut = human[2]
        first_res = next((t for t, s in ev_status if RESOLVED.match(s)), None)
        if first_res is not None and first_res <= cut:
            continue  # já estava resolvida no corte
        funnel["aberta no 3º humano"] += 1
        if not (f.get("description") or "").strip():
            continue
        funnel["com descrição"] += 1
        obs = (last_update - cut).total_seconds() / 86400
        if obs < a.H:
            funnel["sem janela"] += 1
            continue
        lim = cut.timestamp() + a.H * 86400
        escal = any(cut < t and t.timestamp() <= lim and to < fr for t, fr, to in ev_prio)
        reab = any(cut < t and t.timestamp() <= lim and REOPENED.match(s) for t, s in ev_status)
        rest = (first_res - cut).total_seconds() / 86400 if first_res else None
        rows.append({"key": d["key"], "cut": cut, "tipo": (f.get("issuetype") or {}).get("name"),
                     "prio": (f.get("priority") or {}).get("name"), "escal": escal, "reab": reab,
                     "rest": rest, "obs": obs, "_ep": ev_prio, "_es": ev_status})
    df = pd.DataFrame(rows)
    # eventos em lote (> a.bulk no mesmo dia no projeto) não contam como desfecho
    day_e, day_r = Counter(), Counter()
    for d in docs:
        for h in d.get("changelog", {}).get("histories", []):
            for it in h.get("items", []):
                if it.get("field") == "priority":
                    try:
                        if int(it.get("to")) < int(it.get("from")):
                            day_e[h["created"][:10]] += 1
                    except (TypeError, ValueError):
                        pass
                elif it.get("field") == "status" and REOPENED.match(it.get("toString") or ""):
                    day_r[h["created"][:10]] += 1
    bulk_e = {k for k, v in day_e.items() if v > a.bulk}
    bulk_r = {k for k, v in day_r.items() if v > a.bulk}
    print(f"   dias de lote: escalonamento {len(bulk_e)} ({sum(day_e[k] for k in bulk_e)} eventos), "
          f"reabertura {len(bulk_r)} ({sum(day_r[k] for k in bulk_r)} eventos)")
    df["escal"] = [any(cut < t and t.timestamp() <= cut.timestamp() + a.H * 86400 and to < fr
                       and t.strftime("%Y-%m-%d") not in bulk_e for t, fr, to in r["_ep"]) for r, cut in zip(rows, df["cut"])]
    df["reab"] = [any(cut < t and t.timestamp() <= cut.timestamp() + a.H * 86400 and REOPENED.match(s)
                      and t.strftime("%Y-%m-%d") not in bulk_r for t, s in r["_es"]) for r, cut in zip(rows, df["cut"])]
    # travamento: tempo restante acima do p75 do grupo tipo x prioridade (não resolvida conta como infinito)
    df["rest_inf"] = df["rest"].fillna(1e9)
    p75 = df.groupby(["tipo", "prio"])["rest_inf"].transform(lambda s: s.quantile(0.75))
    df["trava"] = (df["rest_inf"] > p75) & ((df["rest"].notna()) | (df["obs"] > p75))
    df["gargalo"] = df["escal"] | df["reab"] | df["trava"]

    for k in ("issues", ">=3 humanos", "aberta no 3º humano", "com descrição", "sem janela"):
        print(f"{funnel[k]:7d}  {k}")
    n = len(df)
    print(f"{n:7d}  analisáveis (observadas >= {a.H} dias após o corte)")
    for c in ("escal", "reab", "trava", "gargalo"):
        print(f"   {c:8s} {df[c].sum():5d} ({100 * df[c].mean():.1f}%)")
    print(f"   p75 global do tempo restante: {df['rest'].quantile(.75):.0f} dias | não resolvidas: {df['rest'].isna().sum()}")
    print("   Sobreposição: escal&trava", int((df.escal & df.trava).sum()), "| reab&trava", int((df.reab & df.trava).sum()),
          "| escal&reab", int((df.escal & df.reab).sum()))
    D = pd.Timestamp(a.D, tz="UTC")
    t = df[df["cut"] >= D]
    print(f"   TESTE (corte >= {a.D}): n={len(t)} escal={t.escal.sum()} reab={t.reab.sum()} trava={t.trava.sum()} gargalo={t.gargalo.sum()}")
    print("   Por ano do corte (escal / reab / trava / total):")
    df["ano"] = df["cut"].map(lambda t: t.year)
    g = df.groupby("ano")[["escal", "reab", "trava"]].sum().join(df.groupby("ano").size().rename("n"))
    print(g.tail(9).to_string())


def main(a):
    db = MongoClient("mongodb://localhost:27017")["JiraReposAnon"]
    for p in a.projects:
        analyse(db["Apache"], p, a)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--projects", nargs="+", default=["SPARK", "FLINK"])
    ap.add_argument("--H", type=int, default=90)
    ap.add_argument("--bulk", type=int, default=15)
    ap.add_argument("--D", default="2019-01-01")
    main(ap.parse_args())
