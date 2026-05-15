from ecosystem.intelligence.llm_serving import get_model_roles

class CoderAgent:
    """The Coder Agent responsible for translating hypotheses into executable Python code."""
    def __init__(self, client):
        self.client = client
        self.roles = get_model_roles()

    async def write_code(self, hypothesis, context: str) -> str:
        prompt = f"Viết mã Python thực thi thí nghiệm cho giả thuyết sau: {hypothesis}"
        system_prompt = "You are a specialized Python coder for scientific experiments. Return only pure Python code without markdown blocks unless specifically asked."
        
        prompt = (
            f"Write executable Python experiment code for this hypothesis: {hypothesis}\n"
            f"Extra context: {context}\n"
            "The experiment must inspect or exercise the real repository under "
            "'d:\\Autobot\\Local Autonomous AI Ecosystem\\'. "
            "Do not generate toy math demos, fake orchestrators, or placeholder unit tests unless explicitly requested. "
            "Prefer concrete repo analysis, AST inspection, targeted runtime probes, or focused validation scripts."
        )
        system_prompt = (
            "You are a specialized Python coder for scientific experiments. "
            "Return only pure Python code without markdown blocks unless specifically asked. "
            "Ground every experiment in the real local codebase and produce output that can be judged objectively."
        )

        code = await self.client.generate(
            prompt,
            model=self.roles["coder"],
            system_prompt=system_prompt,
            temperature=0.0,
            keep_alive=0 # Unload right after coding to save VRAM for the next agent
        )
        # Clean up any potential markdown formatting
        if code.startswith("```python"):
            code = code.split("```python")[1].split("```")[0].strip()
        elif "```" in code:
            code = code.split("```")[1].split("```")[0].strip()
            
        return code
