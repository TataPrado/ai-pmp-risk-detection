# scripts/04_baseline.py — baseline de prompt único (sem agentes, sem RAG)
# Uso: python scripts/04_baseline.py --model gemma-4-31b-it --limit 5   (teste)
#      python scripts/04_baseline.py --model gemma-4-31b-it              (completo)
import argparse

import llm_utils as U

PROMPT = """Você é um analista de risco de projetos de software.
{contexto}

Tarefa: decidir se esta issue tem risco de virar um GARGALO, com base em sinais no texto.
{gargalo}

{categorias}

Responda APENAS com um JSON válido, sem texto fora dele:
{{"alerta": true ou false,
  "risco": inteiro de 0 a 100,
  "tipos_previstos": ["travamento" | "escalonamento" | "retrabalho"; vazio se não houver alerta],
  "evidencias": ["trechos copiados LITERALMENTE do texto da issue (no idioma original), no máximo 3"],
  "justificativa": "2 a 4 frases em português"}}

=== ISSUE ===
{texto}
"""


def make_prompt(text):
    return PROMPT.format(contexto=U.CONTEXTO.format(projeto=U.PROJECT.title()), gargalo=U.GARGALO,
                         categorias=U.CATEGORIAS, texto=text)


def main(a):
    U.set_model(a.model)
    out = U.result_path("baseline")
    test = U.read_jsonl(U.DATA / "test.jsonl")[: a.limit or None]
    done = {r["key"] for r in U.read_jsonl(out)}
    print(f"Modelo {U.MODEL} | {len(test) - len(done & {t['key'] for t in test})} issues a rodar -> {out}")
    for i, it in enumerate(test, 1):
        if it["key"] in done:
            continue
        txt, usage, secs = U.call_llm(make_prompt(it["text"]), tag="baseline", key=it["key"])
        j = U.parse_json(txt) or {}
        U.append_jsonl(out, {
            "key": it["key"], "label": it["label"], "tipos": it["tipos"], "model": U.MODEL,
            "alerta": U.to_bool(j.get("alerta", False)), "risco": j.get("risco"),
            "tipos_previstos": j.get("tipos_previstos", []),
            "evidencias": j.get("evidencias", []), "justificativa": j.get("justificativa", ""),
            "parse_ok": bool(j), "raw": None if j else txt,
            "tokens": usage.get("total_tokens"), "secs": round(secs, 2),
        })
        print(f"[{i}/{len(test)}] {it['key']} label={it['label']} {it['tipos']} alerta={j.get('alerta')} risco={j.get('risco')}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    ap.add_argument("--limit", type=int, default=0)
    main(ap.parse_args())
