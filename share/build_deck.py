"""Deterministic builder for the Quality Matrix "How to Use the New System" deck.

Usage:
    python share/build_deck.py
    python share/build_deck.py --template "C:/path/to/brand-ppt-template-dark.pptx"
    python share/build_deck.py --package-zip

Requirements:
    - Python 3.10+
    - python-pptx 1.0.2 (with Pillow & lxml)
"""

from __future__ import annotations

import argparse
import re
import zipfile
from pathlib import Path
from typing import Iterable, Sequence

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_FILL
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt


# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEMPLATE = Path(
    r"C:\Users\anhminhp\OneDrive - Intel Corporation\Documents\Intel"
    r"\Custom Office Templates\brand-ppt-template-dark.pptx"
)
DEFAULT_SCREENSHOTS_DIR = REPO_ROOT / "docs" / "screenshots"
DEFAULT_OUTPUT_PPTX = REPO_ROOT / "share" / "Quality-Matrix-How-To-Use.pptx"
DEFAULT_OUTPUT_ZIP = REPO_ROOT / "share" / "quality-matrix-how-to-use-package.zip"
DEFAULT_README = REPO_ROOT / "share" / "README.md"

EXPECTED_LAYOUT_COUNT = 45
EXPECTED_SLIDE_COUNT = 20
EXPECTED_PICTURE_COUNT = 18  # 8 Layout-31 slides + 5 Layout-19 dual-screenshot slides

LAYOUT_SPECS = {
    "title": (0, "Title Slide 1"),
    "two_col": (19, "2 Columns + Headers"),
    "title_only": (27, "Title Only"),
    "content_photo": (31, "Title, Sub, Content + Photo"),
    "end": (44, "End Slide"),
}

# Intel Dark Brand Theme Palette
DK1 = RGBColor(0x00, 0x00, 0x00)
LT1 = RGBColor(0xFF, 0xFF, 0xFF)
DK2 = RGBColor(0x00, 0x4A, 0x86)
LT2 = RGBColor(0xE9, 0xE9, 0xE9)
ACCENT1 = RGBColor(0x00, 0x68, 0xB5)
ACCENT2 = RGBColor(0x00, 0xC7, 0xFD)
ACCENT3 = RGBColor(0xFE, 0xC9, 0x1B)
ACCENT6 = RGBColor(0x8B, 0xAE, 0x46)
ICE_CYAN = RGBColor(0xB4, 0xF0, 0xFF)
MUTED_TEXT = RGBColor(0xA6, 0xBF, 0xD6)
ROW_A = RGBColor(0x07, 0x1D, 0x36)
ROW_B = RGBColor(0x0D, 0x2B, 0x4D)
BORDER_RGB = RGBColor(0x1E, 0x4E, 0x79)
BORDER_HEX = "1E4E79"
HEADER_BORDER_HEX = "0093E9"

BODY_FONT_NAME = "IntelOne Text"

# Regex for inline **bold** and `code` spans
_TOKEN_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


# ---------------------------------------------------------------------------
# Template & Placeholder Helpers
# ---------------------------------------------------------------------------


def strip_all_slides(prs: Presentation) -> None:
    """Remove all sample slides cleanly while dropping their package rels."""
    sld_id_lst = prs.slides._sldIdLst
    for sld_id in list(sld_id_lst):
        r_id = sld_id.get(qn("r:id"))
        prs.part.drop_rel(r_id)
        sld_id_lst.remove(sld_id)
    assert len(prs.slides) == 0, f"Expected 0 slides after strip, got {len(prs.slides)}"


def get_layout(prs: Presentation, key: str):
    """Resolve a template layout by name and verify its expected index."""
    expected_idx, expected_name = LAYOUT_SPECS[key]
    if 0 <= expected_idx < len(prs.slide_layouts):
        candidate = prs.slide_layouts[expected_idx]
        if candidate.name == expected_name:
            return candidate
    for lay in prs.slide_layouts:
        if lay.name == expected_name:
            return lay
    raise KeyError(
        f"Layout {expected_name!r} (expected idx {expected_idx}) not found in template."
    )


def placeholders_by_type(slide) -> dict[PP_PLACEHOLDER, list]:
    """Group slide placeholders by placeholder_format.type, sorted by (top, left)."""
    grouped: dict[PP_PLACEHOLDER, list] = {}
    for ph in slide.placeholders:
        p_type = ph.placeholder_format.type
        grouped.setdefault(p_type, []).append(ph)
    for p_type, items in grouped.items():
        items.sort(key=lambda s: (round(s.top.inches, 2), round(s.left.inches, 2)))
    return grouped


def remove_shape(shape) -> None:
    """Remove a shape/placeholder XML element from the slide shape tree."""
    el = shape._element
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def prune_unused_placeholders(slide, used_shape_ids: set[int]) -> None:
    """Remove any placeholder left unused so no prompt boxes render."""
    for ph in list(slide.placeholders):
        if ph.shape_id not in used_shape_ids:
            remove_shape(ph)


def set_shape_bounds(
    shape,
    *,
    left=None,
    top=None,
    width=None,
    height=None,
) -> None:
    """Safely update placeholder geometry without zeroing layout-inherited xfrm fields.

    In python-pptx, writing only `.top`/`.height` on a placeholder that inherits its
    `<a:xfrm>` from the slide layout creates a new `<a:xfrm>` with `x=0, cx=0`.
    Reading all four coordinates first and writing them back avoids collapse.
    """
    orig_left = shape.left
    orig_top = shape.top
    orig_width = shape.width
    orig_height = shape.height
    shape.left = orig_left if left is None else left
    shape.top = orig_top if top is None else top
    shape.width = orig_width if width is None else width
    shape.height = orig_height if height is None else height


def update_master_footer(prs: Presentation, label: str) -> None:
    """Replace the template's placeholder 'Department or Event Name' footer text."""
    for master in prs.slide_masters:
        for sh in master.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip() == "Department or Event Name":
                for p in sh.text_frame.paragraphs:
                    if p.runs:
                        p.runs[0].text = label
                        for extra in p.runs[1:]:
                            extra.text = ""
                    else:
                        p.text = label


def set_notes(slide, text: str) -> None:
    """Assign speaker notes cleanly, overwriting any master boilerplate."""
    notes_slide = slide.notes_slide
    notes_slide.notes_text_frame.text = text.strip()


# ---------------------------------------------------------------------------
# Rich Text Helpers
# ---------------------------------------------------------------------------


def add_rich_runs(
    paragraph,
    text: str,
    *,
    font_size=None,
    font_name: str | None = None,
    base_color: RGBColor | None = None,
    bold_color: RGBColor | None = None,
    lead_bold_color: RGBColor | None = None,
    code_color: RGBColor | None = ICE_CYAN,
    base_bold: bool = False,
) -> None:
    """Populate a paragraph with formatted runs parsed from **bold** and `code`."""
    parts = _TOKEN_RE.split(text)
    lead_candidate = True
    for part in parts:
        if not part:
            continue
        is_bold = base_bold
        color = base_color
        content = part

        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            content = part[2:-2]
            is_bold = True
            if lead_candidate and lead_bold_color is not None and content.endswith(":"):
                color = lead_bold_color
            elif bold_color is not None:
                color = bold_color
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            content = part[1:-1]
            if code_color is not None:
                color = code_color

        lead_candidate = False
        run = paragraph.add_run()
        run.text = content
        if font_name is not None:
            run.font.name = font_name
        if font_size is not None:
            run.font.size = font_size
        if is_bold:
            run.font.bold = True
        if color is not None:
            run.font.color.rgb = color


