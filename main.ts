// make.fun news-image-20261127 — publish step.
// The scored artifact is the PNG committed next to this file; this script only
// copies those exact bytes to the platform's output directory. No rendering,
// no network, no fallbacks: if entry.png is missing the run must fail loudly.
import { copyFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';

const outDir = process.env.MAKEFUN_OUTPUT_DIR ?? '/output';
const src = new URL('./entry.png', import.meta.url);
const dst = join(outDir, 'entry.png');

mkdirSync(outDir, { recursive: true });
copyFileSync(src, dst);
console.log(`copied entry.png -> ${dst}`);
