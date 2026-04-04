# Gemma 4 Benchmarks

Retrieved on 2026-04-04 from:

- https://huggingface.co/google/gemma-4-E2B
- https://deepmind.google/models/gemma/gemma/

## Why this repo uses E2B + E4B

Gemma 4 publishes official benchmark results for the E2B and E4B variants.
These variants are positioned for local and edge deployment, with long context
and explicit support for reasoning and agentic workflows.

## Selected benchmark snapshot

| Benchmark | Gemma 4 E4B | Gemma 4 E2B | Gemma 3 27B |
| --- | ---: | ---: | ---: |
| MMLU Pro | 69.4 | 60.0 | 67.6 |
| AIME 2026 no tools | 42.5 | 37.5 | 20.8 |
| LiveCodeBench v6 | 52.0 | 44.0 | 29.1 |
| Codeforces ELO | 940 | 633 | 110 |
| GPQA Diamond | 58.6 | 43.4 | 42.4 |
| Tau2 average | 42.2 | 24.5 | 16.2 |
| MMMLU | 76.6 | 67.4 | 70.7 |
| MMMU Pro | 52.6 | 44.2 | 49.7 |
| MRCR v2 8 needle 128k | 25.4 | 19.1 | 13.5 |

## Architecture note

These official results support a simpler runtime design:

- E2B handles intent routing and lightweight turns.
- E4B handles deeper reasoning and planning.
- The runtime should prefer fewer legacy judge layers and fewer chained filters.
