// PDF.js loads image decoders, character maps and fonts by URL at run time. Serving our own copy keeps
// documents readable offline and avoids a third-party CDN.
import { cpSync, rmSync } from "node:fs";

for (const folder of ["wasm", "cmaps", "standard_fonts"]) {
  const target = `public/pdfjs/${folder}`;
  rmSync(target, { recursive: true, force: true });
  cpSync(`node_modules/pdfjs-dist/${folder}`, target, { recursive: true });
}
