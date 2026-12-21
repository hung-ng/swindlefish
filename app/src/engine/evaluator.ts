// Keep the build-time guard beside the import so Vite can omit the 40 MB network.
export const USE_NNUE =
  import.meta.env.VITE_SWINDLEFISH_EVAL === "nnue" ||
  import.meta.env.VITE_SWINDLEFISH_EVAL === "nnue11";
export const SEARCH_DEPTH = import.meta.env.VITE_SWINDLEFISH_EVAL === "nnue11" ? 11 : 12;

export async function networkUrl(): Promise<string> {
  if (!USE_NNUE) throw new Error("NNUE was not requested.");
  const file = await import("stockfish/src/nn-5af11540bbfe.nnue?url");
  return new URL(file.default, import.meta.url).href;
}