def set_placeholder_text(
    ph,
    text: str,
    *,
    font_size=None,
    color: RGBColor | None = None,
    bold: bool = False,
    alignment=None,
) -> None:
    """Set single-paragraph text on a placeholder without overriding theme font.name."""
    tf = ph.text_frame
    tf.clear()
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.level = 0
    if alignment is not None:
        p.alignment = alignment
    run = p.add_run()
    run.text = text
    if font_size is not None:
        run.font.size = font_size
    if bold:
        run.font.bold = True
    if color is not None:
        run.font.color.rgb = color


def set_placeholder_bullets(
    ph,
    bullets: Sequence[str],
    *,
    font_size=Pt(15),
    space_after=Pt(8),
    space_before=Pt(0),
    line_spacing: float = 1.12,
    lead_bold_color: RGBColor = ACCENT2,
    bold_color: RGBColor = LT1,
    code_color: RGBColor = ICE_CYAN,
    base_color: RGBColor | None = None,
) -> None:
    """Populate a bulleted placeholder cleanly (no leading empty bullet, theme font intact)."""
    tf = ph.text_frame
    tf.clear()
    tf.word_wrap = True
    for idx, item in enumerate(bullets):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.level = 0
        p.space_before = space_before
        p.space_after = space_after if idx < len(bullets) - 1 else Pt(0)
        p.line_spacing = line_spacing
        add_rich_runs(
            p,
            item,
            font_size=font_size,
            font_name=None,  # Preserve inherited IntelOne Text theme font
            base_color=base_color,
            bold_color=bold_color,
            lead_bold_color=lead_bold_color,
            code_color=code_color,
        )


# ---------------------------------------------------------------------------
# Image Helpers (Zero Crop + Letterbox Fit)
# ---------------------------------------------------------------------------


def _apply_screenshot_border(pic) -> None:
    """Add a subtle dark-theme frame around screenshots for visual crispness."""
    pic.line.color.rgb = BORDER_RGB
    pic.line.width = Pt(1.0)


def _compute_letterbox(
    img_w: int,
    img_h: int,
    box_left: int,
    box_top: int,
    box_w: int,
    box_h: int,
) -> tuple[int, int, int, int]:
    """Return centered (left, top, width, height) in EMUs preserving aspect ratio."""
    scale = min(box_w / img_w, box_h / img_h)
    new_w = int(round(img_w * scale))
    new_h = int(round(img_h * scale))
    new_left = int(round(box_left + (box_w - new_w) / 2))
    new_top = int(round(box_top + (box_h - new_h) / 2))
    return new_left, new_top, new_w, new_h


def insert_placeholder_picture_fit(
    pic_ph,
    img_path: Path,
    *,
    pad_x=Inches(0.06),
    pad_y=Inches(0.06),
):
    """Insert image into a PicturePlaceholder, clear crops, and letterbox-fit inside bounds."""
    ph_left = int(pic_ph.left)
    ph_top = int(pic_ph.top)
    ph_w = int(pic_ph.width)
    ph_h = int(pic_ph.height)

    pic = pic_ph.insert_picture(str(img_path))
    pic.crop_left = 0.0
    pic.crop_right = 0.0
    pic.crop_top = 0.0
    pic.crop_bottom = 0.0

    # Also strip any residual a:srcRect attributes so crops are strictly 0
    blip_fill = pic._element.find(qn("p:blipFill"))
    if blip_fill is not None:
        src_rect = blip_fill.find(qn("a:srcRect"))
        if src_rect is not None:
            blip_fill.remove(src_rect)

    img_w, img_h = pic.image.size
    inner_left = ph_left + int(pad_x)
    inner_top = ph_top + int(pad_y)
    inner_w = max(1, ph_w - 2 * int(pad_x))
    inner_h = max(1, ph_h - 2 * int(pad_y))

    left, top, width, height = _compute_letterbox(
        img_w, img_h, inner_left, inner_top, inner_w, inner_h
    )
    pic.left = left
    pic.top = top
    pic.width = width
    pic.height = height
    _apply_screenshot_border(pic)
    return pic


def add_picture_fit(
    slide,
    img_path: Path,
    *,
    box_left,
    box_top,
    max_w,
    max_h,
    pad_x=Inches(0.04),
    pad_y=Inches(0.04),
):
    """Add a picture shape letterbox-fitted inside the given bounding box with zero crop."""
    pic = slide.shapes.add_picture(str(img_path), box_left, box_top)
    pic.crop_left = 0.0
    pic.crop_right = 0.0
    pic.crop_top = 0.0
    pic.crop_bottom = 0.0

    img_w, img_h = pic.image.size
    inner_left = int(box_left) + int(pad_x)
    inner_top = int(box_top) + int(pad_y)
    inner_w = max(1, int(max_w) - 2 * int(pad_x))
    inner_h = max(1, int(max_h) - 2 * int(pad_y))

    left, top, width, height = _compute_letterbox(
        img_w, img_h, inner_left, inner_top, inner_w, inner_h
    )
    pic.left = left
    pic.top = top
    pic.width = width
    pic.height = height
    _apply_screenshot_border(pic)
    return pic


# ---------------------------------------------------------------------------
# Dark-Theme Table & Callout Helpers
# ---------------------------------------------------------------------------


def _set_cell_borders(cell, color_hex: str = BORDER_HEX, width_pt: float = 0.75) -> None:
    """Apply explicit thin dark-theme borders on all 4 sides of a table cell."""
    tc_pr = cell._tc.get_or_add_tcPr()
    width_emu = str(int(round(width_pt * 12700)))
    for tag in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        existing = tc_pr.find(qn(tag))
        if existing is not None:
            tc_pr.remove(existing)
        ln = etree.SubElement(
            tc_pr,
            qn(tag),
            {"w": width_emu, "cap": "flat", "cmpd": "sng", "algn": "ctr"},
        )
        solid_fill = etree.SubElement(ln, qn("a:solidFill"))
        etree.SubElement(solid_fill, qn("a:srgbClr"), {"val": color_hex})
        etree.SubElement(ln, qn("a:prstDash"), {"val": "solid"})


def _style_table_cell(
    cell,
    text: str,
    *,
    fill_rgb: RGBColor,
    font_size,
    text_rgb: RGBColor = LT1,
    bold: bool = False,
    bold_color: RGBColor = LT1,
    code_color: RGBColor = ICE_CYAN,
    alignment=PP_ALIGN.LEFT,
    border_hex: str = BORDER_HEX,
    pad_lr=Inches(0.08),
    pad_tb=Inches(0.04),
) -> None:
    """Explicitly set fill, borders, margins, anchor, and IntelOne Text runs on a cell."""
    cell.fill.solid()
    cell.fill.fore_color.rgb = fill_rgb
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    cell.margin_left = pad_lr
    cell.margin_right = pad_lr
    cell.margin_top = pad_tb
    cell.margin_bottom = pad_tb
    _set_cell_borders(cell, color_hex=border_hex)

    tf = cell.text_frame
    tf.clear()
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = alignment
    p.space_before = Pt(0)
    p.space_after = Pt(0)
    p.line_spacing = 1.08

    if text:
        add_rich_runs(
            p,
            text,
            font_size=font_size,
            font_name=BODY_FONT_NAME,
            base_color=text_rgb,
            bold_color=bold_color,
            lead_bold_color=bold_color,
            code_color=code_color,
            base_bold=bold,
        )
    else:
        # Ensure even intentionally blank cells carry IntelOne Text defaults
        run = p.add_run()
        run.text = ""
        run.font.name = BODY_FONT_NAME
        run.font.size = font_size
        run.font.color.rgb = text_rgb


