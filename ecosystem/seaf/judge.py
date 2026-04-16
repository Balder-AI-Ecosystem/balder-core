from ecosystem.seaf.types import Evaluation, coerce_float, coerce_text, coerce_verdict
from typing import Dict, Any

class JudgeAgent:
    """The Judge Agent evaluates experiment results based on defined metrics and ground truth."""
    def __init__(self, client):
        self.client = client

    async def evaluate_result(self, result: Dict[str, Any], goal: str) -> Evaluation:
        from ecosystem.llm.models import get_model_roles
        roles = get_model_roles()
        system_prompt = """You are the Supreme Judge of the JARVIS Ecosystem.
Evaluate if the experimental output satisfies the initial goal.
Output in JSON format with fields: score (0.0 to 1.0), verdict (improved, constant, failed), feedback (str).
score must be numeric in the range 0.0 to 1.0."""

        prompt = f"Goal: {goal}\nResult: {result}"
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
                "score": 0.6 if result.get("success") else 0.2,
                "verdict": "improved" if result.get("success") else "failed",
                "feedback": raw,
            }
        
        return Evaluation(
            score=coerce_float(data.get("score"), 0.5),
            verdict=coerce_verdict(data.get("verdict"), "constant"),
            feedback=coerce_text(data.get("feedback"), "No feedback"),
            confidence=1.0,
            metrics={}
        )
