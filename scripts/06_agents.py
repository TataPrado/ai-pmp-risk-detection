# scripts/06_agents.py — arquitetura de 2 agentes com RAG, orquestrada com LangGraph
# Grafo: recuperar -> agente1 (extrator de sinais) -> agente2 (coordenador de risco)
# Uso: python scripts/06_agents.py --model gemma-4-31b-it --limit 5   (teste) | sem --limit (completo)
import argparse
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

import llm_utils as U
from llm_utils import CATEGORIAS, append_jsonl, call_llm, parse_json, read_jsonl, to_bool

CATS = ("ambiguidade_escopo", "sentimento_negativo", "discussao_circular")

P_AGENTE1 = """Você é o Agente Extrator de Sinais de um sistema de gestão de riscos de projetos.
{contexto}

{categorias}

Para CADA categoria, diga se o sinal está presente e cite trechos que o comprovem.
Não decida alerta nem preveja desfecho: só extraia sinais do texto.

Responda APENAS com um JSON válido:
{{"ambiguidade_escopo":  {{"presente": true/false, "trechos": ["cópia LITERAL do texto, idioma original"]}},
  "sentimento_negativo": {{"presente": true/false, "trechos": [...]}},
  "discussao_circular":  {{"presente": true/false, "trechos": [...]}}}}
No máximo 2 trechos por categoria; lista vazia se ausente.

=== ISSUE ===
{texto}
"""

P_AGENTE2 = """Você é o Agente Coordenador de Risco. Decida se a issue abaixo, ainda aberta,
tem risco de virar um GARGALO.
{gargalo}

Você recebe: (1) os sinais extraídos pelo Agente Extrator; (2) {k} issues históricas parecidas
(precedentes) recuperadas por similaridade semântica, com o desfecho real de cada uma.
Use os precedentes como referência, mas não apenas conte votos: compare os sinais.

=== ISSUE ATUAL ===
{cabecalho}

=== SINAIS (Agente Extrator) ===
{sinais}

=== PRECEDENTES ===
{precedentes}

Responda APENAS com um JSON válido:
{{"alerta": true ou false,
  "risco": inteiro de 0 a 100,
  "tipos_previstos": ["travamento" | "escalonamento" | "retrabalho"; vazio se não houver alerta],
  "evidencias": ["trechos LITERAIS da issue atual (pode reutilizar os do Extrator), no máximo 3"],
  "precedentes_citados": ["chaves dos precedentes que pesaram na decisão"],
  "justificativa": "2 a 4 frases em português"}}
"""


class State(TypedDict, total=False):
    item: dict
    precedentes: list
    sinais: dict
    decisao: dict
    tokens: int
    secs: float


def build_graph(pool, retrieval, k):
    def recuperar(s):
        neigh = retrieval[s["item"]["key"]][:k]
        return {"precedentes": [{**n, "text": pool[n["key"]]} for n in neigh], "tokens": 0, "secs": 0.0}

    def agente1(s):
        txt, u, secs = call_llm(P_AGENTE1.format(contexto=U.CONTEXTO.format(projeto=U.PROJECT.title()),
                                                 categorias=CATEGORIAS, texto=s["item"]["text"]),
                                tag="agente1", key=s["item"]["key"])
        j = parse_json(txt) or {}
        sinais = {c: {"presente": to_bool((j.get(c) or {}).get("presente", False)),
                      "trechos": (j.get(c) or {}).get("trechos", [])} for c in CATS}
        sinais["_parse_ok"] = bool(j)
        return {"sinais": sinais, "tokens": s["tokens"] + (u.get("total_tokens") or 0),
                "secs": s["secs"] + secs}

    def agente2(s):
        t = s["item"]["text"]
        cabecalho = t.split("Comentários até o corte:")[0][:1500]
        sinais = "\n".join(f"- {c}: {'PRESENTE' if s['sinais'][c]['presente'] else 'ausente'}; "
                           f"trechos: {s['sinais'][c]['trechos']}" for c in CATS)
        prec = []
        for n in s["precedentes"]:
            desfecho = ("VIROU GARGALO: " + ", ".join(n["tipos"])) if n["label"] else "NÃO virou gargalo"
            prec.append(f"[{n['key']}] similaridade={n['sim']:.2f} | desfecho: {desfecho}\n"
                        f"{n['text'].split('Comentários até o corte:')[0][:600]}")
        txt, u, secs = call_llm(P_AGENTE2.format(gargalo=U.GARGALO, k=len(prec), cabecalho=cabecalho, sinais=sinais,
                                                 precedentes="\n\n".join(prec)),
                                tag="agente2", key=s["item"]["key"])
        j = parse_json(txt) or {}
        j["_parse_ok"] = bool(j)
        if not j["_parse_ok"]:
            j["raw"] = txt
        return {"decisao": j, "tokens": s["tokens"] + (u.get("total_tokens") or 0),
                "secs": s["secs"] + secs}

    g = StateGraph(State)
    g.add_node("recuperar", recuperar)
    g.add_node("agente1", agente1)
    g.add_node("agente2", agente2)
    g.add_edge(START, "recuperar")
    g.add_edge("recuperar", "agente1")
    g.add_edge("agente1", "agente2")
    g.add_edge("agente2", END)
    return g.compile()


def main(a):
    U.set_model(a.model)
    OUT = U.result_path("agentes")
    pool = {p["key"]: p["text"] for p in read_jsonl(U.DATA / "index_pool.jsonl")}
    retrieval = {r["key"]: r["precedentes"] for r in read_jsonl(U.DATA / "retrieval_test.jsonl")}
    app = build_graph(pool, retrieval, a.k)
    test = read_jsonl(U.DATA / "test.jsonl")[: a.limit or None]
    done = {r["key"] for r in read_jsonl(OUT)}
    print(f"Modelo {U.MODEL} -> {OUT}")
    for i, it in enumerate(test, 1):
        if it["key"] in done:
            continue
        s = app.invoke({"item": it})
        d = s["decisao"]
        append_jsonl(OUT, {
            "key": it["key"], "label": it["label"], "tipos": it["tipos"], "model": U.MODEL,
            "alerta": to_bool(d.get("alerta", False)), "risco": d.get("risco"),
            "tipos_previstos": d.get("tipos_previstos", []),
            "evidencias": d.get("evidencias", []), "justificativa": d.get("justificativa", ""),
            "precedentes_citados": d.get("precedentes_citados", []),
            "precedentes": [{k: n[k] for k in ("key", "label", "tipos", "sim")} for n in s["precedentes"]],
            "sinais": s["sinais"], "parse_ok": d["_parse_ok"] and s["sinais"]["_parse_ok"],
            "raw": d.get("raw"), "tokens": s["tokens"], "secs": round(s["secs"], 2),
        })
        cats = "".join("S" if s["sinais"][c]["presente"] else "-" for c in CATS)
        print(f"[{i}/{len(test)}] {it['key']} label={it['label']} {it['tipos']} sinais={cats} "
              f"alerta={d.get('alerta')} risco={d.get('risco')}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--k", type=int, default=5)
    main(ap.parse_args())
