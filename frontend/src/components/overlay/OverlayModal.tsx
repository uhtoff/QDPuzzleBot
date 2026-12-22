/** Full-screen overlay tool for a puzzle: the picker (when the puzzle has
 *  images), then the editor with its sidebar and output buttons. Closing
 *  with unsaved changes asks first; nothing is persisted except by
 *  "Save to puzzle". */
import { Box, Button, Divider, Modal } from "@mantine/core";
import { IconCopy, IconDeviceFloppy, IconDownload } from "@tabler/icons-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAttachPuzzleImage, useUploadMaxBytes, useUploadMedia } from "../../api";
import type { OverlayAction, OverlayState } from "../../lib/overlay/state";
import { keyScope, type KeyTargetLike } from "../../lib/overlay/load";
import type { PickerImage } from "../../lib/overlay/pickerImages";
import { imageFromClipboard, notifyError, notifySuccess } from "../../util";
import { ConfirmModal } from "../ConfirmModal";
import { OverlayEditor, type OverlayImages } from "./OverlayEditor";
import { renderExport, uploadSharpest } from "../../lib/overlay/output";
import { checkedBounds, copyOverlay, downloadOverlay, OVERLAY_FILENAME } from "./overlayExport";
import { OverlayLayerList } from "./OverlayLayerList";
import { OverlayLayerPanel } from "./OverlayLayerPanel";
import { OverlayPicker, type OverlayStart } from "./OverlayPicker";

type Props = {
  opened: boolean;
  onClose: () => void;
  puzzleId: number;
  uid: string;
  images: PickerImage[];
};

function OverlayToolbar({ state, dispatch, images, puzzleId, uid }: {
  state: OverlayState;
  dispatch: React.Dispatch<OverlayAction>;
  images: OverlayImages;
  puzzleId: number;
  uid: string;
}) {
  const { mutateAsync: upload } = useUploadMedia(uid);
  const { mutateAsync: attach } = useAttachPuzzleImage(puzzleId);
  const uploadMaxBytes = useUploadMaxBytes();
  const [saving, setSaving] = useState(false);
  const sceneNow = useRef(state.scene);
  sceneNow.current = state.scene;

  // A ref, not the state: a second click during the PNG encode lands before
  // any re-render, and would otherwise upload and attach a second copy.
  const saveRunning = useRef(false);

  const save = async () => {
    if (saveRunning.current) return;
    saveRunning.current = true;
    setSaving(true);
    const scene = state.scene;
    try {
      const out = checkedBounds(scene);
      if (!out) return;
      const { result: media, scale } = await uploadSharpest(
        out.scale,
        (k, fmt) => renderExport(scene, images, out.bounds, k, fmt),
        (blob, fmt) => upload(fmt === "jpeg"
          ? new File([blob], "overlay.jpg", { type: "image/jpeg" })
          : new File([blob], OVERLAY_FILENAME, { type: "image/png" })),
        uploadMaxBytes,
      );
      await attach(media.id);
      notifySuccess(scale < out.scale
        ? "Saved to puzzle images at reduced sharpness (the full-size copy was too large)"
        : "Saved to puzzle images");
      // Edits made while the upload ran are still unsaved.
      if (sceneNow.current === scene) dispatch({ type: "markSaved" });
    } catch (err) {
      const message = (err instanceof Error ? err.message : String(err)).replace(/\.$/, "");
      notifyError(`${message} — use Download instead.`);
    } finally {
      saveRunning.current = false;
      setSaving(false);
    }
  };

  return (
    <>
      <Button size="xs" variant="light" leftSection={<IconCopy size={16} />}
              onClick={() => void copyOverlay(state.scene, images)}>
        Copy
      </Button>
      <Button size="xs" variant="light" leftSection={<IconDeviceFloppy size={16} />}
              onClick={() => void save()} loading={saving}>
        Save to puzzle
      </Button>
      <Button size="xs" variant="subtle" leftSection={<IconDownload size={16} />}
              onClick={() => void downloadOverlay(state.scene, images)}>
        Download
      </Button>
    </>
  );
}

