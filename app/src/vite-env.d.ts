/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_SWINDLEFISH_EVAL?: string;
  readonly VITE_SWINDLEFISH_CURVE?: string;
  readonly VITE_SWINDLEFISH_CLOCK?: string;
  readonly VITE_SWINDLEFISH_POLICY?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
