"""Expansion métier des requêtes : comble l'écart de vocabulaire entre l'utilisateur et la brochure.

Exemple : la page 9 liste les filières sous le titre « Diplôme d'ingénieur d'État »
et ne contient jamais le mot « filière ». Une question sur « les filières » doit donc
être enrichie avec leurs noms réels avant l'encodage BGE-M3.

Le mappings est données dans synonyms.json (modifiable sans toucher au code).
En phase 2, l'expansion pourra être complétée par Grok (query expansion LLM).
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from config import SYNONYMS_FILE


@lru_cache(maxsize=1)
def load_synonyms() -> dict[str, str]:
    path = Path(SYNONYMS_FILE)
    if not path.is_absolute():
        path = Path(__file__).resolve().parent / path
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(k): str(v) for k, v in data.items()}


def expand_query(query: str) -> str:
    """Ajoute les expansions dont le déclencheur apparaît dans la question."""
    extras = []
    for trigger, expansion in load_synonyms().items():
        if re.search(rf"\b{re.escape(trigger)}\b", query, flags=re.IGNORECASE):
            extras.append(expansion)
    if not extras:
        return query
    return f"{query} {' '.join(extras)}".strip()
