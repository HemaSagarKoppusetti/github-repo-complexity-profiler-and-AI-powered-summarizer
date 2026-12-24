"""Evidence-first AI summarisation, schema validation, and citation checking."""

from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from typing import Any, Literal

import requests
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.core.prompts import SYSTEM_PROMPT

logger = logging.getLogger(__name__)


class Health(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Literal["Healthy", "Watch", "Critical"] = "Watch"
    score: int | None = Field(default=None, ge=0, le=100)
    rationale: str = "Insufficient evidence to rate repository health."


class Purpose(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = "Repository purpose was not inferable from available evidence."
    problem_solved: str = ""
    primary_functionality: list[str] = Field(default_factory=list)


class ArchitectureComponent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    responsibility: str
    files: list[str] = Field(default_factory=list)
    complexity: Literal["Low", "Medium", "High"] = "Low"


class Architecture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = "Architecture could not be determined from available evidence."
    components: list[ArchitectureComponent] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    design_observations: list[str] = Field(default_factory=list)


class Strength(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    description: str
    evidence: list[str] = Field(default_factory=list)


class Concern(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Literal["Low", "Medium", "High", "Critical"] = "Medium"
    title: str
    description: str
    evidence: list[str] = Field(default_factory=list)
    recommendation: str = ""


class KeyInsight(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    description: str
    impact: Literal["Low", "Medium", "High"] = "Medium"
    evidence: list[str] = Field(default_factory=list)


class Roadmap(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    days_30: list[str] = Field(default_factory=list, alias="30_days")
    days_60: list[str] = Field(default_factory=list, alias="60_days")
    days_90: list[str] = Field(default_factory=list, alias="90_days")


class AIReport(BaseModel):
    """Validated structured report contract returned by the analysis API."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    headline: str = "Repository analysis completed with limited evidence."
    health: Health = Field(default_factory=Health)
    purpose: Purpose = Field(default_factory=Purpose)
    architecture: Architecture = Field(default_factory=Architecture)
    strengths: list[Strength] = Field(default_factory=list)
    concerns: list[Concern] = Field(default_factory=list)
    key_insights: list[KeyInsight] = Field(default_factory=list)
    roadmap: Roadmap = Field(default_factory=Roadmap)
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_report(cls, value: Any) -> Any:
        """Normalize saved V2 reports into the current public report schema."""
        if not isinstance(value, dict):
            return value
        payload = dict(value)
        for field_name in ("strengths", "concerns", "key_insights", "limitations"):
            if payload.get(field_name) is None:
                payload[field_name] = []
        if payload.get("headline") is None:
            payload.pop("headline", None)
        purpose = payload.get("purpose")
        if isinstance(purpose, str):
            payload["purpose"] = {"summary": purpose}
        elif purpose is None:
            payload["purpose"] = {}
        if isinstance(payload.get("purpose"), dict):
            purpose_data = dict(payload["purpose"])
            if purpose_data.get("primary_functionality") is None:
                purpose_data["primary_functionality"] = []
            if purpose_data.get("summary") is None:
                purpose_data.pop("summary", None)
            if purpose_data.get("problem_solved") is None:
                purpose_data["problem_solved"] = ""
            payload["purpose"] = purpose_data

        health = payload.get("health")
        if isinstance(health, dict):
            health_data = dict(health)
            if health_data.get("rating") in {None, "At risk"}:
                health_data["rating"] = "Watch"
            if health_data.get("rationale") is None:
                health_data.pop("rationale", None)
            payload["health"] = health_data
        elif health is None:
            payload["health"] = {}

        architecture = payload.get("architecture")
        if isinstance(architecture, dict):
            architecture = dict(architecture)
            for field_name in ("components", "dependencies", "design_observations"):
                if architecture.get(field_name) is None:
                    architecture[field_name] = []
            if architecture.get("summary") is None:
                architecture.pop("summary", None)
            architecture["components"] = [
                {
                    **component,
                    "files": component.get("files") or [],
                }
                if isinstance(component, dict) else component
                for component in architecture["components"]
            ]
            old_strengths = architecture.pop("strengths", [])
            old_concerns = architecture.pop("concerns", [])
            payload["architecture"] = architecture
            if not payload.get("strengths") and old_strengths:
                payload["strengths"] = [
                    {"title": "Architecture strength", "description": str(item)}
                    for item in old_strengths
                ]
            if not payload.get("concerns") and old_concerns:
                payload["concerns"] = [
                    {
                        "severity": "Medium",
                        "title": "Architecture observation",
                        "description": str(item),
                    }
                    for item in old_concerns
                ]
        elif architecture is None:
            payload["architecture"] = {}

        legacy_risks = [
            {
                "severity": _plain_severity(item.get("severity")),
                "title": item.get("why") or "Previously identified risk",
                "description": item.get("why", ""),
                "evidence": [
                    part for part in (
                        item.get("file"),
                        item.get("why"),
                        item.get("blast_radius"),
                        item.get("failure_mode"),
                    ) if part
                ],
                "recommendation": "",
            }
            for item in (payload.get("risks") or [])
            if isinstance(item, dict)
        ]
        payload["concerns"] = [
            *[
                {"title": item[:100], "description": item}
                if isinstance(item, str) else item
                for item in payload.get("concerns", [])
            ],
            *legacy_risks,
        ]
        payload["strengths"] = [
            {"title": item[:100], "description": item}
            if isinstance(item, str)
            else {**item, "evidence": item.get("evidence") or []}
            if isinstance(item, dict)
            else item
            for item in payload.get("strengths", [])
        ]
        payload["concerns"] = [
            {**item, "evidence": item.get("evidence") or []}
            if isinstance(item, dict) else item
            for item in payload["concerns"]
        ]

        if payload.get("key_insights"):
            payload["key_insights"] = [
                {
                    "title": item.get("title", "Technical insight"),
                    "description": item.get("description")
                    or " ".join(
                        part for part in (
                            item.get("so_what", ""),
                            f"Hypothesis: {item['likely_cause']}" if item.get("likely_cause") else "",
                        ) if part
                    )
                    or item.get("title", ""),
                    "impact": item.get("impact")
                    or _impact_from_confidence(item.get("confidence")),
                    "evidence": item.get("evidence") or [],
                }
                for item in payload["key_insights"]
                if isinstance(item, dict)
            ]

        roadmap = payload.get("roadmap")
        if isinstance(roadmap, dict):
            payload["roadmap"] = {
                "30_days": roadmap.get("30_days", roadmap.get("days_30", [])) or [],
                "60_days": roadmap.get("60_days", roadmap.get("days_60", [])) or [],
                "90_days": roadmap.get("90_days", roadmap.get("days_90", [])) or [],
            }
        elif payload.get("recommendations") or payload.get("quick_wins"):
            payload["roadmap"] = {
                "30_days": [
                    item.get("action", "")
                    for item in payload.get("recommendations", [])
                    if isinstance(item, dict) and item.get("action")
                ] or payload.get("quick_wins", []),
                "60_days": [],
                "90_days": [],
            }
        elif roadmap is None:
            payload["roadmap"] = {}
        payload.pop("risks", None)
        payload.pop("recommendations", None)
        payload.pop("quick_wins", None)
        payload.pop("testing_focus", None)
        return payload


PATH_PATTERN = re.compile(
    r"(?<![\w./-])(?:[\w.-]+/)*[\w.-]+\.(?:py|js|jsx|ts|tsx|java|go|rs|rb|php|c|cc|cpp|h|hpp|cs|md|json|yaml|yml|toml|sql)(?![\w])",
    re.IGNORECASE,
)
FUNCTION_PATTERN = re.compile(r"\b([A-Za-z_][\w.]*)\s*\(\)")
NUMBER_PATTERN = re.compile(r"(?<![\w])\d+(?:\.\d+)?%?")
REPORT_JSON_SCHEMA = AIReport.model_json_schema(by_alias=True)


def _plain_severity(value: object) -> Literal["Critical", "High", "Medium", "Low"]:
    """Normalize legacy tier labels to the structured severity vocabulary."""
    text = re.sub(r"[^\w ]", "", str(value or "")).strip()
    for severity in ("Critical", "High", "Medium", "Low"):
        if severity.lower() in text.lower():
            return severity
    return "Medium"


def _impact_from_confidence(value: object) -> str:
    """Convert a legacy confidence label to an impact label during migration."""
    text = str(value or "").title()
    return text if text in {"Low", "Medium", "High"} else "Medium"


def _normal_path(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def _iter_scalars(value: Any):
    if isinstance(value, dict):
        for item in value.values():
            yield from _iter_scalars(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_scalars(item)
    else:
        yield value


def _number_key(value: object) -> str:
    try:
        return format(float(str(value).rstrip("%")), ".10g")
    except (TypeError, ValueError):
        return ""


def _known_citations(evidence: dict[str, Any]) -> tuple[set[str], set[str], set[str]]:
    files = {
        _normal_path(str(entry.get("rel_path")))
        for entry in evidence.get("top_hotspots", [])
        if entry.get("rel_path")
    }
    for package in evidence.get("package_aggregates", []):
        files.update(_normal_path(str(path)) for path in package.get("top_files", []))
    function_names = {
        str(function.get("name"))
        for hotspot in evidence.get("top_hotspots", [])
        for function in hotspot.get("function_context", [])
        if function.get("name")
    }
    allowed_numbers = {
        _number_key(value)
        for value in _iter_scalars(evidence)
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    }
    allowed_numbers.update({"0.65", "0.4", "0.2", "30", "60", "90"})
    allowed_numbers.update(
        _number_key(float(value) * 100)
        for value in list(allowed_numbers)
        if value and float(value) <= 1
    )
    return files, function_names, allowed_numbers


def validate_citations(report: AIReport, evidence: dict[str, Any]) -> tuple[AIReport, list[dict[str, str]]]:
    """Remove unverified file/function/metric citations from a validated report."""
    known_files, known_functions, known_numbers = _known_citations(evidence)
    diagnostics: list[dict[str, str]] = []
    known_dependencies = {
        str(item).strip().lower()
        for item in evidence.get("external_dependencies", [])
        if str(item).strip()
    }

    def clean_text(text: str, field_name: str) -> str:
        def clean_path(match: re.Match[str]) -> str:
            path = _normal_path(match.group(0))
            if path in known_files:
                return path
            diagnostics.append({
                "stage": "report", "file": path, "severity": "warning",
                "message": f"Removed citation to a file absent from the evidence pack ({field_name}).",
            })
            return "[unverified file omitted]"

        text = PATH_PATTERN.sub(clean_path, text)

        def clean_function(match: re.Match[str]) -> str:
            name = match.group(1).split(".")[-1]
            if name in known_functions:
                return match.group(0)
            diagnostics.append({
                "stage": "report", "file": "", "severity": "warning",
                "message": f"Removed citation to an unverified function ({field_name}).",
            })
            return "an unverified function"

        text = FUNCTION_PATTERN.sub(clean_function, text)
        if field_name not in {"priority"}:
            def clean_number(match: re.Match[str]) -> str:
                token = match.group(0)
                base = token.rstrip("%")
                if _number_key(base) in known_numbers:
                    return token
                diagnostics.append({
                    "stage": "report", "file": "", "severity": "warning",
                    "message": f"Replaced an unsupported numeric claim ({field_name}).",
                })
                return "[unverified]"

            text = NUMBER_PATTERN.sub(clean_number, text)
        return text

    def clean_value(value: Any, field_name: str = "") -> Any:
        if isinstance(value, str):
            return clean_text(value, field_name)
        if isinstance(value, list):
            return [clean_value(item, field_name) for item in value]
        if isinstance(value, dict):
            return {key: clean_value(item, key) for key, item in value.items()}
        return value

    data = report.model_dump()
    cleaned = clean_value(data)
    if report.health.score is not None and evidence.get("health_score") != report.health.score:
        cleaned["health"]["score"] = None
        diagnostics.append({
            "stage": "report",
            "file": "",
            "severity": "warning",
            "message": "Removed the health score because no matching composite score exists in the evidence pack.",
        })
    dependencies = []
    for dependency in report.architecture.dependencies:
        if dependency.strip().lower() in known_dependencies:
            dependencies.append(dependency)
        else:
            diagnostics.append({
                "stage": "report",
                "file": "",
                "severity": "warning",
                "message": "Removed an unverified dependency claim from the structured report.",
            })
    cleaned["architecture"]["dependencies"] = dependencies
    return AIReport.model_validate(cleaned), diagnostics


def _safe_default_report(evidence: dict[str, Any], reason: str | None = None) -> AIReport:
    """Construct an evidence-only report when AI generation is unavailable."""
    hotspots = evidence.get("top_hotspots", [])
    concerns: list[Concern] = []
    recommendations: list[str] = []
    insights: list[KeyInsight] = []
    for hotspot in hotspots[:3]:
        path = _normal_path(str(hotspot.get("rel_path", "")))
        if not path:
            continue
        metrics = []
        for key, label in (("risk_score", "risk score"), ("max_cc", "maximum cyclomatic complexity"),
                           ("commit_count", "commits"), ("bug_fix_count", "bug-fix commits")):
            if hotspot.get(key) is not None:
                metrics.append(f"{label} {hotspot[key]}")
        evidence_text = f"{path}: " + ", ".join(metrics)
        tier = _plain_severity(hotspot.get("tier"))
        concerns.append(Concern(
            severity=tier,
            title=f"Measured hotspot: {path}",
            description=(
                f"The static analyzer ranked {path} as a {hotspot.get('tier', 'Low')} hotspot "
                f"based on the reported metrics."
            ),
            evidence=[evidence_text],
            recommendation="Review the measured risk components and add a focused regression check before changing this file.",
        ))
        insights.append(KeyInsight(
            title=f"Review {path} before high-impact changes",
            description=f"Measured hotspot metrics: {', '.join(metrics)}.",
            impact="High" if tier in {"Critical", "High"} else "Medium",
            evidence=[path, *metrics],
        ))
        recommendations.append(
            f"Review {path} using its measured risk components and add a focused regression check before changing it."
        )
    limitations = [
        "Static analysis cannot establish runtime behavior, production failures, or test coverage.",
        "Maintainability index is available only for Python files.",
    ]
    if evidence.get("repo", {}).get("history_truncated"):
        limitations.append("Git history is shallow or capped; lifetime churn may be incomplete.")
    if reason:
        limitations.append(reason)
    critical_count = int(evidence.get("kpis", {}).get("critical_hotspots", 0) or 0)
    health_rating: Literal["Healthy", "Watch", "Critical"] = (
        "Critical" if critical_count else "Watch" if concerns else "Healthy"
    )
    report = AIReport(
        headline=f"{evidence.get('repo', {}).get('name', 'Repository')} analysis is limited to measured static and Git-history evidence.",
        health=Health(
            rating=health_rating,
            score=None,
            rationale="No composite health score is defined; this rating reflects only the available hotspot evidence.",
        ),
        purpose=Purpose(
            summary=f"Static analysis of {evidence.get('repo', {}).get('name', 'the repository')} measured source structure, complexity, dependencies, and Git history.",
            problem_solved="The available evidence does not establish the repository's user-facing problem.",
            primary_functionality=[],
        ),
        architecture=Architecture(
            summary="The available evidence describes file-level metrics and dependencies; it does not establish runtime architecture.",
            components=[],
            dependencies=[],
            design_observations=[],
        ),
        concerns=concerns,
        key_insights=insights,
        roadmap=Roadmap.model_validate({
            "30_days": recommendations,
            "60_days": [],
            "90_days": [],
        }),
        limitations=limitations,
    )
    return validate_citations(report, evidence)[0]


def build_fallback_report(evidence: dict[str, Any], reason: str | None = None) -> AIReport:
    """Build a citation-checked report without contacting an LLM."""
    return _safe_default_report(evidence, reason)


def render_report_markdown(
    report: AIReport,
    diagnostics: list[dict[str, Any]] | None = None,
) -> str:
    """Render the validated structured report as Markdown."""
    data = report.model_dump()
    sections = [
        f"# {data['headline']}",
        f"## Executive summary\n\n**Health:** {data['health']['rating']}"
        + (f" · **Score:** {data['health']['score']}/100" if data["health"]["score"] is not None else "")
        + f"\n\n{data['health']['rationale']}",
        "## Project purpose\n\n"
        + f"{data['purpose']['summary']}\n\n"
        + f"**Problem solved:** {data['purpose']['problem_solved'] or 'Not established by available evidence.'}\n\n"
        + (
            "\n".join(f"- {item}" for item in data["purpose"]["primary_functionality"])
            if data["purpose"]["primary_functionality"] else "No primary functionality was verified."
        ),
        f"## Architecture\n\n{data['architecture']['summary']}",
    ]
    components = data["architecture"]["components"]
    sections.append("### Components\n\n" + (
        "\n".join(
            f"- **{item['name']}** ({item['complexity']}): {item['responsibility']}"
            + (f" — Files: {', '.join(item['files'])}" if item["files"] else "")
            for item in components
        ) if components else "No architecture components were verified."
    ))
    sections.append("### Dependencies\n\n" + (
        "\n".join(f"- {item}" for item in data["architecture"]["dependencies"])
        if data["architecture"]["dependencies"] else "No dependencies were verified."
    ))
    sections.append("### Design observations\n\n" + (
        "\n".join(f"- {item}" for item in data["architecture"]["design_observations"])
        if data["architecture"]["design_observations"] else "No design observations were returned."
    ))
    for heading, items in (
        ("Strengths", data["strengths"]),
        ("Risk assessment", data["concerns"]),
        ("Key technical insights", data["key_insights"]),
    ):
        rendered = []
        for item in items:
            if heading == "Strengths":
                rendered.append(f"- **{item['title']}**: {item['description']}")
                evidence = item["evidence"]
            elif heading == "Risk assessment":
                rendered.append(
                    f"- **{item['severity']} — {item['title']}**: {item['description']} "
                    f"Recommendation: {item['recommendation'] or 'Review against measured evidence.'}"
                )
                evidence = item["evidence"]
            else:
                rendered.append(f"- **{item['title']}** ({item['impact']} impact): {item['description']}")
                evidence = item["evidence"]
            if evidence:
                rendered[-1] += f"\n  - Evidence: {'; '.join(evidence)}"
        sections.append(f"## {heading}\n\n" + ("\n".join(rendered) if rendered else "No verified items."))

    roadmap = data["roadmap"]
    sections.extend(
        f"## Next {days} days\n\n" + ("\n".join(f"- {action}" for action in actions) if actions else "No evidence-specific action was established.")
        for days, actions in ((30, roadmap["days_30"]), (60, roadmap["days_60"]), (90, roadmap["days_90"]))
    )
    quality_lines = [
        f"- {item.get('severity', 'info')} · {item.get('stage', 'analysis')}"
        + (f" · {item['file']}" if item.get("file") else "")
        + f": {item.get('message', '')}"
        for item in diagnostics or []
    ]
    quality_lines.extend(f"- Limitation: {item}" for item in data["limitations"])
    sections.append("## Limitations and data quality\n\n" + (
        "\n".join(quality_lines) if quality_lines else "No additional limitations were recorded."
    ))
    return "\n\n".join(sections)


def repair_json_response(raw: str) -> dict[str, Any]:
    """Extract a JSON object and repair common trailing-comma/fence issues."""
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.IGNORECASE | re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    if start < 0:
        raise ValueError("No JSON object found in model response.")
    depth = 0
    in_string = False
    escaped = False
    end = -1
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    if end < 0:
        raise ValueError("Model response contains incomplete JSON.")
    candidate = re.sub(r",\s*([}\]])", r"\1", text[start:end])
    parsed = json.loads(candidate)
    if not isinstance(parsed, dict):
        raise ValueError("Model response JSON must be an object.")
    return parsed


def _markdown_fallback(raw: str) -> dict[str, Any]:
    """Convert recognizable Markdown report sections without showing raw output."""
    sections: dict[str, list[str]] = {}
    current = "headline"
    for line in raw.strip().splitlines():
        heading = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        if heading:
            current = heading.group(1).strip().lower()
            sections.setdefault(current, [])
        elif line.strip():
            sections.setdefault(current, []).append(line.strip())

    def find_section(*terms: str) -> str:
        for heading, lines in sections.items():
            if any(term in heading for term in terms):
                return " ".join(line.lstrip("-* ").strip() for line in lines)
        return ""

    def find_items(*terms: str) -> list[str]:
        items: list[str] = []
        for heading, lines in sections.items():
            if any(term in heading for term in terms):
                items.extend(line.lstrip("-* ").strip() for line in lines if line.strip())
        return items

    first_heading = re.search(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", raw, re.MULTILINE)
    title = first_heading.group(1).strip() if first_heading else ""
    headline = find_section("headline", "executive summary") or title
    if not headline:
        headline = next((key.title() for key in sections if key != "headline"), "Repository assessment")

    purpose = find_section("purpose", "what this codebase does", "project overview")
    architecture = find_section("architecture")
    strengths = find_items("strength")
    concerns = find_items("risk", "concern")
    insights = find_items("insight")
    limitations = find_items("limitation", "data quality")
    roadmap_30 = find_items("30 day", "next 30", "quick win")
    roadmap_60 = find_items("60 day", "next 60")
    roadmap_90 = find_items("90 day", "next 90")
    recognized = bool(purpose or architecture or strengths or concerns or insights or limitations
                      or roadmap_30 or roadmap_60 or roadmap_90)
    if not recognized:
        raise ValueError("Response is neither valid JSON nor a recognizable Markdown report.")

    return {
        "headline": headline,
        "health": {"rating": "Watch", "score": None, "rationale": "The model returned Markdown; health details were not provided in structured form."},
        "purpose": {
            "summary": purpose or "Purpose was not present in the Markdown response.",
            "problem_solved": "",
            "primary_functionality": [],
        },
        "architecture": {
            "summary": architecture or "Architecture was not present in the Markdown response.",
            "components": [],
            "dependencies": [],
            "design_observations": [],
        },
        "strengths": [
            {"title": item.split(":", 1)[0][:100], "description": item, "evidence": []}
            for item in strengths
        ],
        "concerns": [
            {"severity": "Medium", "title": item.split(":", 1)[0][:100], "description": item, "evidence": []}
            for item in concerns
        ],
        "key_insights": [
            {"title": item.split(":", 1)[0][:100], "description": item, "impact": "Medium", "evidence": []}
            for item in insights
        ],
        "roadmap": {"30_days": roadmap_30, "60_days": roadmap_60, "90_days": roadmap_90},
        "limitations": [
            *limitations,
            "The model returned Markdown; unavailable structured details were not inferred.",
        ],
    }


def _estimate_tokens(value: Any, model: str) -> int:
    """Estimate prompt tokens with tiktoken when installed, otherwise chars/4."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    try:
        import tiktoken

        try:
            encoder = tiktoken.encoding_for_model(model)
        except KeyError:
            encoder = tiktoken.get_encoding("cl100k_base")
        return len(encoder.encode(text))
    except ImportError:
        return max(1, (len(text) + 3) // 4)


def _get_model_context_length(model: str, base_url: str) -> int:
    """Fetch OpenRouter's model context length, with a conservative fallback."""
    if not model or model == "openrouter/free":
        return 24_000
    try:
        response = requests.get(f"{base_url.rstrip('/')}/models", timeout=8)
        if response.status_code != 200:
            return 24_000
        for item in response.json().get("data", []):
            if item.get("id") == model and isinstance(item.get("context_length"), int):
                return item["context_length"]
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        logger.info("Model context lookup unavailable; using conservative token budget.")
    return 24_000


def build_evidence_pack(
    repo_name: str,
    scan: dict[str, Any],
    complexity: dict[str, Any],
    churn: dict[str, Any],
    graph: dict[str, Any],
    hotspots: dict[str, Any],
    diagnostics: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Collect high-priority, path-verifiable evidence from every analysis stage."""
    hotspot_rows = hotspots.get("hotspots", [])[:15]
    repo_stats = churn.get("stats", {})
    scan_diagnostics = scan.get("diagnostics", [])
    quality = list(diagnostics or []) + list(scan_diagnostics)
    quality.extend({
        "stage": "churn", "file": "", "severity": "warning", "message": warning,
    } for warning in churn.get("warnings", []))
    if not complexity.get("summary", {}).get("total_python_files_analysed", complexity.get("summary", {}).get("total_files_analysed", 0)):
        quality.append({
            "stage": "complexity", "file": "", "severity": "info",
            "message": "No Python maintainability index measurements are available.",
        })

    packages: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for hotspot in hotspots.get("hotspots", []):
        path = str(hotspot.get("rel_path", ""))
        package = path.split("/", 1)[0] if "/" in path else "(repository root)"
        packages[package].append(hotspot)
    package_aggregates = []
    for name, items in packages.items():
        package_aggregates.append({
            "package": name,
            "file_count": len(items),
            "average_risk": round(sum(item.get("risk_score", 0.0) for item in items) / len(items), 4),
            "average_complexity": round(sum(item.get("max_cc", 0) for item in items) / len(items), 2),
            "top_files": [item.get("rel_path") for item in sorted(items, key=lambda row: row.get("risk_score", 0), reverse=True)[:5]],
        })
    package_aggregates.sort(key=lambda item: (-item["average_risk"], item["package"]))
    ownership = sorted(
        hotspot_rows,
        key=lambda item: (item.get("bus_factor", 0) or 10**6, -item.get("top_author_share", 0)),
    )[:10]
    summary = complexity.get("summary", {})
    return {
        "repo": {
            "name": repo_name,
            "analysed_window": repo_stats.get("analysed_window", "No history window available"),
            "history_truncated": bool(repo_stats.get("history_truncated", False)),
            "analysis_truncated": bool(scan.get("truncated", False)),
        },
        "data_quality": {
            "diagnostics_count": len(quality),
            "flags": [item.get("message", "") for item in quality[:30]],
            "stages_with_gaps": sorted({item.get("stage", "unknown") for item in quality}),
        },
        "kpis": {
            "total_files": scan.get("total_files", 0),
            "total_loc": scan.get("total_loc", 0),
            "languages": scan.get("language_breakdown", {}),
            "roles": scan.get("role_breakdown", {}),
            "python_files": summary.get("total_python_files_analysed", summary.get("total_files_analysed", 0)),
            "functions": summary.get("total_functions", 0),
            "average_mi": summary.get("avg_mi_score", 0.0),
            "commits": repo_stats.get("total_commits", 0),
            "authors": repo_stats.get("total_authors", 0),
            "cycle_count": graph.get("stats", {}).get("cycle_count", 0),
            "critical_hotspots": hotspots.get("summary", {}).get("critical_count", 0),
            "risk_weights": hotspots.get("summary", {}).get("risk_weights", {}),
        },
        "top_hotspots": hotspot_rows,
        "scc_cycles": graph.get("cycle_components", [])[:20],
        "cycle_examples": graph.get("cycles", [])[:20],
        "hub_modules": graph.get("hub_modules", [])[:15],
        "ownership_outliers": ownership,
        "temporal_coupling": churn.get("temporal_coupling", [])[:10],
        "external_dependencies": graph.get("external_packages", [])[:100],
        "package_aggregates": package_aggregates[:30],
        "language_and_role_breakdown": {
            "languages": scan.get("language_breakdown", {}),
            "roles": scan.get("role_breakdown", {}),
        },
        "diagnostics": quality[:30],
    }


def _fit_evidence_budget(evidence: dict[str, Any], budget_tokens: int, model: str) -> tuple[dict[str, Any], bool]:
    """Keep the highest priority evidence until the input token budget is reached."""
    result = {
        key: evidence[key]
        for key in ("repo", "data_quality", "kpis")
    }
    if _estimate_tokens(result, model) >= budget_tokens:
        return result, True
    truncated = False
    for section in (
        "top_hotspots", "scc_cycles", "cycle_examples", "hub_modules",
        "ownership_outliers", "temporal_coupling", "package_aggregates",
        "language_and_role_breakdown", "diagnostics",
    ):
        if section == "language_and_role_breakdown":
            trial = {**result, section: evidence.get(section, {})}
            if _estimate_tokens(trial, model) > budget_tokens:
                truncated = True
                break
            result = trial
            continue
        result[section] = []
        for item in evidence.get(section, []):
            trial = dict(result)
            trial[section] = [*result[section], item] if isinstance(result[section], list) else item
            if _estimate_tokens(trial, model) > budget_tokens:
                truncated = True
                break
            result = trial
        if truncated:
            break
    return result, truncated


def _parse_ai_report(raw: str) -> AIReport:
    """Parse JSON or convert a recognizable Markdown report into the schema."""
    try:
        value = repair_json_response(raw)
    except (ValueError, json.JSONDecodeError):
        value = _markdown_fallback(raw)
    return AIReport.model_validate(value)


def _prompt_for(evidence: dict[str, Any]) -> str:
    """Create the user prompt with the machine-readable output schema."""
    return (
        "EVIDENCE PACK (JSON):\n"
        + json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))
        + "\n\nOUTPUT SCHEMA (JSON Schema):\n"
        + json.dumps(REPORT_JSON_SCHEMA, ensure_ascii=False, separators=(",", ":"))
    )


def _safe_response_for_log(raw: str) -> str:
    """Redact common credential formats before retaining model output in logs."""
    safe = re.sub(
        r"(?i)\b(api[_-]?key|access[_-]?token|password|secret|authorization)"
        r"(\s*[:=]\s*)([\"']?)[^\s,\"'}]+",
        r"\1\2[REDACTED]",
        raw,
    )
    safe = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+", "Bearer [REDACTED]", safe)
    safe = re.sub(
        r"\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b",
        "[REDACTED]",
        safe,
    )
    return safe[:12_000]


def generate_structured_report(
    evidence: dict[str, Any],
    llm_client: Any,
    model: str = "openrouter/free",
    base_url: str = "https://openrouter.ai/api/v1",
) -> tuple[AIReport, list[dict[str, str]]]:
    """Generate a schema-valid report using direct or bounded map-reduce calls."""
    context_length = _get_model_context_length(model, base_url)
    output_reserve = min(4000, max(1000, context_length // 6))
    input_budget = max(1000, int(context_length * 0.60) - output_reserve)
    fitted, truncated = _fit_evidence_budget(evidence, input_budget, model)
    diagnostics: list[dict[str, str]] = []
    call_count = 0

    def generate_and_parse(prompt_evidence: dict[str, Any], max_tokens: int) -> AIReport:
        nonlocal call_count
        raw_response = llm_client.generate(
            _prompt_for(prompt_evidence),
            max_tokens=max_tokens,
            system_prompt=SYSTEM_PROMPT,
            json_mode=True,
        )
        call_count += 1
        try:
            report = _parse_ai_report(raw_response)
        except (ValidationError, ValueError, TypeError, json.JSONDecodeError) as exc:
            logger.warning(
                "Structured report response failed validation (%s); response=%s",
                type(exc).__name__,
                _safe_response_for_log(str(raw_response)),
            )
            diagnostics.append({
                "stage": "report",
                "file": "",
                "severity": "warning",
                "message": "The model response did not match the report schema; a schema-repair retry was requested.",
            })
            if call_count >= 8:
                raise ValueError("Structured report remained invalid after the bounded repair budget.") from exc
            repair_prompt = (
                _prompt_for(prompt_evidence)
                + "\n\nThe previous response failed JSON/schema validation. Generate a corrected report "
                "using only the evidence above. Return all required sections as valid JSON."
            )
            raw_response = llm_client.generate(
                repair_prompt,
                max_tokens=max_tokens,
                system_prompt=SYSTEM_PROMPT,
                json_mode=True,
            )
            call_count += 1
            try:
                report = _parse_ai_report(raw_response)
            except (ValidationError, ValueError, TypeError, json.JSONDecodeError) as repair_exc:
                logger.warning(
                    "Structured report repair failed (%s); response=%s",
                    type(repair_exc).__name__,
                    _safe_response_for_log(str(raw_response)),
                )
                raise ValueError("The model could not produce a valid structured report.") from repair_exc
        if re.search(r"^\s*#{1,6}\s", str(raw_response), re.MULTILINE):
            diagnostics.append({
                "stage": "report",
                "file": "",
                "severity": "warning",
                "message": "The Markdown response was converted to structured sections; omitted details remain unavailable.",
            })
        return report

    try:
        if not truncated:
            report = generate_and_parse(fitted, output_reserve)
        else:
            package_outputs = []
            packages = evidence.get("package_aggregates", [])[:3]
            global_paths = {
                item.get("rel_path") for item in evidence.get("top_hotspots", [])
            }
            for package in packages:
                package_name = package.get("package")
                package_paths = set(package.get("top_files", []))
                package_evidence = {
                    "repo": evidence.get("repo", {}),
                    "package": package,
                    "files": [
                        item for item in evidence.get("top_hotspots", [])
                        if item.get("rel_path") in package_paths
                    ],
                    "global_hotspot_paths": sorted(global_paths),
                }
                map_report = generate_and_parse(package_evidence, min(1000, output_reserve))
                package_outputs.append({
                    "package": package_name,
                    "report": map_report.model_dump(mode="json", by_alias=True),
                })
            reduce_evidence = {
                "global_kpis": evidence.get("kpis", {}),
                "top_hotspots": evidence.get("top_hotspots", [])[:15],
                "map_findings": package_outputs,
                "data_quality": evidence.get("data_quality", {}),
            }
            report = generate_and_parse(reduce_evidence, output_reserve)
    except Exception as exc:
        logger.warning(
            "AI report generation unavailable (%s); response processing failed safely.",
            type(exc).__name__,
        )
        diagnostics.append({
            "stage": "report", "file": "", "severity": "warning",
            "message": f"AI report generation failed ({type(exc).__name__}); generated evidence-only fallback.",
        })
        return _safe_default_report(evidence, "AI synthesis was unavailable; deterministic evidence-only findings are shown."), diagnostics

    report, citation_diagnostics = validate_citations(report, evidence)
    diagnostics.extend(citation_diagnostics)
    if truncated:
        diagnostics.append({
            "stage": "report", "file": "", "severity": "info",
            "message": "Evidence exceeded the direct prompt budget and was summarized by package.",
        })
    return report, diagnostics


def build_prompt(
    repo_name: str,
    scan: dict[str, Any],
    complexity: dict[str, Any],
    churn: dict[str, Any],
    graph: dict[str, Any],
    hotspots: dict[str, Any],
) -> str:
    """Preserve the legacy prompt helper while supplying structured evidence."""
    evidence = build_evidence_pack(repo_name, scan, complexity, churn, graph, hotspots)
    return _prompt_for(evidence)
