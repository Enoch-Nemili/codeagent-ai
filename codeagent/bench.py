"""Benchmark: does CodeAgent find seeded bugs, and do specialists beat one generalist?

Each case is a small file with at most one seeded logic or security bug (see
``bench/cases.yaml``). The same model reviews every file twice:

* ``specialists``: the production logic and security agents, as CodeAgent runs them;
* ``generalist``: one prompt asked to find both kinds of issue (the baseline the
  README's "specialists instead of one generic prompt" claim is measured against).

A finding *catches* a bug when its category is of the right kind (logic or security)
and it points within ``LINE_TOLERANCE`` lines of the bug. ``loose`` recall drops the
line requirement, which separates "missed the bug" from "found it, wrong line".
Style findings are not scored: no style issues are seeded.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from codeagent.models.findings import Category, Finding

LINE_TOLERANCE = 3

SECURITY_CATEGORIES = {
    Category.SQL_INJECTION,
    Category.XSS,
    Category.HARDCODED_SECRET,
    Category.INPUT_VALIDATION,
    Category.INSECURE_DESERIALIZATION,
    Category.PATH_TRAVERSAL,
    Category.DEPENDENCY_RISK,
    Category.COMMAND_INJECTION,
    Category.INSECURE_CRYPTO,
    Category.MISSING_AUTHORIZATION,
}
LOGIC_CATEGORIES = {
    Category.BUG,
    Category.EDGE_CASE,
    Category.NULL_REFERENCE,
    Category.OFF_BY_ONE,
    Category.RACE_CONDITION,
    Category.TYPE_ERROR,
    Category.RESOURCE_LEAK,
}

GENERALIST_PROMPT = """You are a senior software engineer doing code review.
Review the code diff and identify logic bugs and security vulnerabilities.

Look for logic errors (off-by-one, None references, edge cases, race conditions, wrong
boolean logic, type bugs, resource leaks) and security issues (SQL injection, XSS,
hardcoded secrets, insecure deserialization, path traversal, command injection, missing
authorization, weak cryptography).

For each finding, assess your confidence from 0.0 to 1.0. Only report findings you're at least 50% confident about.

Respond with a JSON array of findings. Each finding must have exactly these fields:
{
    "file": "path/to/file.py",
    "line": 42,
    "severity": "critical" | "warning" | "suggestion",
    "category": "bug" | "edge-case" | "null-reference" | "off-by-one" | "race-condition" | "type-error" | "resource-leak" | "sql-injection" | "xss" | "hardcoded-secret" | "input-validation" | "insecure-deserialization" | "path-traversal" | "dependency-risk" | "command-injection" | "insecure-crypto" | "missing-authorization",
    "message": "Clear explanation of the issue",
    "suggestion": "Concrete fix recommendation",
    "confidence": 0.85
}

If you find no issues, respond with an empty array: []
Do NOT wrap the JSON in markdown code blocks. Return ONLY the JSON array."""


@dataclass
class SeededBug:
    line: int
    kind: str  # "logic" | "security"
    categories: list[str]


@dataclass
class BenchCase:
    id: str
    file: str
    code: str
    bug: SeededBug | None

    @property
    def diff(self) -> str:
        """The file as a pull request that adds it."""
        lines = self.code.rstrip("\n").split("\n")
        body = "\n".join("+" + ln for ln in lines)
        return f"--- /dev/null\n+++ b/{self.file}\n@@ -0,0 +1,{len(lines)} @@\n{body}\n"


def load_cases(path: str | Path) -> list[BenchCase]:
    """Load cases, turning each bug's snippet into its line number."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    cases: list[BenchCase] = []
    seen: set[str] = set()
    for item in raw["cases"]:
        if item["id"] in seen:
            raise ValueError(f"duplicate case id: {item['id']}")
        seen.add(item["id"])
        bug = None
        if item.get("bug"):
            b = item["bug"]
            hits = [i for i, ln in enumerate(item["code"].split("\n"), 1) if b["snippet"] in ln]
            if len(hits) != 1:
                raise ValueError(
                    f"{item['id']}: snippet must appear on exactly one line, found {len(hits)}"
                )
            if b["kind"] not in ("logic", "security"):
                raise ValueError(f"{item['id']}: kind must be logic or security")
            bug = SeededBug(line=hits[0], kind=b["kind"], categories=list(b["categories"]))
        cases.append(BenchCase(id=item["id"], file=item["file"], code=item["code"], bug=bug))
    return cases


