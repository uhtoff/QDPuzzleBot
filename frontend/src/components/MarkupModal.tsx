import { Modal } from "@mantine/core";
import { useState } from "react";
import type { PickerImage } from "../lib/overlay/pickerImages";
import type { PostTarget } from "../types";
import { CaptionHeader } from "./CaptionHeader";
import { MarkupCanvas } from "./MarkupCanvas";

type Props = {
  mediaId: number | null;
  alt: string;
  onClose: () => void;
  /** When set, the editor offers "Post to Discord" for this target. */
  postTarget?: PostTarget;
  /** Where the post lands, for the dialog (see postDestination). */
  postDestination?: string;
  /** Pictures that can be added as jigsaw pieces; only a surface that knows the puzzle passes it. */
  pieceSources?: PickerImage[];
  /** The hunt the puzzle is in: lets pieces be added from the computer. */
  huntUid?: string;
};

/** Full-screen wrapper so a marked-up image gets the whole window. Everything
 *  else lives in MarkupCanvas, which is reused by any surface that has a
 *  media id. */
export function MarkupModal({ mediaId, alt, onClose, postTarget, postDestination, pieceSources, huntUid }: Props) {
  /** Escape is the editor's while it holds a selected piece or the piece picker. */
  const [escapeHeld, setEscapeHeld] = useState(false);
  return (
    <Modal
      opened={mediaId != null}
      onClose={onClose}
      closeOnEscape={!escapeHeld}
      fullScreen
      title={mediaId != null ? <CaptionHeader mediaId={mediaId} /> : "Mark up"}
      // The canvas sizes itself to whatever the body gives it, so the body has
      // to be a full-height flex column rather than shrink-wrapping its child —
      // otherwise the frame inside has no definite height to fill.
      styles={{
        content: { display: "flex", flexDirection: "column" },
        body: { flex: 1, minHeight: 0, display: "flex", flexDirection: "column" },
      }}
    >
      {mediaId != null && (
        <MarkupCanvas mediaId={mediaId} alt={alt} onSave={onClose}
                      postTarget={postTarget} postDestination={postDestination}
                      pieceSources={pieceSources} huntUid={huntUid} onHoldEscape={setEscapeHeld} />
      )}
    </Modal>
  );
}
