# scripts/llm_utils.py
# Utilitários compartilhados: chamada ao LLM com log de tokens/latência,
# parse de JSON, leitura/escrita incremental de resultados e textos dos prompts.
import json
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
MODEL = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
PROJECT = os.getenv("PROJECT", "FLINK")
LOG = Path("data/llm_log.jsonl")
DATA = Path("data") / PROJECT
RESULTS = Path("results") / PROJECT
TYPES = ("escalonamento", "retrabalho", "travamento")


def _interval(model):
    # s entre chamadas no free tier: Flash Lite 15 RPM; Gemma 16K tokens/min (~4 chamadas/min)
    if os.getenv("LLM_MIN_INTERVAL"):
        return float(os.getenv("LLM_MIN_INTERVAL"))
    return 10.0 if model.startswith("gemma") else 4.5


MIN_INTERVAL = _interval(MODEL)


def set_model(name):
    """Troca o modelo em tempo de execução (usado por --model nos scripts)."""
    global MODEL, MIN_INTERVAL, _llm
    if name:
        MODEL, MIN_INTERVAL, _llm = name, _interval(name), None
    return MODEL


def slug(model=None):
    return (model or MODEL).replace("/", "_")


def result_path(approach, model=None):
    return RESULTS / f"{approach}__{slug(model)}.jsonl"


CONTEXTO = """Abaixo está uma issue do Jira do projeto Apache {projeto}, AINDA ABERTA, com título, tipo,
prioridade, descrição e os comentários feitos até agora. Autores anonimizados (P1, P2...).
(HUMANO) = comentário no Jira; (PR) = comentário humano de revisão no GitHub espelhado no Jira;
(AUTO) = bot ou notificação automática."""

GARGALO = """Gargalo, nos próximos 90 dias, é qualquer um destes desfechos:
- travamento: a issue demora para ser resolvida muito mais que issues do mesmo tipo e prioridade;
- escalonamento: a prioridade da issue precisa ser aumentada;
- retrabalho: a issue é dada como resolvida e depois reaberta."""

CATEGORIAS = """Categorias de sinal de risco (AI-PMP, Meng 2025):
- ambiguidade_escopo: requisitos ou comportamento esperado indefinidos, mudança de entendimento
  entre os participantes, dúvida sobre o que exatamente deve ser feito ou se a correção é a certa.
- sentimento_negativo: frustração, insatisfação, desgaste, discordância áspera ou tom que se degrada
  ao longo dos comentários.
- discussao_circular: os comentários revisitam o mesmo ponto sem avançar, perguntas repetidas,
  idas e vindas sem decisão."""

_llm = None
_last = 0.0


def _get_llm():
    global _llm
    if _llm is None:
        from langchain_google_genai import ChatGoogleGenerativeAI
        # timeout: uma chamada pendurada (sem resposta do servidor) vira erro e é refeita, em vez de travar o script
        _llm = ChatGoogleGenerativeAI(model=MODEL, temperature=0, max_retries=0,
                                      timeout=float(os.getenv("LLM_TIMEOUT", "300")))
    return _llm


def _text(content):
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)


def call_llm(prompt, tag, key=None, tries=int(os.getenv("LLM_TRIES", "6"))):
    """Chama o LLM. Devolve (texto, usage, segundos) e grava uma linha em data/llm_log.jsonl."""
    global _last
    for attempt in range(tries):
        wait = MIN_INTERVAL - (time.time() - _last)
        if wait > 0:
            time.sleep(wait)
        t0 = time.time()
        _last = t0
        try:
            resp = _get_llm().invoke(prompt)
        except Exception as e:  # 429 / 5xx: espera e tenta de novo
            msg = str(e)
            if "NOT_FOUND" in msg or "NotFound" in type(e).__name__:
                raise SystemExit(f"Modelo '{MODEL}' não encontrado: {msg[:200]}")
            if "PerDay" in msg or "per day" in msg.lower():
                raise SystemExit(f"Cota diária esgotada: {msg[:300]}\nRode de novo amanhã; o script retoma.")
            backoff = min(60, 5 * 2 ** attempt)
            print(f"  [erro {type(e).__name__}] tentando de novo em {backoff}s: {msg[:150]}")
            time.sleep(backoff)
            continue
        secs = time.time() - t0
        usage = dict(resp.usage_metadata or {})
        usage = {k: usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")}
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "tag": tag, "key": key,
                                 "model": MODEL, "secs": round(secs, 3), **usage}) + "\n")
        return _text(resp.content), usage, secs
    raise RuntimeError(f"Falhou após {tries} tentativas ({tag}, {key})")


def parse_json(texto):
    """Extrai o primeiro objeto JSON do texto (tolera ```json ... ```). Devolve dict ou None."""
    t = re.sub(r"```(?:json)?", "", texto or "").strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        return json.loads(t[i:j + 1])
    except json.JSONDecodeError:
        return None


def read_jsonl(path):
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(l) for l in p.open(encoding="utf-8") if l.strip()]


def append_jsonl(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False) + "\n")


def to_bool(v):
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("true", "sim", "1", "yes")
