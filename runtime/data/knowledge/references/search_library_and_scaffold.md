# Search Library And Scaffold
## Tags: [search, scaffold, library, weights, metadata, retrieval]
## Source: local_repo
## Date: 2026-04-04

## Summary
`ecosystem/memory/library.py` is the retrieval engine and scaffold bootstrapper for the knowledge roots.

## Key Concepts
- Defines local scaffold zones: `facts`, `notes`, `references`, `workflows`, `sessions`.
- Defines external brain scaffold zones including `core_knowledge`, `knowledge_base`, `skills_library`, `memory`, `graph_system`, and others.
- Creates missing directory trees with `ensure_structure()`.
- Searches documents by token overlap plus zone weight plus metadata bonus.
- Extracts markdown metadata from `Tags`, `Source`, `Date`, and `Summary`.
- Normalizes result paths to POSIX style for stable output.

## Reads And Writes
- Reads from knowledge roots under `runtime/data/`
- Reads config from `config/external_brain.json` and optional `config/local_knowledge.json`
- Writes missing scaffold directories only

## Applications
- Use this reference when debugging why one result outranks another.
- Use this reference when changing zone weights or scaffold structure.