def kind_of(finding: Finding) -> str:
    """logic, security or style, from the category the agent reported."""
    if finding.category in SECURITY_CATEGORIES:
        return "security"
    if finding.category in LOGIC_CATEGORIES:
        return "logic"
    return "style"


def catches(finding: Finding, case: BenchCase, strict: bool = True) -> bool:
    bug = case.bug
    if bug is None or kind_of(finding) != bug.kind:
        return False
    if not strict:
        return True
    return finding.file.lstrip("./") == case.file and abs(finding.line - bug.line) <= LINE_TOLERANCE


@dataclass
class CaseResult:
    id: str
    kind: str  # logic | security | clean
    caught: bool
    caught_loose: bool
    category_ok: bool
    false_alarms: int
    latency_s: float
    findings: list[dict] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)


def score_case(case: BenchCase, findings: list[Finding], latency_s: float, stats: dict) -> CaseResult:
    scored = [f for f in findings if kind_of(f) != "style"]
    hits = [f for f in scored if catches(f, case)]
    return CaseResult(
        id=case.id,
        kind=case.bug.kind if case.bug else "clean",
        caught=bool(hits),
        caught_loose=any(catches(f, case, strict=False) for f in scored),
        category_ok=any(f.category.value in case.bug.categories for f in hits) if case.bug else False,
        false_alarms=len(scored) - len(hits),
        latency_s=round(latency_s, 2),
        findings=[f.model_dump(mode="json") for f in findings],
        stats=stats,
    )


def summarize(results: list[CaseResult]) -> dict[str, Any]:
    buggy = [r for r in results if r.kind != "clean"]
    clean = [r for r in results if r.kind == "clean"]
    caught = sum(r.caught for r in buggy)
    true_pos = caught  # one seeded bug per file: a file counts once however many hits
    flagged = sum(r.false_alarms for r in results) + true_pos

    def rate(n: int, d: int) -> float | None:
        return round(n / d, 3) if d else None

    by_kind = {
        k: rate(sum(r.caught for r in buggy if r.kind == k), sum(1 for r in buggy if r.kind == k))
        for k in ("logic", "security")
    }
    dropped = sum(r.stats.get("invalid", 0) for r in results)
    remapped = sum(len(r.stats.get("remapped_categories", [])) for r in results)
    rejected: dict[str, int] = {}
    for r in results:
        for c in r.stats.get("rejected_categories", []):
            rejected[c] = rejected.get(c, 0) + 1
    return {
        "cases": len(results),
        "seeded_bugs": len(buggy),
        "recall": rate(caught, len(buggy)),
        "recall_loose": rate(sum(r.caught_loose for r in buggy), len(buggy)),
        "recall_by_kind": by_kind,
        "precision": rate(true_pos, flagged),
        "category_accuracy": rate(sum(r.category_ok for r in buggy if r.caught), caught),
        "false_alarms": sum(r.false_alarms for r in results),
        "clean_files_flagged": sum(1 for r in clean if r.false_alarms),
        "clean_files": len(clean),
        "dropped_invalid_findings": dropped,
        "remapped_categories": remapped,
        "rejected_categories": dict(sorted(rejected.items(), key=lambda kv: -kv[1])),
        "unparseable_responses": sum(r.stats.get("unparseable", 0) for r in results),
        "latency_s_total": round(sum(r.latency_s for r in results), 1),
    }


