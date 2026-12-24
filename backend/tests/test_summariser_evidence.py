from app.core.summariser import (
    AIReport,
    _fit_evidence_budget,
    _parse_ai_report,
    build_evidence_pack,
    generate_structured_report,
    repair_json_response,
    validate_citations,
)
from app.services.llm import MockLLMClient


def _evidence():
    return {
        "repo": {"name": "sample", "analysed_window": "2026-01-01 to 2026-02-01", "history_truncated": False},
        "data_quality": {"diagnostics_count": 0, "flags": [], "stages_with_gaps": []},
        "kpis": {"total_files": 2, "commits": 3, "average_mi": 60.0},
        "top_hotspots": [{
            "rel_path": "src/module.py",
            "risk_score": 0.8,
            "tier": "Critical",
            "commit_count": 3,
            "max_cc": 12,
            "function_context": [{"name": "run", "signature": "run(value)", "docstring": "Execute the operation."}],
        }],
        "package_aggregates": [{"package": "src", "top_files": ["src/module.py"]}],
    }


def test_json_repair_extracts_fenced_object_and_trailing_commas():
    parsed = repair_json_response('answer:\n```json\n{"headline":"ok", "items":[1,2,],}\n```')
    assert parsed == {"headline": "ok", "items": [1, 2]}


def test_citation_validation_removes_unverified_file_and_function():
    report = AIReport.model_validate({
        "headline": "Review src/module.py and other.py after run() and invented().",
        "health": {"rating": "Watch", "rationale": "Evidence shows 3 commits."},
        "purpose": "Inspect the supplied module.",
        "concerns": [{
            "severity": "High",
            "title": "Review other.py and invented().",
            "description": "Evidence does not include other.py.",
            "evidence": ["other.py", "invented()"],
        }],
    })

    cleaned, diagnostics = validate_citations(report, _evidence())
    encoded = cleaned.model_dump_json()
    assert "other.py" not in encoded
    assert "invented()" not in encoded
    assert "[unverified file omitted]" in encoded
    assert len(diagnostics) >= 2


def test_evidence_pack_contains_hotspots_cycles_ownership_and_quality():
    evidence = build_evidence_pack(
        "sample",
        {"total_files": 1, "total_loc": 10, "language_breakdown": {"Python": 1}, "role_breakdown": {"source": 1}},
        {"summary": {"total_python_files_analysed": 1, "total_functions": 1, "avg_mi_score": 75}},
        {"stats": {"total_commits": 2, "analysed_window": "window"}, "temporal_coupling": []},
        {"stats": {"cycle_count": 1}, "cycle_components": [["pkg.a", "pkg.b"]]},
        {"hotspots": [{
            "rel_path": "pkg/a.py", "risk_score": 0.7, "max_cc": 9,
            "bus_factor": 1, "top_author_share": 1.0, "function_context": [],
        }]},
        [{"stage": "scan", "message": "One file was skipped."}],
    )

    assert evidence["scc_cycles"] == [["pkg.a", "pkg.b"]]
    assert evidence["ownership_outliers"][0]["bus_factor"] == 1
    assert evidence["diagnostics"][0]["message"] == "One file was skipped."


def test_evidence_budget_truncates_low_priority_tail():
    evidence = _evidence()
    evidence["diagnostics"] = [{"message": "tail " * 5000}]

    packed, truncated = _fit_evidence_budget(evidence, 100, "openrouter/free")

    assert truncated
    assert "top_hotspots" in packed
    assert "diagnostics" not in packed


def test_mock_structured_report_validates_and_renders():
    report, diagnostics = generate_structured_report(_evidence(), MockLLMClient())

    assert report.headline
    assert isinstance(report, AIReport)
    assert diagnostics == []


def test_structured_report_accepts_fenced_json_and_defaults_optional_fields():
    report = _parse_ai_report(
        'Here is the assessment:\n```json\n'
        '{"headline":"Measured report","purpose":{"summary":"A measured purpose","primary_functionality":null},'
        '"health":{"rating":"Watch","score":null,"rationale":null},'
        '"architecture":{"summary":null,"components":null,"dependencies":null,"design_observations":null},'
        '"strengths":[],"concerns":[],"key_insights":[],"roadmap":{"30_days":null},'
        '"limitations":[]}\n```'
    )

    assert report.headline == "Measured report"
    assert report.health.score is None
    assert report.architecture.components == []
    assert report.purpose.primary_functionality == []
    assert report.roadmap.days_30 == []
    assert report.concerns == []


def test_markdown_report_is_converted_to_structured_sections():
    report = _parse_ai_report(
        "# Repository assessment\n"
        "## Project purpose\nThe repository automates package analysis.\n"
        "## Architecture\nA scanner feeds the analysis pipeline.\n"
        "## Strengths\n- Metrics are separated by stage.\n"
        "## Risks\n- A missing runtime signal limits confidence.\n"
        "## Next 30 days\n- Validate the analysis against a representative repo.\n"
    )

    assert report.headline == "Repository assessment"
    assert report.purpose.summary == "The repository automates package analysis."
    assert report.strengths[0].description == "Metrics are separated by stage."
    assert report.concerns[0].description == "A missing runtime signal limits confidence."
    assert report.roadmap.days_30
    assert any("Markdown" in limitation for limitation in report.limitations)


def test_invalid_json_uses_one_bounded_schema_repair_attempt():
    class RepairingClient:
        def __init__(self):
            self.responses = [
                '{"headline":',
                '{"headline":"Repaired report","health":{"rating":"Healthy","rationale":"Evidence reviewed"}}',
            ]
            self.calls = 0

        def generate(self, prompt, **kwargs):
            self.calls += 1
            return self.responses.pop(0)

    client = RepairingClient()
    report, diagnostics = generate_structured_report(_evidence(), client)

    assert report.headline == "Repaired report"
    assert client.calls == 2
    assert any("schema-repair retry" in item["message"] for item in diagnostics)


def test_invalid_json_after_repair_returns_evidence_only_report():
    class InvalidClient:
        def generate(self, prompt, **kwargs):
            return '{"health":{"score":101}}'

    report, diagnostics = generate_structured_report(_evidence(), InvalidClient())

    assert isinstance(report, AIReport)
    assert report.concerns[0].evidence[0].startswith("src/module.py")
    assert any("generation failed" in item["message"] for item in diagnostics)


def test_llm_api_failure_returns_evidence_only_report():
    report, diagnostics = generate_structured_report(
        _evidence(),
        MockLLMClient(should_fail=True, error_message="service unavailable"),
    )

    assert isinstance(report, AIReport)
    assert report.concerns
    assert any("generation failed" in item["message"] for item in diagnostics)


def test_unverified_health_score_and_dependency_are_removed():
    report = AIReport.model_validate({
        "health": {"rating": "Healthy", "score": 88, "rationale": "Looks healthy."},
        "architecture": {"dependencies": ["invented-package"]},
    })

    cleaned, diagnostics = validate_citations(report, _evidence())

    assert cleaned.health.score is None
    assert cleaned.architecture.dependencies == []
    assert len(diagnostics) == 2
