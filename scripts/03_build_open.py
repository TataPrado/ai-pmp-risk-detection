# scripts/03_build_open.py — amostra do desenho "gargalos" (corte com a issue ABERTA)
# Corte: instante do 3º comentário humano ([HUMANO] ou [PR]), com a issue ainda não resolvida.
# Desfechos em até H dias após o corte (eventos de lote excluídos):
#   escalonamento = prioridade aumentada | retrabalho = reaberta
#   travamento    = tempo corte->1ª resolução acima do p75 do grupo tipo x prioridade-no-corte
#                   (p75 calculado só no período do índice; não resolvida e observada além do p75 também conta)
# Saídas em data/<PROJ>/: index_pool.jsonl (período anterior a D, todas), test.jsonl (estratificado), funnel.txt
# Uso: python scripts/03_build_open.py --project FLINK --D 2019-01-01 --per-type 50 --neg 150
import argparse
import json
import random
from collections import Counter
from pathlib import Path

import pandas as pd
from pymongo import MongoClient

import jira_common as J


def build_text(item, a):
    lines, speakers = [], {}
    for t, author, kind, body in item["pre"]:
        sp = speakers.setdefault(author, f"P{len(speakers) + 1}") if author else "?"
        txt = J.clean_pr(body) if kind == "PR" else body.strip()
        cap = a.auto_cap if kind == "AUTO" else a.comment_cap
        lines.append(f"[{t:%Y-%m-%d}] {sp} ({kind}): {txt[:cap]}")
    head = (f"Título: {item['summary'].strip()}\n"
            f"Tipo: {item['tipo']} | Prioridade no corte: {item['prio_nome']}\n"
            f"Descrição: {item['description'].strip()[: a.desc_cap]}\n"
            "Comentários até o corte:\n")
    budget, kept = a.cap - len(head), []
    for ln in reversed(lines):  # mantém os mais recentes
        if len(ln) + 1 > budget:
            break
        kept.append(ln)
        budget -= len(ln) + 1
    return head + "\n".join(reversed(kept))


