# Settings Runtime State And Model Policy
## Tags: [settings, config, runtime_state, ollama, models]
## Source: local_repo
## Date: 2026-04-04

## Summary
`ecosystem/config/settings.py` defines runtime directories, model names, and Ollama client timing behavior. It is the main config root for runtime state and local model policy.

## Key Concepts
- Creates `knowledge_dir`, `external_brain_dir`, `logs_dir`, `outputs_dir`, `state_dir`, and `tmp_dir`.
- Loads `config/models.json` and `config/runtime.json`.
- Stores model role names for `intent`, `reasoning`, and `fast`.
- Stores Ollama timeouts for connect, health, warmup, and keep-alive policy.

## Applications
- Use this reference when the runtime behaves differently across environments.
- Use this reference when startup, warmup, or path bootstrap needs debugging.