def _strip_default_table_style(table) -> None:
    """Disable PowerPoint's light-theme default table style so explicit fills govern."""
    table.first_row = False
    table.last_row = False
    table.first_col = False
    table.last_col = False
    table.horz_banding = False
    table.vert_banding = False
    tbl_pr = table._tbl.tblPr
    style_id = tbl_pr.find(qn("a:tableStyleId"))
    if style_id is not None:
        tbl_pr.remove(style_id)


def build_themed_table(
    slide,
    *,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    col_widths_in: Sequence[float],
    left_in: float = 0.70,
    top_in: float = 1.28,
    header_height_in: float = 0.44,
    row_height_in: float = 0.50,
    header_font_pt: float = 11.5,
    body_font_pt: float = 10.5,
    col_alignments: Sequence | None = None,
    cell_color_fn=None,
    cell_bold_cols: Iterable[int] = (),
):
    """Create and fully style a dark-theme table on a Title Only slide."""
    n_rows = 1 + len(rows)
    n_cols = len(headers)
    total_w = sum(col_widths_in)
    total_h = header_height_in + len(rows) * row_height_in

    table_shape = slide.shapes.add_table(
        n_rows,
        n_cols,
        Inches(left_in),
        Inches(top_in),
        Inches(total_w),
        Inches(total_h),
    )
    table = table_shape.table
    _strip_default_table_style(table)

    for c_idx, w_in in enumerate(col_widths_in):
        table.columns[c_idx].width = Inches(w_in)

    table.rows[0].height = Inches(header_height_in)
    for c_idx, h_text in enumerate(headers):
        align = col_alignments[c_idx] if col_alignments else PP_ALIGN.LEFT
        _style_table_cell(
            table.cell(0, c_idx),
            h_text,
            fill_rgb=ACCENT1,
            font_size=Pt(header_font_pt),
            text_rgb=LT1,
            bold=True,
            bold_color=LT1,
            alignment=align,
            border_hex=HEADER_BORDER_HEX,
            pad_tb=Inches(0.05),
        )

    bold_col_set = set(cell_bold_cols)
    for r_idx, row_vals in enumerate(rows):
        table.rows[r_idx + 1].height = Inches(row_height_in)
        row_fill = ROW_A if r_idx % 2 == 0 else ROW_B
        for c_idx, val in enumerate(row_vals):
            align = col_alignments[c_idx] if col_alignments else PP_ALIGN.LEFT
            txt_color = LT1 if c_idx in bold_col_set else LT2
            is_bold = c_idx in bold_col_set
            if cell_color_fn is not None:
                override = cell_color_fn(r_idx, c_idx, val)
                if override is not None:
                    txt_color, is_bold = override
            _style_table_cell(
                table.cell(r_idx + 1, c_idx),
                val,
                fill_rgb=row_fill,
                font_size=Pt(body_font_pt),
                text_rgb=txt_color,
                bold=is_bold,
                bold_color=ACCENT2 if c_idx in bold_col_set else LT1,
                code_color=ACCENT3 if c_idx == 0 else ICE_CYAN,
                alignment=align,
                border_hex=BORDER_HEX,
                pad_tb=Inches(0.035),
            )
    return table_shape


def add_footer_rules_card(
    slide,
    bullets: Sequence[str],
    *,
    left_in: float = 0.70,
    top_in: float = 5.45,
    width_in: float = 11.93,
    height_in: float = 1.40,
    font_pt: float = 11.5,
) -> None:
    """Add a styled Intel-dark footer rules strip textbox with explicit IntelOne Text font."""
    tb = slide.shapes.add_textbox(
        Inches(left_in), Inches(top_in), Inches(width_in), Inches(height_in)
    )
    tb.fill.solid()
    tb.fill.fore_color.rgb = ROW_A
    tb.line.color.rgb = BORDER_RGB
    tb.line.width = Pt(1.0)

    tf = tb.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = Inches(0.16)
    tf.margin_right = Inches(0.16)
    tf.margin_top = Inches(0.08)
    tf.margin_bottom = Inches(0.08)

    for idx, item in enumerate(bullets):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_before = Pt(0)
        p.space_after = Pt(4) if idx < len(bullets) - 1 else Pt(0)
        p.line_spacing = 1.12

        bullet_run = p.add_run()
        bullet_run.text = "•  "
        bullet_run.font.name = BODY_FONT_NAME
        bullet_run.font.size = Pt(font_pt)
        bullet_run.font.bold = True
        bullet_run.font.color.rgb = ACCENT2

        add_rich_runs(
            p,
            item,
            font_size=Pt(font_pt),
            font_name=BODY_FONT_NAME,
            base_color=LT2,
            bold_color=LT1,
            lead_bold_color=ACCENT2,
            code_color=ACCENT3,
        )


# ---------------------------------------------------------------------------
# Slide Builders (by Layout)
# ---------------------------------------------------------------------------


def build_title_slide(
    prs: Presentation,
    *,
    kicker: str,
    title: str,
    subtitle: str,
    note: str,
) -> None:
    """Layout 0 | Title Slide 1."""
    slide = prs.slides.add_slide(get_layout(prs, "title"))
    phs = placeholders_by_type(slide)
    used: set[int] = set()

    kicker_ph = phs[PP_PLACEHOLDER.BODY][0]
    title_ph = phs[PP_PLACEHOLDER.CENTER_TITLE][0]
    sub_ph = phs[PP_PLACEHOLDER.SUBTITLE][0]

    set_placeholder_text(kicker_ph, kicker)
    set_placeholder_text(title_ph, title, font_size=Pt(52))
    set_placeholder_text(sub_ph, subtitle)

    used.update({kicker_ph.shape_id, title_ph.shape_id, sub_ph.shape_id})
    prune_unused_placeholders(slide, used)
    set_notes(slide, note)


def build_content_photo_slide(
    prs: Presentation,
    *,
    title: str,
    subtitle: str,
    bullets: Sequence[str],
    screenshot: Path,
    note: str,
) -> None:
    """Layout 31 | Title, Sub, Content + Photo."""
    slide = prs.slides.add_slide(get_layout(prs, "content_photo"))
    phs = placeholders_by_type(slide)
    used: set[int] = set()

    title_ph = phs[PP_PLACEHOLDER.TITLE][0]
    sub_ph = phs[PP_PLACEHOLDER.BODY][0]
    body_ph = phs[PP_PLACEHOLDER.OBJECT][0]
    pic_ph = phs[PP_PLACEHOLDER.PICTURE][0]

    # Harmonize left-column vertical rhythm so 2-line titles and subtitles never overlap
    col_left = Inches(0.70)
    col_w = Inches(5.40)

    # Let the screenshot own the full right side so it stays readable from the back of a room
    set_shape_bounds(
        pic_ph,
        left=Inches(6.26),
        top=Inches(0.42),
        width=Inches(6.58),
        height=Inches(6.48),
    )

    set_shape_bounds(title_ph, left=col_left, top=Inches(0.34), width=col_w, height=Inches(0.84))
    title_pt = Pt(22) if len(title) > 40 else Pt(24)
    set_placeholder_text(title_ph, title, font_size=title_pt)

    set_shape_bounds(sub_ph, left=col_left, top=Inches(1.22), width=col_w, height=Inches(0.46))
    sub_pt = Pt(12.5) if len(subtitle) > 58 else Pt(14)
    set_placeholder_text(sub_ph, subtitle, font_size=sub_pt)

    set_shape_bounds(body_ph, left=col_left, top=Inches(1.80), width=col_w, height=Inches(5.00))
    body_pt = Pt(13.5) if len(bullets) >= 6 else Pt(14.5)
    body_space = Pt(7) if len(bullets) >= 6 else Pt(10)
    set_placeholder_bullets(
        body_ph,
        bullets,
        font_size=body_pt,
        space_after=body_space,
    )

    pic = insert_placeholder_picture_fit(pic_ph, screenshot)

    used.update({title_ph.shape_id, sub_ph.shape_id, body_ph.shape_id, pic.shape_id})
    prune_unused_placeholders(slide, used)
    set_notes(slide, note)


