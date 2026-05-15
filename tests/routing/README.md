# Route Test Layout

Muc tieu cua cay nay la gom tat ca test lien quan den router vao mot cho de de
quan ly va refactor.

## Cau truc

- `tests/routing/core/`
  - Test route authority, signal scoring, envelope, Balder mapping, intent/self
    routing, semantic scoring.
- `tests/routing/runtime/`
  - Test dispatch runtime, fail-closed, office/web executor contract, turn
    snapshot, office chat bridge.
- `tests/routing/contracts/`
  - Test office/web/desktop route contract parser va envelope contract o lane
    level.

## Nguyen tac

- Route truth nam o `ecosystem.domains.action_router.reducer.reduce_route`.
- `surfaces.py` la shim thu signal va tra `TurnSurfaceDecision`.
- Runtime test trong thu muc nay chi duoc kiem tra dispatch va envelope
  consumption, khong nen tron voi reasoning/LAB benchmark rong.
