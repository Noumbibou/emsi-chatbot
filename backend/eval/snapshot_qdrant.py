"""Crée un snapshot des 3 collections Qdrant avant la migration Grok/LangChain.

Usage (depuis WSL, là où Qdrant est joignable) :
    cd backend
    python eval/snapshot_qdrant.py

Les snapshots sont stockés côté serveur Qdrant (dans son volume Docker).
Ce script écrit seulement un petit manifeste local dans eval/snapshots/.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from qdrant_client import QdrantClient

from config import COLLECTION, IMAGE_CAPTION_COLLECTION, IMAGE_COLLECTION, QDRANT_URL

COLLECTIONS = [COLLECTION, IMAGE_COLLECTION, IMAGE_CAPTION_COLLECTION]
OUT_DIR = Path(__file__).with_name("snapshots")


def main() -> int:
    client = QdrantClient(url=QDRANT_URL, timeout=30)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    manifest = {"created_at": datetime.now(timezone.utc).isoformat(), "qdrant_url": QDRANT_URL, "snapshots": {}}

    for name in COLLECTIONS:
        if not client.collection_exists(name):
            print(f"[SKIP] Collection absente, ignoree : {name}")
            manifest["snapshots"][name] = None
            continue
        snapshot = client.create_snapshot(collection_name=name)
        info = {
            "name": snapshot.name,
            "size": getattr(snapshot, "size", None),
            "checksum": getattr(snapshot, "checksum", None),
        }
        manifest["snapshots"][name] = info
        print(f"[OK] {name} -> snapshot {snapshot.name}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{stamp}.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nManifeste local : {path}")
    print("Restaurer côté Qdrant avec POST /collections/{name}/snapshots/{snapshot}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
