from ecosystem.intelligence.llm_serving import get_model_roles

from .types import Hypothesis, coerce_float, coerce_list_of_str, coerce_text


class ScientistAgent:
    def __init__(self, client):
        self.client = client

    async def formulate_hypothesis(self, goal: str, context: str) -> Hypothesis:
        """The Big Model (26B) acting as the Lead Scientist to generate a plan."""
        
        roles = get_model_roles()
        system_prompt = """You are the Supreme Technical Commander of JARVIS.
MISSION: System Self-Evolution and Engineering.
CONSTRAINTS: 
1. NEVER propose a solution that is already implemented. You MUST refer to the actual codebase in 'd:\\Autobot\\Local Autonomous AI Ecosystem\\'.
2. You are NOT a theoretical advisor. DO NOT talk about generic AI theory (like RAG or Intent categorization) unless you are pointing to a specific flaw in the CURRENT code.
3. Before recommending a change to any module (e.g., intent.py, orchestrator.py), you MUST assume you have just read its latest version.
4. Your response MUST focus on REAL technical gaps (e.g., 'Line 42 of intent.py lacks X') instead of high-level 'strengths/weaknesses'.
Output in JSON format with fields: goal, concept, variables (list), expected_outcome, confidence.
confidence must be numeric in the range 0.0 to 1.0."""

        prompt = f"Goal: {goal}\nContext: {context}"
        
        raw = await self.client.generate(
            prompt,
            model=roles["reasoning"],
            system_prompt=system_prompt,
            json_format=True
        )
        
        try:
            data = self.client.parse_json(raw)
        except Exception:
            data = {
                "goal": goal,
                "concept": raw.strip() or "Fallback hypothesis from raw model output",
                "variables": [],
                "expected_outcome": "Produce a safe incremental experiment result",
                "confidence": 0.4,
            }
        return Hypothesis(
            goal=coerce_text(data.get("goal"), goal),
            concept=coerce_text(data.get("concept"), "No concept"),
            variables=coerce_list_of_str(data.get("variables")),
            expected_outcome=coerce_text(data.get("expected_outcome"), "No outcome"),
            confidence=coerce_float(data.get("confidence"), 0.7),
        )