def build_two_column_slide(
    prs: Presentation,
    *,
    title: str,
    col_a_header: str,
    col_a_bullets: Sequence[str],
    col_b_header: str,
    col_b_bullets: Sequence[str],
    note: str,
    col_a_screenshot: Path | None = None,
    col_b_screenshot: Path | None = None,
) -> None:
    """Layout 19 | 2 Columns + Headers (with optional dual bottom screenshots)."""
    slide = prs.slides.add_slide(get_layout(prs, "two_col"))
    phs = placeholders_by_type(slide)
    used: set[int] = set()

    title_ph = phs[PP_PLACEHOLDER.TITLE][0]
    headers = phs[PP_PLACEHOLDER.BODY]
    bodies = phs[PP_PLACEHOLDER.OBJECT]
    assert len(headers) == 2 and len(bodies) == 2, (
        f"Expected 2 headers + 2 bodies on Layout 19, got {len(headers)} / {len(bodies)}"
    )

    header_a, header_b = headers[0], headers[1]
    body_a, body_b = bodies[0], bodies[1]

    title_pt = Pt(25) if len(title) > 52 else Pt(27)
    set_placeholder_text(title_ph, title, font_size=title_pt)

    # Keep Layout 19's inherited cyan fill + dark centered header text
    set_placeholder_text(header_a, col_a_header, font_size=Pt(19), alignment=PP_ALIGN.CENTER)
    set_placeholder_text(header_b, col_b_header, font_size=Pt(19), alignment=PP_ALIGN.CENTER)

    has_shots = col_a_screenshot is not None or col_b_screenshot is not None
    if has_shots:
        # Preserve layout-inherited left/width while compacting header + body above dual shots;
        # the text block yields height so the screenshots read larger from the audience.
        set_shape_bounds(header_a, top=Inches(1.22), height=Inches(0.56))
        set_shape_bounds(header_b, top=Inches(1.22), height=Inches(0.56))

        body_top = Inches(1.78)
        body_h = Inches(1.80)
        set_shape_bounds(body_a, top=body_top, height=body_h)
        set_shape_bounds(body_b, top=body_top, height=body_h)

        set_placeholder_bullets(
            body_a,
            col_a_bullets,
            font_size=Pt(13),
            space_after=Pt(4),
            line_spacing=1.06,
        )
        set_placeholder_bullets(
            body_b,
            col_b_bullets,
            font_size=Pt(13),
            space_after=Pt(4),
            line_spacing=1.06,
        )

        shot_top = Inches(3.64)
        shot_h = Inches(3.26)
        if col_a_screenshot is not None:
            add_picture_fit(
                slide,
                col_a_screenshot,
                box_left=body_a.left,
                box_top=shot_top,
                max_w=body_a.width,
                max_h=shot_h,
            )
        if col_b_screenshot is not None:
            add_picture_fit(
                slide,
                col_b_screenshot,
                box_left=body_b.left,
                box_top=shot_top,
                max_w=body_b.width,
                max_h=shot_h,
            )
    else:
        # Text-only two-column slide (Slide 16): preserve spacious full column height
        set_placeholder_bullets(
            body_a,
            col_a_bullets,
            font_size=Pt(16),
            space_after=Pt(14),
            line_spacing=1.18,
        )
        set_placeholder_bullets(
            body_b,
            col_b_bullets,
            font_size=Pt(16),
            space_after=Pt(14),
            line_spacing=1.18,
        )

    used.update(
        {
            title_ph.shape_id,
            header_a.shape_id,
            header_b.shape_id,
            body_a.shape_id,
            body_b.shape_id,
        }
    )
    prune_unused_placeholders(slide, used)
    set_notes(slide, note)


def build_title_only_slide(prs: Presentation, *, title: str, note: str):
    """Layout 27 | Title Only — returns slide for adding tables/callouts."""
    slide = prs.slides.add_slide(get_layout(prs, "title_only"))
    phs = placeholders_by_type(slide)
    used: set[int] = set()

    title_ph = phs[PP_PLACEHOLDER.TITLE][0]
    set_placeholder_text(title_ph, title, font_size=Pt(27))
    used.add(title_ph.shape_id)
    prune_unused_placeholders(slide, used)
    set_notes(slide, note)
    return slide


def build_end_slide(prs: Presentation, *, note: str) -> None:
    """Layout 44 | End Slide — untouched Intel brand graphic, speaker notes only."""
    slide = prs.slides.add_slide(get_layout(prs, "end"))
    set_notes(slide, note)


# ---------------------------------------------------------------------------
# Slide Content Assembly (Slides 1..20)
# ---------------------------------------------------------------------------


def _require_screenshots(ss_dir: Path, names: Iterable[str]) -> dict[str, Path]:
    """Validate that every referenced screenshot exists before building."""
    resolved: dict[str, Path] = {}
    missing: list[str] = []
    for name in names:
        p = ss_dir / name
        if not p.is_file():
            missing.append(str(p))
        else:
            resolved[name] = p
    if missing:
        raise FileNotFoundError(
            "Missing required screenshot(s):\n  " + "\n  ".join(missing)
        )
    return resolved


def _role_matrix_cell_style(_r_idx: int, c_idx: int, val: str):
    """Highlight capability matrix answers for fast visual scanning."""
    if c_idx == 0:
        return (LT1, False)
    if val in ("Yes", "Yes / Yes"):
        return (ACCENT6, True)
    if "PdO owner" in val:
        return (ACCENT3, True)
    if val in ("No", "No / No"):
        return (MUTED_TEXT, False)
    if "Yes" in val:
        return (ICE_CYAN, True)
    return (LT2, False)


