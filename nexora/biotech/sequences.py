"""Basic DNA sequence analysis for educational research; not clinical interpretation."""
from __future__ import annotations

_VALID = set("ACGTN")
_COMPLEMENT = str.maketrans("ACGTN", "TGCAN")


def analyze_dna_sequence(sequence: str) -> dict[str, object]:
    normalized = "".join(sequence.split()).upper()
    if not normalized or len(normalized) > 100_000:
        raise ValueError("DNA sequence must contain 1 to 100000 bases")
    invalid = sorted(set(normalized) - _VALID)
    if invalid:
        raise ValueError(f"Invalid DNA symbols: {''.join(invalid)}")
    known = len(normalized) - normalized.count("N")
    gc = normalized.count("G") + normalized.count("C")
    return {
        "length": len(normalized),
        "counts": {base: normalized.count(base) for base in "ACGTN"},
        "gc_content_percent": round(100 * gc / known, 4) if known else None,
        "ambiguous_bases": normalized.count("N"),
        "reverse_complement": normalized.translate(_COMPLEMENT)[::-1],
        "scope": "Basic sequence statistics only; not medical or clinical advice.",
    }
