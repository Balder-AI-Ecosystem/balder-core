from .types import Failure, coerce_float, coerce_text

class FailureAnalyzer:
    """The Failure Analysis Module classifies and analyzes experiment errors."""
    def __init__(self, client):
        self.client = client

    async def analyze_failure(self, error: str, context: str) -> Failure:
        from ecosystem.intelligence.llm_serving import get_model_roles
        roles = get_model_roles()
        system_prompt = """You are the Lead Forensic Analyst of the JARVIS Ecosystem.
Analyze the provided error message and context.
Output in JSON format with fields: reason (str), suggestion (str), severity (0.0 to 1.0)."""

        prompt = f"Error: {error}\nContext: {context}"
        raw = await self.client.generate(
            prompt,
            model=roles["reasoning"],
            system_prompt=system_prompt,
            json_format=True
        )
        try:
            data = self.client.parse_json(raw)
        except Exception:
            data = {"reason": error, "suggestion": raw, "severity": 0.8}
        
        return Failure(
            reason=coerce_text(data.get("reason"), error),
            suggestion=coerce_text(data.get("suggestion"), "Check code logic"),
            severity=coerce_float(data.get("severity"), 0.8)
        )
