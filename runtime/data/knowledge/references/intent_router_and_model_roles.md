# Intent Router And Model Roles
## Tags: [intent, router, model_roles, cognition, llm]
## Source: local_repo
## Date: 2026-04-04

## Summary
Intent routing and model role selection define how the system decides chat vs research vs plan vs execute, and which local model handles each turn.

## Key Concepts
- `ecosystem/cognition/intent.py` returns `mode`, `intent`, `complexity`, `needs_knowledge`, `needs_execution`, `refined_query`, `answer_model`, and `confidence`.
- `fallback_intent(...)` is used when structured model routing fails.
- `ecosystem/llm/models.py` maps configured models into `intent`, `reasoning`, and `fast` roles.
- Plan and execute modes force the `reasoning` model.

## Applications
- Use this reference when checking why the runtime picked a specific mode or model.
- Use this reference when tuning routing behavior or debugging unexpected task classification.
