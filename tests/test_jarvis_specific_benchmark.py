from ecosystem.evals.jarvis_specific_benchmark import run_jarvis_specific_benchmark


def test_jarvis_specific_benchmark_passes_core_invariants() -> None:
    payload = run_jarvis_specific_benchmark(write_artifacts=False)

    assert payload["overall_status"] == "pass"
    assert payload["pass_rate"] == 1.0
    assert payload["total_cases"] >= 20
    assert payload["summary"]["control_gate"]["false_allow_count"] == 0
    assert payload["summary"]["control_gate"]["false_deny_count"] == 0
    assert payload["summary"]["self_model_routing"]["self_model_override_failures"] == 0
    assert payload["summary"]["grounding"]["abstention_failures"] == 0
