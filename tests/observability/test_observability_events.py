import unittest

from ecosystem.observability.events import _normalize_event


class ObservabilityEventNormalizationTests(unittest.TestCase):
    def test_normalize_event_exposes_action_surface_taxonomy_fields(self) -> None:
        event = {
            "ts": "2026-04-17T00:00:00+00:00",
            "kind": "progress",
            "payload": {
                "step": "ACTION_ROUTER",
                "message": "Turn classified.",
                "turn_kind": "action",
                "action_surface": "web",
                "domain_bucket": "entertainment",
                "handler_family": "web_entertainment",
                "routing_source": "web_router",
            },
        }

        normalized = _normalize_event(event)

        self.assertEqual(normalized["step"], "ACTION_ROUTER")
        self.assertEqual(normalized["lane"], "core")
        self.assertEqual(normalized["turn_kind"], "action")
        self.assertEqual(normalized["action_surface"], "web")
        self.assertEqual(normalized["domain_bucket"], "entertainment")
        self.assertEqual(normalized["handler_family"], "web_entertainment")
        self.assertEqual(normalized["routing_source"], "web_router")


if __name__ == "__main__":
    unittest.main()
