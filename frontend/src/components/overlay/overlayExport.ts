/** The output buttons' shared steps, so the toolbar's Copy and the editor's
 *  Ctrl+C run one routine: exportCheck (its message on failure), render the
 *  PNG, then copy / download. */
import { notifications } from "@mantine/notifications";
import { copyPng, downloadPng, exportCheck, renderExport } from "../../lib/overlay/output";
import type { Scene } from "../../lib/overlay/types";
import { notifyError, notifySuccess } from "../../util";

export const OVERLAY_FILENAME = "overlay.png";

/** The scene as a PNG, or null after telling the user why not. */
export async function exportOverlayPng(
  scene: Scene, images: Map<string, CanvasImageSource>,
): Promise<Blob | null> {
  const check = exportCheck(scene);
  if (!check.ok) {
    notifications.show({ color: "red", message: check.message });
    return null;
  }
  try {
    return await renderExport(scene, images, check.bounds);
  } catch (err) {
    notifyError(err);
    return null;
  }
}

/** Copy the result; where the clipboard refuses, download it and say so. */
export async function copyOverlay(scene: Scene, images: Map<string, CanvasImageSource>): Promise<void> {
  const blob = await exportOverlayPng(scene, images);
  if (!blob) return;
  if ((await copyPng(blob)) === "unsupported") {
    downloadPng(blob, OVERLAY_FILENAME);
    notifications.show({ message: "Clipboard not available — downloaded instead" });
  } else {
    notifySuccess("Copied");
  }
}

export async function downloadOverlay(scene: Scene, images: Map<string, CanvasImageSource>): Promise<void> {
  const blob = await exportOverlayPng(scene, images);
  if (blob) downloadPng(blob, OVERLAY_FILENAME);
}
