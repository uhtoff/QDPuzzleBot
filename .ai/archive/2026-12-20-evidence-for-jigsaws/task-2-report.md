# Task 2 report
Implemented fitView(bg, W, H, layers=[]) fitting union of framed bg and visible layers' layerBounds, centred on the union (reduces to old formula with no layers). Both OverlayEditor callers pass layers (fit(): stateRef.current.scene.layers; once-per-background effect: state.scene.layers, deps unchanged).
Tests added (geometry.test.ts): no-layers unchanged, hidden layer ignored, far layer widens fit and stays in viewport.
RED: `npx vitest run src/lib/overlay/geometry.test.ts` -> 1 failed | 43 passed (the widening test).
GREEN: 44 passed. src/components/overlay has no tests. Full suite 84 files / 1110 tests pass; build OK. ESLint not configured (no flat config), so exhaustive-deps not checked.
Files: frontend/src/lib/overlay/geometry.ts, geometry.test.ts, components/overlay/OverlayEditor.tsx.
Concern: effect reads state.scene.layers without it in deps, per brief (intentional).