ReviewFn = Callable[[str, dict[str, str], dict], list[Finding]]


def run_mode(
    cases: list[BenchCase],
    reviewers: list[ReviewFn],
    progress: Callable[[int, CaseResult], None] | None = None,
) -> tuple[list[CaseResult], dict[str, Any]]:
    """Run every case through the reviewers (one per agent) and score the findings.

    Reviewers run one after another so each call's latency is measured on its own; the
    production graph runs them in parallel.
    """
    results: list[CaseResult] = []
    for i, case in enumerate(cases, 1):
        stats: dict[str, Any] = {}
        findings: list[Finding] = []
        start = time.perf_counter()
        for review in reviewers:
            findings += review(case.diff, {case.file: case.code}, stats)
        result = score_case(case, findings, time.perf_counter() - start, stats)
        results.append(result)
        if progress:
            progress(i, result)
    return results, summarize(results)


def production_reviewers(config) -> dict[str, list[ReviewFn]]:
    """The two modes, wired to the real agents and model from ``config``."""
    from codeagent.agents.base import run_agent
    from codeagent.agents.logic_agent import run_logic_agent
    from codeagent.agents.security_agent import run_security_agent

    def generalist(diff: str, files: dict[str, str], stats: dict) -> list[Finding]:
        return run_agent(config, GENERALIST_PROMPT, diff, files, "logic", stats)

    return {
        "specialists": [
            lambda d, f, s: run_logic_agent(config, d, f, s),
            lambda d, f, s: run_security_agent(config, d, f, s),
        ],
        "generalist": [generalist],
    }


def markdown(model: str, summaries: dict[str, dict[str, Any]]) -> str:
    """A results table for the README."""

    def pct(v: float | None) -> str:
        return "–" if v is None else f"{v:.0%}"

    modes = list(summaries)
    first = summaries[modes[0]]
    rows = [
        ("Bugs caught (within ±3 lines)", lambda s: f"{pct(s['recall'])} ({round(s['recall'] * s['seeded_bugs']) if s['recall'] is not None else 0}/{s['seeded_bugs']})"),
        ("Bugs caught, any line", lambda s: pct(s["recall_loose"])),
        ("Logic bugs caught", lambda s: pct(s["recall_by_kind"]["logic"])),
        ("Security bugs caught", lambda s: pct(s["recall_by_kind"]["security"])),
        ("Precision", lambda s: pct(s["precision"])),
        ("False alarms (total)", lambda s: str(s["false_alarms"])),
        ("Clean files flagged", lambda s: f"{s['clean_files_flagged']}/{s['clean_files']}"),
        ("Findings dropped by schema validation", lambda s: str(s["dropped_invalid_findings"])),
        ("Unknown categories kept under a fallback", lambda s: str(s.get("remapped_categories", 0))),
        ("Model time, all cases", lambda s: f"{s['latency_s_total']} s"),
    ]
    out = [
        f"Model `{model}`, {first['cases']} files ({first['seeded_bugs']} with one seeded bug, "
        f"{first['clean_files']} clean), temperature from config.",
        "",
        "| | " + " | ".join(modes) + " |",
        "|---" * (len(modes) + 1) + "|",
    ]
    out += [f"| {label} | " + " | ".join(fn(summaries[m]) for m in modes) + " |" for label, fn in rows]
    for m in modes:
        rej = summaries[m]["rejected_categories"]
        if rej:
            out += ["", f"{m}: rejected categories " + ", ".join(f"`{k}` ×{v}" for k, v in rej.items())]
    return "\n".join(out)


def save(path: str | Path, model: str, runs: dict[str, tuple[list[CaseResult], dict]]) -> None:
    import json

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "model": model,
        "line_tolerance": LINE_TOLERANCE,
        "modes": {m: {"summary": s, "cases": [asdict(r) for r in res]} for m, (res, s) in runs.items()},
    }
    Path(path).write_text(json.dumps(payload, indent=2), encoding="utf-8")
