import unittest


class EcosystemArchitectureFacadeTests(unittest.TestCase):
    def test_kernel_facades_import(self) -> None:
        from ecosystem.kernel.intent import IntentDecision, analyze_intent
        from ecosystem.kernel.orchestrator import run_turn

        self.assertTrue(callable(analyze_intent))
        self.assertTrue(callable(run_turn))
        self.assertEqual(IntentDecision.__name__, "IntentDecision")

    def test_domain_facades_import(self) -> None:
        from ecosystem.domains.desktop_control import ToolActionManager, route_desktop_action
        from ecosystem.domains.memory import MemoryKnowledgeModule, NavigationMemory
        from ecosystem.domains.office import OfficeAssistantModule
        from ecosystem.evolution import ResearchSelfEvolutionModule
        from ecosystem.skills.execution_lab import ExecutionLabModule

        self.assertEqual(MemoryKnowledgeModule.__name__, "MemoryKnowledgeModule")
        self.assertEqual(NavigationMemory.__name__, "NavigationMemory")
        self.assertEqual(ExecutionLabModule.__name__, "ExecutionLabModule")
        self.assertEqual(ResearchSelfEvolutionModule.__name__, "ResearchSelfEvolutionModule")
        self.assertEqual(OfficeAssistantModule.__name__, "OfficeAssistantModule")
        self.assertEqual(ToolActionManager.__name__, "ToolActionManager")
        self.assertTrue(route_desktop_action("open https://example.com").matched)

    def test_intelligence_and_governance_facades_import(self) -> None:
        from ecosystem.governance_layer.tool_registry import ToolAdapterRegistry
        from ecosystem.intelligence.graph import RepoGraphView, ScopeResolver
        from ecosystem.intelligence.llm_serving import get_model_roles
        from ecosystem.intelligence.self_model import SelfQueryRouter

        self.assertEqual(RepoGraphView.__name__, "RepoGraphView")
        self.assertEqual(ScopeResolver.__name__, "ScopeResolver")
        self.assertEqual(ToolAdapterRegistry.__name__, "ToolAdapterRegistry")
        self.assertEqual(SelfQueryRouter.__name__, "SelfQueryRouter")
        self.assertIn("fast", get_model_roles())

    def test_runtime_surface_config_facade_imports_without_api_side_effect(self) -> None:
        from ecosystem.runtime_surface.config import get_settings

        self.assertTrue(str(get_settings().root_dir))


if __name__ == "__main__":
    unittest.main()
