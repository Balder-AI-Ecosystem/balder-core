from ecosystem.domains.action_router import build_route_envelope


def test_email_send_forbidden_calendar_pivots_to_calendar_agenda() -> None:
    envelope = build_route_envelope(
        message="Check my calendar today, do not send email.",
        balder_plan={
            "intent_class": "PERFORM_ACTION",
            "action_surface": "office",
            "capability_group": "office.email",
            "endpoint": "email.send",
            "confidence": 0.93,
        },
    )

    assert envelope.action_surface == "office"
    assert envelope.endpoint == "office.calendar_agenda"
    assert envelope.capability_group == "office.calendar"
    assert envelope.constraints["forbidden_email_send"] is True


def test_email_send_forbidden_calendar_pivots_with_vietnamese_diacritics() -> None:
    envelope = build_route_envelope(
        message="Xem lịch hôm nay, không gửi email.",
        balder_plan={
            "intent_class": "PERFORM_ACTION",
            "action_surface": "office",
            "capability_group": "office.email",
            "endpoint": "email.send",
            "confidence": 0.93,
        },
    )

    assert envelope.action_surface == "office"
    assert envelope.endpoint == "office.calendar_agenda"
    assert envelope.constraints["forbidden_email_send"] is True


def test_email_send_forbidden_without_alternate_target_blocks_route() -> None:
    envelope = build_route_envelope(
        message="Do not send email to client@example.com.",
        balder_plan={
            "intent_class": "PERFORM_ACTION",
            "action_surface": "office",
            "capability_group": "office.email",
            "endpoint": "email.send",
            "confidence": 0.91,
        },
    )

    assert envelope.action_surface == "blocked"
    assert envelope.endpoint == "route.blocked"
    assert "forbade sending email" in envelope.blocked_reason


def test_target_url_read_uses_web_read_target() -> None:
    envelope = build_route_envelope(
        message="Read and summarize https://example.com/report for me",
        balder_plan={
            "intent_class": "PERFORM_ACTION",
            "action_surface": "web",
            "capability_group": "web.search",
            "endpoint": "web.search.general",
            "confidence": 0.88,
        },
    )

    assert envelope.action_surface == "web"
    assert envelope.endpoint == "web.read.target"
    assert envelope.arguments["target_hint"] == "https://example.com/report"


def test_lab_sandbox_prompt_routes_to_lab_sandbox() -> None:
    envelope = build_route_envelope(
        message="Run a lab sandbox smoke command that prints hello and verify artifact.",
        balder_plan={
            "intent_class": "PERFORM_ACTION",
            "action_surface": "desktop",
            "capability_group": "desktop.app",
            "endpoint": "desktop.tool.execute",
            "confidence": 0.66,
        },
    )

    assert envelope.action_surface == "lab"
    assert envelope.endpoint == "lab.sandbox.run"
