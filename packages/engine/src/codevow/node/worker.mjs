// Codevow worker for JavaScript/TypeScript SDKs. Copied into each SDK environment and run by the
// engine with `node codevow-worker.mjs`. Node standard library only. Same JSON-lines protocol as
// worker.py (see ADR 0002). Bare imports resolve from this file's directory, i.e. the environment's
// node_modules, which is why the SDK is loaded here and handed to the adapter.
import { readFileSync } from "node:fs";
import net from "node:net";
import dns from "node:dns";
import { createInterface } from "node:readline";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const out = (obj) => process.stdout.write(JSON.stringify(obj) + "\n");
// Adapter and SDK logging must not corrupt the protocol.
console.log = console.info = console.debug = (...a) => console.error(...a);

function denyNetwork() {
  const blocked = () => { throw new Error("network access is disabled inside the Codevow worker"); };
  net.Socket.prototype.connect = blocked;
  net.connect = net.createConnection = blocked;
  dns.lookup = blocked;
  dns.promises.lookup = async () => blocked();
  globalThis.fetch = async () => blocked();
}

function describe(err, adapter) {
  let signature = null;
  try { signature = adapter && adapter.failureSignature ? adapter.failureSignature(err) : null; } catch { signature = null; }
  const name = err && err.constructor ? err.constructor.name : typeof err;
  if (!signature) {
    const frame = String(err && err.stack || "").split("\n").find((l) => l.trim().startsWith("at ")) || "";
    const fn = (frame.trim().match(/^at (?:async )?([^\s(]+)/) || [])[1] || "?";
    signature = `${name}@${fn}`;
  }
  return {
    type: name,
    message: String(err && err.message !== undefined ? err.message : err).slice(0, 2000),
    signature,
    traceback: String(err && err.stack || "").split("\n").slice(0, 9).join("\n").slice(0, 8000),
  };
}

// Plain data only: JSON round trip, with values JSON cannot hold made visible instead of dropped.
const plain = (v) => JSON.parse(JSON.stringify(v, (_k, x) =>
  typeof x === "bigint" ? `${x}n` : x === undefined ? null : typeof x === "number" && !Number.isFinite(x) ? String(x) : x));

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
let adapter = null;
for await (const line of lines) {
  if (!line.trim()) continue;
  const msg = JSON.parse(line);
  if (adapter === null) {
    try {
      if (msg.deny_network !== false) denyNetwork();
      const here = dirname(fileURLToPath(import.meta.url));
      const meta = JSON.parse(readFileSync(join(here, "node_modules", msg.package, "package.json"), "utf8"));
      const sdk = await import(msg.package);
      const mod = await import(pathToFileURL(msg.adapter).href);
      const Adapter = mod.Adapter || mod.default;
      adapter = new Adapter();
      await adapter.initialize(msg.config || {}, sdk);
      out({ ready: true, package_version: meta.version, python: `node ${process.versions.node}` });
    } catch (err) {
      out({ ready: false, error: describe(err, null) });
      process.exit(0);
    }
    continue;
  }
  const t0 = performance.now();
  let reply;
  try {
    const result = await adapter.decodeResponse(msg.response);
    const obs = await adapter.extractObservations(await adapter.normalizeResult(result));
    reply = { id: msg.id, kind: "ok", observations: plain(obs) };
  } catch (err) {
    reply = { id: msg.id, kind: "error", error: describe(err, adapter) };
  }
  reply.duration_ms = Math.round((performance.now() - t0) * 1000) / 1000;
  out(reply);
}
