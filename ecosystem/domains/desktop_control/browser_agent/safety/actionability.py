from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ActionabilityReport:
    visible: bool
    enabled: bool
    stable: bool
    obscured: bool
    in_expected_container: bool

    @property
    def ok(self) -> bool:
        return (
            self.visible
            and self.enabled
            and self.stable
            and not self.obscured
            and self.in_expected_container
        )


def assess_actionability(
    *,
    visible: bool,
    enabled: bool,
    stable: bool = True,
    obscured: bool = False,
    in_expected_container: bool = True,
) -> ActionabilityReport:
    return ActionabilityReport(
        visible=visible,
        enabled=enabled,
        stable=stable,
        obscured=obscured,
        in_expected_container=in_expected_container,
    )