/** One opening of the tool: mounted per open, so each starts afresh. */
function OverlaySession({ puzzleId, uid, images, onDirtyChange }: {
  puzzleId: number;
  uid: string;
  images: PickerImage[];
  onDirtyChange: (dirty: boolean) => void;
}) {
  const [start, setStart] = useState<OverlayStart | null>(() => (images.length > 0 ? null : []));
  const pastedUrl = useRef<string | null>(null);
  useEffect(() => () => {
    if (pastedUrl.current) URL.revokeObjectURL(pastedUrl.current);
  }, []);

  // While the picker shows, the editor (and its capture-phase paste guard)
  // is not mounted yet, so this one stands in: a pasted image must not reach
  // PuzzleImages' document listener and be uploaded. It skips the picker and
  // opens the editor with that image as the background. Only in the picker
  // stage, so a paste is never handled by both guards.
  const picking = start === null;
  useEffect(() => {
    if (!picking) return;
    const onPaste = (e: ClipboardEvent) => {
      const file = imageFromClipboard(e.clipboardData);
      if (!file) return;
      e.preventDefault();
      e.stopPropagation();
      const url = URL.createObjectURL(file);
      pastedUrl.current = url;
      setStart([{ id: "pasted-background", label: "Pasted image", url }]);
    };
    document.addEventListener("paste", onPaste, true);
    return () => document.removeEventListener("paste", onPaste, true);
  }, [picking]);

  if (start === null) {
    return <OverlayPicker images={images} onStart={setStart} onSkip={() => setStart([])} />;
  }
  return (
    <OverlayEditor
      initial={start}
      pictures={images}
      onDirtyChange={onDirtyChange}
      renderToolbar={(s, dispatch, imgs) => (
        <OverlayToolbar state={s} dispatch={dispatch} images={imgs} puzzleId={puzzleId} uid={uid} />
      )}
      renderSidebar={(s, dispatch, imgs) => (
        <Box w={300} style={{ flex: "none", overflowY: "auto", minHeight: 0 }}>
          <OverlayLayerList state={s} dispatch={dispatch} images={imgs} />
          <Divider my="sm" />
          <OverlayLayerPanel state={s} dispatch={dispatch} />
        </Box>
      )}
    />
  );
}

export function OverlayModal({ opened, onClose, puzzleId, uid, images }: Props) {
  const [dirty, setDirty] = useState(false);
  const [confirming, setConfirming] = useState(false);
  /** Set the moment the confirm opens, cleared a tick after it closes: an Esc
   *  that dismisses the confirm must not then reach the handler below and
   *  reopen it (React can re-render between the event's phases). */
  const confirmingNow = useRef(false);
  const bodyRef = useRef<HTMLDivElement>(null);

  const endConfirm = useCallback(() => {
    setConfirming(false);
    setTimeout(() => { confirmingNow.current = false; }, 0);
  }, []);

  const close = useCallback(() => {
    endConfirm();
    setDirty(false);
    onClose();
  }, [endConfirm, onClose]);

  const requestClose = useCallback(() => {
    if (confirmingNow.current) return;
    if (dirty) {
      confirmingNow.current = true;
      setConfirming(true);
    } else close();
  }, [dirty, close]);

  // Esc is handled here rather than by Mantine: Mantine's window listener
  // would run alongside the editor's own Esc (deselect, cancel crop) and the
  // confirm dialog's, since all three listen on the window. Bubble phase, so
  // a key the editor used (it stops propagation in the capture phase) never
  // gets here; a Mantine dropdown marks its Esc the way Mantine checks. An
  // Esc inside another dialog (the confirm) is that dialog's.
  useEffect(() => {
    if (!opened) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.isComposing || e.defaultPrevented || confirmingNow.current) return;
      const t = e.target as Element | null;
      if (t?.getAttribute?.("data-mantine-stop-propagation") === "true") return;
      if (keyScope(t as KeyTargetLike | null, bodyRef.current) === "elsewhere") return;
      requestClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [opened, requestClose]);

  return (
    <>
      <Modal
        opened={opened}
        onClose={requestClose}
        closeOnEscape={false}
        fullScreen
        title="Overlay"
        // As MarkupModal: the editor sizes itself to the body, so the body is
        // a full-height flex column.
        styles={{
          content: { display: "flex", flexDirection: "column" },
          body: { flex: 1, minHeight: 0, display: "flex", flexDirection: "column" },
        }}
      >
        <div ref={bodyRef} style={{ display: "contents" }}>
          {opened && (
            <OverlaySession puzzleId={puzzleId} uid={uid} images={images} onDirtyChange={setDirty} />
          )}
        </div>
      </Modal>
      <ConfirmModal
        opened={confirming}
        onClose={endConfirm}
        onConfirm={close}
        title="Discard this overlay?"
        message="The arrangement isn't saved anywhere; closing loses it."
        confirmLabel="Discard"
        confirmColor="red"
      />
    </>
  );
}
