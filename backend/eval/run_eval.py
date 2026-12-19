"""Évalue le retrieval du RAG sur le petit jeu de test questions.json.

Usage (depuis WSL, là où Qdrant est joignable) :
    cd backend
    python eval/run_eval.py
    python eval/run_eval.py --top-k 5 --verbose
    python eval/run_eval.py --strict   # code de sortie 1 si une question échoue

Le script est 100 % local : embeddings BGE-M3 + Qdrant. Aucune clé API requise.
"""

import argparse
import json
import statistics
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from qdrant_client import QdrantClient
from sentence_transformers import SentenceTransformer

from config import COLLECTION, EMBEDDING_MODEL, QDRANT_URL, TOP_K
from synonyms import expand_query

QUESTIONS_FILE = Path(__file__).with_name("questions.json")
DEFAULT_REPORT = Path(__file__).with_name("last_report.json")

LIGATURES = {"\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}


def normalize(text: str) -> str:
    """Minuscule, sans accents ni ligatures — pour comparer avec le texte du PDF."""
    text = text.lower()
    for ligature, replacement in LIGATURES.items():
        text = text.replace(ligature, replacement)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = unicodedata.normalize("NFKD", text)
    return "".join(char for char in text if not unicodedata.combining(char))


def load_questions() -> list[dict]:
    data = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    return data["questions"]


def evaluate(question: dict, model, client, top_k: int, expand: bool = True) -> dict:
    started = time.perf_counter()
    query = expand_query(question["question"]) if expand else question["question"]
    vector = model.encode(query, normalize_embeddings=True).tolist()
    result = client.query_points(
        collection_name=COLLECTION, query=vector, limit=top_k
    )
    latency_ms = (time.perf_counter() - started) * 1000

    points = result.points
    pages = [point.payload.get("page") for point in points]
    expected = set(question["expected_pages"])
    retrieved = set(pages)

    hits = retrieved & expected
    rank = next(
        (i for i, page in enumerate(pages, start=1) if page in expected), None
    )
    corpus = normalize(" ".join(str(p.payload.get("text", "")) for p in points))
    keywords = question.get("expected_keywords", [])
    found = [kw for kw in keywords if normalize(kw) in corpus]

    return {
        "id": question["id"],
        "question": question["question"],
        "query_used": query,
        "expanded": expand and query != question["question"],
        "expected_pages": sorted(expected),
        "retrieved_pages": pages,
        "hit": bool(hits),
        "reciprocal_rank": 1.0 / rank if rank else 0.0,
        "precision": len(hits) / len(retrieved) if retrieved else 0.0,
        "recall": len(hits) / len(expected) if expected else 0.0,
        "keywords_found": len(found),
        "keywords_total": len(keywords),
        "keywords_missing": [kw for kw in keywords if kw not in found],
        "latency_ms": round(latency_ms, 1),
        "top_scores": [round(float(p.score), 3) for p in points],
    }


def summarize(results: list[dict]) -> dict:
    def mean(key: str) -> float:
        return round(statistics.fmean(r[key] for r in results), 3)

    return {
        "questions": len(results),
        "hits": sum(r["hit"] for r in results),
        "hit_rate": mean("hit"),
        "mrr": mean("reciprocal_rank"),
        "precision_at_k": mean("precision"),
        "recall": mean("recall"),
        "keyword_coverage": round(
            statistics.fmean(
                r["keywords_found"] / r["keywords_total"]
                for r in results
                if r["keywords_total"]
            ),
            3,
        )
        if any(r["keywords_total"] for r in results)
        else 0.0,
        "mean_latency_ms": round(
            statistics.fmean(r["latency_ms"] for r in results), 1
        ),
    }


def run_evaluation(
    model,
    client,
    *,
    top_k: int = TOP_K,
    expand: bool = True,
    report_path: Path = DEFAULT_REPORT,
) -> dict:
    questions = load_questions()
    results = [
        evaluate(question, model, client, top_k, expand=expand)
        for question in questions
    ]
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "config": {
            "qdrant_url": QDRANT_URL,
            "collection": COLLECTION,
            "embedding_model": EMBEDDING_MODEL,
            "top_k": top_k,
            "expansion_enabled": expand,
        },
        "summary": summarize(results),
        "results": results,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--top-k", type=int, default=TOP_K)
    parser.add_argument("--verbose", action="store_true", help="afficher les pages et scores")
    parser.add_argument("--strict", action="store_true", help="échec si hit_rate < 1")
    parser.add_argument(
        "--no-expand", action="store_true", help="désactive l'expansion métier (référence)"
    )
    parser.add_argument(
        "--report", type=Path, default=DEFAULT_REPORT, help="fichier JSON de sortie"
    )
    args = parser.parse_args()

    print(f"Modèle d'embedding : {EMBEDDING_MODEL}")
    print(f"Qdrant : {QDRANT_URL} | collection : {COLLECTION} | top_k={args.top_k}")
    questions = load_questions()
    print(f"Chargement de {len(questions)} questions...\n")

    model = SentenceTransformer(EMBEDDING_MODEL)
    client = QdrantClient(url=QDRANT_URL, timeout=30)
    report = run_evaluation(
        model,
        client,
        top_k=args.top_k,
        expand=not args.no_expand,
        report_path=args.report,
    )
    for result in report["results"]:
        status = "OK " if result["hit"] else "MISS"
        print(
            f"[{status}] {result['id']} | {result['question']}\n"
            f"       pages attendues={result['expected_pages']} "
            f"trouvées={result['retrieved_pages']} "
            f"mots-clés={result['keywords_found']}/{result['keywords_total']} "
            f"({result['latency_ms']} ms)"
        )
        if result["keywords_missing"]:
            print(f"       mots-clés absents : {result['keywords_missing']}")
        if args.verbose:
            print(f"       scores : {result['top_scores']}")

    summary = report["summary"]
    print("\n=== RÉSUMÉ ===")
    for key, value in summary.items():
        print(f"{key:>18} : {value}")

    print(f"\nRapport écrit dans {args.report}")

    if args.strict and summary["hit_rate"] < 1.0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
