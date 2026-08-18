import { describe, expect, it } from "vitest";
import { PriorityLeasePool } from "./priorityLeasePool";

describe("PriorityLeasePool", () => {
  it("hands the next released resource to interactive work", async () => {
    const leases = new PriorityLeasePool(["engine"]);
    const running = await leases.acquire("background");
    const order: string[] = [];
    const background = leases
      .acquire("background")
      .then(() => order.push("background"));
    const interactive = leases
      .acquire("interactive")
      .then(() => order.push("interactive"));

    leases.release(running);
    await interactive;
    leases.release("engine");
    await background;

    expect(order).toEqual(["interactive", "background"]);
  });

  it("keeps FIFO order within one priority", async () => {
    const leases = new PriorityLeasePool(["engine"]);
    const running = await leases.acquire("background");
    const order: number[] = [];
    const first = leases.acquire("interactive").then(() => order.push(1));
    const second = leases.acquire("interactive").then(() => order.push(2));
    leases.release(running);
    await first;
    leases.release("engine");
    await second;
    expect(order).toEqual([1, 2]);
  });
});
