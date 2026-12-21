import assert from "node:assert/strict";
import test from "node:test";
import { average, isotonic, limit, smooth } from "./openingClock.mjs";

const equal = Array(limit).fill(1);

test("a linear forecast survives all three smoothers", () => {
  const read = (t) => (20 - t) / 32;
  const fit = isotonic(read, equal);
  for (let t = 0; t <= limit; t++) {
    assert.equal(average(read, t), read(t));
    assert.equal(smooth(read, t), read(t));
    assert.equal(fit[t], read(t));
  }
  assert.equal(smooth(read, 13), read(13));
  assert.equal(average(read, 13), read(13));
});

test("more time cannot increase either monotone curve or move the anchor", () => {
  const read = (t) => [0.5, 0.4, 0.8, 0.3, 0.2][t % 5];
  const fit = isotonic(read, equal);
  for (let t = 1; t <= limit; t++) {
    assert(fit[t - 1] >= fit[t]);
    assert(smooth(read, t - 1) >= smooth(read, t));
  }
  assert.equal(fit[limit], read(limit));
  assert.equal(smooth(read, limit), read(limit));
});

test("a pooled block uses October frequencies after local averaging", () => {
  const read = (t) => (t === 0 ? 0.25 : t === 1 ? 0.75 : 0.125);
  const weights = [3, ...equal.slice(1)];
  const fit = isotonic(read, weights);
  const pooled = (3 * read(0) + average(read, 1)) / 4;
  assert.equal(fit[0], pooled);
  assert.equal(fit[1], pooled);
  assert.equal(fit[2], average(read, 2));
  assert.throws(() => isotonic(read, []), /weight/);
});
