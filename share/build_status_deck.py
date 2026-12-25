"""Deterministic builder for the brief Quality Matrix "Project Status Summary" deck.

A 5-slide, Intel dark-theme companion to the 20-slide "How to Use the New System"
deck: delivered features, completion status, and the future plan.

Usage:
    python share/build_status_deck.py
    python share/build_status_deck.py --template "C:/path/to/brand-ppt-template-dark.pptx"
    python share/build_status_deck.py --output "C:/path/to/out.pptx"

Requirements:
    - Python 3.10+
    - python-pptx 1.0.2 (with Pillow & lxml)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from pptx import Presentation
from pptx.enum.dml import MSO_FILL
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

SHARE_DIR = Path(__file__).resolve().parent
REPO_ROOT = SHARE_DIR.parent
if str(SHARE_DIR) not in sys.path:
    sys.path.insert(0, str(SHARE_DIR))

import build_deck as bd  # noqa: E402 - reuse the Intel dark-theme helpers

DEFAULT_TEMPLATE = bd.DEFAULT_TEMPLATE
DEFAULT_OUTPUT_PPTX = SHARE_DIR / "Quality-Matrix-Project-Status.pptx"
EXPECTED_SLIDE_COUNT = 5
EXPECTED_PICTURE_COUNT = 0
DECK_LABEL = "Quality Matrix — Project Status Summary"

FORBIDDEN_PHRASES = (
    "click to add",
    "click to edit",
    "click icon to add",
    "lorem ipsum",
)


# ---------------------------------------------------------------------------
# Status Colour Helpers
# ---------------------------------------------------------------------------


def _status_cell_style(_r_idx: int, c_idx: int, val: str):
    """Colour the status column: Complete = green, In progress = yellow."""
    if c_idx == 1 and val == "Complete":
        return (bd.ACCENT6, True)
    if c_idx == 1 and val == "In progress":
        return (bd.ACCENT3, True)
    return None


def _live_cell_style(_r_idx: int, c_idx: int, val: str):
    """Colour the delivered-features status column: Live = green."""
    if c_idx == 2 and val == "Live":
        return (bd.ACCENT6, True)
    return None


# ---------------------------------------------------------------------------
# Layout 20 — 3 Columns + Headers (text only)
# ---------------------------------------------------------------------------


def _layout(prs: Presentation, idx: int, name: str):
    candidate = prs.slide_layouts[idx]
    if candidate.name == name:
        return candidate
    for lay in prs.slide_layouts:
        if lay.name == name:
            return lay
    raise KeyError(f"Layout {name!r} not found in template")


def build_three_column_slide(
    prs: Presentation,
    *,
    title: str,
    headers: Sequence[str],
    columns: Sequence[Sequence[str]],
    note: str,
) -> None:
    """Layout 20 | 3 Columns + Headers."""
    slide = prs.slides.add_slide(_layout(prs, 20, "3 Columns + Headers"))
    phs = bd.placeholders_by_type(slide)
    used: set[int] = set()

    title_ph = phs[PP_PLACEHOLDER.TITLE][0]
    header_phs = phs[PP_PLACEHOLDER.BODY]
    body_phs = phs[PP_PLACEHOLDER.OBJECT]
    assert len(header_phs) == 3 and len(body_phs) == 3, (
        f"Expected 3 headers + 3 bodies on Layout 20, got {len(header_phs)} / {len(body_phs)}"
    )

    bd.set_placeholder_text(title_ph, title, font_size=Pt(27))
    used.add(title_ph.shape_id)

    for header_ph, body_ph, header, bullets in zip(header_phs, body_phs, headers, columns):
        bd.set_placeholder_text(header_ph, header, font_size=Pt(18), alignment=PP_ALIGN.CENTER)
        bd.set_placeholder_bullets(
            body_ph,
            bullets,
            font_size=Pt(15),
            space_after=Pt(14),
            line_spacing=1.15,
        )
        used.update({header_ph.shape_id, body_ph.shape_id})

    bd.prune_unused_placeholders(slide, used)
    bd.set_notes(slide, note)


# ---------------------------------------------------------------------------
# Slide Content Assembly (Slides 1..5)
# ---------------------------------------------------------------------------


def build_presentation(template_path: Path, output_pptx: Path) -> Path:
    """Generate the 5-slide status deck and save it to output_pptx."""
    if not template_path.is_file():
        raise FileNotFoundError(f"PowerPoint template not found: {template_path}")

    prs = Presentation(str(template_path))
    assert len(prs.slide_layouts) == bd.EXPECTED_LAYOUT_COUNT, (
        f"Expected {bd.EXPECTED_LAYOUT_COUNT} layouts in template, found {len(prs.slide_layouts)}"
    )
    bd.strip_all_slides(prs)
    bd.update_master_footer(prs, DECK_LABEL)

    # Slide 1 — Title
    bd.build_title_slide(
        prs,
        kicker="Product Quality Workspace — Status Summary",
        title="Quality Matrix:\nProject Status Summary",
        subtitle="Features delivered · completion status · next steps · Dec 2026",
        note=(
            "Quick status readout: what is live, how complete the project is, "
            "and what comes next."
        ),
    )

    # Slide 2 — Delivered features
    s2 = bd.build_title_only_slide(
        prs,
        title="Delivered: Six Workspaces in Production",
        note=(
            "Each workspace is live in production; the counts are the live totals "
            "as of Dec 24, 2026."
        ),
    )
    bd.build_themed_table(
        s2,
        headers=["Workspace", "Delivered capability", "Status"],
        rows=[
            [
                "Home",
                "Start page with quick search, recent activity, and personal display settings",
                "Live",
            ],
            [
                "Product Info",
                "Create quality tickets, fill the shared checklist, and route through TI → ME review to final submit",
                "Live",
            ],
            [
                "Actionable Items",
                "Maintain the quality action-item catalogue: add, filter, and edit checks by module",
                "Live",
            ],
            [
                "Quality Product Matrix",
                "Record product-by-action decisions, attach evidence, track completion, and export CSV",
                "Live",
            ],
            [
                "Chat",
                "Ask questions about live project data and get answers grounded in current records",
                "Live",
            ],
            [
                "Users & Governance",
                "Approve accounts, assign roles, review activity history, and follow changes with watches",
                "Live",
            ],
            [
                "Auth & Notifications",
                "Role-based access, email alerts on key submissions, and due-date reminders",
                "Live",
            ],
        ],
        col_widths_in=[2.35, 7.25, 2.33],
        left_in=0.70,
        top_in=1.22,
        header_height_in=0.44,
        row_height_in=0.50,
        header_font_pt=11.0,
        body_font_pt=10.5,
        col_alignments=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.CENTER],
        cell_color_fn=_live_cell_style,
        cell_bold_cols=[0],
    )
    bd.add_footer_rules_card(
        s2,
        bullets=[
            "All six workspaces are live at `quality-matrix-vnat.intel.com` with role-based access.",
            "Data stays on the NetApp share (CSV, no database): 257 products · 105 action items · 110 submissions.",
            "Docs & training: 22 topic docs in `docs/` + the 20-slide How-To-Use onboarding deck in `share/`.",
        ],
        top_in=5.36,
        height_in=1.36,
        font_pt=11.5,
    )

    # Slide 3 — Completion status
    s3 = bd.build_title_only_slide(
        prs,
        title="Completion Status: Core Scope Delivered",
        note=(
            "Six of seven areas are complete; the open item is the training and "
            "adoption rollout."
        ),
    )
    bd.build_themed_table(
        s3,
        headers=["Area", "Status", "Evidence / detail"],
        rows=[
            [
                "Core workspaces (6)",
                "Complete",
                "Home, Product Info, Actionable Items, Quality Product Matrix, Chat, Users — live",
            ],
            [
                "Product Info workflow",
                "Complete",
                "TI → ME review → Final, revisions (`Rev of <id>`), field options, due reminders",
            ],
            [
                "Actionable Items data",
                "Complete",
                "105 items: HDMx 57 · STHI 19 · LCBI 18 · HDBI 11 (29 keyed Dec 24)",
            ],
            [
                "Quality Product Matrix",
                "Complete",
                "257 products · 105 actions · decision + evidence capture · CSV export",
            ],
            [
                "Governance & notifications",
                "Complete",
                "Approvals, roles, activity audit, feeds, watches, email alerts + review gate",
            ],
            [
                "Chat assistant (Phase 1)",
                "Complete",
                "Answers follow live data updates; short and module-only questions handled",
            ],
            [
                "Training & adoption",
                "In progress",
                "20-slide onboarding deck ready; rollout sessions ongoing",
            ],
        ],
        col_widths_in=[2.45, 1.35, 8.13],
        left_in=0.70,
        top_in=1.22,
        header_height_in=0.44,
        row_height_in=0.52,
        header_font_pt=11.0,
        body_font_pt=10.5,
        col_alignments=[PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.LEFT],
        cell_color_fn=_status_cell_style,
        cell_bold_cols=[0],
    )
    bd.add_footer_rules_card(
        s3,
        bullets=[
            "**Bottom line:** all core scope is live — the only open item is the training & adoption rollout.",
            "6 of 7 areas complete; core product scope 100% delivered.",
        ],
        top_in=5.46,
        height_in=1.26,
        font_pt=11.5,
    )

    # Slide 4 — Future plan
    build_three_column_slide(
        prs,
        title="Future Plan: What's Next",
        headers=[
            "Now — Excursion Automation",
            "Next — Chat Phases 2–3",
            "Later — Harden & Scale",
        ],
        columns=[
            [
                "**Excursion action data from ILM:** automate the pull instead of manual entry.",
                "**Auto-sync into Actionable Items:** new and updated excursion actions flow in automatically.",
                "**Payoff:** fresher data, fewer entry errors, less manual effort.",
            ],
            [
                "**Phase 2:** deterministic Polars query engine + BM25 retrieval — exact counts, filters, joins.",
                "**Phase 3:** citations with deep links, streaming answers (SSE), conversation memory.",
            ],
            [
                "**Phase 4:** golden evaluation harness (30–50 questions) + prompt-injection guardrails.",
            ],
        ],
        note=(
            "The next step is automating excursion action data from ILM so the action "
            "catalogue stays current without manual entry; the chat roadmap runs "
            "Phase 2 to 4."
        ),
    )

    # Slide 5 — End
    bd.build_end_slide(
        prs,
        note=(
            "Wrap up: Quality Matrix is live and core scope is complete. Next milestones: "
            "excursion action automation from ILM and Chat Phase 2. Invite questions and feedback."
        ),
    )

    output_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_pptx))
    return output_pptx


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def verify_deck(pptx_path: Path) -> dict:
    """Reopen pptx_path and assert the status-deck structural contract."""
    prs = Presentation(str(pptx_path))
    errors: list[str] = []

    slide_count = len(prs.slides)
    if slide_count != EXPECTED_SLIDE_COUNT:
        errors.append(f"Slide count {slide_count} != {EXPECTED_SLIDE_COUNT}")

    w_in = round(prs.slide_width.inches, 3)
    h_in = round(prs.slide_height.inches, 3)
    if abs(w_in - 13.333) > 0.005 or abs(h_in - 7.5) > 0.005:
        errors.append(f"Slide size {w_in}x{h_in} in != 13.333x7.5 in")

    picture_count = 0
    table_cell_count = 0
    notes_present = 0

    for master in prs.slide_masters:
        for sh in master.shapes:
            if sh.has_text_frame and "department or event name" in sh.text_frame.text.lower():
                errors.append(
                    f"Slide master shape {sh.name!r} still contains 'Department or Event Name'"
                )

    for idx, slide in enumerate(prs.slides, start=1):
        note_text = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            note_text = slide.notes_slide.notes_text_frame.text.strip()
        if not note_text:
            errors.append(f"Slide {idx}: missing speaker notes")
        else:
            notes_present += 1
            for phrase in FORBIDDEN_PHRASES:
                if phrase in note_text.lower():
                    errors.append(f"Slide {idx}: forbidden phrase {phrase!r} in notes")

        for sh in bd._iter_all_shapes(slide.shapes):
            if sh.is_placeholder:
                if not bd._is_image_shape(sh):
                    txt = sh.text_frame.text.strip() if sh.has_text_frame else ""
                    if not txt:
                        errors.append(f"Slide {idx}: empty placeholder {sh.name!r}")
                if sh.width < Inches(0.25) or sh.height < Inches(0.25):
                    errors.append(
                        f"Slide {idx}: collapsed placeholder {sh.name!r} "
                        f"({sh.width/914400:.2f}x{sh.height/914400:.2f} in)"
                    )

            if sh.has_text_frame:
                low_txt = sh.text_frame.text.lower()
                for phrase in FORBIDDEN_PHRASES:
                    if phrase in low_txt:
                        errors.append(
                            f"Slide {idx}: forbidden phrase {phrase!r} in shape {sh.name!r}"
                        )

            if sh.has_table:
                if sh.top + sh.height > prs.slide_height:
                    errors.append(
                        f"Slide {idx}: table {sh.name!r} extends past slide bottom "
                        f"({(sh.top + sh.height)/914400:.2f} in)"
                    )
                for r_i, row in enumerate(sh.table.rows):
                    for c_i, cell in enumerate(row.cells):
                        table_cell_count += 1
                        if cell.fill.type != MSO_FILL.SOLID:
                            errors.append(
                                f"Slide {idx}: table cell ({r_i},{c_i}) missing solid fill"
                            )
                        for phrase in FORBIDDEN_PHRASES:
                            if phrase in cell.text_frame.text.lower():
                                errors.append(
                                    f"Slide {idx}: forbidden phrase {phrase!r} "
                                    f"in table cell ({r_i},{c_i})"
                                )
                        for p in cell.text_frame.paragraphs:
                            for run in p.runs:
                                if run.text and run.font.name != bd.BODY_FONT_NAME:
                                    errors.append(
                                        f"Slide {idx}: table cell ({r_i},{c_i}) font "
                                        f"{run.font.name!r} != {bd.BODY_FONT_NAME!r}"
                                    )

            if bd._is_image_shape(sh):
                picture_count += 1

    if picture_count != EXPECTED_PICTURE_COUNT:
        errors.append(f"Picture count {picture_count} != expected {EXPECTED_PICTURE_COUNT}")

    summary = {
        "slides": slide_count,
        "width_in": w_in,
        "height_in": h_in,
        "pictures": picture_count,
        "table_cells": table_cell_count,
        "notes_present": notes_present,
        "errors": errors,
    }
    if errors:
        raise AssertionError("Deck verification failed:\n  - " + "\n  - ".join(errors))
    return summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build the Quality Matrix project-status summary deck."
    )
    parser.add_argument(
        "--template",
        type=Path,
        default=DEFAULT_TEMPLATE,
        help="Path to Intel dark PowerPoint template (.pptx).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PPTX,
        help="Output .pptx file path.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    out_pptx = build_presentation(args.template, args.output)
    summary = verify_deck(out_pptx)
    print(f"Generated: {out_pptx}")
    print(
        "Verified:  "
        f"{summary['slides']} slides | "
        f"{summary['width_in']}x{summary['height_in']} in | "
        f"{summary['table_cells']} styled table cells | "
        f"{summary['notes_present']}/{summary['slides']} speaker notes | "
        "0 errors"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
