# scripts/05_build_index.py — índice FAISS dos precedentes (Naive RAG: indexação + recuperação)
# e duas referências SEM LLM avaliadas no mesmo teste:
#   knn       : alerta se a fração de precedentes com gargalo entre os k vizinhos > taxa-base do índice
#   estrutural: regressão logística em atributos estruturais (nº de comentários, tamanho da descrição,
#               dias aberta, tipo, prioridade), treinada no período do índice
import argparse
import json

import faiss
import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer
from sklearn.linear_model import LogisticRegression

import llm_utils as U

EMB_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
FEATS = ["n_human", "n_pr", "n_auto", "desc_len", "days_open"]


def embed(model, texts):
    # MiniLM trunca em 256 tokens: na prática representa título, tipo/prioridade e início da descrição
    return model.encode(texts, batch_size=64, normalize_embeddings=True,
                        show_progress_bar=True).astype("float32")


def X_struct(rows, cols=None):
    df = pd.DataFrame(rows)
    X = df[FEATS].astype(float).apply(np.log1p)
    X = pd.concat([X, pd.get_dummies(df[["tipo", "prio"]].astype(str))], axis=1)
    if cols is not None:
        X = X.reindex(columns=cols, fill_value=0)
    return X.astype(float)


def main(a):
    U.RESULTS.mkdir(parents=True, exist_ok=True)
    pool = U.read_jsonl(U.DATA / "index_pool.jsonl")
    test = U.read_jsonl(U.DATA / "test.jsonl")
    base = sum(p["label"] for p in pool) / len(pool)

    model = SentenceTransformer(EMB_MODEL)
    X = embed(model, [p["text"] for p in pool])
    index = faiss.IndexFlatIP(X.shape[1])  # produto interno de vetores normalizados = cosseno
    index.add(X)
    faiss.write_index(index, str(U.DATA / "index.faiss"))
    print(f"Índice: {index.ntotal} vetores (dim {X.shape[1]}), taxa-base de gargalo {base:.2f}")

    S, I = index.search(embed(model, [t["text"] for t in test]), a.k)
    with open(U.DATA / "retrieval_test.jsonl", "w", encoding="utf-8") as fh, \
         open(U.RESULTS / "knn__semllm.jsonl", "w", encoding="utf-8") as fk:
        for t, s, idx in zip(test, S, I):
            neigh = [{"key": pool[j]["key"], "label": pool[j]["label"], "tipos": pool[j]["tipos"],
                      "sim": round(float(x), 4)} for x, j in zip(s, idx)]
            fh.write(json.dumps({"key": t["key"], "precedentes": neigh}) + "\n")
            frac = sum(n["label"] for n in neigh) / a.k
            fk.write(json.dumps({"key": t["key"], "label": t["label"], "tipos": t["tipos"],
                                 "alerta": frac > base, "risco": round(100 * frac)}) + "\n")

    Xtr = X_struct(pool)
    clf = LogisticRegression(class_weight="balanced", max_iter=2000).fit(Xtr, [p["label"] for p in pool])
    prob = clf.predict_proba(X_struct(test, Xtr.columns))[:, 1]
    with open(U.RESULTS / "estrutural__semllm.jsonl", "w", encoding="utf-8") as fh:
        for t, p in zip(test, prob):
            fh.write(json.dumps({"key": t["key"], "label": t["label"], "tipos": t["tipos"],
                                 "alerta": bool(p >= 0.5), "risco": round(100 * float(p))}) + "\n")
    print(f"Referências sem LLM salvas em {U.RESULTS}/ (knn__semllm, estrutural__semllm)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=5)
    main(ap.parse_args())