def main(a):
    col = MongoClient("mongodb://localhost:27017")["JiraReposAnon"][a.collection]
    proj = {"key": 1, "fields.updated": 1, "fields.created": 1, "fields.issuetype.name": 1,
            "fields.priority.id": 1, "fields.priority.name": 1, "fields.summary": 1, "fields.description": 1,
            "fields.comments.created": 1, "fields.comments.body": 1, "fields.comments.author.key": 1,
            "changelog.histories.created": 1, "changelog.histories.items": 1}
    docs = list(col.find({"fields.project.key": a.project}, proj))
    tpl = J.detect_templates(docs)
    bulk_e, bulk_r = J.bulk_days(docs, a.bulk)
    last_update = max(J.ts(d["fields"]["updated"]) for d in docs)
    prio_names = {}
    for d in docs:
        p = d["fields"].get("priority") or {}
        if p.get("id"):
            prio_names[int(p["id"])] = p.get("name")

    funnel, items = Counter(), []
    for d in docs:
        f = d["fields"]
        funnel["Issues do projeto"] += 1
        st, pr = J.events(d)
        com = sorted([(J.ts(c["created"]), (c.get("author") or {}).get("key"),
                       J.comment_kind(c.get("body"), tpl), c.get("body") or "")
                      for c in f.get("comments", []) if c.get("created")], key=lambda c: c[0])
        human = [c for c in com if c[2] != "AUTO"]
        if len(human) < 3:
            continue
        funnel[">= 3 comentários humanos ([HUMANO] ou [PR])"] += 1
        cut = human[2][0]
        first_res = next((t for t, s in st if J.RESOLVED.match(s) and t > cut), None)
        if any(J.RESOLVED.match(s) and t <= cut for t, s in st):
            continue
        funnel["Ainda aberta no 3º comentário humano"] += 1
        if not (f.get("description") or "").strip():
            continue
        funnel["Com descrição não vazia"] += 1
        obs = (last_update - cut).total_seconds() / 86400
        if obs < a.H:
            continue
        funnel[f"Observada por >= {a.H} dias após o corte"] += 1
        lim = cut.timestamp() + a.H * 86400
        cur = int((f.get("priority") or {}).get("id") or 0) or None
        pid = J.priority_at(pr, cur, cut)
        items.append({
            "key": d["key"], "cut": cut, "obs": obs,
            "tipo": (f.get("issuetype") or {}).get("name"), "prio": pid, "prio_nome": prio_names.get(pid, str(pid)),
            "escalonamento": any(cut < t and t.timestamp() <= lim and to < fr and t.date() not in bulk_e
                                 for t, fr, to in pr),
            "retrabalho": any(cut < t and t.timestamp() <= lim and J.REOPENED.match(s) and t.date() not in bulk_r
                              for t, s in st),
            "rest": (first_res - cut).total_seconds() / 86400 if first_res else None,
            "pre": [c for c in com if c[0] <= cut],
            "summary": f.get("summary") or "", "description": f.get("description") or "",
            "days_open": (cut - J.ts(f["created"])).total_seconds() / 86400,
        })

    D = pd.Timestamp(a.D, tz="UTC")
    df = pd.DataFrame([{k: v for k, v in it.items() if k not in ("pre", "summary", "description")} for it in items])
    df["periodo"] = "meio"
    df.loc[df["cut"] + pd.Timedelta(days=a.H) <= D, "periodo"] = "indice"
    df.loc[df["cut"] >= D, "periodo"] = "teste"
    # p75 do tempo restante por tipo x prioridade, só no período do índice (não resolvida = infinito)
    ref = df[df["periodo"] == "indice"].assign(r=lambda x: x["rest"].fillna(1e9))
    g75 = ref.groupby(["tipo", "prio"])["r"].quantile(.75)
    gn = ref.groupby(["tipo", "prio"]).size()
    t75 = ref.groupby("tipo")["r"].quantile(.75)
    all75 = ref["r"].quantile(.75)

    def thr(row):
        k = (row["tipo"], row["prio"])
        if k in gn and gn[k] >= 30:
            return g75[k]
        return t75.get(row["tipo"], all75)

    df["p75"] = df.apply(thr, axis=1)
    rest = df["rest"].fillna(1e9)
    df["travamento"] = (rest > df["p75"]) & (df["rest"].notna() | (df["obs"] > df["p75"]))
    df["indefinido"] = df["rest"].isna() & (df["obs"] <= df["p75"])
    df["gargalo"] = df["escalonamento"] | df["retrabalho"] | df["travamento"]
    TYPES = ["escalonamento", "retrabalho", "travamento"]

    out = Path(f"data/{a.project}")
    out.mkdir(parents=True, exist_ok=True)
    rep = ["== Funil ==", *[f"{v:7d}  {k}" for k, v in funnel.items()],
           f"Textos-modelo detectados: {len(tpl)} | dias de lote: escalonamento {len(bulk_e)}, reabertura {len(bulk_r)}"]
    for per in ("indice", "teste"):
        p = df[(df["periodo"] == per) & ~df["indefinido"]]
        rep.append(f"{per}: n={len(p)} " + " ".join(f"{t}={int(p[t].sum())}" for t in TYPES + ["gargalo"]))
    rep.append("p75 (dias) por tipo x prioridade no índice (grupos com n>=30):")
    for k, v in g75[gn >= 30].items():
        rep.append(f"   {k[0]:12s} {prio_names.get(k[1], k[1])!s:10s} p75={min(v, 99999):8.1f}  n={gn[k]}")
    print("\n".join(rep))
    (out / "funnel.txt").write_text("\n".join(rep), encoding="utf-8")

    by_key = {it["key"]: it for it in items}

    def record(r):
        it = by_key[r["key"]]
        kinds = Counter(c[2] for c in it["pre"])
        return {"key": r["key"], "label": int(r["gargalo"]), "tipos": [t for t in TYPES if r[t]],
                "cut": r["cut"].isoformat(), "tipo": r["tipo"], "prio": it["prio_nome"],
                "n_human": kinds["HUMANO"], "n_pr": kinds["PR"], "n_auto": kinds["AUTO"],
                "desc_len": len(it["description"]), "days_open": round(it["days_open"], 2),
                "text": build_text(it, a)}

    idx = df[(df["periodo"] == "indice") & ~df["indefinido"]]
    with open(out / "index_pool.jsonl", "w", encoding="utf-8") as fh:
        for _, r in idx.iterrows():
            fh.write(json.dumps(record(r), ensure_ascii=False) + "\n")

    tst = df[(df["periodo"] == "teste") & ~df["indefinido"]]
    rnd, chosen, strata = random.Random(0), set(), {}
    for t in ("retrabalho", "escalonamento", "travamento"):  # do mais raro ao mais comum
        pool = sorted(set(tst[tst[t]]["key"]) - chosen)
        strata[t] = rnd.sample(pool, min(a.per_type, len(pool)))
        chosen |= set(strata[t])
    strata["nenhum"] = rnd.sample(sorted(tst[~tst["gargalo"]]["key"]), a.neg)
    # ordem intercalada: qualquer prefixo (ex.: --limit 150) mantém os estratos balanceados
    for v in strata.values():
        rnd.shuffle(v)
    order, n_pos = [], sum(len(strata[t]) for t in ("retrabalho", "escalonamento", "travamento"))
    pos_cycle = [k for trio in zip(*(strata[t] for t in ("retrabalho", "escalonamento", "travamento"))) for k in trio]
    pos_cycle += [k for t in ("retrabalho", "escalonamento", "travamento") for k in strata[t] if k not in pos_cycle]
    for i in range(max(len(pos_cycle), len(strata["nenhum"]))):
        if i < len(pos_cycle):
            order.append((pos_cycle[i], "pos"))
        if i < len(strata["nenhum"]):
            order.append((strata["nenhum"][i], "neg"))
    tst_by = tst.set_index("key")
    with open(out / "test.jsonl", "w", encoding="utf-8") as fh:
        for k, _ in order:
            r = tst_by.loc[k].copy()
            r["key"] = k
            rec = record(r)
            rec["estrato"] = next(t for t, v in strata.items() if k in v)
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"\nÍndice: {len(idx)} issues ({int(idx['gargalo'].sum())} com gargalo) -> {out}/index_pool.jsonl")
    print(f"Teste: {len(order)} issues, estratos " + ", ".join(f"{t}={len(v)}" for t, v in strata.items())
          + f" -> {out}/test.jsonl")
    T = [json.loads(l) for l in open(out / "test.jsonl")]
    print("Tipos no teste (com sobreposição):", Counter(t for r in T for t in r["tipos"]),
          "| primeiros 150 pos/neg:", Counter(r["label"] for r in T[:150]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="FLINK")
    ap.add_argument("--collection", default="Apache")
    ap.add_argument("--D", default="2019-01-01")
    ap.add_argument("--H", type=int, default=90)
    ap.add_argument("--bulk", type=int, default=15)
    ap.add_argument("--per-type", type=int, default=50)
    ap.add_argument("--neg", type=int, default=150)
    ap.add_argument("--cap", type=int, default=12000)
    ap.add_argument("--desc-cap", type=int, default=4000)
    ap.add_argument("--comment-cap", type=int, default=1500)
    ap.add_argument("--auto-cap", type=int, default=200)
    main(ap.parse_args())
