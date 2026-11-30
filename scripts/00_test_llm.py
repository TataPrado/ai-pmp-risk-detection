# scripts/00_test_llm.py — teste de fumaça: confere a chave do .env, o modelo (LLM_MODEL) e a gravação em data/llm_log.jsonl
# Uso: python scripts/00_test_llm.py
from llm_utils import MODEL, call_llm, parse_json

txt, usage, secs = call_llm('Responda só com o JSON {"ok": true}', tag="teste")
print("Modelo:", MODEL)
print("Resposta:", txt.strip())
print("JSON:", parse_json(txt), "| tokens:", usage, f"| {secs:.2f}s")