def build_presentation(
    template_path: Path,
    screenshots_dir: Path,
    output_pptx: Path,
) -> Path:
    """Generate the complete 20-slide presentation and save it to output_pptx."""
    if not template_path.is_file():
        raise FileNotFoundError(f"PowerPoint template not found: {template_path}")

    required_images = [
        "01-login-page.png",
        "02-request-account-form.png",
        "03-home-overview.png",
        "04-navigation-sidebar.png",
        "06-product-info-review-submissions.png",
        "08-product-info-new-ticket.png",
        "10-product-info-ticket-me-view.png",
        "11-product-info-readonly-me.png",
        "12-product-info-field-options.png",
        "13-product-info-matrix-grid.png",
        "17-actionable-items-active-filters.png",
        "18-actionable-items-add-form.png",
        "20-quality-matrix-overview.png",
        "21-quality-matrix-cell-editor.png",
        "24-chat-overview.png",
        "26-admin-users-active.png",
        "27-appearance-settings.png",
        "29-actionable-items-admin-actions.png",
    ]
    ss = _require_screenshots(screenshots_dir, required_images)

    prs = Presentation(str(template_path))
    assert len(prs.slide_layouts) == EXPECTED_LAYOUT_COUNT, (
        f"Expected {EXPECTED_LAYOUT_COUNT} layouts in template, found {len(prs.slide_layouts)}"
    )
    strip_all_slides(prs)
    update_master_footer(prs, "Quality Matrix — Onboarding Guide")

    # Slide 1 — Title Slide
    build_title_slide(
        prs,
        kicker="Product Quality Workspace — Onboarding Guide",
        title="Quality Matrix:\nHow to Use the New System",
        subtitle="Practical workflows for TI, ME, Quality Rep, Admin, and Viewers",
        note=(
            "Introduce Quality Matrix as the single web workspace replacing scattered "
            "spreadsheets. This refreshed guide covers 2026 workflows: TI/Admin final "
            "revisions, QS timeline due reminders, and SOPMOD Phase 3."
        ),
    )

    # Slide 2 — One Workspace for Product Quality
    build_content_photo_slide(
        prs,
        title="One Workspace for Product Quality",
        subtitle="Four connected workspaces plus admin governance",
        bullets=[
            "**Product Info:** capture metadata, timeline, and module answers once.",
            "**Actionable Items:** maintain quality checks and product applicability rules.",
            "**Quality Product Matrix:** record product-by-action decisions and No Go evidence.",
            "**Chat (SOPMOD):** read-only Q&A with citations across live data and XRB.",
            "**Users (Admin):** approve accounts, assign roles, audit history, and manage watches.",
        ],
        screenshot=ss["03-home-overview.png"],
        note=(
            "Walk through how data flows from Product Info and Actionable Items into "
            "Quality Product Matrix decisions and SOPMOD retrieval. Non-admins see "
            "\"4 workspaces ready\" on Home; Admins also see the Users workspace."
        ),
    )

    # Slide 3 — Roles, Scope, and Edit Rules
    s3 = build_title_only_slide(
        prs,
        title="Roles, Scope, and Edit Rules",
        note=(
            "Emphasize that ME and Quality Rep permissions are driven by exact email "
            "match on each module's PdO owner (email) cell."
        ),
    )
    build_themed_table(
        s3,
        headers=["Capability", "Admin", "TI", "Quality Rep", "ME", "Viewer / Guest"],
        rows=[
            ["Browse Home, Quality Product Matrix, Export CSV, Chat", "Yes", "Yes", "Yes", "Yes", "Yes"],
            [
                "Product Info: create, edit TI, Submit TI / Final",
                "Yes",
                "Yes",
                "No",
                "No",
                "No",
            ],
            [
                "Product Info: edit ME cells & Mark review done",
                "Yes",
                "No",
                "PdO owner only",
                "PdO owner only",
                "No",
            ],
            [
                "Product Info: Field options / Revise Final",
                "Yes / Yes",
                "Yes / Yes",
                "No / No",
                "No / No",
                "No / No",
            ],
            [
                "Actionable Items: add & edit / delete",
                "Yes / Yes",
                "Yes / No",
                "Yes / No",
                "No / No",
                "No / No",
            ],
            [
                "Quality Product Matrix: edit decisions",
                "Yes",
                "Yes",
                "PdO owner only",
                "PdO owner only",
                "No",
            ],
        ],
        col_widths_in=[4.58, 1.15, 1.15, 1.75, 1.75, 1.55],
        left_in=0.70,
        top_in=1.22,
        header_height_in=0.46,
        row_height_in=0.58,
        header_font_pt=11.0,
        body_font_pt=10.5,
        col_alignments=[
            PP_ALIGN.LEFT,
            PP_ALIGN.CENTER,
            PP_ALIGN.CENTER,
            PP_ALIGN.CENTER,
            PP_ALIGN.CENTER,
            PP_ALIGN.CENTER,
        ],
        cell_color_fn=_role_matrix_cell_style,
    )
    add_footer_rules_card(
        s3,
        bullets=[
            "ME and Quality Rep edit only where email matches `PdO owner (email)`.",
            "Every mutation requires an active, admin-approved account; pending accounts cannot edit.",
            "Finals are immutable: TI and Admin revise (`Rev of <id>`); Admin only deletes.",
            "Missing edit buttons mean your current role or email lacks scope.",
        ],
        top_in=5.32,
        height_in=1.52,
        font_pt=11.5,
    )

    # Slide 4 — Getting Started: Sign In, Sign Up, or Browse as Guest
    build_two_column_slide(
        prs,
        title="Getting Started: Sign In, Sign Up, or Browse as Guest",
        col_a_header="Sign In, SSO, or Guest",
        col_a_bullets=[
            "Sign in with credentials, or **Microsoft SSO** when enabled by IT.",
            "Use **Continue as Guest (view only)** for read-only browsing.",
            "Desktop `≥ 1280×720` recommended; guests see **Log in to edit**.",
        ],
        col_a_screenshot=ss["01-login-page.png"],
        col_b_header="Request an Account",
        col_b_bullets=[
            "Click **Need access? Request an account** (scroll inside card if needed).",
            "**Work email is required** for all requests (links `PdO owner` for ME/QRep).",
            "Pending accounts sign in read-only until Admin approves a role.",
        ],
        col_b_screenshot=ss["02-request-account-form.png"],
        note=(
            "The Microsoft SSO button appears only when Entra ID is enabled; first-time "
            "SSO creates a pending request. Auth pages keep the dark space/wood theme."
        ),
    )

    # Slide 5 — Navigation, Quick Search, and Personal Settings
    build_two_column_slide(
        prs,
        title="Navigation, Quick Search, and Personal Settings",
        col_a_header="Sidebar & Home Search",
        col_a_bullets=[
            "Sidebar opens **Home**, **Product Info**, **Actionable Items**, **Quality Product Matrix**, **Chat**.",
            "**Users** appears in the sidebar for Admins only.",
            "On **Home**, press `/` to search workspaces and `Enter` to launch.",
        ],
        col_a_screenshot=ss["04-navigation-sidebar.png"],
        col_b_header="Appearance & Password",
        col_b_bullets=[
            "Bottom-left user menu opens **Appearance**, **Change password**, **Log out**.",
            "Pick **Midnight**, **Intel Light**, **Intel Dark**, **Text size**, **Table rows**.",
            "Preferences persist per browser; password updates apply immediately.",
        ],
        col_b_screenshot=ss["27-appearance-settings.png"],
        note=(
            "Point out `/` quick-launch on Home. Guide screenshots use Intel Light "
            "(`qm:theme = intel-light`); preferences are saved in browser storage."
        ),
    )

    # Slide 6 — Product Info: Starting a Ticket
    build_content_photo_slide(
        prs,
        title="Product Info: Starting a Ticket",
        subtitle="Tabs: Matrix Submission, Review Submissions, and Field options (TI/Admin)",
        bullets=[
            "Click **Select applicable modules** first to unlock fields and matrix columns.",
            "Fill required `*` metadata: **Product Name**, **Implementation stage** (`ES|QS|PRQ|HVM`).",
            "Set **Expected completion date** (`mm/dd/yyyy`) for 7-day due reminders.",
            "**Product group email** is required for **Final submit** (optional for drafts).",
            "Toolbar provides **Role**, **Show columns**, **Next missing**, and **Duplicate ticket**.",
            "Click **Save draft** anytime; Product Info never autosaves unsaved edits.",
        ],
        screenshot=ss["08-product-info-new-ticket.png"],
        note=(
            "Highlight module selection first. Implementation stage and Expected completion "
            "date are general info shared across selected modules; TP name rules are on the next slide."
        ),
    )

    # Slide 7 — Product Info: Matrix Grid & Ticket Lifecycle
    build_content_photo_slide(
        prs,
        title="Product Info: Matrix Grid & Ticket Lifecycle",
        subtitle="Draft → Waiting for ME → Final; revisions create `Rev of <id>`",
        bullets=[
            "Matrix rows split between **TI** and **ME**; **Apply to all** copies shared answers.",
            "**TP name**: letters, digits, `%` only; 7-char min on `HDMx_Class` only.",
            "Pick **Other (specify value)** → **Add** when a standard option is missing.",
            "**Submit TI part** sets **Waiting for ME** and emails each `PdO owner`.",
            "**Final submit** records **Final** once required cells and group email pass.",
            "**TI & Admin** revise finals (`Edit (revise)` → `Rev of <id>`, old `Superseded`).",
        ],
        screenshot=ss["13-product-info-matrix-grid.png"],
        note=(
            "Final submit warns but does not hard-block on pending ME marks. Final delete "
            "stays Admin-only, and resaving a Final sends no workflow mail."
        ),
    )

    # Slide 8 — Product Info: ME Module Review vs. Read-Only View
    build_two_column_slide(
        prs,
        title="Product Info: ME Module Review vs. Read-Only View",
        col_a_header="Owned Module (Editable ME)",
        col_a_bullets=[
            "Notification link opens the ticket focused on your owned module.",
            "Fill required ME cells, click **Save**, then **Mark my review done**.",
            "Reviewed modules show **Reopen my review** if follow-up edits are needed.",
        ],
        col_a_screenshot=ss["10-product-info-ticket-me-view.png"],
        col_b_header="Non-Owner ME & Progress",
        col_b_bullets=[
            "**Mark my review done** fails while any required ME cell is empty.",
            "Banner tracks `ME review n/m` progress across module pills.",
            "Non-owner MEs see disabled **Save**, no review button, and `Read only` cells.",
        ],
        col_b_screenshot=ss["11-product-info-readonly-me.png"],
        note=(
            "Contrast the two screenshots so MEs recognize expected read-only behavior. "
            "Owner-scoped saves validate only owned modules; legacy values never block an ME."
        ),
    )

    # Slide 9 — Product Info: Review Submissions & Field Options
    build_two_column_slide(
        prs,
        title="Product Info: Review Submissions & Field Options",
        col_a_header="Review Submissions",
        col_a_bullets=[
            "Filter **All**, **Draft**, **Waiting for ME**, **Final**; view `Rev of` & `Superseded`.",
            "**View** opens full-width detail (`?detail=<id>`): **General info**, matrix, **Edit history**.",
            "Use **Continue Editing** or **Edit (revise)** (TI/Admin); Final delete is Admin-only.",
        ],
        col_a_screenshot=ss["06-product-info-review-submissions.png"],
        col_b_header="Field Options — TI & Admin",
        col_b_bullets=[
            "Custom **Other** entries queue under **Field options** as **Pending**.",
            "Filter by **Pending**, **Approved**, **Mapped**, **Rejected**, or **All**.",
            "Standardize values with **Approve**, **Map to existing**, or **Reject**.",
        ],
        col_b_screenshot=ss["12-product-info-field-options.png"],
        note=(
            "The detail view has a sticky header, frozen Question column, and Back/Esc "
            "navigation. Field options queue counts vary with data (65 pending in this sample)."
        ),
    )

    # Slide 10 — Actionable Items: Browse, Search, and Filter
    build_content_photo_slide(
        prs,
        title="Actionable Items: Browse, Search, and Filter",
        subtitle="Catalogue of quality checks and product applicability rules",
        bullets=[
            "Switch 7 module tabs with live counts (for example, `HDMx (57)`).",
            "Search globally or open column header menus for multi-select and text filters.",
            "Active filters appear as removable chips above the table with **Clear all**.",
            "**Applicability** columns mirror Product Info fields (`Package`, `Foveros`, `Segment`, etc.).",
            "**Update by** and **Updated at** record the latest editor automatically.",
        ],
        screenshot=ss["17-actionable-items-active-filters.png"],
        note=(
            "Explain how Actionable Items applicability rules determine which actions "
            "automatically apply or become NA auto in the Quality Product Matrix."
        ),
    )

    # Slide 11 — Actionable Items: Add, Edit, and Role Controls
    build_two_column_slide(
        prs,
        title="Actionable Items: Add, Edit, and Role Controls",
        col_a_header="Adding & Editing Items",
        col_a_bullets=[
            "Click `+` (**Add new item**) or row pencil (**Edit**) to open dialog.",
            "Required fields: **Actionable item**, **Reference**, and one or more **Modules**.",
            "**Event ID** max 50 chars (no `|`); **All** overrides other applicability picks.",
        ],
        col_a_screenshot=ss["18-actionable-items-add-form.png"],
        col_b_header="Role Permissions in Actionable Items",
        col_b_bullets=[
            "**Admin, TI, Quality Rep** can add and edit action items.",
            "**Admin only** sees the trash icon to delete an item.",
            "**ME and Viewer** accounts are strictly read-only (action icons hidden).",
        ],
        col_b_screenshot=ss["29-actionable-items-admin-actions.png"],
        note=(
            "Call out the Event ID constraints (<= 50 chars, no pipe character) and why "
            "MEs see no + or pencil buttons here."
        ),
    )

    # Slide 12 — Quality Product Matrix: Statuses & Completion
    build_content_photo_slide(
        prs,
        title="Quality Product Matrix: Statuses & Completion",
        subtitle="Product-by-action decision grid across module groups",
        bullets=[
            "Statuses: **Yes**, **Pending (CP)**, **No Go with approval**, **NA**, plus **Draft**.",
            "`Completion = (Yes + No Go) / (applicable actions - NA)`.",
            "`Proliferation = Yes / (applicable actions - NA)`.",
            "**NA auto** marks actions excluded automatically from Product Info answers.",
            "Tick **Needs review only** and sort `% Done` ascending to prioritize work.",
            "Click **Export CSV** (download icon) to export filtered rows and statuses.",
        ],
        screenshot=ss["20-quality-matrix-overview.png"],
        note=(
            "Explain completion and proliferation, the overall banner KPIs (products, actions, "
            "applicable cells), and how Needs review only plus % Done surfaces incomplete products."
        ),
    )

    # Slide 13 — Quality Product Matrix: Recording Decisions & Evidence
    build_content_photo_slide(
        prs,
        title="Quality Product Matrix: Recording Decisions & Evidence",
        subtitle="Draft vs. Final rules in the product decision editor",
        bullets=[
            "Click a row pencil or decision cell to open per-action cards.",
            "**Save draft** keeps work in progress (`Draft` badge; comment optional).",
            "Final **Save** requires a **Comment when reviewed** on every decided action.",
            "Final **No Go with approval** requires a comment **and** attached evidence file.",
            "**Save** buttons stay disabled until you modify a status, comment, or file.",
            "ME and Quality Rep edit only rows matching their `PdO owner (email)`.",
        ],
        screenshot=ss["21-quality-matrix-cell-editor.png"],
        note=(
            "Stress the two validation gates on final Save: mandatory comment for all "
            "final statuses, plus mandatory attachment for No Go."
        ),
    )

    # Slide 14 — Chat Assistant (SOPMOD)
    build_content_photo_slide(
        prs,
        title="Chat Assistant (SOPMOD)",
        subtitle="Read-only AI Q&A grounded in live CSV data (XRB refreshes hourly)",
        bullets=[
            "Start from role-based quick prompts or ask about products, modules, and XRB.",
            "Follow-ups inherit product/module across last 3 turns; explicit pivots reset.",
            "Click **citation pills** to deep-link records, or tap **follow-up chips**.",
            "**Owner handoff cards** link straight to the right tab and `PdO owner`.",
            "Thread persists per user in browser; click **Clear chat** to reset.",
            "Read-only (~3s typical reply); edit requests redirect without calling NYRA.",
        ],
        screenshot=ss["24-chat-overview.png"],
        note=(
            "Phase 3 runs deepseek-v4.1-flash with a deterministic router, exact analytics, "
            "BM25F retrieval, sticky entities, and merged citations (p50 ~3s). Boundary "
            "replies are instant; a banner appears if NYRA is not configured."
        ),
    )

    # Slide 15 — Users (Admin Only): Account Approvals & Roles
    build_content_photo_slide(
        prs,
        title="Users (Admin Only): Account Approvals & Roles",
        subtitle="Top tabs: Users, Activity, Dashboard, and Watches",
        bullets=[
            "Filter accounts by **Pending**, **Active**, **Rejected**, or **Disabled** sub-tabs.",
            "Approve requests via **Approve as...** (`Admin`, `TI`, `Quality Rep`, `ME`, `Viewer`).",
            "**ME** and **Quality Rep** approvals require a valid account email first.",
            "Change roles or click **Disable** on **Active** users to revoke mutations.",
            "Admins cannot change their own role or disable their own account.",
        ],
        screenshot=ss["26-admin-users-active.png"],
        note=(
            "Highlight self-lockout protection and the Active (7) sample. Verify ME/Quality Rep "
            "work emails match PdO owner (email) before approving."
        ),
    )

    # Slide 16 — Users (Admin Only): Activity, Feeds, and Change Watches
    build_two_column_slide(
        prs,
        title="Users (Admin Only): Activity, Feeds, and Change Watches",
        col_a_header="Activity, History & Feeds",
        col_a_bullets=[
            "**Activity** logs every mutation with filters, stats (**Dashboard**), and CSV export.",
            "Click a row's **Ticket** to inspect per-version snapshots and compare diffs.",
            "Admin-only **RSS 2.0** and **JSON Feed 1.1** expose grouped change events.",
        ],
        col_b_header="Change Watches",
        col_b_bullets=[
            "**Watches** tab creates alert rules matching `entity_type`, `entity_id`, and `username`.",
            "Matching saves email `notify_email` once per event and update `Last notified`.",
            "Pause, activate, or delete watch rules anytime without affecting saves.",
        ],
        note=(
            "Cover the audit trail tools admins use to diff historical ticket versions, "
            "subscribe via RSS/JSON feeds, or watch sensitive entities."
        ),
    )

    # Slide 17 — Email Notifications: When & Who
    s17 = build_title_only_slide(
        prs,
        title="Email Notifications: When & Who",
        note=(
            "Clarify exactly who gets emailed at each transition so TI and ME owners "
            "know mail is deduplicated per review cycle."
        ),
    )
    build_themed_table(
        s17,
        headers=["Workflow Trigger", "To / Cc / Bcc Recipients"],
        rows=[
            [
                "TI clicks **Submit TI part** (`Waiting for ME`)",
                "**To:** each `PdO owner` (deep link) · **Cc:** TI submitter · **Bcc:** admins",
            ],
            [
                "All owned modules marked reviewed",
                '**To:** submitting TI once ("ready for final submit"); admins if TI has no email',
            ],
            [
                "Draft saved as **Final**",
                "**To:** product group + PdO owners (1 email) · **Cc:** ICMPCS WG · **Bcc:** admins",
            ],
            [
                "**Expected completion date** `≤ 7 days`",
                "**To:** PdO owners + product group + TI · **Bcc:** admins (once/UTC day)",
            ],
            [
                "Final ticket resaved as revision (TI/Admin)",
                "**Nobody** — revisions suppress workflow mail",
            ],
        ],
        col_widths_in=[4.55, 7.38],
        left_in=0.70,
        top_in=1.24,
        header_height_in=0.46,
        row_height_in=0.66,
        header_font_pt=11.5,
        body_font_pt=10.5,
        cell_bold_cols=(0,),
    )
    add_footer_rules_card(
        s17,
        bullets=[
            "Fixed ICMPCS Cc (`vnat.ted.icm.pcs.wg@intel.com`) and admin Bcc pair apply server-side.",
            "Leaving **Waiting for ME** or revising resets module review marks.",
            "Admin **Watches** rules send separate `change_watch` alerts on matching edits.",
        ],
        top_in=5.18,
        height_in=1.54,
        font_pt=11.0,
    )

    # Slide 18 — Troubleshooting Quick Reference
    s18 = build_title_only_slide(
        prs,
        title="Troubleshooting Quick Reference",
        note=(
            'Point teammates to this single slide before filing support requests—almost '
            'every "missing button" issue is role/email scope or form state.'
        ),
    )
    build_themed_table(
        s18,
        headers=["Symptom", "Cause & Fix"],
        rows=[
            [
                "Everything `Read only` / **Save** disabled",
                "Email not in module `PdO owner (email)`, Viewer role, or account pending.",
            ],
            [
                "**Mark my review done** missing",
                "Visible only to module owner (or Admin) while ticket is `Waiting for ME`.",
            ],
            [
                "Submit failed: missing cells / email",
                "Click **Next missing**; enter valid **Product group email** before Final submit.",
            ],
            [
                '"All required filled" on blank form',
                "Click **Select applicable modules** first so required cells populate.",
            ],
            [
                "Invalid **TP name** or date error",
                "TP name: letters/digits/`%` (`≥7` on `HDMx_Class`); date must be `mm/dd/yyyy`.",
            ],
            [
                "**Save** / **Save draft** greyed out (Quality Product Matrix)",
                "Change a status, comment, or attachment first to enable saving.",
            ],
            [
                "**No Go** decision won't save",
                "Add a final comment **and** attach at least one evidence file.",
            ],
            [
                "Conflict: **Reload latest** / Can't revise Final",
                "Click **Reload latest** on conflicts; Finals need **TI/Admin** `Edit (revise)`.",
            ],
            [
                "Sign Up rejected or SSO says pending",
                "Work email is required; scroll card to submit and await Admin approval.",
            ],
        ],
        col_widths_in=[4.35, 7.58],
        left_in=0.70,
        top_in=1.22,
        header_height_in=0.44,
        row_height_in=0.565,
        header_font_pt=11.5,
        body_font_pt=10.0,
        cell_bold_cols=(0,),
    )

    # Slide 19 — Glossary
    s19 = build_title_only_slide(
        prs,
        title="Glossary",
        note=(
            "Keep as a leave-behind glossary of the roles, fields and terms used "
            "across the app."
        ),
    )
    build_themed_table(
        s19,
        headers=["Term", "Definition", "Term", "Definition"],
        rows=[
            [
                "TI",
                "Creates Product Info tickets; fills TI matrix rows.",
                "ME",
                "Reviews owned modules; fills ME rows when email matches.",
            ],
            [
                "PdO owner",
                "Module owner email controlling ME/Quality Rep edit scope.",
                "Quality Rep",
                "Owner-scoped like ME, plus Actionable Items add/edit rights.",
            ],
            [
                "Module",
                "Product area (`STHI`, `LCBI`, `HDMx`; `HDMx_*` groups together).",
                "SOPMOD",
                "Read-only AI chat grounded in live CSV data & XRB.",
            ],
            [
                "Ticket",
                "One saved Product Info submission record with an ID.",
                "NSB",
                "Non-Synergy-Build metadata field in Product Info.",
            ],
            [
                "Revision",
                "TI/Admin edit of Final (`Rev of <id>`; old `Superseded`).",
                "MCP",
                "Multi-chip package (`Y/N`) flag in Product Info.",
            ],
            [
                "Action item",
                "Quality check in Actionable Items evaluated per product.",
                "ProdGroup3",
                "Product group identifier displayed beside a product name.",
            ],
            [
                "Event ID",
                "Optional action identifier (`≤ 50` chars, no `|`).",
                "XRB",
                "Case records; SOPMOD summarizes them from live CSV data.",
            ],
        ],
        col_widths_in=[1.48, 4.485, 1.48, 4.485],
        left_in=0.70,
        top_in=1.22,
        header_height_in=0.44,
        row_height_in=0.68,
        header_font_pt=11.0,
        body_font_pt=10.0,
        cell_bold_cols=(0, 2),
    )

    # Slide 20 — Close
    build_end_slide(
        prs,
        note=(
            "Close with your team's live app URL, admin contact for account approvals, "
            "and location of this deck package. This refreshed guide reflects December 2026 "
            "workflows; UI captures use Intel Light."
        ),
    )

    output_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_pptx))
    return output_pptx


