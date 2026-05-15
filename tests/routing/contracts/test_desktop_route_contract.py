from __future__ import annotations

import unittest
from unittest.mock import patch

from ecosystem.domains.desktop.desktop_route_contract import plan_desktop_route
from ecosystem.domains.desktop_control.desktop_actions import DesktopActionPlan


class DesktopRouteContractTests(unittest.TestCase):
    def test_planner_maps_known_intent_to_endpoint(self) -> None:
        with patch(
            "ecosystem.domains.desktop.desktop_route_contract.route_desktop_action",
            return_value=DesktopActionPlan(matched=True, intent="open_url", action="open_url", summary="open youtube"),
        ):
            route = plan_desktop_route("mo youtube")

        self.assertEqual(route.endpoint, "desktop.browser.open_url")
        self.assertTrue(route.plan.matched)

    def test_planner_returns_no_match_when_desktop_router_misses(self) -> None:
        with patch(
            "ecosystem.domains.desktop.desktop_route_contract.route_desktop_action",
            return_value=DesktopActionPlan(),
        ):
            route = plan_desktop_route("ban nghi sao ve design nay")

        self.assertEqual(route.endpoint, "desktop.no_match")
        self.assertFalse(route.plan.matched)


if __name__ == "__main__":
    unittest.main()