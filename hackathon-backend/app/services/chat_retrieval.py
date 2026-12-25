"""Targeted data retrieval for the AI chat endpoint.

BM25F ranking over per-section indexes (chat_bm25.py), `[source: file | id: id]`
record cards, retrieval citations, sticky-entity injection from the router and
superseded-submission down-ranking. All reads are read-only.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import DATA_DIR
from app.io.csv_excel import is_excel_file, normalize_row, read_csv_file, read_excel_like
from app.schema_config import MODULE_CONFIG, MODULE_SOLUTION_CONFIG, SOLUTION_CONFIG
from app.services import chat_bm25
from app.services.chat_bm25 import BM25Index, IndexedDoc

logger = logging.getLogger(__name__)

MAX_BLOCK_CHARS = 4200
XRB_TTL_SECONDS = 3600
MIN_CITATION_SCORE = 1.0
MAX_CITATIONS = 8

_SUBMISSIONS_FILE = "QualityMatrix/PYPCS_Submissions.csv"
_CELLS_FILE = "QualityMatrix/PYPCS_SubmissionCells.csv"
_MODULES_FILE = "QualityMatrix/Settings/PYPCS_Modules.csv"
_QUESTIONS_FILE = "QualityMatrix/Settings/PYPCS_Questions.csv"
_QUESTION_MAP_FILE = "QualityMatrix/Settings/PYPCS_QuestionModuleMap.csv"
_ACTION_ITEMS_FILE = "View2/PYPCS_ActionItems.csv"
_VIEW3_FILE = "View3/PYPCS_ProductActionDecisions.csv"
_XRB_FILE = "XRB.csv"

_IDENTITY_CONFIG = {"fields": [], "original_to_fe": {}, "fe_to_original": {}}

_RAW_TOKEN_RE = re.compile(r"#?[a-z0-9][a-z0-9._\-/]*")
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


_STOPWORDS = frozenset({
    "about", "action", "all", "also", "an", "and", "answer", "answers", "any",
    "are", "at", "be", "by", "can", "case", "cases", "could", "current", "data",
    "describe", "description", "descriptions", "detail", "details", "did", "do",
    "does", "each", "exist", "existing", "exists", "file", "files", "find",
    "for", "from", "give", "has", "have", "how", "however", "in", "into", "is",
    "it", "item", "items", "its", "just", "latest", "like", "list", "many",
    "matrix", "me", "module", "modules", "more", "most", "much", "n/a", "need",
    "new", "of", "on", "only", "or", "our", "over", "own", "owned", "owner", "owns", "per",
    "please", "product", "products", "pypcs", "quality", "question", "questions",
    "as", "if", "my", "ok", "okay", "so",
    "record", "records", "row", "rows", "show", "some", "status", "submission",
    "submissions", "such", "summarise", "summarize", "summary", "system", "tell",
    "than", "that", "the", "their", "them", "then", "there", "these", "they",
    "this", "those", "to", "under", "us", "use", "used", "using", "view", "want",
    "was", "we", "were", "what", "when", "where", "which", "who", "whose", "why",
    "with", "would", "xrb", "you", "your",
    "bao", "cac", "cho", "co", "cua", "du", "gi", "hay", "he", "ke", "la",
    "liet", "may", "nao", "nhieu", "nhung", "tat", "thong", "toi", "tom",
    "trong", "va", "ve",
})

_XRB_FIELDS = (
    "excursion_id",
    "excursion_title",
    "excursion_status",
    "excursion_type",
    "module_detected",
    "create_date",
    "problem_owner_name",
    "responsible_func_area",
    "root_cause_fix_summary",
)

_ACTION_FIELDS = (
    "nbr",
    "event_id",
    "module",
    "actionable_item",
    "reference",
    "description",
    "package",
    "foveros",
    "segment",
    "xvi_tool_type",
    "lts_ball",
    "hdmx_ap_pan",
    "update_by",
    "scenario",
    "updated_at",
)

_VIEW3_FIELDS = (
    "product_key",
    "module_group",
    "action_nbr",
    "status",
    "decision_state",
    "comment",
    "product_name",
    "prodgroup3",
    "actionable_item",
)


@dataclass
class RetrievalBundle:
    """Retrieved text block plus the citations/back-references it renders."""

    text: str = ""
    citations: list[dict[str, str]] = field(default_factory=list)
    followups: list[str] = field(default_factory=list)


def _flat(value: object, limit: int = 80) -> str:
    text = str(value or "")
    text = _TAG_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "..."


def _fold(text: object) -> str:
    return chat_bm25.fold(text)


def _tokens(message: str) -> list[str]:
    tokens: list[str] = []
    for raw in _RAW_TOKEN_RE.findall(_fold(message)):
        explicit_id = raw.startswith("#")
        token = raw.lstrip("#").strip("._-/")
        if not token or token in _STOPWORDS or token in tokens:
            continue
        short_ok = len(token) == 2 and token.isalnum()
        if not explicit_id and len(token) < 3 and not short_ok:
            continue
        tokens.append(token)
    return tokens


_cache: dict[str, tuple[tuple[int, int], list[dict[str, str]]]] = {}
_cache_lock = threading.Lock()
_index_cache: dict[str, tuple[tuple, tuple[list[IndexedDoc], BM25Index]]] = {}
_index_lock = threading.Lock()


def _read_table(path: Path) -> list[dict[str, str]]:
    """Read a CSV/XLSX file into header-keyed row dicts (cached by mtime_ns + size)."""
    if not path.exists():
        return []
    try:
        stat = path.stat()
    except OSError:
        return []
    fingerprint = (stat.st_mtime_ns, stat.st_size)
    key = str(path)
    with _cache_lock:
        cached = _cache.get(key)
    if cached and cached[0] == fingerprint:
        return cached[1]
    try:
        if is_excel_file(path):
            _, rows = read_excel_like(path, _IDENTITY_CONFIG)
        else:
            _, rows = read_csv_file(path, _IDENTITY_CONFIG)
    except Exception:
        logger.warning("chat retrieval failed to read %s", path, exc_info=True)
        return []
    clean = [
        {
            (name or "").lstrip("\ufeff").strip(): (value or "")
            for name, value in row.items()
        }
        for row in rows
    ]
    with _cache_lock:
        _cache[key] = (fingerprint, clean)
    return clean


def _col(row: dict[str, str], name: str) -> str:
    value = row.get(name)
    if isinstance(value, str):
        return value
    target = name.casefold()
    for key, item in row.items():
        if (key or "").casefold() == target:
            return item or ""
    return ""


def _matches_modules(value: str, module_terms: list[str]) -> bool:
    if not module_terms:
        return False
    folded = _fold(value).strip()
    if not folded:
        return False
    for term in module_terms:
        if term in folded:
            return True
        if len(folded) >= 3 and (term.startswith(folded) or folded.startswith(term)):
            return True
    return False


def _module_terms(tokens: list[str]) -> list[str]:
    keys = {
        _fold(row.get("module_key") or "").strip()
        for row in _read_table(DATA_DIR / _MODULES_FILE)
        if (row.get("module_key") or "").strip()
    }
    terms = []
    for token in tokens:
        if token in keys or token == "hdmx":
            terms.append(token)
    return terms


def _sort_order(row: dict[str, str]) -> int:
    try:
        return int(float(_col(row, "sort_order") or 0))
    except (TypeError, ValueError):
        return 0


def _card(source_file: str, doc_id: str, pairs: list[tuple[str, str]], suffix: str = "") -> str:
    body = " ".join(f"{key}={value}" for key, value in pairs if value)
    return f"  - [source: {source_file} | id: {doc_id}] {body}{suffix}"


def _submission_answers(row: dict[str, str]) -> list[str]:
    submission_id = row.get("submission_id", "")
    if not submission_id:
        return []
    cells = [
        cell
        for cell in _read_table(DATA_DIR / _CELLS_FILE)
        if cell.get("submission_id") == submission_id
    ]
    if not cells:
        return []
    questions = {
        _col(question, "question_id"): question
        for question in _read_table(DATA_DIR / _QUESTIONS_FILE)
        if _col(question, "question_id")
    }
    lines = []
    for cell in cells[:10]:
        question = questions.get(cell.get("question_id", ""), {})
        label = _flat(
            _col(question, "display_label")
            or _col(question, "header")
            or cell.get("question_id", ""),
            50,
        )
        module_key = _flat(cell.get("module_key", ""), 16)
        answer = _flat(cell.get("answer", ""), 70)
        prefix = f"    {label}"
        if module_key:
            prefix += f" [{module_key}]"
        lines.append(f"{prefix} = {answer}" if answer else f"{prefix} = (blank)")
    if len(cells) > 10:
        lines.append(f"    (+{len(cells) - 10} more answers)")
    return lines


# --------------------------------------------------------------------------- #
# Section indexes (BM25F)
# --------------------------------------------------------------------------- #

_SECTION_FILES: dict[str, list[str]] = {
    "submissions": [_SUBMISSIONS_FILE],
    "action_items": [_ACTION_ITEMS_FILE],
    "solutions": [SOLUTION_CONFIG["file"]],
    "pdo": [config["file"] for config in MODULE_SOLUTION_CONFIG.values()],
    "product_basis": [config["file"] for config in MODULE_CONFIG.values()],
    "view3": [_VIEW3_FILE],
}

_SECTION_WEIGHTS: dict[str, dict[str, float]] = {
    "submissions": {
        "product_name": 3.0,
        "prodgroup3": 3.0,
        "submission_id": 3.0,
        "selected_modules": 2.0,
        "status": 1.5,
        "submitted_by": 1.0,
        "operation": 1.0,
        "role": 1.0,
    },
    "action_items": {
        "nbr": 3.0,
        "event_id": 3.0,
        "actionable_item": 2.5,
        "reference": 2.0,
        "module": 1.8,
        "update_by": 1.8,
        "description": 1.0,
        "scenario": 1.0,
        "ar_follow_up": 1.0,
    },
    "solutions": {
        "ID": 3.0,
        "Solution": 2.5,
        "Module": 2.0,
        "Key Summary": 1.5,
        "Excursion": 1.0,
    },
    "pdo": {"PdID": 3.0, "SolutionID": 2.5, "Status": 1.8, "Note": 1.2, "module": 1.0},
    "product_basis": {"product": 3.0, "prodgroup3": 3.0, "module": 2.0},
    "view3": {
        "product_name": 3.0,
        "prodgroup3": 3.0,
        "product_key": 3.0,
        "action_nbr": 2.5,
        "module_group": 2.0,
        "status": 2.0,
        "actionable_item": 1.2,
        "comment": 1.2,
        "decision_state": 1.2,
    },
}


def _superseded_map(rows: list[dict[str, str]]) -> dict[str, str]:
    """previous_id -> the newer submission_id that superseded it."""
    superseded_by: dict[str, str] = {}
    for row in rows:
        previous = _col(row, "previous_id").strip()
        if previous:
            superseded_by.setdefault(previous, _col(row, "submission_id").strip())
    return superseded_by


def _build_docs(section: str) -> list[IndexedDoc]:
    if section == "submissions":
        rows = _read_table(DATA_DIR / _SUBMISSIONS_FILE)
        superseded_by = _superseded_map(rows)
        docs = []
        for row in rows:
            submission_id = _col(row, "submission_id").strip()
            docs.append(
                IndexedDoc(
                    doc_id=submission_id,
                    section=section,
                    source_file=_SUBMISSIONS_FILE,
                    row=row,
                    fields={
                        name: _col(row, name)
                        for name in (
                            "product_name",
                            "prodgroup3",
                            "submission_id",
                            "selected_modules",
                            "status",
                            "submitted_by",
                            "operation",
                            "role",
                        )
                    },
                    meta={
                        "module_text": _col(row, "selected_modules"),
                        "superseded_by": superseded_by.get(submission_id, ""),
                        "previous_id": _col(row, "previous_id").strip(),
                    },
                )
            )
        return docs
    if section == "action_items":
        return [
            IndexedDoc(
                doc_id=_col(row, "nbr").strip(),
                section=section,
                source_file=_ACTION_ITEMS_FILE,
                row=row,
                fields={name: _col(row, name) for name in _ACTION_FIELDS},
                meta={"module_text": _col(row, "module")},
            )
            for row in _read_table(DATA_DIR / _ACTION_ITEMS_FILE)
        ]
    if section == "solutions":
        return [
            IndexedDoc(
                doc_id=_col(row, "ID").strip(),
                section=section,
                source_file=SOLUTION_CONFIG["file"],
                row=row,
                fields={
                    "ID": _col(row, "ID"),
                    "Module": _col(row, "Module"),
                    "Solution": _col(row, "Solution"),
                    "Key Summary": _col(row, "Key Summary"),
                    "Excursion": _col(row, "Excursion Releated"),
                },
                meta={"module_text": _col(row, "Module")},
            )
            for row in _read_table(DATA_DIR / SOLUTION_CONFIG["file"])
        ]
    if section == "pdo":
        docs = []
        for module, config in MODULE_SOLUTION_CONFIG.items():
            for row in _read_table(DATA_DIR / config["file"]):
                docs.append(
                    IndexedDoc(
                        doc_id=f"{module}:{_col(row, 'SolutionID')}:{_col(row, 'PdID')}"[:80],
                        section=section,
                        source_file=config["file"],
                        row=row,
                        fields={
                            "PdID": _col(row, "PdID"),
                            "SolutionID": _col(row, "SolutionID"),
                            "Status": _col(row, "Status"),
                            "Note": _col(row, "Note"),
                            "module": module,
                        },
                        meta={"module_text": module, "module": module},
                    )
                )
        return docs
    if section == "product_basis":
        docs = []
        for module, config in MODULE_CONFIG.items():
            for raw in _read_table(DATA_DIR / config["file"]):
                row = normalize_row(raw, config)
                doc_id = str(row.get("prodgroup3") or row.get("product") or "").strip()
                docs.append(
                    IndexedDoc(
                        doc_id=doc_id or module,
                        section=section,
                        source_file=config["file"],
                        row=row,
                        fields={
                            **{name: str(row.get(name, "") or "") for name in config["fields"]},
                            "module": module,
                        },
                        meta={"module_text": module, "module": module},
                    )
                )
        return docs
    if section == "view3":
        return [
            IndexedDoc(
                doc_id=f"{_col(row, 'product_key')}:{_col(row, 'action_nbr')}"[:80],
                section=section,
                source_file=_VIEW3_FILE,
                row=row,
                fields={name: _col(row, name) for name in _VIEW3_FIELDS},
                meta={"module_text": _col(row, "module_group")},
            )
            for row in _read_table(DATA_DIR / _VIEW3_FILE)
        ]
    return []


def _section_fingerprint(section: str) -> tuple:
    parts = []
    for relative in _SECTION_FILES.get(section, []):
        path = DATA_DIR / relative
        try:
            stat = path.stat()
            parts.append((str(path), stat.st_mtime_ns, stat.st_size))
        except OSError:
            parts.append((str(path), 0, 0))
    return tuple(parts)


def _weights_for(section: str, docs: list[IndexedDoc]) -> dict[str, float]:
    weights = dict(_SECTION_WEIGHTS.get(section, {}))
    if section == "product_basis":
        for doc in docs:
            for name in doc.fields:
                weights.setdefault(name, 1.0)
    return weights


def _section_index(section: str) -> tuple[list[IndexedDoc], BM25Index]:
    fingerprint = _section_fingerprint(section)
    with _index_lock:
        cached = _index_cache.get(section)
    if cached and cached[0] == fingerprint:
        return cached[1]
    docs = _build_docs(section)
    index = BM25Index().build(docs, _weights_for(section, docs))
    with _index_lock:
        _index_cache[section] = (fingerprint, (docs, index))
    return docs, index


def _search(
    section: str,
    query_terms: list[tuple[str, float]],
    module_terms: list[str],
    module_only: bool = False,
    limit: int = 200,
) -> list[tuple[float, IndexedDoc]]:
    """BM25 ranking + module boost (+4) with module-only fallback rows."""
    docs, index = _section_index(section)
    ranked = index.search(query_terms, limit=limit) if query_terms else []
    scored: list[tuple[float, IndexedDoc]] = []
    seen: set[int] = set()
    for score, doc in ranked:
        if module_terms and _matches_modules(doc.meta.get("module_text", ""), module_terms):
            score += 4.0
        scored.append((score, doc))
        seen.add(id(doc))
    if module_only and module_terms:
        for doc in docs:
            if id(doc) in seen:
                continue
            if _matches_modules(doc.meta.get("module_text", ""), module_terms):
                scored.append((1.0, doc))
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored


def _citations_from(
    scored: list[tuple[float, IndexedDoc]],
    limit: int = 3,
    to_citation=None,
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for score, doc in scored:
        if len(out) >= limit:
            break
        if score < MIN_CITATION_SCORE:
            continue
        citation = to_citation(doc) if to_citation else None
        if citation:
            out.append(citation)
    return out


def _submission_citation(doc: IndexedDoc) -> dict[str, str]:
    submission_id = _col(doc.row, "submission_id").strip()
    return {
        "source": "PYPCS_Submissions",
        "id": submission_id,
        "label": f"{_col(doc.row, 'product_name').strip() or submission_id} - "
        f"{_col(doc.row, 'status').strip() or 'submission'}",
        "route": f"/product-info?detail={submission_id}",
    }


def _action_citation(doc: IndexedDoc) -> dict[str, str]:
    nbr = _col(doc.row, "nbr").strip()
    return {
        "source": "View2/PYPCS_ActionItems.csv",
        "id": nbr,
        "label": f"Action item #{nbr}",
        "route": "/actionable-items",
    }


def _solution_citation(doc: IndexedDoc) -> dict[str, str]:
    solution_id = _col(doc.row, "ID").strip()
    return {
        "source": "GL-MQR/Solution.csv",
        "id": solution_id,
        "label": f"Solution {solution_id}",
        "route": "",
    }


def _view3_citation(doc: IndexedDoc) -> dict[str, str]:
    return {
        "source": "View3",
        "id": _col(doc.row, "product_key").strip(),
        "label": "View 3 - Quality Product Matrix",
        "route": "/quality-product-matrix",
    }


def _cap_citations(citations: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, str]] = []
    for item in citations:
        key = (str(item.get("source", "")).casefold(), str(item.get("id", "")).casefold())
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
        if len(out) >= MAX_CITATIONS:
            break
    return out


# --------------------------------------------------------------------------- #
# Section renderers
# --------------------------------------------------------------------------- #


def _submissions_section(
    query_terms: list[tuple[str, float]],
    module_terms: list[str],
    module_only: bool = False,
    history: bool = False,
) -> tuple[str, list[dict[str, str]]]:
    scored = _search("submissions", query_terms, module_terms, module_only)
    if not scored:
        return "", []
    if not history:
        active_products = {
            _fold(_col(doc.row, "prodgroup3"))
            for _, doc in scored
            if not doc.meta.get("superseded_by")
        }
        filtered: list[tuple[float, IndexedDoc]] = []
        for score, doc in scored:
            if doc.meta.get("superseded_by"):
                if _fold(_col(doc.row, "prodgroup3")) in active_products:
                    continue
                score *= 0.25
            filtered.append((score, doc))
        scored = sorted(filtered, key=lambda item: item[0], reverse=True)
        if not scored:
            return "", []
    lines = ["PYPCS submissions matched:"]
    cited: list[tuple[float, IndexedDoc]] = []
    for score, doc in scored[:5]:
        row = doc.row
        submission_id = _col(row, "submission_id").strip()
        pairs = [
            ("id", _flat(submission_id, 8)),
            ("product", _flat(_col(row, "product_name"), 40)),
            ("prodgroup3", _flat(_col(row, "prodgroup3"), 20)),
            ("modules", _flat(_col(row, "selected_modules"), 40)),
            ("status", _flat(_col(row, "status"), 12)),
            ("answers", _flat(_col(row, "answer_count"), 6)),
            ("updated", _flat(_col(row, "updated_at"), 20)),
        ]
        suffix = ""
        if doc.meta.get("superseded_by"):
            pairs.append(("superseded_by", _flat(doc.meta["superseded_by"], 8)))
            suffix = " [SUPERSEDED]"
        lines.append(_card(_SUBMISSIONS_FILE, submission_id, pairs, suffix))
        cited.append((score, doc))
    if len(scored) > 5:
        lines.append(f"  (showing 5 of {len(scored)} matching submissions)")
    if query_terms and scored:
        detail = _submission_answers(scored[0][1].row)
        if detail:
            lines.append("  Answers of the closest matching submission:")
            lines.extend(detail)
    return "\n".join(lines), _citations_from(cited, to_citation=_submission_citation)


def _action_items_section(
    query_terms: list[tuple[str, float]],
    module_terms: list[str],
    module_only: bool = False,
) -> tuple[str, list[dict[str, str]]]:
    scored = _search("action_items", query_terms, module_terms, module_only)
    if not scored:
        return "", []
    lines = ["View 2 action items matched:"]
    for _, doc in scored[:12]:
        row = doc.row
        nbr = _col(row, "nbr").strip()
        pairs = [
            ("#", _flat(nbr, 6)),
            ("module", _flat(_col(row, "module"), 16)),
            ("by", _flat(_col(row, "update_by"), 24)),
            ("item", f'"{_flat(_col(row, "actionable_item"), 90)}"'),
            ("ref", f'"{_flat(_col(row, "reference"), 40)}"'),
            ("updated", _flat(_col(row, "updated_at"), 20)),
        ]
        lines.append(_card(_ACTION_ITEMS_FILE, nbr, pairs))
    if len(scored) > 12:
        lines.append(f"  (showing 12 of {len(scored)} matching action items)")
    return "\n".join(lines), _citations_from(scored, to_citation=_action_citation)


def _solutions_section(
    query_terms: list[tuple[str, float]],
    module_terms: list[str],
    allow_module_fallback: bool = False,
    module_only: bool = False,
) -> tuple[str, set[str], list[dict[str, str]]]:
    scored = _search("solutions", query_terms, module_terms, False)
    if not scored and module_terms and (allow_module_fallback or module_only):
        docs, _ = _section_index("solutions")
        scored = [
            (1.0, doc)
            for doc in docs
            if _matches_modules(doc.meta.get("module_text", ""), module_terms)
        ]
    if not scored:
        return "", set(), []
    lines = ["GL-MQR solutions matched:"]
    for _, doc in scored[:8]:
        row = doc.row
        solution_id = _col(row, "ID").strip()
        pairs = [
            ("ID", _flat(solution_id, 8)),
            ("module", _flat(_col(row, "Module"), 16)),
            ("solution", f'"{_flat(_col(row, "Solution"), 90)}"'),
            ("summary", f'"{_flat(_col(row, "Key Summary"), 50)}"'),
            ("excursion", _flat(_col(row, "Excursion Releated"), 6)),
        ]
        lines.append(_card(SOLUTION_CONFIG["file"], solution_id, pairs))
    if len(scored) > 8:
        lines.append(f"  (showing 8 of {len(scored)} matching solutions)")
    solution_ids = {
        _col(doc.row, "ID").strip() for _, doc in scored[:10] if _col(doc.row, "ID").strip()
    }
    return "\n".join(lines), solution_ids, _citations_from(scored, to_citation=_solution_citation)


def _pdo_section(
    query_terms: list[tuple[str, float]],
    solution_ids: set[str],
    module_terms: list[str],
    module_only: bool = False,
) -> tuple[str, list[dict[str, str]]]:
    scored = _search("pdo", query_terms, module_terms, module_only)
    seen = {id(doc) for _, doc in scored}
    if solution_ids:
        boosted = []
        for score, doc in scored:
            if _col(doc.row, "SolutionID").strip() in solution_ids:
                score = max(score, 30.0)
            boosted.append((score, doc))
        scored = boosted
        docs, _ = _section_index("pdo")
        for doc in docs:
            if id(doc) in seen:
                continue
            if _col(doc.row, "SolutionID").strip() in solution_ids:
                scored.append((30.0, doc))
        scored.sort(key=lambda item: item[0], reverse=True)
    if not scored:
        return "", []
    lines = ["PdO product-solution rows matched:"]
    for _, doc in scored[:6]:
        row = doc.row
        module = doc.meta.get("module", "")
        doc_id = f"{module}:{_col(row, 'SolutionID').strip()}"
        pairs = [
            ("module", module),
            ("PdID", f'"{_flat(_col(row, "PdID"), 70)}"'),
            ("solutionID", _flat(_col(row, "SolutionID"), 8)),
            ("status", _flat(_col(row, "Status"), 20)),
            ("note", f'"{_flat(_col(row, "Note"), 40)}"'),
        ]
        lines.append(_card(doc.source_file, doc_id, pairs))
    if len(scored) > 6:
        lines.append(f"  (showing 6 of {len(scored)} matching PdO rows)")
    return "\n".join(lines), []


def _product_basis_section(
    query_terms: list[tuple[str, float]],
    module_terms: list[str],
    module_only: bool = False,
) -> tuple[str, list[dict[str, str]]]:
    scored = _search("product_basis", query_terms, module_terms, module_only)
    if not scored:
        return "", []
    lines: list[str] = []
    for _, doc in scored[:5]:
        row = doc.row
        module = doc.meta.get("module", "")
        pairs: list[tuple[str, str]] = [("source", f"ProductBasisInfo_{module}")]
        for field in MODULE_CONFIG[module]["fields"]:
            value = _flat(row.get(field, ""), 30)
            if value:
                pairs.append((field, f'"{value}"'))
            if len(pairs) >= 9:
                break
        doc_id = str(row.get("prodgroup3") or row.get("product") or "").strip()
        lines.append(_card(doc.source_file, doc_id, pairs))
    header = f"Product Basis (TI) rows matched ({len(scored)} total, top shown):"
    return "\n".join([header, *lines]), []


def _questions_section(module_terms: list[str]) -> str:
    questions = _read_table(DATA_DIR / _QUESTIONS_FILE)
    by_id = {
        _col(row, "question_id"): row
        for row in questions
        if _col(row, "question_id")
    }
    mapping = _read_table(DATA_DIR / _QUESTION_MAP_FILE)
    if module_terms:
        items: list[tuple[int, str]] = []
        for row in mapping:
            module_key = _col(row, "module_key").casefold()
            if not module_key or not any(
                module_key.startswith(term) for term in module_terms
            ):
                continue
            visible = _col(row, "visible_default").strip().upper()
            if visible not in {"Y", "YES", "TRUE", "1"}:
                continue
            question = by_id.get(_col(row, "question_id"))
            if not question:
                continue
            label = _flat(
                _col(question, "display_label") or _col(question, "header"), 60
            )
            if label:
                items.append((_sort_order(question), label))
        if not items:
            return ""
        items.sort(key=lambda entry: entry[0])
        labels = [label for _, label in items]
        shown = labels[:20]
        suffix = f"; +{len(labels) - 20} more" if len(labels) > 20 else ""
        return (
            f"Questions visible for module(s) {', '.join(module_terms).upper()} "
            f"({len(labels)}): " + "; ".join(shown) + suffix
        )
    counts: dict[str, int] = {}
    for row in mapping:
        module_key = _col(row, "module_key").strip()
        if not module_key:
            continue
        visible = _col(row, "visible_default").strip().upper()
        if visible not in {"Y", "YES", "TRUE", "1"}:
            continue
        counts[module_key] = counts.get(module_key, 0) + 1
    if not counts:
        return ""
    summary = ", ".join(
        f"{name}={count}" for name, count in sorted(counts.items())
    )
    return (
        f"Visible questions per module ({len(questions)} questions defined): "
        f"{summary}"
    )


def _view3_section(
    query_terms: list[tuple[str, float]],
    module_terms: list[str],
    module_only: bool = False,
) -> tuple[str, list[dict[str, str]]]:
    scored = _search("view3", query_terms, module_terms, module_only)
    if not scored:
        return "", []
    lines = ["View 3 product action rows matched:"]
    for _, doc in scored[:4]:
        row = doc.row
        pairs = [
            ("product", _flat(_col(row, "product_name"), 40)),
            ("prodgroup3", _flat(_col(row, "prodgroup3"), 20)),
            ("group", _flat(_col(row, "module_group"), 16)),
            ("action", f"#{_flat(_col(row, 'action_nbr'), 6)}"),
            ("status", _flat(_col(row, "status"), 16)),
            ("state", _flat(_col(row, "decision_state"), 12)),
            ("comment", f'"{_flat(_col(row, "comment"), 50)}"'),
        ]
        doc_id = f"{_col(row, 'product_name')}:{_col(row, 'module_group')}"[:80]
        lines.append(_card(_VIEW3_FILE, doc_id, pairs))
    return "\n".join(lines), _citations_from(scored, to_citation=_view3_citation)


# --------------------------------------------------------------------------- #
# XRB (optional large export, background-built index)
# --------------------------------------------------------------------------- #

_xrb_state: dict[str, object] = {
    "rows": [],
    "at": 0.0,
    "building": False,
    "index": None,
}
_xrb_lock = threading.Lock()


def _xrb_path() -> Path:
    return DATA_DIR / _XRB_FILE


def _build_xrb_index() -> list[dict[str, str]]:
    import csv as _csv

    path = _xrb_path()
    if not path.exists():
        return []
    _csv.field_size_limit(10 * 1024 * 1024)
    rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        for row in _csv.DictReader(handle):
            compact = {name: (row.get(name) or "").strip() for name in _XRB_FIELDS}
            compact["_search"] = " ".join(
                (
                    compact["excursion_id"],
                    compact["excursion_title"][:120],
                    compact["excursion_status"],
                    compact["excursion_type"],
                    compact["module_detected"],
                    compact["problem_owner_name"],
                    compact["responsible_func_area"],
                    compact["root_cause_fix_summary"][:150],
                )
            ).casefold()
            rows.append(compact)
    return rows


def _xrb_rows() -> list[dict[str, str]] | None:
    path = _xrb_path()
    now = time.time()
    with _xrb_lock:
        rows = _xrb_state["rows"]
        if (
            isinstance(rows, list)
            and rows
            and now - float(_xrb_state["at"] or 0.0) < XRB_TTL_SECONDS
        ):
            return rows
        if _xrb_state["building"] or not path.exists():
            return rows if isinstance(rows, list) else []
        _xrb_state["building"] = True

    def worker() -> None:
        try:
            built = _build_xrb_index()
        except Exception:
            logger.warning("XRB chat index build failed", exc_info=True)
            built = []
        with _xrb_lock:
            _xrb_state["rows"] = built
            _xrb_state["at"] = time.time()
            _xrb_state["building"] = False
            _xrb_state["index"] = None

    threading.Thread(target=worker, name="chat-xrb-index", daemon=True).start()
    return None


def _xrb_bm25(rows: list[dict[str, str]]) -> BM25Index:
    with _xrb_lock:
        cached = _xrb_state.get("index")
        if cached is not None and _xrb_state.get("rows") is rows:
            return cached  # type: ignore[return-value]
    docs = [
        IndexedDoc(
            doc_id=str(row.get("excursion_id", "")),
            section="xrb",
            source_file=_XRB_FILE,
            row=row,
            fields={"text": str(row.get("_search", ""))},
        )
        for row in rows
    ]
    index = BM25Index().build(docs, {"text": 1.0})
    with _xrb_lock:
        _xrb_state["index"] = index
    return index


_XRB_HINTS = (
    "xrb",
    "excursion",
    "root cause",
    "root-cause",
    "root_cause",
    "problem owner",
    "problem_owner",
    "responsible_func_area",
    "corrective",
)


def _wants_xrb(folded: str) -> bool:
    return any(hint in folded for hint in _XRB_HINTS)


def _xrb_section(
    query_terms: list[tuple[str, float]], message: str
) -> tuple[str, list[dict[str, str]]]:
    folded = _fold(message)
    if not _wants_xrb(folded):
        return "", []
    if not _xrb_path().exists():
        return (
            f"  - {_XRB_FILE} was not found in the data directory ({DATA_DIR}); "
            "XRB details are unavailable from files right now."
        ), []
    rows = _xrb_rows()
    if rows is None:
        return (
            "  - The XRB index is still loading (large export); "
            "repeat the question in a moment."
        ), []
    if not rows:
        return "", []
    matches = _xrb_bm25(rows).search(query_terms, limit=5)
    if not matches:
        return "", []
    lines = [f"  - {len(matches)} XRB cases matched; top examples:"]
    for _, doc in matches:
        row = doc.row
        pairs = [
            ("id", row.get("excursion_id", "")),
            ("title", f'"{_flat(row.get("excursion_title"), 70)}"'),
            ("status", _flat(row.get("excursion_status"), 24)),
            ("type", _flat(row.get("excursion_type"), 30)),
            ("module", _flat(row.get("module_detected"), 16)),
            ("owner", _flat(row.get("problem_owner_name"), 24)),
            ("created", _flat(row.get("create_date"), 10)),
            ("fix", f'"{_flat(row.get("root_cause_fix_summary"), 80)}"'),
        ]
        lines.append(_card(_XRB_FILE, str(row.get("excursion_id", "")), pairs))
    return "\n".join(lines), []


_MODULE_ONLY_HINTS: dict[str, tuple[str, ...]] = {
    "questions": ("question",),
    "action_items": ("action", "view 2", "view2", "hanh dong"),
    "solutions": ("solution", "gl-mqr", "glmqr"),
    "pdo": ("pdo", "product-solution", "product solution"),
    "submissions": ("submission", "pypcs", "product info"),
    "product_basis": ("product basis", "productbasis", "product basic"),
    "view3": ("view 3", "view3", "decision", "product action", "hoan thanh", "quyet dinh"),
}


def _module_only_sections(folded: str) -> set[str]:
    """Sections named by a module-only question; empty means show all of them."""
    return {
        name
        for name, hints in _MODULE_ONLY_HINTS.items()
        if any(hint in folded for hint in hints)
    }


def _history_text(history: list[dict[str, str]] | None, limit: int = 3) -> str:
    """Raw text of the most recent user turns, used to resolve follow-ups."""
    parts: list[str] = []
    seen = 0
    for item in reversed(history or []):
        if not isinstance(item, dict):
            continue
        if str(item.get("role", "")).casefold() != "user":
            continue
        parts.append(str(item.get("content", "")))
        seen += 1
        if seen >= limit:
            break
    return " ".join(parts)


def _sticky_tokens(sticky: Any, text: str) -> list[str]:
    """Tokens for the sticky entity values (product/module/#nbr) from the router."""
    if sticky is None:
        return []
    tokens: list[str] = []
    folded_text = _fold(text)
    for attr in ("prodgroup3", "product_name", "module", "action_nbr"):
        value = getattr(sticky, attr, None)
        if not value:
            continue
        if _fold(str(value)) in folded_text:
            continue
        for token in _tokens(str(value)):
            if token not in tokens:
                tokens.append(token)
    return tokens


def retrieve_relevant_data(
    message: str,
    history: list[dict[str, str]] | None = None,
    sticky: Any = None,
) -> RetrievalBundle:
    """Retrieve the RELEVANT DATA block plus its citations and follow-ups."""
    try:
        text = str(message or "")
        tokens = _tokens(text)
        carried = False
        history_text = ""
        if not tokens:
            history_text = _history_text(history)
            tokens = _tokens(history_text)
            carried = bool(tokens)
        for token in _sticky_tokens(sticky, text):
            if token not in tokens:
                tokens.append(token)
        module_terms = _module_terms(tokens)
        module_set = set(module_terms)
        content_tokens = [token for token in tokens if token not in module_set]
        folded = _fold(text)
        if carried:
            folded = f"{folded} {_fold(history_text)}"
        if not content_tokens and not module_terms and not _wants_xrb(folded):
            return RetrievalBundle()
        module_only = bool(module_terms) and not content_tokens
        query_terms = chat_bm25.expand_query(content_tokens, folded)
        history_question = bool(chat_bm25.HISTORY_RE.search(folded))
        module_sections = _module_only_sections(folded) if module_only else set()

        def wants(section: str) -> bool:
            """Module-only questions fall back only for the sections they name."""
            if not module_only:
                return False
            return not module_sections or section in module_sections

        lines: list[str] = []
        citations: list[dict[str, str]] = []

        sub_text, sub_cites = _submissions_section(
            query_terms, module_terms, wants("submissions"), history_question
        )
        if sub_text:
            lines.append(sub_text)
            citations.extend(sub_cites)
        act_text, act_cites = _action_items_section(
            query_terms, module_terms, wants("action_items")
        )
        if act_text:
            lines.append(act_text)
            citations.extend(act_cites)
        sol_text, solution_ids, sol_cites = _solutions_section(
            query_terms, module_terms, "solution" in folded, wants("solutions")
        )
        if sol_text:
            lines.append(sol_text)
            citations.extend(sol_cites)
        pdo_text, pdo_cites = _pdo_section(
            query_terms, solution_ids, module_terms, wants("pdo")
        )
        if pdo_text:
            lines.append(pdo_text)
            citations.extend(pdo_cites)
        pb_text, pb_cites = _product_basis_section(
            query_terms, module_terms, wants("product_basis")
        )
        if pb_text:
            lines.append(pb_text)
            citations.extend(pb_cites)
        if "question" in folded or ("module" in folded and module_terms):
            questions = _questions_section(module_terms)
            if questions:
                lines.append(questions)
        v3_text, v3_cites = _view3_section(query_terms, module_terms, wants("view3"))
        if v3_text:
            lines.append(v3_text)
            citations.extend(v3_cites)
        xrb_text, xrb_cites = _xrb_section(
            query_terms, text if not carried else f"{text} {history_text}"
        )
        if xrb_text:
            lines.append(xrb_text)
            citations.extend(xrb_cites)

        block = "\n".join(lines)
        if not block:
            return RetrievalBundle()
        if len(block) > MAX_BLOCK_CHARS:
            block = block[:MAX_BLOCK_CHARS].rstrip() + "\n  ...(truncated)"
        return RetrievalBundle(
            text=block, citations=_cap_citations(citations), followups=[]
        )
    except Exception:
        logger.warning("chat retrieval failed", exc_info=True)
        return RetrievalBundle()


def get_relevant_data(
    message: str, history: list[dict[str, str]] | None = None
) -> str:
    """Return the RELEVANT DATA text block (backward-compatible string API)."""
    return retrieve_relevant_data(message, history).text


def clear_cache() -> None:
    """Drop all table/index/XRB caches (tests and explicit refreshes)."""
    with _cache_lock:
        _cache.clear()
    with _index_lock:
        _index_cache.clear()
    with _xrb_lock:
        _xrb_state["rows"] = []
        _xrb_state["at"] = 0.0
        _xrb_state["building"] = False
        _xrb_state["index"] = None
