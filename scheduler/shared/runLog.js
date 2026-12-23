/**
 * Per-run JSONL event log (v2, P0-5). Enabled only when SCHED_RUN_LOG is set;
 * one file per run (never a shared append log). Timestamps: t_mono_ms from
 * performance.now() (same-process monotonic) plus t_epoch_ms for coarse alignment only.
 */
import fs from 'fs';
import path from 'path';
import { performance } from 'perf_hooks';

const RUN_LOG = process.env.SCHED_RUN_LOG || '';
let stream = null;
if (RUN_LOG) {
  fs.mkdirSync(path.dirname(RUN_LOG), { recursive: true });
  stream = fs.createWriteStream(RUN_LOG, { flags: 'wx' }); // refuse to overwrite an existing run log
}

export const runLogEnabled = () => stream !== null;

export function runLog(ev, fields = {}) {
  if (!stream) return;
  stream.write(JSON.stringify({ ev, t_mono_ms: +performance.now().toFixed(3), t_epoch_ms: Date.now(), ...fields }) + '\n');
}

export function closeRunLog() {
  return new Promise((resolve) => (stream ? stream.end(resolve) : resolve()));
}
