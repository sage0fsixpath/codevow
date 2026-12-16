# Evidence: the problem, existing tools, and what Codevow shows

Collected 2026-12-15 from public sources. Re-check before quoting; vendor pages describe their own products.

## The problem shows up in public
- **New enum values break older SDKs.** Speakeasy's documentation treats adding a value to a closed
  enum as breaking for older SDKs, and makes open enums its default for SDKs distributed to third
  parties ([Speakeasy: forward compatibility](https://www.speakeasy.com/docs/sdks/manage/forward-compatibility)).
  Their TypeScript post notes that strict enum validation rejects the entire response even when the
  request succeeded ([Speakeasy blog](https://www.speakeasy.com/blog/typescript-forward-compatibility)).
- **Vendors ship workarounds for it.** Genesys Cloud added an `outdated_sdk_version` catch-all enum
  value because older SDKs threw errors on unknown enum values
  ([Genesys developer forum](https://developer.genesys.cloud/forum/t/new-feature-robust-enum-handling-in-0-30-1-83/537)).
  Fern's generated Python SDKs added an option to skip pydantic validation
  ([Fern changelog](https://buildwithfern.com/learn/sdks/legacy/generators/python/changelog/2024/4/3)).
- **Response models drifting from what the API sends.** For example openai-python issue
  [#2502](https://github.com/openai/openai-python/issues/2502) (Realtime response models incomplete
  for a status type) and [#1763](https://github.com/openai/openai-python/issues/1763)
  (intermittent ValidationError on a response model).
- **Strict decoders and new fields.** marshmallow raises "Unknown field" on fields a schema does not
  declare (reproduced in r3 below), and users report `unknown` handling surprises in practice
  ([flask-smorest #611](https://github.com/marshmallow-code/flask-smorest/issues/611): behaviour
  differing between local and production). The Pinecone
  Java client changed to accept additional properties because new response properties made it
  error ([pinecone-java-client #95](https://github.com/pinecone-io/pinecone-java-client/pull/95)).

Takeaway: the problem is real and known, and SDK generators are already reducing it by design.
That is both validation and competition.

## Existing tools (what they already cover)
- **Schema diff in CI:** oasdiff is open source, supports OpenAPI 3.0 and 3.1, and can fail a CI job on
  breaking changes ([oasdiff](https://github.com/TuFin/oasdiff)). Optic, long the open-source default,
  is reported as archived ([migration guide](https://dev.to/deepaksatyam/optic-is-dead-a-2026-migration-guide-for-openapi-breaking-changes-4go2)).
- **SDK generators** (Speakeasy, Fern, Stainless and others) add forward-compatible types.
- **Contract testing** (Pact and similar) checks agreed interactions between specific consumers and providers.

Codevow should not compete with schema diffs. Its claim has to be the part they cannot see.

## What only execution shows (real-package benchmark, `benchmarks/real-packages`)
Libraries real Python SDKs are built on, installed from PyPI. Reproduce with
`codevow benchmark benchmarks/real-packages/manifest.yaml`. Result on 2026-12-15: 6/6 expected
findings, 0 unexpected, about 6 seconds with cached environments.

| Scenario | Schema diff says | Execution shows |
|---|---|---|
| r1 id: string -> string or integer | risky change | pydantic 2 SDK rejects integer ids; pydantic 1 SDK coerces them |
| r2 amount: integer -> number | risky change | pydantic 2 rejects 0.5; pydantic 1 silently turns 0.5 into 0 (no error at all) |
| r3 optional field added | usually safe | marshmallow 3.26 and 4.4 both reject the new field ("Unknown field") |
| r5 no contract change | nothing to report | upgrading the SDK from pydantic 1 to 2 breaks integer ids the contract always allowed |
| r4 control | nothing | nothing (no false positives) |

Each finding comes with a reduced response (for example `{"id": 1}`) and a regression test that
was run and fails on the affected version only.

Honest limits: these are libraries, not complete vendor SDKs.

## A real vendor SDK: qdrant-client (see [case study](../case-studies/qdrant.md))
Three released qdrant-client versions against server spec v1.12 -> v1.20, the real client over a mock
transport. Verified by hand: clients 1.12 and 1.16 fail on a `memory` field the 1.20 spec allows
(outside Qdrant's documented one-minor-version window, so expected); and 1.20.1 rejects unknown fields
inside nested objects such as `quantization_config`, a forward-compatibility risk inside that window.
Useful as a concrete, honest example in conversations with SDK maintainers; it is not a report of a
Qdrant incident.
