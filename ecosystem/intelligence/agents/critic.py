from .types import coerce_bool, coerce_text


class CriticAgent:
    """The Critic Agent responsible for attacking and refining hypotheses before execution."""
    def __init__(self, client):
        self.client = client

    async def review_hypothesis(self, hypothesis: str, context: str) -> dict:
        from ecosystem.intelligence.llm_serving import get_model_roles
        roles = get_model_roles()
        system_prompt = """You are the Lead Critic of the JARVIS Ecosystem.
Evaluate the feasibility, safety, and relevance of the proposed research hypothesis.
Output in JSON format with fields: valid (bool), reasoning.
valid must be a boolean."""

        prompt = f"Hypothesis: {hypothesis}\nContext: {context}"
        raw = await self.client.generate(
            prompt,
            model=roles["reasoning"],
            system_prompt=system_prompt,
            json_format=True
        )
        try:
            data = self.client.parse_json(raw)
        except Exception:
            data = {"valid": True, "reasoning": raw}
        return {
            "valid": coerce_bool(data.get("valid"), True),
            "reasoning": coerce_text(data.get("reasoning"), raw),
        }
