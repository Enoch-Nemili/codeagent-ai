"""Base agent utilities shared across all specialist agents."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import SecretStr, ValidationError

from codeagent.config import Config
from codeagent.models.findings import Category, Finding

# When a model invents a category outside the schema (e.g. "logic-error"), the finding is
# kept under the agent's general category instead of being thrown away.
FALLBACK_CATEGORY = {
    "logic": Category.BUG,
    "security": Category.INPUT_VALIDATION,
    "style": Category.BEST_PRACTICE,
}
_KNOWN_CATEGORIES = {c.value for c in Category}


def create_llm(config: Config) -> ChatOpenAI:
    """Create a configured LLM instance."""
    # A local OpenAI-compatible server (Ollama, vLLM) ignores the key, but the client requires one.
    key = config.openai_api_key or ("local" if config.llm_base_url else "")
    return ChatOpenAI(
        model=config.llm_model,
        temperature=config.llm_temperature,
        api_key=SecretStr(key),  # SecretStr keeps the key out of reprs and logs
        base_url=config.llm_base_url or None,
        timeout=300,
    )


def number_lines(code: str) -> str:
    """Prefix each line with its 1-based number so the model doesn't have to count."""
    lines = code.split("\n")
    width = len(str(len(lines)))
    return "\n".join(f"{i:>{width}} | {line}" for i, line in enumerate(lines, 1))


def run_agent(
    config: Config,
    system_prompt: str,
    diff: str,
    file_contents: dict[str, str],
    agent_name: str,
    stats: dict[str, Any] | None = None,
) -> list[Finding]:
    """Run a specialist agent and return its findings.

    Args:
        config: Application configuration
        system_prompt: The agent's specialized system prompt
        diff: The PR diff to review
        file_contents: Full file contents for context
        agent_name: Name of the agent ('logic', 'style', or 'security')
        stats: Optional dict that receives counts of what was parsed, rejected and filtered

    Returns:
        List of validated findings, capped at max_findings_per_agent
    """
    llm = create_llm(config)

    # Build the context message
    context_parts = [f"## Pull Request Diff\n\n```diff\n{diff}\n```\n"]
    for filename, content in file_contents.items():
        numbered = number_lines(content[:5000])
        context_parts.append(
            f"## Full file: {filename} (each line starts with its line number; "
            f"use these numbers in the \"line\" field)\n\n```\n{numbered}\n```\n"
        )
    context = "\n".join(context_parts)

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=context),
    ]

    response = llm.invoke(messages)

    # Parse the structured output
    findings = _parse_findings(response.content, agent_name, stats)

    # Cap findings and filter low-confidence ones
    confident = [f for f in findings if f.confidence >= 0.5]
    kept = confident[: config.max_findings_per_agent]
    if stats is not None:
        stats["low_confidence"] = stats.get("low_confidence", 0) + len(findings) - len(confident)
        stats["over_cap"] = stats.get("over_cap", 0) + len(confident) - len(kept)
    return kept


def _parse_findings(
    response_text: Any, agent_name: str, stats: dict[str, Any] | None = None
) -> list[Finding]:
    """Parse LLM response into validated Finding objects.

    Expects the LLM to return a JSON array of finding objects.
    Gracefully handles malformed output. When ``stats`` is given, it records how many
    items were unparseable or failed validation, and which categories were rejected,
    so silent drops can be measured.
    """
    if stats is None:
        stats = {}
    if not isinstance(response_text, str):
        stats["unparseable"] = stats.get("unparseable", 0) + 1
        return []

    # Try to extract JSON from the response
    text = response_text.strip()

    # Handle markdown code blocks
    if "```json" in text:
        start = text.index("```json") + 7
        end = text.index("```", start)
        text = text[start:end].strip()
    elif "```" in text:
        start = text.index("```") + 3
        end = text.index("```", start)
        text = text[start:end].strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # Try to find a JSON array in the response
        bracket_start = text.find("[")
        bracket_end = text.rfind("]")
        if bracket_start != -1 and bracket_end != -1:
            try:
                data = json.loads(text[bracket_start : bracket_end + 1])
            except json.JSONDecodeError:
                stats["unparseable"] = stats.get("unparseable", 0) + 1
                return []
        else:
            stats["unparseable"] = stats.get("unparseable", 0) + 1
            return []

    if not isinstance(data, list):
        data = [data]

    findings: list[Finding] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        # Inject the agent name
        item["agent"] = agent_name
        category = item.get("category")
        if category not in _KNOWN_CATEGORIES and agent_name in FALLBACK_CATEGORY:
            remapped = stats.setdefault("remapped_categories", [])
            remapped.append(str(category))
            item["category"] = FALLBACK_CATEGORY[agent_name].value
        try:
            findings.append(Finding.model_validate(item))
        except ValidationError:
            # Skip malformed findings, but record them so the drop is measurable
            stats["invalid"] = stats.get("invalid", 0) + 1
            rejected = stats.setdefault("rejected_categories", [])
            rejected.append(str(item.get("category")))
            continue

    return findings
