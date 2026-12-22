"""Tests for the seeded-bug benchmark: labels, matching, scoring and the CLI."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from codeagent import bench
from codeagent.bench import BenchCase, SeededBug, load_cases, run_mode, summarize
from codeagent.models.findings import Finding

CASES = "bench/cases.yaml"


def finding(file: str, line: int, category: str, agent: str = "logic") -> Finding:
    return Finding(
        file=file,
        line=line,
        severity="warning",
        category=category,
        agent=agent,
        message="m",
        suggestion="s",
        confidence=0.9,
    )


def test_real_cases_load_with_one_line_per_bug():
    cases = load_cases(CASES)
    assert len(cases) == 26
    kinds = [c.bug.kind if c.bug else "clean" for c in cases]
    assert kinds.count("security") == 10
    assert kinds.count("logic") == 10
    assert kinds.count("clean") == 6
    for c in cases:
        if c.bug:
            assert 1 <= c.bug.line <= len(c.code.split("\n"))


def test_case_code_never_hints_at_the_answer():
    for c in load_cases(CASES):
        lowered = c.code.lower()
        assert "# bug" not in lowered
        assert "vulnerab" not in lowered
        assert "todo" not in lowered


def test_snippet_must_match_exactly_one_line(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(
        "cases:\n  - id: x\n    file: a.py\n    code: |\n      x = 1\n      x = 1\n"
        "    bug: {snippet: 'x = 1', kind: logic, categories: [bug]}\n"
    )
    with pytest.raises(ValueError, match="exactly one line"):
        load_cases(p)


def test_duplicate_ids_and_bad_kind_are_rejected(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("cases:\n  - {id: a, file: a.py, code: 'x', bug: null}\n  - {id: a, file: b.py, code: 'y', bug: null}\n")
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(p)
    p.write_text("cases:\n  - id: a\n    file: a.py\n    code: 'x = 1'\n    bug: {snippet: 'x', kind: style, categories: []}\n")
    with pytest.raises(ValueError, match="kind"):
        load_cases(p)


def test_diff_adds_every_line():
    c = BenchCase(id="a", file="pkg/a.py", code="one\ntwo\n", bug=None)
    assert c.diff == "--- /dev/null\n+++ b/pkg/a.py\n@@ -0,0 +1,2 @@\n+one\n+two\n"


def test_matching_needs_right_kind_and_nearby_line():
    c = BenchCase(id="a", file="a.py", code="", bug=SeededBug(line=10, kind="security", categories=["xss"]))
    assert bench.catches(finding("a.py", 12, "xss"), c)
    assert bench.catches(finding("./a.py", 7, "input-validation"), c)
    assert not bench.catches(finding("a.py", 14, "xss"), c)  # too far
    assert bench.catches(finding("a.py", 40, "xss"), c, strict=False)
    assert not bench.catches(finding("a.py", 10, "bug"), c)  # logic category for a security bug
    assert not bench.catches(finding("b.py", 10, "xss"), c)
    clean = BenchCase(id="c", file="a.py", code="", bug=None)
    assert not bench.catches(finding("a.py", 1, "bug"), clean)


def test_scoring_counts_false_alarms_and_ignores_style():
    bug = BenchCase(id="b", file="a.py", code="", bug=SeededBug(line=5, kind="logic", categories=["off-by-one"]))
    clean = BenchCase(id="c", file="c.py", code="", bug=None)
    fakes = {
        "b": [finding("a.py", 5, "off-by-one"), finding("a.py", 1, "edge-case"), finding("a.py", 2, "naming", "style")],
        "c": [finding("c.py", 3, "sql-injection", "security")],
    }

    def reviewer(diff, files, stats):
        stats["invalid"] = stats.get("invalid", 0) + 1
        stats.setdefault("rejected_categories", []).append("command-injection")
        return fakes["b" if "a.py" in files else "c"]

    seen = []
    results, s = run_mode([bug, clean], [reviewer], progress=lambda i, r: seen.append(r.id))
    assert seen == ["b", "c"]
    assert results[0].caught and results[0].category_ok
    assert results[0].false_alarms == 1  # the edge-case finding; naming is style, not scored
    assert s["recall"] == 1.0
    assert s["recall_by_kind"] == {"logic": 1.0, "security": None}
    assert s["precision"] == round(1 / 3, 3)
    assert s["clean_files_flagged"] == 1
    assert s["dropped_invalid_findings"] == 2
    assert s["rejected_categories"] == {"command-injection": 2}


def test_summary_of_misses():
    bug = BenchCase(id="b", file="a.py", code="", bug=SeededBug(line=5, kind="logic", categories=["bug"]))
    results, s = run_mode([bug], [lambda d, f, st: [finding("a.py", 30, "bug")]])
    assert not results[0].caught and results[0].caught_loose
    assert s["recall"] == 0.0 and s["recall_loose"] == 1.0
    assert s["category_accuracy"] is None
    assert summarize([])["recall"] is None


def test_cli_bench_with_fake_model(tmp_path, monkeypatch):
    from codeagent import cli as cli_mod

    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("LLM_MODEL", "fake")

    def fake_reviewers(config):
        def rev(diff, files, stats):
            return []
        return {"specialists": [rev, rev], "generalist": [rev]}

    monkeypatch.setattr(bench, "production_reviewers", fake_reviewers)
    out, md = tmp_path / "r.json", tmp_path / "R.md"
    res = CliRunner().invoke(cli_mod.main, ["bench", "--cases", CASES, "--out", str(out), "--markdown", str(md)])
    assert res.exit_code == 0, res.output
    data = json.loads(out.read_text())
    assert set(data["modes"]) == {"specialists", "generalist"}
    assert data["modes"]["generalist"]["summary"]["recall"] == 0.0
    text = md.read_text()
    assert "| | specialists | generalist |" in text and "0/20" in text


def test_cli_bench_needs_a_model(monkeypatch):
    from codeagent import cli as cli_mod

    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setattr("codeagent.config.load_dotenv", lambda: None)
    res = CliRunner().invoke(cli_mod.main, ["bench", "--cases", CASES])
    assert res.exit_code == 1


def test_production_reviewers_wire_the_real_agents(monkeypatch):
    from codeagent.agents import base
    from codeagent.config import Config

    calls = []

    def fake_run_agent(config, system_prompt, diff, file_contents, agent_name, stats=None):
        calls.append((agent_name, system_prompt[:40]))
        return []

    monkeypatch.setattr(base, "run_agent", fake_run_agent)
    monkeypatch.setattr("codeagent.agents.logic_agent.run_agent", fake_run_agent)
    monkeypatch.setattr("codeagent.agents.security_agent.run_agent", fake_run_agent)
    revs = bench.production_reviewers(Config(llm_base_url="http://x"))
    for r in revs["specialists"] + revs["generalist"]:
        r("diff", {"a.py": "x"}, {})
    assert [c[0] for c in calls] == ["logic", "security", "logic"]
    assert "generalist" not in calls[2][1] and calls[2][1].startswith("You are a senior software engineer doing")


def test_parse_findings_keeps_unknown_categories_and_records_drops():
    from codeagent.agents.base import _parse_findings

    stats: dict = {}
    item = {"file": "a.py", "severity": "critical", "message": "m", "suggestion": "s", "confidence": 0.9}
    text = json.dumps(
        [
            {**item, "line": 1, "category": "command-injection"},  # in the schema now
            {**item, "line": 2, "category": "logic-error"},  # invented: kept as "bug"
            {**item, "line": 0, "category": "bug"},  # invalid line: dropped
        ]
    )
    found = _parse_findings(text, "logic", stats)
    assert [(f.line, f.category.value) for f in found] == [(1, "command-injection"), (2, "bug")]
    assert stats == {"remapped_categories": ["logic-error"], "invalid": 1, "rejected_categories": ["bug"]}
    sec = _parse_findings(json.dumps([{**item, "line": 3, "category": "weak-crypto"}]), "security", {})
    assert sec[0].category.value == "input-validation"
    assert _parse_findings("no json here", "security", stats) == []
    assert _parse_findings(None, "security", stats) == []
    assert stats["unparseable"] == 2


def test_every_category_a_prompt_offers_is_in_the_schema():
    import re

    from codeagent.agents import logic_agent, security_agent, style_agent
    from codeagent.models.findings import Category

    known = {c.value for c in Category}
    for mod in (logic_agent, security_agent, style_agent, bench):
        prompt = getattr(mod, "SYSTEM_PROMPT", None) or bench.GENERALIST_PROMPT
        line = next(ln for ln in prompt.splitlines() if '"category":' in ln)
        offered = set(re.findall(r'"([a-z-]+)"', line.split(":", 1)[1]))
        assert offered <= known, offered - known


def test_run_agent_counts_low_confidence_and_cap(monkeypatch):
    from codeagent.agents import base
    from codeagent.config import Config

    items = [
        {"file": "a.py", "line": i, "severity": "warning", "category": "bug",
         "message": "m", "suggestion": "s", "confidence": c}
        for i, c in enumerate([0.9, 0.8, 0.2], 1)
    ]

    class FakeLLM:
        def invoke(self, messages):
            class R:
                content = json.dumps(items)
            return R()

    monkeypatch.setattr(base, "create_llm", lambda config: FakeLLM())
    stats: dict = {}
    out = base.run_agent(Config(max_findings_per_agent=1), "p", "d", {"a.py": "x"}, "logic", stats)
    assert len(out) == 1
    assert stats == {"low_confidence": 1, "over_cap": 1}


def test_local_base_url_needs_no_api_key():
    from codeagent.agents.base import create_llm
    from codeagent.config import Config

    cfg = Config(llm_base_url="http://localhost:11434/v1", llm_model="qwen2.5:7b", github_token="t")
    assert cfg.validate() == []
    llm = create_llm(cfg)
    assert str(llm.openai_api_base).startswith("http://localhost:11434")
    assert "OPENAI_API_KEY" in Config(github_token="t").validate()[0]


def test_number_lines():
    from codeagent.agents.base import number_lines

    assert number_lines("a\nb") == "1 | a\n2 | b"
    ten = number_lines("\n".join("x" * 10))
    assert ten.splitlines()[0] == " 1 | x" and ten.splitlines()[-1] == "10 | x"


def test_agent_sees_numbered_file(monkeypatch):
    from codeagent.agents import base
    from codeagent.config import Config

    seen = []

    class FakeLLM:
        def invoke(self, messages):
            seen.append(messages[1].content)

            class R:
                content = "[]"
            return R()

    monkeypatch.setattr(base, "create_llm", lambda config: FakeLLM())
    base.run_agent(Config(), "p", "diff", {"a.py": "import os\nprint(1)"}, "logic")
    assert "1 | import os\n2 | print(1)" in seen[0]
    assert "line number" in seen[0]
