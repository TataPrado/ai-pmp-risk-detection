# scripts/08_fig_arquitetura.py — figura da arquitetura (grafo LangGraph + baseline) para o relatório
# Saída: figures/arquitetura.png e figures/arquitetura.pdf
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

fig, ax = plt.subplots(figsize=(12, 5.2))
ax.set_xlim(0, 12); ax.set_ylim(-0.05, 5.2); ax.axis("off")
C = {"data": "#e8eef7", "llm": "#ede7f6", "out": "#e8f5e9", "edge": "#37474f", "grafo": "#7e57c2"}


def box(x, y, w, h, title, sub, color):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=color, ec=C["edge"], lw=1.2))
    ax.text(x + w / 2, y + h - 0.28, title, ha="center", va="top", fontsize=10.5, weight="bold")
    ax.text(x + w / 2, y + h - 0.62, sub, ha="center", va="top", fontsize=8.3, linespacing=1.35)


def arrow(x1, y1, x2, y2, label=None):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=14, lw=1.3, color=C["edge"]))
    if label:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.12, label, ha="center", fontsize=7.5, color="#455a64")


# grafo LangGraph
ax.add_patch(FancyBboxPatch((2.35, 2.35), 7.3, 2.6, boxstyle="round,pad=0.02,rounding_size=0.15",
                            fc="none", ec=C["grafo"], lw=1.4, ls="--"))
ax.text(2.5, 4.82, "Grafo LangGraph (06_agents.py)", fontsize=9, color=C["grafo"], weight="bold", va="top")

box(0.1, 2.75, 2.0, 1.75, "Issue no corte", "título, tipo, prioridade,\ndescrição e comentários\naté o 3º humano", C["data"])
box(2.55, 2.55, 2.1, 2.0, "recuperar", "FAISS + MiniLM\n5 issues antigas mais\nsimilares e seus\ndesfechos reais\n(sem LLM)", C["data"])
box(5.0, 2.55, 2.1, 2.0, "agente1", "Extrator de Sinais\n3 categorias AI-PMP\npresente/ausente\n+ trechos literais\n(1 chamada LLM)", C["llm"])
box(7.45, 2.55, 2.1, 2.0, "agente2", "Coordenador de Risco\nsinais + precedentes\n→ alerta, risco,\ntipo, justificativa\n(1 chamada LLM)", C["llm"])
box(9.95, 2.75, 1.95, 1.75, "Saída (JSON)", "alerta, risco 0–100,\ntipos previstos,\nevidências,\njustificativa", C["out"])

arrow(2.1, 3.62, 2.55, 3.62)
arrow(4.65, 3.55, 5.0, 3.55, "")
arrow(7.1, 3.55, 7.45, 3.55)
arrow(9.55, 3.62, 9.95, 3.62)
ax.annotate("", xy=(3.6, 2.55), xytext=(3.6, 1.55), arrowprops=dict(arrowstyle="-|>", color=C["edge"], lw=1.1))
box(2.55, 0.45, 2.1, 1.1, "Índice de precedentes", "5.634 issues anteriores\na 2019 (com rótulo)", C["data"])

# baseline
box(5.0, 0.45, 4.55, 1.1, "Baseline: prompt único (04_baseline.py)", "mesma issue, mesma definição de gargalo e categorias,\nsem agentes e sem RAG (1 chamada LLM)", C["llm"])
ax.plot([1.1, 1.1, 5.6], [2.75, 0.15, 0.15], color="#90a4ae", lw=1.1)
ax.annotate("", xy=(5.6, 0.45), xytext=(5.6, 0.15), arrowprops=dict(arrowstyle="-|>", color="#90a4ae", lw=1.1))
ax.annotate("", xy=(10.9, 2.75), xytext=(9.55, 1.0), arrowprops=dict(arrowstyle="-|>", color="#90a4ae", lw=1.1,
                                                                    connectionstyle="arc3,rad=0.25"))
ax.text(11.9, -0.02, "Comparação no mesmo conjunto de teste (300 issues) e mesmo LLM", ha="right", fontsize=7.5,
        color="#607d8b", style="italic")
plt.tight_layout()
for ext in ("png", "pdf"):
    fig.savefig(f"figures/arquitetura.{ext}", dpi=200, bbox_inches="tight")
print("figures/arquitetura.png e .pdf")
