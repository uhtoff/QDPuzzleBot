/** The output buttons' shared steps, so the toolbar's Copy and the editor's
 *  Ctrl+C run one routine: exportCheck (its message on failure), render the
 *  PNG, then copy / download. */
import { notifications } from "@mantine/notifications";
import { copyPng, downloadPng, exportCheck, renderExport } from "../../lib/overlay/output";
import type { Bounds, Scene } from "../../lib/overlay/types";
import { notifyError, notifySuccess } from "../../util";

export const OVERLAY_FILENAME = "overlay.png";

/** The export bounds and scale, or null after telling the user why the scene can't be exported. */
export function checkedBounds(scene: Scene): { bounds: Bounds; scale: number } | null {
  const check = exportCheck(scene);
  if (check.ok) return { bounds: check.bounds, scale: check.scale };
  notifications.show({ color: "red", message: check.message });
  return null;
}

/** The scene as a PNG, or null after telling the user why not. */
export async function exportOverlayPng(
  scene: Scene, images: Map<string, CanvasImageSource>,
): Promise<Blob | null> {
  const out = checkedBounds(scene);
  if (!out) return null;
  try {
    return await renderExport(scene, images, out.bounds, out.scale);
  } catch (err) {
    notifyError(err);
    return null;
  }
}

/** Copy the result; where the clipboard refuses, download it and say so. */
export async function copyOverlay(scene: Scene, images: Map<string, CanvasImageSource>): Promise<void> {
  const out = checkedBounds(scene);
  if (!out) return;
  // The clipboard write must start in the user's gesture, before any await
  // (Safari), so it is handed the PNG still rendering. The async wrapper
  // turns a throw while drawing into a rejection.
  const png = (async () => renderExport(scene, images, out.bounds, out.scale))();
  void png.catch(() => {}); // handled below, once the clipboard has had its turn
  if ((await copyPng(png)) === "copied") {
    notifySuccess("Copied");
    return;
  }
  let blob: Blob;
  try {
    blob = await png;
  } catch (err) {
    notifyError(err);
    return;
  }
  downloadPng(blob, OVERLAY_FILENAME);
  notifications.show({ message: "Clipboard not available — downloaded instead" });
}

export async function downloadOverlay(scene: Scene, images: Map<string, CanvasImageSource>): Promise<void> {
  const blob = await exportOverlayPng(scene, images);
  if (blob) downloadPng(blob, OVERLAY_FILENAME);
}
