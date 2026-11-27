/** Full-screen overlay tool for a puzzle: the picker (when the puzzle has
 *  images), then the editor with its sidebar and output buttons. Closing
 *  with unsaved changes asks first; nothing is persisted except by
 *  "Save to puzzle". */
import { Box, Button, Divider, Modal } from "@mantine/core";
import { IconCopy, IconDeviceFloppy, IconDownload } from "@tabler/icons-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAttachPuzzleImage, useUploadMedia } from "../../api";
import type { OverlayAction, OverlayState } from "../../lib/overlay/state";
import type { PuzzleImage } from "../../types";
import { notifyError, notifySuccess } from "../../util";
import { ConfirmModal } from "../ConfirmModal";
import { OverlayEditor, type OverlayImages } from "./OverlayEditor";
import { copyOverlay, downloadOverlay, exportOverlayPng, OVERLAY_FILENAME } from "./overlayExport";
import { OverlayLayerList } from "./OverlayLayerList";
import { OverlayLayerPanel } from "./OverlayLayerPanel";
import { OverlayPicker, type OverlayStart } from "./OverlayPicker";

type Props = {
  opened: boolean;
  onClose: () => void;
  puzzleId: number;
  uid: string;
  images: PuzzleImage[];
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
  const [saving, setSaving] = useState(false);
  const sceneNow = useRef(state.scene);
  sceneNow.current = state.scene;

  const save = async () => {
    const scene = state.scene;
    const blob = await exportOverlayPng(scene, images);
    if (!blob) return;
    setSaving(true);
    try {
      const media = await upload(new File([blob], OVERLAY_FILENAME, { type: "image/png" }));
      await attach(media.id);
      notifySuccess("Saved to puzzle images");
      // Edits made while the upload ran are still unsaved.
      if (sceneNow.current === scene) dispatch({ type: "markSaved" });
    } catch (err) {
      const message = (err instanceof Error ? err.message : String(err)).replace(/\.$/, "");
      notifyError(`${message} — use Download instead.`);
    } finally {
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
  images: PuzzleImage[];
  onDirtyChange: (dirty: boolean) => void;
}) {
  const [start, setStart] = useState<OverlayStart | null>(() => (images.length > 0 ? null : []));

  if (start === null) {
    return <OverlayPicker images={images} onStart={setStart} onSkip={() => setStart([])} />;
  }
  return (
    <OverlayEditor
      initial={start}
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

  const close = useCallback(() => {
    setConfirming(false);
    setDirty(false);
    onClose();
  }, [onClose]);

  const requestClose = useCallback(() => {
    if (dirty) setConfirming(true);
    else close();
  }, [dirty, close]);

  // Esc is handled here rather than by Mantine: Mantine's window listener
  // would run alongside the editor's own Esc (deselect, cancel crop) and the
  // confirm dialog's, since all three listen on the window. Bubble phase, so
  // a key the editor used (it stops propagation in the capture phase) never
  // gets here; a Mantine dropdown marks its Esc the way Mantine checks.
  useEffect(() => {
    if (!opened || confirming) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.isComposing || e.defaultPrevented) return;
      const t = e.target as Element | null;
      if (t?.getAttribute?.("data-mantine-stop-propagation") === "true") return;
      requestClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [opened, confirming, requestClose]);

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
        {opened && (
          <OverlaySession puzzleId={puzzleId} uid={uid} images={images} onDirtyChange={setDirty} />
        )}
      </Modal>
      <ConfirmModal
        opened={confirming}
        onClose={() => setConfirming(false)}
        onConfirm={close}
        title="Discard this overlay?"
        message="The arrangement isn't saved anywhere; closing loses it."
        confirmLabel="Discard"
        confirmColor="red"
      />
    </>
  );
}
