# scripts/jira_common.py — perfilamento do projeto e regras de rótulo (compartilhado por 03_build_open.py)
# Tudo que é específico de um projeto é DETECTADO a partir dos dados (textos-modelo, dias de lote,
# limiares de tempo por tipo x prioridade), não fixado à mão — base do módulo de perfilamento do TG2.
import re
from collections import Counter
from datetime import datetime

RESOLVED = re.compile(r"^(resolved|closed|done)$", re.I)
REOPENED = re.compile(r"^reopen", re.I)
PR_HUMAN = re.compile(r"^git ?hub user \S+ commented on (the issue|a diff in the pull request|the pull request)", re.I)
PR_EVENT = re.compile(r"^git ?hub user \S+ (opened|closed|reopened) (a |the )?pull request", re.I)
AUTO_BODY = [re.compile(p, re.I) for p in (
    r"^User '[^']+' has created a pull request for this issue", r"^Issue resolved by pull request",
    r"^AmplabJenkins (commented|removed a comment)", r"^Imported from Github issue",
    r"^I am the \[Flink Jira Bot", r"^This issue (was|has been) labeled \"stale",
)]
DIFF = re.compile(r"[—–-]+\s*Diff:.*?End diff\s*[—–-]+", re.S | re.I)


def ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%f%z")


def prefix(body):
    return re.sub(r"[\d#]+", "0", (body or "").strip().lower())[:30]


def detect_templates(docs, min_n=100):
    """Início de comentário (30 chars) repetido >= min_n vezes no projeto = texto-modelo."""
    cnt = Counter(prefix(c.get("body")) for d in docs for c in d["fields"].get("comments", []))
    return {p for p, n in cnt.items() if len(p) == 30 and n >= min_n}


def comment_kind(body, templates):
    b = (body or "").strip()
    if PR_HUMAN.match(b):
        return "PR"
    if PR_EVENT.match(b) or any(p.match(b) for p in AUTO_BODY) or prefix(b) in templates:
        return "AUTO"
    return "HUMANO"


def clean_pr(body):
    """Espelho do GitHub: tira cabeçalho, link e trecho de diff; fica a fala do revisor."""
    b = DIFF.sub(" ", body)
    lines = [l for l in b.splitlines()[1:] if not re.match(r"^\s*\[?https?://github\.com/\S+\]?\s*$", l)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(l.strip() for l in lines)).strip()


def events(doc):
    st, pr = [], []
    for h in doc.get("changelog", {}).get("histories", []):
        t = ts(h["created"])
        for it in h.get("items", []):
            if it.get("field") == "status":
                st.append((t, it.get("toString") or ""))
            elif it.get("field") == "priority":
                try:
                    pr.append((t, int(it.get("from")), int(it.get("to"))))
                except (TypeError, ValueError):
                    pass
    return sorted(st), sorted(pr)


def bulk_days(docs, limit):
    """Dias com mais de `limit` escalonamentos (ou reaberturas) no projeto = operação em lote."""
    e, r = Counter(), Counter()
    for d in docs:
        st, pr = events(d)
        for t, fr, to in pr:
            if to < fr:
                e[t.date()] += 1
        for t, s in st:
            if REOPENED.match(s):
                r[t.date()] += 1
    return {k for k, v in e.items() if v > limit}, {k for k, v in r.items() if v > limit}


def priority_at(pr_events, current_id, t):
    """Prioridade (id) vigente no instante t."""
    before = [to for ts_, fr, to in pr_events if ts_ <= t]
    if before:
        return before[-1]
    if pr_events:
        return pr_events[0][1]
    return current_id
