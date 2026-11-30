# scripts/review/10_build_review_page.py — gera a página de revisão manual a partir dos CSVs review_*.csv
# Uso: python scripts/review/10_build_review_page.py scripts/review/review_tpl.html results/FLINK/revisao.html [results/FLINK/review_raw]
# Sem o 3º argumento, gera a página em branco (para uma nova revisão); com ele, carrega as marcações já feitas.
# Aberta direto no navegador, a página funciona em modo local (marca e exporta JSON).
# Gabarito NÃO vai para a página (revisão cega). Marcações exportadas em results/FLINK/review_raw/*.json
import csv, json, re, sys
rd = lambda p: {json.loads(l)["key"]: json.loads(l) for l in open(p, encoding="utf-8")}
T = rd("data/FLINK/test.jsonl"); P = rd("data/FLINK/index_pool.jsonl")
M = "gemini-3.1-flash-lite"
RES = {"baseline": rd(f"results/FLINK/baseline__{M}.jsonl"), "agentes": rd(f"results/FLINK/agentes__{M}.jsonl")}
CATN = {"ambiguidade_escopo": "Ambiguidade de escopo", "sentimento_negativo": "Sentimento negativo", "discussao_circular": "Discussão circular"}

def spans(text, quotes):
    """Marca no texto as ocorrências das evidências (tolerando diferenças de espaço e caixa)."""
    marks = []
    for q in quotes:
        q = str(q).strip().strip('"\'“”…. ')
        if len(q) < 4: continue
        pat = r"\s+".join(re.escape(w) for w in q.split())
        m = re.search(pat, text, re.I)
        if m: marks.append((m.start(), m.end()))
    marks.sort(); out, pos = [], 0
    for a, b in marks:
        if a < pos: a = pos
        if a >= b: continue
        if a > pos: out.append([text[pos:a], 0])
        out.append([text[a:b], 1]); pos = b
    if pos < len(text): out.append([text[pos:], 0])
    return out

def found(text, q):
    q = str(q).strip().strip('"\'“”…. ')
    return bool(q) and re.search(r"\s+".join(re.escape(w) for w in q.split()), text, re.I) is not None

items = []
for ap in ("baseline", "agentes"):
    for row in csv.DictReader(open(f"results/FLINK/review_{ap}__{M}.csv", encoding="utf-8")):
        k = row["key"]; r = RES[ap][k]; t = T[k]["text"]
        quotes = list(r.get("evidencias") or [])
        it = {"id": f"{ap}__{k}", "ap": ap, "key": k, "alerta": bool(r["alerta"]), "risco": r.get("risco"),
              "tipos_prev": r.get("tipos_previstos") or [], "just": r.get("justificativa", ""),
              "evid": [[str(e), found(t, e)] for e in quotes if str(e).strip()]}
        if ap == "agentes":
            sig = []
            for c in CATN:
                s = r["sinais"][c]; quotes += s["trechos"]
                sig.append([CATN[c], bool(s["presente"]), [[str(x), found(t, x)] for x in s["trechos"]]])
            it["sinais"] = sig
            it["prec"] = [[n["key"], n["sim"], ("Virou gargalo: " + ", ".join(n["tipos"])) if n["label"] else "Não virou gargalo",
                           P[n["key"]]["text"].split("\n")[0].replace("Título: ", "")[:90]] for n in r["precedentes"]]
            it["citados"] = r.get("precedentes_citados") or []
        it["text"] = spans(t, quotes)
        items.append(it)
data = json.dumps(items, ensure_ascii=False).replace("<", "\\u003c")
marks = {}
if len(sys.argv) > 3:
    from pathlib import Path
    for f in Path(sys.argv[3]).glob("*.json"):
        d = json.load(open(f, encoding="utf-8")); marks[f.stem] = {"veredito": d["veredito"], "obs": d.get("obs", "")}
page = (open(sys.argv[1], encoding="utf-8").read().replace("%%DATA%%", data)
        .replace("%%MARKS%%", json.dumps(marks, ensure_ascii=False).replace("<", "\\u003c")))
open(sys.argv[2], "w", encoding="utf-8").write(page); print("ok", len(items), len(page))
