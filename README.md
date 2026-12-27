<!-- top -->
<a href="https://enoch-nemili.github.io/codeagent-ai/"><img src="docs/social-preview.png" alt="CodeAgent" width="100%"></a>

# CodeAgent

A team of AI reviewers that checks GitHub pull requests for bugs, style and security problems.

**Result:** bugs caught rose from 50% to 75% after testing exposed two flaws in the pipeline.

**[Open the website](https://enoch-nemili.github.io/codeagent-ai/)** · [All my projects](https://enoch-nemili.github.io/)

---

**Multi-agent AI code review system** that analyzes GitHub pull requests using specialized AI agents for logic bugs, style issues, and security vulnerabilities.

[![CI](https://github.com/Enoch-Nemili/codeagent-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/Enoch-Nemili/codeagent-ai/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://opensource.org/licenses/MIT)
[![Release](https://img.shields.io/github/v/release/Enoch-Nemili/codeagent-ai)](https://github.com/Enoch-Nemili/codeagent-ai/releases)

**[▶ Try the live demo](https://enoch-nemili.github.io/codeagent-ai/)**: watch three review agents and the orchestrator work through a pull request; the merge and ranking run the real Python code in your browser.

## Architecture

CodeAgent uses a **fan-out/fan-in multi-agent architecture** powered by [LangGraph](https://github.com/langchain-ai/langgraph). Three specialist agents review code in parallel, and an orchestrator merges their findings into a single prioritized report.

```
                    ┌──────────────┐
                    │  GitHub PR   │
                    │  (diff +     │
                    │   context)   │
                    └──────┬───────┘
                           │
                    ┌──────▼───────┐
                    │ Orchestrator │
                    │  (routes &   │
                    │   merges)    │
                    └──┬───┬───┬───┘
                       │   │   │
              ┌────────┘   │   └────────┐
              ▼            ▼            ▼
        ┌──────────┐ ┌──────────┐ ┌──────────┐
        │  Logic   │ │  Style   │ │ Security │
        │  Agent   │ │  Agent   │ │  Agent   │
        │          │ │          │ │          │
        │ bugs,    │ │ naming,  │ │ SQLi,    │
        │ edge     │ │ patterns,│ │ XSS,     │
        │ cases    │ │ idioms   │ │ secrets  │
        └────┬─────┘ └────┬─────┘ └────┬─────┘
             │             │             │
             └─────────┬───┘─────────────┘
                       │
              ┌────────▼────────┐
              │  Final Report   │
              │  (deduplicated, │
              │   prioritized)  │
              └────────┬────────┘
                       │
              ┌────────▼────────┐
              │  Post to PR as  │
              │  review comment │
              └─────────────────┘
```

## Agents

| Agent | Focus | Example Findings |
|-------|-------|-----------------|
| **Logic Agent** | Bugs, edge cases, error handling | Off-by-one errors, null references, unhandled exceptions |
| **Style Agent** | Code quality, readability, best practices | Poor naming, high complexity, code duplication |
| **Security Agent** | Vulnerabilities, security risks | SQL injection, hardcoded secrets, path traversal |
| **Orchestrator** | Deduplication, prioritization, reporting | Merges overlapping findings, assigns final severity |

## Quick Start

### Prerequisites

- Python 3.11+
- An OpenAI API key (GPT-4o-mini recommended for cost efficiency), **or** a free local model: run [Ollama](https://ollama.com) and set `LLM_BASE_URL=http://localhost:11434/v1` and `LLM_MODEL=qwen2.5:7b`. Any OpenAI-compatible server works
- A GitHub fine-grained personal access token with *Pull requests: Read and write* on the repos you review

### Installation

```bash
# Clone the repo
git clone https://github.com/Enoch-Nemili/codeagent-ai.git
cd codeagent-ai

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -e ".[dev]"

# Configure environment
cp .env.example .env
# Edit .env with your API keys
```

### Usage

```bash
# Review a pull request
codeagent review https://github.com/owner/repo/pull/123

# Review and post comments to the PR
codeagent review https://github.com/owner/repo/pull/123 --post

# Verbose output with detailed findings
codeagent review https://github.com/owner/repo/pull/123 -v

# Verify your configuration
codeagent check-config
```

### Example Output

```
╭──────────────────────────────────╮
│ 🔍 CodeAgent                    │
│ Reviewing: owner/repo#123       │
╰──────────────────────────────────╯

⚠️ Found 2 critical issue(s) that should be addressed before merging.
Review identified 7 total findings across logic, style, and security.

┌──────────────┬───────┐
│ Severity     │ Count │
├──────────────┼───────┤
│ 🔴 Critical  │     2 │
│ 🟡 Warning   │     3 │
│ 💡 Suggestion │     2 │
└──────────────┴───────┘
```

## Benchmark: does it find real bugs?

A review tool is only useful if it catches bugs without burying them in false alarms, so CodeAgent ships with a benchmark instead of a claim.

- **26 small files** in [`bench/cases.yaml`](bench/cases.yaml): 10 with a seeded security bug (SQL injection, path traversal, unsafe `pickle`/`yaml`, command injection, XSS, MD5 passwords, missing authorization, TLS verification off, a hardcoded token), 10 with a seeded logic bug (off-by-one, `None` dereference, mutable default, boundary check, integer division, resource leak, operator precedence, unlocked counter, mutating a dict while iterating, wrong sort order), and **6 clean files** written to tempt false alarms (parameterized SQL, `subprocess` with a list, `yaml.safe_load`, a locked counter, a secret read from the environment).
- Each bug is labelled by a code snippet, not a line number, and the code has no hint comments, so the model sees ordinary code.
- A finding **catches** a bug when its category is the right kind (logic or security) and it points within 3 lines. "Any line" recall drops the line requirement, separating *missed it* from *found it, wrong line*.
- **Specialists vs generalist:** the same model reviews every file twice, once with the production logic and security agents and once with a single combined prompt. That tests this project's core design choice directly.
- It also counts findings the pipeline **silently drops** because the model used a category outside the schema.

```bash
ollama pull qwen2.5:7b
LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=qwen2.5:7b LLM_TEMPERATURE=0 codeagent bench
```

Results, with every finding, are saved to `bench/results.json` and summarized in [`bench/RESULTS.md`](bench/RESULTS.md).

### Results: three runs, two fixes

`qwen2.5:7b` on Ollama, temperature 0, 20 seeded bugs and 6 clean files. Each run's full output is in [`bench/runs/`](bench/runs/).

| Run | What changed | Specialists: caught / precision | Generalist: caught / precision | Findings dropped |
|---|---|---|---|---|
| [1](bench/runs/1-baseline.md) | Baseline | 10/20 (50%) / 67% | 8/20 (40%) / 62% | 2 per mode |
| [2](bench/runs/2-category-fix.md) | Added missing categories; unknown ones kept, not dropped | 11/20 (55%) / 79% | 8/20 (40%) / 67% | 0 |
| [3](bench/runs/3-numbered-lines.md) | Agents see the file with line numbers | **15/20 (75%)** / 65% | 12/20 (60%) / **92%** | 0 |

What the benchmark found:

- **CodeAgent was throwing away correct findings.** The prompts asked agents to look for command injection, weak crypto, authorization gaps and resource leaks, but the result schema had no category for them, so validation deleted the right answers. Fixed in [#10](https://github.com/Enoch-Nemili/codeagent-ai/pull/10), with a test that every category a prompt offers exists in the schema.
- **Models can't count lines.** Some bugs were found but reported at the wrong line (a hardcoded token at line 12 instead of 4). Showing the file with line numbers ([#12](https://github.com/Enoch-Nemili/codeagent-ai/pull/12)) raised recall by 20 points in both modes, the biggest single gain.
- **Specialists vs one prompt is a trade-off, not a clear win.** Specialists caught more bugs in all three runs, most clearly logic bugs (70% vs 40% in run 3). The single generalist prompt is far more precise (92% vs 65%: 1 false alarm against 8) and used less model time (70 s vs 123 s in run 3). A real deployment could run specialists and filter their findings, or tune the logic agent's precision.
- **Caveats.** 20 bugs is a small set, and individual cases flip between runs when prompt wording changes, so gaps of 2–3 bugs are within noise. Missed in every run by both modes: the mutable default argument, the unlocked counter, mutating a dict while iterating, and the missing authorization check.

## Development

```bash
# Run tests
pytest tests/ -v

# Run linter
ruff check codeagent/ tests/

# Run type checker
mypy codeagent/ --ignore-missing-imports
```

## Project Structure

```
codeagent/
├── agents/           # Specialist review agents
│   ├── base.py       # Shared agent utilities
│   ├── logic_agent.py
│   ├── style_agent.py
│   ├── security_agent.py
│   └── orchestrator.py
├── graph/            # LangGraph workflow
│   ├── state.py
│   └── workflow.py
├── github/           # GitHub API integration
│   ├── fetcher.py    # PR diff retrieval
│   └── commenter.py  # Review comment posting
├── models/           # Pydantic schemas
│   ├── findings.py   # Finding & ReviewReport
│   └── state.py      # Shared ReviewState
├── cli.py            # Click CLI entry point
└── config.py         # Configuration management
```

## Tech Stack

- **[LangGraph](https://github.com/langchain-ai/langgraph)** — Graph-based agent orchestration with parallel execution
- **[OpenAI GPT-4o-mini](https://openai.com/)** — LLM backbone for each specialist agent
- **[PyGithub](https://github.com/PyGithub/PyGithub)** — GitHub API integration for PR fetching and commenting
- **[Pydantic](https://docs.pydantic.dev/)** — Structured output validation and data models
- **[Click](https://click.palletsprojects.com/)** + **[Rich](https://rich.readthedocs.io/)** — CLI interface with formatted output
- **[Pytest](https://docs.pytest.org/)** — Testing framework with coverage reporting
- **[Ruff](https://docs.astral.sh/ruff/)** — Fast Python linter and formatter

## Design Decisions

**Why LangGraph over CrewAI?** LangGraph provides fine-grained control over error handling with per-node retries, built-in checkpointing for resumable reviews, and first-class support for parallel agent execution — all critical for a reliable code review pipeline.

**Why structured output?** Each agent returns findings as validated Pydantic models rather than free-form text. This ensures consistent formatting, enables programmatic deduplication, and makes the review parseable for downstream integrations.

**Why fan-out/fan-in?** The three agents run in parallel, so review time is set by the slowest agent rather than the sum of all three (expected to be up to ~3x faster; not yet benchmarked). The orchestrator's deduplication step prevents the same issue from being reported by multiple agents.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md) and [SECURITY.md](SECURITY.md).

## Contact

**Nemili Enoch Das**, MS Computer Science @ George Washington University. Open to full-time and early-career software engineering roles in AI infrastructure, backend and ML systems.

- Email: [enoch.das@gmail.com](mailto:enoch.das@gmail.com)
- GitHub: [@Enoch-Nemili](https://github.com/Enoch-Nemili)
- LinkedIn: [enoch-nemili](https://www.linkedin.com/in/enoch-nemili/)

## License

MIT
