"""임베딩 모델 비교: 일본어 질문 → 한국어 허가문서의 맞는 조각을 찾는가.
실행: python experiments/exp_embed.py [모델 …]
제품 하나 안에서 검색한다. random = 아무 조각이나 골랐을 때의 기대값.
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.rag import embed  # noqa: E402

products = json.loads((ROOT / "seed/kr_docs.json").read_text(encoding="utf-8"))["products"]
questions = json.loads((ROOT / "tests/data/rag_questions.json").read_text(encoding="utf-8"))["questions"]


def relevant(c: dict, q: dict) -> bool:
    import re
    if q.get("section") and c["section"] != q["section"]:
        return False
    return not q.get("pattern") or bool(re.search(q["pattern"], c["title"] + "\n" + c["text"]))


def random_hit(n: int, r: int, k: int) -> float:
    return 1.0 if n - r < k else 1 - math.comb(n - r, k) / math.comb(n, k)


def main():
    flat = [(seq, c) for seq, p in products.items() for c in p["chunks"]]
    gold = {seq: [[relevant(c, q) for c in p["chunks"]] for q in questions] for seq, p in products.items()}
    cases = [(seq, i) for seq in products for i in range(len(questions)) if any(gold[seq][i])]
    base = {k: sum(random_hit(len(products[s]["chunks"]), sum(gold[s][i]), k) for s, i in cases) / len(cases) for k in (1, 4)}
    print(f"제품 {len(products)} · 조각 {len(flat)} · 질문 {len(cases)}건\nrandom  hit@1 {base[1]:.1%}  hit@4 {base[4]:.1%}")
    out = {"cases": len(cases), "random": base, "models": {}}
    for name in sys.argv[1:] or list(embed.MODELS):
        t = time.time()
        model = embed.Embedder(name)
        load = time.time() - t
        t = time.time()
        vec = model.passages([embed.passage_text(c) for _, c in flat])
        index_s = time.time() - t
        by: dict[str, list[int]] = {}
        for j, (seq, _) in enumerate(flat):
            by.setdefault(seq, []).append(j)
        t = time.time()
        qv = [model.query(q["q"]) for q in questions]
        q_ms = (time.time() - t) / len(questions) * 1000
        hit = {1: 0, 4: 0}
        per_q = [[0, 0] for _ in questions]
        for seq, i in cases:
            order = np.argsort(-(vec[by[seq]] @ qv[i]))
            for k in hit:
                hit[k] += any(gold[seq][i][j] for j in order[:k])
            per_q[i][0] += any(gold[seq][i][j] for j in order[:4])
            per_q[i][1] += 1
        res = {"hit@1": hit[1] / len(cases), "hit@4": hit[4] / len(cases), "load_s": round(load, 1),
               "index_s": round(index_s, 1), "query_ms": round(q_ms), 
               "per_question_hit@4": {q["q"]: f"{a}/{b}" for q, (a, b) in zip(questions, per_q)}}
        out["models"][name] = res
        print(f"{name}\n  hit@1 {res['hit@1']:.1%}  hit@4 {res['hit@4']:.1%}  색인 {index_s:.0f}s  질문당 {q_ms:.0f}ms")
        for q, v in res["per_question_hit@4"].items():
            print(f"    {v:>6}  {q}")
    dst = ROOT / "experiments/result_embed.json"
    old = json.loads(dst.read_text(encoding="utf-8")) if dst.exists() else {}
    out["models"] = old.get("models", {}) | out["models"]
    dst.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
