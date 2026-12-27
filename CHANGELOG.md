# Changelog

All notable changes to CodeAgent. Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-26

Measured against known bugs for the first time, and fixed what that exposed. The share of planted bugs caught rose from 50% to 75%.

### Added
- Benchmark with 20 planted bugs and 6 clean files, comparing the specialist team with one all-in-one prompt (#8). Results for three runs are in `bench/RESULTS.md` (#14).

### Fixed
- Correct findings were silently thrown away when their category wasn't in the schema. Missing categories were added, and unknown ones are now kept (#10).
- Agents reported bugs on the wrong line because they had to count lines. They now see line numbers (#12).

### Known trade-off
- The specialist team catches more bugs than a single prompt (75% vs 60%) but raises more false alarms (65% vs 92% precision).

## [0.1.0] - 2026-10-09

First release.

### Added
- **Multi-agent review** of GitHub pull requests: logic, style and security specialist agents run in parallel (LangGraph fan-out/fan-in), and an orchestrator deduplicates findings and assigns final severity.
- **Structured findings**: every agent returns validated Pydantic models, so reports are consistent and machine-readable.
- **GitHub integration** (PyGithub): fetch PR diffs, and optionally post the review as a PR comment (`--post`).
- **CLI** (Click + Rich): `codeagent review <pr-url>`, `--verbose`, `codeagent check-config`.
- 28 tests (agents, fetcher, models, orchestrator) and CI running ruff, mypy and pytest with coverage.

[0.2.0]: https://github.com/Enoch-Nemili/codeagent-ai/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Enoch-Nemili/codeagent-ai/releases/tag/v0.1.0
