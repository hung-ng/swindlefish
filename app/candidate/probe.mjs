// Benchmark only. Read the actual WASM linear memories after each inference.
const memories = new Set();
WebAssembly.Memory = new Proxy(WebAssembly.Memory, {
  construct(target, args) {
    const memory = new target(...args);
    memories.add(memory);
    return memory;
  },
});
const send = self.postMessage.bind(self);
self.postMessage = (data) => {
  const bytes = [...memories].reduce((sum, m) => sum + m.buffer.byteLength, 0);
  send({ ...data, bytes });
};
await import(self.name === "maia3" ? "./worker3.mjs" : "./worker.mjs");
send({ ready: true });
