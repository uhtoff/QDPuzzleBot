import { ApiError } from "../api";
import type { PendingOp } from "./matching";

export interface QueueDeps {
  send(op: PendingOp): Promise<{ sheet_warning?: string }>;
  refetch(): Promise<void>;
  onChange(ops: PendingOp[]): void;
  onError(op: PendingOp, message: string): void;
  onWarning(message: string): void;
}

/** Sends pending operations one at a time, in order. An op stays in `ops`
 *  until the refetch started after its request resolves has itself resolved,
 *  so the optimistic overlay is never dropped before fresh server data lands. */
export class PendingQueue {
  private queue: PendingOp[] = [];
  private unsent: PendingOp[] = [];
  private running = false;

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
        let refetched: Promise<void>;
        try {
          refetched = Promise.resolve(this.deps.refetch());
        } catch {
          refetched = Promise.resolve();
        }
        void refetched.catch(() => undefined).then(() => this.remove(current));
      }
    } finally {
      this.running = false;
    }
  }
}
