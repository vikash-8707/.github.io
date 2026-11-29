// Tile builder worker: decode MapTiler vector tiles and build city geometry off the main thread.
import { VectorTile } from './vendor/vector-tile.js';
import Pbf from './vendor/pbf.js';
import { processTile, transferables } from './city-core.js';

self.onmessage = e => {
  const job = e.data;
  try {
    const out = processTile(job, VectorTile, Pbf);
    self.postMessage(out, transferables(out));
  } catch (err) {
    self.postMessage({ key: job.key, seq: job.seq, error: String(err && err.message || err) });
  }
};
self.postMessage({ ready: true });
