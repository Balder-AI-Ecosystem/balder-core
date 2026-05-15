# Evaluation Layer Boundary

This package remains in the core repo as a compatibility boundary for runtime callers that still import evaluation runners directly.

Current state:

- the current core tree remains live for existing imports from `apps/api.py`, runtime watchdog/autonomy paths, scripts, and tests
- a canonical copy now exists in `D:\Autobot\skill-lab\evaluation_layer`

Cleanup direction:

- canonical LAB-owned benchmark/readiness content belongs in `D:\Autobot\skill-lab`
- core should converge toward thin import-stable shims and bridge surfaces only
- do not add new LAB-owned evaluation logic here unless it is required to preserve an existing core caller during migration