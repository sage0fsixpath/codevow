# JavaScript and TypeScript SDKs (alpha)

Codevow runs JavaScript SDKs the same way it runs Python ones: one isolated environment per SDK
version, the SDK's real decoding code, the same generation, classification, reduction and reports.
TypeScript SDKs are tested through the JavaScript they publish.

Requires Node.js 20+ and npm on the runner.

```yaml
sdk:
  language: javascript
  package: "@acme/payments"         # npm package name
  versions:
    - {version: "3.2.0", source: npm}         # installs @acme/payments@3.2.0 from the registry
    - {version: "4.0.0", source: ./sdk-build}  # a local package folder (packed, then installed)
execution:
  approved_sources: [npm, local]
adapter: ./codevow-adapter.mjs
```

## Adapter contract
An ES module exporting `Adapter` (or a default class). Codevow imports the SDK from the version's
environment and passes it in, so one adapter works against every version:

```js
export class Adapter {
  async initialize(config, sdk) { this.sdk = sdk; }          // sdk = the package's module namespace
  async decodeResponse(response) { ... }                     // {status, headers, body, raw_body}
  async normalizeResult(result) { return result; }           // plain data
  async extractObservations(result) { return {...}; }        // {name: JSON value} to compare
  failureSignature(err) { return null; }                     // optional, without input values
}
```

Have your mock transport return `response.raw_body`, the exact JSON text. JavaScript parsing of large
integers loses precision, and a real SDK parses the raw HTTP body, so it must see the same text.
See `examples/js-payment-api/adapter.mjs`.

## Isolation
- npm installs run with `--ignore-scripts`: no package lifecycle script (postinstall and so on) runs.
  Tested with a package whose postinstall would write a file.
- The worker runs with a minimal environment (no inherited tokens), blocks `net`, `dns` and `fetch`
  on a best-effort basis, and redirects `console.log` so SDK output cannot corrupt the protocol.
- As with Python: isolation for dependencies, not a security sandbox.

## Regression tests
Written as `node:test` files (`test_cv_xxxxxxxx.mjs`), no dependencies. Run against any version's
environment with `CODEVOW_SDK_DIR=<env dir> node --test test_cv_xxxxxxxx.mjs`.

## What the example found
`examples/js-payment-api` runs the payment contracts against two zod-based SDK builds. Besides the
same regressions the Python example finds in 1.0.0, Codevow found one nobody planted: 2.0.0 accepts
numeric ids but zod 4's `z.number().int()` rejects integers outside JavaScript's safe range, while
the contract allows any integer from 1 up. Reduced response: `{"payment_id": 9007199254740993, ...}`.

Not supported yet: SDKs that need a browser environment, CommonJS-only quirks beyond what Node's
`import()` handles, and private npm registries (npm's own configuration is used as is).
