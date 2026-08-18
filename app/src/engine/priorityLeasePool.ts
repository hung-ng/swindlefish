export type SearchPriority = "interactive" | "background";

/**
 * A small, non-preemptive resource scheduler.
 *
 * Running work is never interrupted, but the next released resource goes to
 * interactive analysis before background review. FIFO order is preserved
 * within each priority.
 */
export class PriorityLeasePool<T> {
  private idle: T[];
  private waiting: Record<SearchPriority, Array<(resource: T) => void>> = {
    interactive: [],
    background: [],
  };

  constructor(resources: T[]) {
    this.idle = [...resources];
  }

  acquire(priority: SearchPriority): Promise<T> {
    const free = this.idle.pop();
    if (free !== undefined) return Promise.resolve(free);
    return new Promise((resolve) => this.waiting[priority].push(resolve));
  }

  release(resource: T): void {
    const next =
      this.waiting.interactive.shift() ?? this.waiting.background.shift();
    if (next) next(resource);
    else this.idle.push(resource);
  }

  get idleCount(): number {
    return this.idle.length;
  }
}
