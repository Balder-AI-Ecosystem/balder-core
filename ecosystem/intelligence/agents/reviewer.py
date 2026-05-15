from ecosystem.intelligence.llm_serving import get_model_roles

from .types import coerce_bool, coerce_text

class CodeReviewer:
    """The Big Model (26B) acting as a Senior Reviewer for the Coder's work."""
    def __init__(self, client):
        self.client = client
        self.roles = get_model_roles()

    async def review_code(self, code: str, hypothesis: str) -> dict:
        system_prompt = """You are the Senior Technical Lead of JARVIS.
Review the code written by your junior engineer. Ensure it correctly implements the hypothesis and follows architectural best practices.
Output in JSON format with fields: approved (bool), reasoning (str), fix_suggestions (str).
approved must be a boolean."""

        prompt = f"Hypothesis: {hypothesis}\nProposed Code:\n```python\n{code}\n```"
        
        raw = await self.client.generate(
            prompt,
            model=self.roles["reasoning"],
            system_prompt=system_prompt,
            json_format=True
        )
        try:
            data = self.client.parse_json(raw)
        except Exception:
            data = {"approved": False, "reasoning": raw, "fix_suggestions": ""}
        return {
            "approved": coerce_bool(data.get("approved"), False),
            "reasoning": coerce_text(data.get("reasoning"), raw),
            "fix_suggestions": coerce_text(data.get("fix_suggestions"), ""),
        }
