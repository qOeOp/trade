- IDE (change): `ide/web` no longer installs `@huggingface/transformers`, which it used only for types (the page loads
  the runtime from a CDN); the translation worker declares the few types it uses. An install of the page's
  dependencies drops from about 737 MB to 266 MB (`onnxruntime-node` and `onnxruntime-web` are gone); the built page
  is byte-identical (#4938).
