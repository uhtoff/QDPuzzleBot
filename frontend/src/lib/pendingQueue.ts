import { hashKey, type QueryClient, type QueryKey } from "@tanstack/react-query";
import { ApiError } from "../api";
import type { PendingOp } from "./matching";

export const STALE_BOARD_WARNING =
  "Couldn't reload the board. Your change is saved and stays shown here until the board reloads.";

export interface QueueDeps {
  send(op: PendingOp): Promise<{ sheet_warning?: string }>;
  /** Reload the server data; true only when fresh data landed (see refetchFresh). */
  refetch(): Promise<boolean>;
  onChange(ops: PendingOp[]): void;
  onError(op: PendingOp, message: string): void;
  onWarning(message: string): void;
}

/** Refetch `queryKey` and say whether fresh data landed. refetchQueries resolves
 *  even when the fetch fails (TanStack v5), so success is read off the query state. */
export async function refetchFresh(qc: QueryClient, queryKey: QueryKey): Promise<boolean> {
  const before = qc.getQueryState(queryKey)?.dataUpdatedAt ?? 0;
  await qc.refetchQueries({ queryKey });
  // A board push cancels the running fetch and starts a newer one, which ours then waits on;
  // but if a second push cancels that one too, ours settles with nothing fetched. So while a
  // fetch is still running, join it (cancelRefetch: false) rather than call the reload failed.
  for (let i = 0; i < 10 && qc.getQueryState(queryKey)?.fetchStatus === "fetching"; i++) {
    await qc.refetchQueries({ queryKey }, { cancelRefetch: false });
  }
  const after = qc.getQueryState(queryKey);
  return !!after && after.status === "success" && after.dataUpdatedAt > before;
}

/** Call `onFresh` whenever a fetch of `queryKey` succeeds (not on setQueryData). */
export function watchFreshData(qc: QueryClient, queryKey: QueryKey, onFresh: () => void): () => void {
  const hash = hashKey(queryKey);
  return qc.getQueryCache().subscribe((e) => {
    if (e.type === "updated" && e.query.queryHash === hash && e.action.type === "success" && !e.action.manual) {
      onFresh();
    }
  });
}

/** Sends pending operations one at a time, in order. An op stays in `ops`
 *  until a refetch started after its request resolves has brought fresh
 *  server data, so the optimistic overlay is never dropped before that data
 *  lands. When that reload fails the op stays (with a warning) until fresh
 *  data does arrive: the next op's reload, or dataRefreshed(). */
export class PendingQueue {
  private queue: PendingOp[] = [];
  private unsent: PendingOp[] = [];
  private running = false;
  /** Ops whose request finished and that await a refetch to retire them. */
  private finished: PendingOp[] = [];
  /** Ops whose own reload failed: any later fresh data retires them. */
  private unconfirmed: PendingOp[] = [];
  private refetchGen = 0;

  constructor(private readonly deps: QueueDeps) {}

  get ops(): PendingOp[] {
    return [...this.queue];
  }

  enqueue(op: PendingOp): void {
    this.queue.push(op);
    this.unsent.push(op);
    this.deps.onChange(this.ops);
    if (!this.running) void this.run();
  }

  /** Fresh server data arrived (e.g. the board's poll): retire the ops whose own reload
   *  failed. Those reloads started after the ops' responses, so this data is newer still. */
  dataRefreshed(): void {
    if (this.unconfirmed.length === 0) return;
    this.retire(this.unconfirmed);
  }

  private retire(ops: PendingOp[]): void {
    const gone = [...ops];
    this.finished = this.finished.filter((o) => !gone.includes(o));
    this.unconfirmed = this.unconfirmed.filter((o) => !gone.includes(o));
    for (const o of gone) {
      const i = this.queue.indexOf(o);
      if (i >= 0) this.queue.splice(i, 1);
    }
    this.deps.onChange(this.ops);
  }

  private remove(op: PendingOp): void {
    const i = this.queue.indexOf(op);
    if (i >= 0) this.queue.splice(i, 1);
    this.deps.onChange(this.ops);
  }

  /** Requests go out strictly one at a time; each op's refetch runs alongside
   *  the following request, and only that refetch settling retires the op. */
  private async run(): Promise<void> {
    this.running = true;
    try {
      let op: PendingOp | undefined;
      while ((op = this.unsent.shift()) !== undefined) {
        const current = op;
        let result: { sheet_warning?: string };
        try {
          result = await this.deps.send(current);
        } catch (err) {
          this.remove(current);
          this.deps.onError(current, err instanceof ApiError ? err.message : String(err));
          continue;
        }
        if (result?.sheet_warning) this.deps.onWarning(result.sheet_warning);
        this.finished.push(current);
        // A refetch that is cancelled by a newer fetch resolves with that newer fetch's
        // result (query-core 5.101), so it already waits for fresh data. The generation
        // guard is extra safety: only the most recently started refetch retires ops.
        const gen = ++this.refetchGen;
        const covered = [...this.finished];
        let refetched: Promise<boolean>;
        try {
          refetched = Promise.resolve(this.deps.refetch());
        } catch {
          refetched = Promise.resolve(false);
        }
        void refetched.catch(() => false).then((fresh) => {
          if (gen !== this.refetchGen) return;
          if (fresh) {
            this.retire([...covered, ...this.unconfirmed]);
            return;
          }
          // Keep the overlay: retiring now would show the old cached assignment as if
          // the saved change had been undone.
          this.finished = this.finished.filter((o) => !covered.includes(o));
          this.unconfirmed.push(...covered);
          this.deps.onWarning(STALE_BOARD_WARNING);
        });
      }
    } finally {
      this.running = false;
    }
  }
}
