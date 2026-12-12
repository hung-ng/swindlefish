/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "v3.4" scores with the Plan 001 v3.4 curve; anything else keeps v2. */
  readonly VITE_SWINDLEFISH_CURVE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
