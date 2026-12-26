"""Independent DH fixture only. Never imports the SE packet or its identifiers."""
import pytest
from pthoven_analysis.b06 import run_b06

pytest_plugins = ["test_b06"]


@pytest.mark.parametrize("lifecycle,confirmed", [
    ("confirmed_applied", True),
    ("confirmed_not_applied", False),
    ("reconciliation_required", False),
])
def test_lifecycle(b06_fixture, lifecycle, confirmed):
    request, context, store, state = b06_fixture()
    changes = {"lifecycle": lifecycle}
    if not confirmed:
        changes.update(actual_config=None, actual_config_ref=None, applied_at_ms=None,
                       applied_clock_id=None, effective_attempt_ref=None)
    intervention = request.intervention.model_copy(update=changes)
    result = run_b06(request.model_copy(update={"intervention": intervention}),
                     context, store, lambda: state)
    assert result.status == "success"
    comparison = result.data.intervention_comparison
    assert comparison.application_confirmed is confirmed
    expected = "intervention_review_ready" if confirmed else "intervention_review_deferred"
    assert result.data.reassessment_event.event_type == expected
    if not confirmed:
        assert comparison.summary_code == "application_unconfirmed"
    print(lifecycle, result.outcome, comparison.summary_code, expected)
