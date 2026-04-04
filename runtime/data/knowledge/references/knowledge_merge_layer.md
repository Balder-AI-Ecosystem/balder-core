# Knowledge Merge Layer
## Tags: [knowledge, merge, local_first, retrieval, external_brain]
## Source: local_repo
## Date: 2026-04-04

## Summary
`ecosystem/memory/knowledge.py` is the local-first merge layer. It combines search results from local knowledge and the external brain, then orders them with local preference on score ties.

## Key Concepts
- Instantiates `LocalKnowledgeLibrary` and `ExternalBrainLibrary`.
- `search(...)` queries both roots and merges the hits.
- On equal score, local hits are preferred over external brain hits.
- `build_context(...)` serializes merged hits into `[SOURCE]` blocks.
- `status(...)` returns per-root and per-zone counts for both local and external sources.

## Reads And Writes
- Reads from `runtime/data/knowledge/`
- Reads from `runtime/data/external_brain/`
- Does not persist new knowledge by itself

## Applications
- Use this reference when debugging retrieval order.
- Use this reference when deciding whether a document belongs in local knowledge or external brain.