# ---------------------------------------------------------------------------
# Verification & Packaging
# ---------------------------------------------------------------------------


def _iter_all_shapes(shapes):
    """Yield every shape recursively, including inside groups."""
    for sh in shapes:
        yield sh
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_all_shapes(sh.shapes)


def _is_image_shape(shape) -> bool:
    """Detect both free Picture shapes and filled PlaceholderPicture shapes."""
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        return True
    try:
        _ = shape.image
        return True
    except Exception:
        return False


def verify_deck(pptx_path: Path) -> dict:
    """Reopen pptx_path and run strict structural & visual-contract assertions."""
    prs = Presentation(str(pptx_path))
    errors: list[str] = []

    slide_count = len(prs.slides)
    if slide_count != EXPECTED_SLIDE_COUNT:
        errors.append(f"Slide count {slide_count} != {EXPECTED_SLIDE_COUNT}")

    w_in = round(prs.slide_width.inches, 3)
    h_in = round(prs.slide_height.inches, 3)
    if abs(w_in - 13.333) > 0.005 or abs(h_in - 7.5) > 0.005:
        errors.append(f"Slide size {w_in}x{h_in} in != 13.333x7.5 in")

    forbidden_phrases = ("click to add", "click to edit", "click icon to add", "lorem ipsum")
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
        # 1. Speaker notes check
        note_text = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            note_text = slide.notes_slide.notes_text_frame.text.strip()
        if not note_text:
            errors.append(f"Slide {idx}: missing speaker notes")
        else:
            notes_present += 1
            low_note = note_text.lower()
            for phrase in forbidden_phrases:
                if phrase in low_note:
                    errors.append(f"Slide {idx}: forbidden phrase {phrase!r} in notes")

        # 2. Shapes, placeholders, tables, and pictures
        for sh in _iter_all_shapes(slide.shapes):
            if sh.is_placeholder:
                is_img = _is_image_shape(sh)
                if not is_img:
                    txt = sh.text_frame.text.strip() if sh.has_text_frame else ""
                    if not txt:
                        errors.append(
                            f"Slide {idx}: empty placeholder {sh.name!r} "
                            f"(type={sh.placeholder_format.type})"
                        )
                if sh.width < Inches(0.25) or sh.height < Inches(0.25):
                    errors.append(
                        f"Slide {idx}: collapsed placeholder {sh.name!r} "
                        f"({sh.width/914400:.2f}x{sh.height/914400:.2f} in)"
                    )

            if sh.has_text_frame:
                low_txt = sh.text_frame.text.lower()
                for phrase in forbidden_phrases:
                    if phrase in low_txt:
                        errors.append(
                            f"Slide {idx}: forbidden phrase {phrase!r} in shape {sh.name!r}"
                        )

            if sh.has_table:
                for r_i, row in enumerate(sh.table.rows):
                    for c_i, cell in enumerate(row.cells):
                        table_cell_count += 1
                        if cell.fill.type != MSO_FILL.SOLID:
                            errors.append(
                                f"Slide {idx}: table cell ({r_i},{c_i}) missing solid fill"
                            )
                        cell_txt = cell.text_frame.text
                        low_cell = cell_txt.lower()
                        for phrase in forbidden_phrases:
                            if phrase in low_cell:
                                errors.append(
                                    f"Slide {idx}: forbidden phrase {phrase!r} "
                                    f"in table cell ({r_i},{c_i})"
                                )
                        for p in cell.text_frame.paragraphs:
                            for run in p.runs:
                                if run.text and run.font.name != BODY_FONT_NAME:
                                    errors.append(
                                        f"Slide {idx}: table cell ({r_i},{c_i}) font "
                                        f"{run.font.name!r} != {BODY_FONT_NAME!r}"
                                    )

            if _is_image_shape(sh):
                picture_count += 1
                left = sh.left
                top = sh.top
                right = sh.left + sh.width
                bottom = sh.top + sh.height
                if sh.width < Inches(0.5) or sh.height < Inches(0.5):
                    errors.append(
                        f"Slide {idx}: collapsed picture {sh.name!r} "
                        f"({sh.width/914400:.2f}x{sh.height/914400:.2f} in)"
                    )
                if (
                    left < 0
                    or top < 0
                    or right > prs.slide_width
                    or bottom > prs.slide_height
                ):
                    errors.append(
                        f"Slide {idx}: picture {sh.name!r} out of slide bounds "
                        f"({left/914400:.2f},{top/914400:.2f})..({right/914400:.2f},{bottom/914400:.2f})"
                    )
                for attr in ("crop_left", "crop_right", "crop_top", "crop_bottom"):
                    crop_val = getattr(sh, attr, 0.0) or 0.0
                    if abs(crop_val) > 1e-6:
                        errors.append(
                            f"Slide {idx}: picture {sh.name!r} has non-zero {attr}={crop_val}"
                        )

    if picture_count != EXPECTED_PICTURE_COUNT:
        errors.append(
            f"Picture count {picture_count} != expected {EXPECTED_PICTURE_COUNT}"
        )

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
        raise AssertionError(
            "Deck verification failed:\n  - " + "\n  - ".join(errors)
        )
    return summary


