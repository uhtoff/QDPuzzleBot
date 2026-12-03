import { notifications } from "@mantine/notifications";
import { notifyError } from "../util";

/** Where a tracked action's toasts go (the real one is Mantine's notifications). */
export interface ToastSink {
  progress(id: string, message: string): void;
  done(id: string, message: string, color: ToastColor, autoClose: number): void;
  hide(id: string): void;
  error(e: unknown): void;
}

export type ToastColor = "green" | "yellow" | "blue";

export interface Tracked<T> {
  /** Shown while the request runs, e.g. `Deleting "X"…`. */
  pending: string;
  run: () => Promise<T>;
  /** The result toast (green, 4s, unless said otherwise). */
  done: (data: T) => { message: string; color?: ToastColor; autoClose?: number };
  /** The error toast's wording, given the server's reason; null when the caller
   *  has dealt with this failure itself (reopened its dialog, say). */
  failed: (reason: string, err: unknown) => string | null;
}

const mantineSink: ToastSink = {
  progress: (id, message) =>
    notifications.show({ id, loading: true, message, autoClose: false, withCloseButton: false }),
  done: (id, message, color, autoClose) =>
    notifications.update({ id, loading: false, color, message, autoClose, withCloseButton: true }),
  hide: (id) => notifications.hide(id),
  error: notifyError,
};

let seq = 0;

/**
 * Run a slow action whose dialog has already closed, following it in a toast of
 * its own so several can run at once: progress, then the result or the reason
 * it failed. Resolves to the action's data, or undefined when it failed.
 *
 * Pass `run` a mutateAsync call, not mutate: mutate's per-call callbacks only
 * fire for the latest call when several overlap.
 */
export async function trackInToast<T>(t: Tracked<T>, sink: ToastSink = mantineSink): Promise<T | undefined> {
  const id = `tracked-${Date.now()}-${++seq}`;
  sink.progress(id, t.pending);
  let data: T;
  try {
    data = await t.run();
  } catch (err) {
    sink.hide(id);
    const message = t.failed(err instanceof Error ? err.message : String(err), err);
    if (message !== null) sink.error(new Error(message));
    return undefined;
  }
  const { message, color = "green", autoClose = 4000 } = t.done(data);
  sink.done(id, message, color, autoClose);
  return data;
}
