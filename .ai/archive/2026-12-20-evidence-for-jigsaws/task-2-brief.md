### Task 2: Overlay Fit takes in every visible piece

**Files:**
- Modify: `frontend/src/lib/overlay/geometry.ts` (`fitView`)
- Modify: `frontend/src/components/overlay/OverlayEditor.tsx:125-145` (both callers)
- Test: `frontend/src/lib/overlay/geometry.test.ts`

**Interfaces:**
- Produces: `fitView(bg: Background, frameW: number, frameH: number, layers: Layer[] = []): ViewTransform` — fits the union of the framed background rect `{x:-FRAME*bg.w, y:-FRAME*bg.h, w:bg.w*(1+2*FRAME), h:bg.h*(1+2*FRAME)}` and `layerBounds(l)` of each `l.visible` layer, centred on that union.

- [ ] **Step 1: Failing tests:**
  - `"fit with no layers is unchanged"`: `fitView(bg, W, H, [])` deep-equals today's result for `bg={w:1000,h:500}`, `W=800,H=600` (compute expected: scale `min(800/1500, 600/750)=0.5333…`, offset x `400-500*s`, y `300-250*s`).
  - `"hidden layers do not widen the fit"`: a layer at `cx:5000` with `visible:false` → same as no layers.
  - `"a layer beyond the frame widens the fit"`: visible layer with bounds reaching x=3000 → `scale` smaller than the no-layer scale, and the layer's right edge maps inside `W`.
- [ ] **Step 2: Run**; new tests FAIL (the third).
- [ ] **Step 3: Implement**; pass `stateRef.current.scene.layers` in `fit()` and `state.scene.layers` in the once-per-background effect (do **not** add layers to that effect's deps — it must still fit once per background).
- [ ] **Step 4: Run** `geometry.test.ts` and `src/components/overlay`; PASS.
- [ ] **Step 5: Commit** `feat(overlay): Fit takes in every visible piece, not just the background`

