"""doc_lint - deterministic structure gates for SDD documents.

Every lab gate that says "... lint PASS" is implemented here, so the rule
is written once (99_toolchain) and reused by every session.

  python doc_lint.py adr      <file>           # 결정·근거·기각 대안·결과
  python doc_lint.py verify   <file>           # Status·Retained Checks·Residual Risk
  python doc_lint.py runbook  <file>           # Delivery State·Deployment·Rollback·Monitoring
  python doc_lint.py todos    <file>           # 5 fixed sections + feature code
  python doc_lint.py lineage  <file>           # Origin & Lineage required items
  python doc_lint.py impact   <file>           # AI 영향평가서 required items
  python doc_lint.py modelcard <file>
  python doc_lint.py datacontract <file>
  python doc_lint.py ears     <file> [--min N] [--all-patterns]
  python doc_lint.py nfr      <file>... [--min N]   # numeric (measurable) bullet items
Common flag: --strict  -> also fail on placeholders (TODO, <...>), for learner docs.
Exit 0 = PASS, 1 = FAIL. Output is ASCII-only.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# kind -> list of (section label, aliases matched case-insensitively in headings)
SECTIONS = {
    "adr": [("Decision", ["decision", "결정"]),
            ("Rationale", ["rationale", "근거"]),
            ("Rejected Alternatives", ["rejected", "alternatives", "기각"]),
            ("Consequences", ["consequences", "결과"])],
    "verify": [("Status", ["status"]),
               ("Retained Checks", ["retained checks"]),
               ("Residual Risk", ["residual risk"])],
    "runbook": [("Delivery State", ["delivery state"]),
                ("Deployment", ["deployment"]),
                ("Rollback", ["rollback"]),
                ("Monitoring", ["monitoring"])],
    "todos": [("domain summary", ["domain summary"]),
              ("feature items", ["feature items"]),
              ("acceptance", ["acceptance"]),
              ("current notes", ["current notes"]),
              ("latest verification", ["latest verification"])],
    "lineage": [("Origin", ["origin", "출처"]),
                ("License", ["license", "라이선스"]),
                ("Personal Data", ["personal data", "개인정보"]),
                ("Lineage", ["lineage", "계보"]),
                ("Version", ["version", "버전"]),
                ("Known Limitations", ["limitation", "한계"])],
    "impact": [("System Overview", ["system overview", "시스템 개요"]),
               ("High-Impact Classification", ["high-impact", "고영향"]),
               ("Stakeholders", ["stakeholder", "이해관계자"]),
               ("Risks", ["risk", "위험"]),
               ("Mitigations", ["mitigation", "완화"]),
               ("Human Oversight", ["human oversight", "사람 감독"]),
               ("Monitoring", ["monitoring", "모니터링"]),
               ("Residual Risk", ["residual risk", "잔여 위험"])],
    "modelcard": [("Model Details", ["model details"]),
                  ("Intended Use", ["intended use"]),
                  ("Training Data", ["training data"]),
                  ("Evaluation", ["evaluation"]),
                  ("Limitations", ["limitations", "ethical"])],
    "datacontract": [("Owner", ["owner"]),
                     ("Schema", ["schema"]),
                     ("Quality Rules", ["quality"]),
                     ("Freshness / SLA", ["freshness", "sla"]),
                     ("Personal Data", ["personal data", "pii", "개인정보"])],
}
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*)$", re.MULTILINE)
PLACEHOLDER = re.compile(r"\bTODO\b|<[^<>\n]{1,40}>")
FEATURE_CODE = re.compile(r"\b[A-Z]{2,10}-F\d{3}\b")
AC_LINE = re.compile(r"^\s*(?:[-*]|\|)\s*\**\s*(AC-\d+)\b(.*)$", re.MULTILINE)
EARS_KEYWORDS = {
    "event": re.compile(r"\bwhen\b", re.I),
    "state": re.compile(r"\bwhile\b", re.I),
    "optional": re.compile(r"\bwhere\b", re.I),
    "unwanted": re.compile(r"\bif\b.*\bthen\b", re.I),
}
NUMBER = re.compile(r"\d")


def headings(text: str) -> list[str]:
    return [h.strip().lower() for h in HEADING.findall(text)]


def check_sections(kind: str, text: str) -> list[str]:
    hs = headings(text)
    errors = []
    for label, aliases in SECTIONS[kind]:
        if not any(a in h for h in hs for a in aliases):
            errors.append(f"missing section: {label}")
    if kind == "todos" and not FEATURE_CODE.search(text):
        errors.append("no feature code like DOMAIN-F001")
    return errors


def ears_items(text: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2)) for m in AC_LINE.finditer(text)]


def ears_pattern(statement: str) -> str:
    for name, rx in EARS_KEYWORDS.items():
        if name == "unwanted" and rx.search(statement):
            return name
    for name in ("event", "state", "optional"):
        if EARS_KEYWORDS[name].search(statement):
            return name
    return "ubiquitous"


def check_ears(text: str, minimum: int, all_patterns: bool) -> list[str]:
    errors = []
    items = ears_items(text)
    if len(items) < minimum:
        errors.append(f"found {len(items)} AC statements, need >= {minimum}")
    seen = set()
    for ac_id, statement in items:
        if not re.search(r"\bshall\b", statement, re.I):
            errors.append(f"{ac_id}: missing 'shall'")
        if not NUMBER.search(statement):
            errors.append(f"{ac_id}: no measurable number")
        seen.add(ears_pattern(statement))
    if all_patterns:
        for p in ("ubiquitous", "event", "state", "optional", "unwanted"):
            if p not in seen:
                errors.append(f"EARS pattern not used: {p}")
    return errors


def count_numeric_items(text: str) -> int:
    count = 0
    for line in text.splitlines():
        s = line.strip()
        if (s.startswith(("- ", "* ")) or (s.startswith("|") and not set(s) <= set("|-: "))) \
                and NUMBER.search(s) and not PLACEHOLDER.search(s):
            count += 1
    return count


def lint(kind: str, paths: list[Path], minimum: int = 0, all_patterns: bool = False,
         strict: bool = False) -> list[str]:
    errors: list[str] = []
    texts = []
    for p in paths:
        if not p.is_file():
            errors.append(f"file not found: {p.name}")
            continue
        texts.append(p.read_text(encoding="utf-8"))
    if errors:
        return errors
    text = "\n".join(texts)
    if kind in SECTIONS:
        errors += check_sections(kind, text)
    elif kind == "ears":
        errors += check_ears(text, minimum or 1, all_patterns)
    elif kind == "nfr":
        n = count_numeric_items(text)
        if n < (minimum or 5):
            errors.append(f"found {n} measurable items, need >= {minimum or 5}")
    else:
        errors.append(f"unknown kind: {kind}")
    if strict and PLACEHOLDER.search(text):
        errors.append("placeholder left in document (TODO or <...>)")
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=sorted(list(SECTIONS) + ["ears", "nfr"]))
    ap.add_argument("files", nargs="+")
    ap.add_argument("--min", type=int, default=0)
    ap.add_argument("--all-patterns", action="store_true")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    errors = lint(a.kind, [Path(f) for f in a.files], a.min, a.all_patterns, a.strict)
    for e in errors:
        print(f"FAIL {a.kind}: {e}".encode("ascii", "backslashreplace").decode("ascii"))
    if not errors:
        print(f"PASS {a.kind}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
