from migrator.nodes import route_after_approve, route_after_validate


def test_validate_routes_to_repair_on_failure_before_cap():
    assert route_after_validate({"status": "invalid", "attempt": 1, "max_attempts": 3}) == "repair"
    assert route_after_validate({"status": "invalid", "attempt": 2, "max_attempts": 3}) == "repair"


def test_validate_routes_to_approve_on_success_or_cap():
    assert route_after_validate({"status": "valid", "attempt": 1, "max_attempts": 3}) == "approve"
    assert route_after_validate({"status": "invalid", "attempt": 3, "max_attempts": 3}) == "approve"


def test_edit_resumes_at_validate():
    assert route_after_approve({"status": "edited"}) == "validate"
    assert route_after_approve({"status": "migrated"}) == "load_file"
