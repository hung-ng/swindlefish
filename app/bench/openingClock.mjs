/** All readings are expected points for the player who just moved. */
export const limit = 12;

export function average(read, spent) {
  if (spent <= 0 || spent >= limit) return read(spent);
  return (read(spent - 1) + 2 * read(spent) + read(spent + 1)) / 4;
}

/**
 * Anchor the curve to the app at 12 seconds. Work backwards so spending
 * more time never helps inside the interval. Interpolate three-second knots.
 */
export function smooth(read, spent) {
  if (spent < 0 || spent >= limit) return read(spent);
  const left = 3 * Math.floor(spent / 3);
  let rightValue = read(limit);
  for (let t = limit - 3; t > left; t -= 3) {
    rightValue = Math.max(read(t), rightValue);
  }
  const leftValue = Math.max(read(left), rightValue);
  return leftValue + ((spent - left) / 3) * (rightValue - leftValue);
}

/**
 * Fit decreasing blocks to the locally averaged forecasts. A reading that
 * appears often in the fit sample has more influence on its block.
 */
export function isotonic(read, weights) {
  const blocks = [];
  for (let t = 0; t < limit; t++) {
    const weight = weights[t];
    if (!(weight > 0)) throw new Error("Missing clock weight");
    blocks.push({ weight, total: weight * average(read, t), length: 1 });
    while (blocks.length >= 2) {
      const b = blocks.at(-1),
        a = blocks.at(-2);
      if (a.total / a.weight >= b.total / b.weight) break;
      a.weight += b.weight;
      a.total += b.total;
      a.length += b.length;
      blocks.pop();
    }
  }
  const last = read(limit);
  return [...blocks.flatMap((b) => Array(b.length).fill(Math.max(b.total / b.weight, last))), last];
}
