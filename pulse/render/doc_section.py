"""
doc_section.py — Converts a PulseReport into an ordered list of DocBlock dicts
that the Google Docs MCP server understands.

Block format accepted by the MCP tool 'append_section':
  { "type": "heading1" | "heading2" | "paragraph" | "bullet", "text": str }
"""
from __future__ import annotations

from typing import Any, Dict, List


def build_doc_blocks(report: Dict[str, Any], iso_week: str, window_weeks: int) -> List[Dict[str, str]]:
    """
    Build the ordered list of structured blocks for one weekly pulse section.

    Parameters
    ----------
    report      : PulseReport dict produced by the summariser.
                  Expected keys: themes (list of theme dicts).
                  Each theme: {theme_name, summary, quotes, action_ideas[{title, detail}]}
    iso_week    : e.g. "2026-W23"
    window_weeks: rolling review window length in weeks

    Returns
    -------
    List of block dicts ordered as they should appear in the document.
    """
    from datetime import datetime, timezone

    generated_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    product_display = report.get("product_display", "Groww")
    themes: List[Dict[str, Any]] = report.get("themes", [])

    blocks: List[Dict[str, str]] = []

    # ── Heading 1: section anchor ─────────────────────────────────────────────
    blocks.append(
        {
            "type": "heading1",
            "text": f"{product_display} — Weekly Review Pulse — {iso_week}",
        }
    )

    # ── Metadata paragraph ────────────────────────────────────────────────────
    blocks.append(
        {
            "type": "paragraph",
            "text": (
                f"Period: Last {window_weeks} weeks (rolling)  ·  "
                f"Source: Google Play Store  ·  "
                f"Generated: {generated_ts}"
            ),
        }
    )

    if not themes:
        blocks.append({"type": "paragraph", "text": "No themes were identified this week."})
        return blocks

    # ── Top Themes ────────────────────────────────────────────────────────────
    blocks.append({"type": "heading2", "text": "Top themes"})
    for theme in themes:
        name = theme.get("theme_name", "Unknown theme")
        summary = theme.get("summary", "")
        blocks.append({"type": "bullet", "text": f"{name} — {summary}"})

    # ── Real User Quotes ──────────────────────────────────────────────────────
    all_quotes: List[str] = []
    for theme in themes:
        all_quotes.extend(theme.get("quotes", []))

    if all_quotes:
        blocks.append({"type": "heading2", "text": "Real user quotes"})
        for quote in all_quotes:
            blocks.append({"type": "bullet", "text": f'"{quote}"'})

    # ── Action Ideas ──────────────────────────────────────────────────────────
    all_actions: List[Dict[str, str]] = []
    for theme in themes:
        all_actions.extend(theme.get("action_ideas", []))

    if all_actions:
        blocks.append({"type": "heading2", "text": "Action ideas"})
        for action in all_actions:
            title = action.get("title", "")
            detail = action.get("detail", "")
            blocks.append({"type": "bullet", "text": f"{title} — {detail}"})

    # ── Who this helps ────────────────────────────────────────────────────────
    blocks.append({"type": "heading2", "text": "Who this helps"})
    blocks.append({"type": "bullet", "text": "Product — Prioritise roadmap from feature requests and UX pain points."})
    blocks.append({"type": "bullet", "text": "Support — Spot repeating complaints and sudden spikes in bug reports."})
    blocks.append({"type": "bullet", "text": "Leadership — Fast, high-level health snapshot tied to customer voice."})

    return blocks
