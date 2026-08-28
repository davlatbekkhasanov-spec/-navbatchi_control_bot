"""Yordamchi hub uchun kunlik xulosa matni."""

from __future__ import annotations

import re


def compact_hub_summary(
    *,
    score: int,
    status: str,
    before: int = 0,
    after: int = 0,
) -> str:
    st = (status or "unknown").strip().lower()
    return (
        f"Navbatchi: ball={int(score)}, status {st}, "
        f"before {int(before)}, after {int(after)}"
    )


def parse_hub_summary(summary: str) -> dict | None:
    """Hub summary → {score, status, before, after}."""
    text = (summary or "").strip()
    if not text.lower().startswith("navbatchi:"):
        return None
    ball_m = re.search(r"ball\s*[=:]?\s*([+-]?\d+)", text, re.I)
    if not ball_m:
        return None
    status_m = re.search(r"status\s+(\w+)", text, re.I)
    before_m = re.search(r"before\s+(\d+)", text, re.I)
    after_m = re.search(r"after\s+(\d+)", text, re.I)
    return {
        "score": int(ball_m.group(1)),
        "status": (status_m.group(1) if status_m else "unknown").lower(),
        "before": int(before_m.group(1)) if before_m else 0,
        "after": int(after_m.group(1)) if after_m else 0,
    }