def build_zip_package(
    zip_path: Path,
    pptx_path: Path,
    script_path: Path,
    readme_path: Path,
) -> list[str]:
    """Bundle PPTX, optional PDF, build script, and README into a deflated ZIP archive."""
    members = [pptx_path, script_path, readme_path]
    pdf_path = pptx_path.with_suffix(".pdf")
    if pdf_path.is_file():
        members.append(pdf_path)
    missing = [str(m) for m in members if not m.is_file()]
    if missing:
        raise FileNotFoundError(
            "Cannot build zip; missing file(s):\n  " + "\n  ".join(missing)
        )

    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for member in members:
            zf.write(member, arcname=member.name)

    with zipfile.ZipFile(zip_path, mode="r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise AssertionError(f"Corrupt member in zip archive: {bad}")
        return zf.namelist()


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description='Build the Quality Matrix "How to Use the New System" deck.'
    )
    parser.add_argument(
        "--template",
        type=Path,
        default=DEFAULT_TEMPLATE,
        help="Path to Intel dark PowerPoint template (.pptx).",
    )
    parser.add_argument(
        "--screenshots",
        type=Path,
        default=DEFAULT_SCREENSHOTS_DIR,
        help="Path to docs/screenshots directory.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PPTX,
        help="Output .pptx file path.",
    )
    parser.add_argument(
        "--package-zip",
        action="store_true",
        help="Also build share/quality-matrix-how-to-use-package.zip (requires share/README.md).",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    out_pptx = build_presentation(args.template, args.screenshots, args.output)
    summary = verify_deck(out_pptx)
    print(f"Generated: {out_pptx}")
    print(
        "Verified:  "
        f"{summary['slides']} slides | "
        f"{summary['width_in']}x{summary['height_in']} in | "
        f"{summary['pictures']} pictures (0 crops) | "
        f"{summary['table_cells']} styled table cells | "
        f"{summary['notes_present']}/{summary['slides']} speaker notes | "
        "0 errors"
    )

    if args.package_zip:
        names = build_zip_package(
            DEFAULT_OUTPUT_ZIP,
            out_pptx,
            Path(__file__).resolve(),
            DEFAULT_README,
        )
        print(f"Packaged:  {DEFAULT_OUTPUT_ZIP} ({', '.join(names)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
