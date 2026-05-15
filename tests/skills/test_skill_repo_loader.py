import unittest

from ecosystem.skills import SkillRepoRegistry, load_local_plugin_skill


class SkillRepoLoaderTests(unittest.TestCase):
    def test_load_local_plugin_skill_from_registry(self) -> None:
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability("office_mail.triage_inbox")

        self.assertIsNotNone(registered)
        assert registered is not None
        skill = load_local_plugin_skill(registered)

        self.assertEqual(skill.manifest().name, "skill-office-mail")
        self.assertIn("office_mail.triage_inbox", skill.manifest().capability_ids())

    def test_load_local_plugin_calendar_skill_from_registry(self) -> None:
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability("office_calendar.calendar_agenda")

        self.assertIsNotNone(registered)
        assert registered is not None
        skill = load_local_plugin_skill(registered)

        self.assertEqual(skill.manifest().name, "skill-office-calendar")
        self.assertIn("office_calendar.calendar_agenda", skill.manifest().capability_ids())

    def test_load_local_plugin_reminder_skill_from_registry(self) -> None:
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability("office_reminder.create_reminder")

        self.assertIsNotNone(registered)
        assert registered is not None
        skill = load_local_plugin_skill(registered)

        self.assertEqual(skill.manifest().name, "skill-office-reminder")
        self.assertIn("office_reminder.create_reminder", skill.manifest().capability_ids())

    def test_load_local_plugin_docs_skill_from_registry(self) -> None:
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability("office_docs.meeting_notes_summary")

        self.assertIsNotNone(registered)
        assert registered is not None
        skill = load_local_plugin_skill(registered)

        self.assertEqual(skill.manifest().name, "skill-office-docs")
        self.assertIn("office_docs.meeting_notes_summary", skill.manifest().capability_ids())

    def test_load_local_plugin_web_research_skill_from_registry(self) -> None:
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability("web_research.search_news")

        self.assertIsNotNone(registered)
        assert registered is not None
        skill = load_local_plugin_skill(registered)

        self.assertEqual(skill.manifest().name, "skill-web-research")
        self.assertIn("web_research.search_news", skill.manifest().capability_ids())

    def test_load_local_plugin_web_browser_skill_from_registry(self) -> None:
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability("web_browser.fetch")

        self.assertIsNotNone(registered)
        assert registered is not None
        skill = load_local_plugin_skill(registered)

        self.assertEqual(skill.manifest().name, "skill-web-browser")
        self.assertIn("web_browser.fetch", skill.manifest().capability_ids())

    def test_load_local_plugin_browser_session_skill_from_registry(self) -> None:
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability("browser_session.observe_page")

        self.assertIsNotNone(registered)
        assert registered is not None
        skill = load_local_plugin_skill(registered)

        self.assertEqual(skill.manifest().name, "skill-browser-session")
        self.assertIn("browser_session.observe_page", skill.manifest().capability_ids())

    def test_load_local_plugin_memory_recall_skill_from_registry(self) -> None:
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability("memory_knowledge.retrieve_context")

        self.assertIsNotNone(registered)
        assert registered is not None
        skill = load_local_plugin_skill(registered)

        self.assertEqual(skill.manifest().name, "skill-memory-recall")
        self.assertIn("memory_knowledge.retrieve_context", skill.manifest().capability_ids())

    def test_load_local_plugin_navigation_memory_skill_from_registry(self) -> None:
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability("memory_knowledge.save_navigation_destination")

        self.assertIsNotNone(registered)
        assert registered is not None
        skill = load_local_plugin_skill(registered)

        self.assertEqual(skill.manifest().name, "skill-navigation-memory")
        self.assertIn("memory_knowledge.save_navigation_destination", skill.manifest().capability_ids())
        self.assertIn("memory_knowledge.save_preferred_site", skill.manifest().capability_ids())

    def test_load_local_plugin_google_workspace_skill_from_registry(self) -> None:
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability("gmail.list_labels")

        self.assertIsNotNone(registered)
        assert registered is not None
        skill = load_local_plugin_skill(registered)

        self.assertEqual(skill.manifest().name, "skill-google-workspace")
        self.assertIn("gmail.list_labels", skill.manifest().capability_ids())
        self.assertIn("google_drive.list_files", skill.manifest().capability_ids())

    def test_registry_manifest_matches_loaded_skill_manifest_for_local_plugins(self) -> None:
        registry = SkillRepoRegistry(probe_service_health=False)

        for registered in registry.load():
            if registered.mode != "local_plugin" or registered.status != "enabled":
                continue
            assert registered.manifest is not None
            skill = load_local_plugin_skill(registered)
            self.assertEqual(
                registered.manifest.capability_ids(),
                skill.manifest().capability_ids(),
                msg=f"Capability drift for {registered.name}",
            )


if __name__ == "__main__":
    unittest.main()