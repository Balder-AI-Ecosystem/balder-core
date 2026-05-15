# Test Gates

Tai lieu nay giup chay dung cum test thay vi ban full suite moi lan.

## Quick gate

```text
python -m pytest tests/architecture -q
python -m pytest tests --collect-only -q
```

## Route gate

```text
python -m pytest tests/routing/core tests/routing/runtime tests/routing/contracts -q
```

Trang thai hien tai:

```text
152 passed
```

## Runtime gate

```text
python -m pytest tests/runtime -q
```

## Browser/Desktop gate

```text
python -m pytest tests/browser_agent tests/desktop_control -q
```

## Office/Connector gate

```text
python -m pytest tests/office tests/connectors -q
```

## Memory/Kernel gate

```text
python -m pytest tests/memory tests/kernel -q
```

## Autonomy/Research gate

```text
python -m pytest tests/autonomy tests/research -q
```

## Governance/Skills gate

```text
python -m pytest tests/governance tests/skills -q
```

## Heavy gate

```text
python -m pytest tests/benchmarks tests/system -q
```
