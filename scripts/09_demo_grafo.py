# scripts/09_demo_grafo.py — mostra o grafo LangGraph executando, nó a nó, para UMA issue do teste
# Não grava nada em results/ (só registra as 2 chamadas no data/llm_log.jsonl, como toda chamada).
# Uso: python scripts/09_demo_grafo.py --key FLINK-12461 --model gemini-3.5-flash-lite
import argparse
import importlib.util
import textwrap
import time
from pathlib import Path

import llm_utils as U

spec = importlib.util.spec_from_file_location("agentes", Path(__file__).with_name("06_agents.py"))
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)

LINE = "─" * 90


def w(txt, n=86, ind="   "):
    return textwrap.indent(textwrap.fill(str(txt), n), ind)


def main(a):
    U.set_model(a.model)
    test = {t["key"]: t for t in U.read_jsonl(U.DATA / "test.jsonl")}
    it = test[a.key] if a.key else next(iter(test.values()))
    pool = {p["key"]: p["text"] for p in U.read_jsonl(U.DATA / "index_pool.jsonl")}
    retrieval = {r["key"]: r["precedentes"] for r in U.read_jsonl(U.DATA / "retrieval_test.jsonl")}
    app = A.build_graph(pool, retrieval, 5)

    print(LINE, f"\nENTRADA  {it['key']}  (modelo {U.MODEL})", "\n" + LINE)
    print(textwrap.indent(it["text"][:1500] + (" [...]" if len(it["text"]) > 1500 else ""), "   "))
    t0 = time.time()
    for step in app.stream({"item": it}, stream_mode="updates"):
        for node, upd in step.items():
            print("\n" + LINE + f"\nNÓ: {node}   (t = {time.time() - t0:.1f}s)\n" + LINE)
            if node == "recuperar":
                for n in upd["precedentes"]:
                    out = ("GARGALO: " + ", ".join(n["tipos"])) if n["label"] else "sem gargalo"
                    titulo = n["text"].split("\n")[0][:70]
                    print(f"   {n['key']:12s} sim={n['sim']:.2f}  {out:35s} {titulo}")
            elif node == "agente1":
                for c in A.CATS:
                    s = upd["sinais"][c]
                    print(f"   {c:22s} {'PRESENTE' if s['presente'] else 'ausente'}")
                    for tr in s["trechos"]:
                        print(w(f'“{tr}”', ind="        "))
            elif node == "agente2":
                d = upd["decisao"]
                print(f"   alerta={d.get('alerta')}  risco={d.get('risco')}  tipos={d.get('tipos_previstos')}")
                print(f"   precedentes citados: {d.get('precedentes_citados')}")
                print("   justificativa:\n" + w(d.get("justificativa", ""), ind="      "))
    print("\n" + LINE + f"\nGABARITO REAL: {'GARGALO: ' + ', '.join(it['tipos']) if it['label'] else 'sem gargalo'}\n" + LINE)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default=None)
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    main(ap.parse_args())
