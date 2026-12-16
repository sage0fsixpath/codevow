# Case study: qdrant-client against Qdrant server 1.20 responses

Date: 2026-12-16. Independent study on public, Apache-2.0 licensed code. Qdrant is not a Codevow
customer or partner and was not involved.

## Question
If the server's API is at version 1.20, which released Python client versions break when decoding
`GET /collections/{collection_name}` responses the server's own OpenAPI spec allows?

## Setup
| | |
|---|---|
| Contract | Qdrant server OpenAPI spec, v1.12.0 (commit `a0d2ecc`) → v1.20.0 (commit `222b2e4`), fetched and checksum-verified by `examples/case-studies/qdrant/fetch_specs.py` |
| SDK versions | `qdrant-client` 1.12.2, 1.16.2, 1.20.1 from PyPI |
| Execution | the real `QdrantClient.get_collection`, its own HTTP layer and generated models, over an httpx mock transport (no server, no network) |
| Run | 300 schema-valid responses, seed 7, 4,101 executions, about 2 minutes with cached environments |

Reproduce: `python examples/case-studies/qdrant/fetch_specs.py` then
`codevow run examples/case-studies/qdrant/codevow.yaml`.

## What a schema diff says
Codevow's contract analysis lists the changes between the two specs for this response: three new
`datatype` enum values, `wal_config` and two optimizer fields becoming optional, `on_disk_payload`
becoming nullable, `vectors_count` removed, and many new optional fields, each rated "usually safe".

## What execution showed
Root causes, with the number of generated responses that hit each one per client version (top rows):

| Root cause | 1.12.2 | 1.16.2 | 1.20.1 |
|---|---|---|---|
| `config.params.vectors.memory` rejected as an unknown field | 104 | 104 | - |
| `...vectors.quantization_config.scalar.memory` rejected | 103 | 104 | - |
| `...vectors.hnsw_config.memory` rejected | 101 | 101 | - |
| `...vectors.hnsw_config.inline_storage` rejected | 101 | - | - |
| `optimizer_config.deleted_threshold` missing (required by the client) | 36 | 36 | - |
| `optimizer_config.vacuum_min_vector_number` missing | 30 | 30 | - |
| `wal_config` missing | 38 | - | - |
| new payload-index parameters (`enable_hnsw`, `memory`, `nested`, `prefix`) rejected | yes | yes | - |
| an unknown field inside `quantization_config` rejected | yes | yes | **yes** |
| response with no `result` (the spec marks it optional) | yes | yes | yes |

The "new optional field, usually safe" rating does not hold for this client: its nested config models
reject fields they do not declare, while the top-level object ignores them.

## Verified by hand
Two realistic responses written by hand (not generated) and run through each real client:

| Response | 1.12.2 | 1.16.2 | 1.20.1 |
|---|---|---|---|
| vectors config with `"memory": "cached"` (allowed by the 1.20 spec) | fails: extra inputs not permitted | fails: same | ok |
| `wal_config` omitted (optional in the 1.20 spec) | fails: field required | ok | ok |
| a hypothetical new field inside `quantization_config.scalar` | fails | fails | **fails** |
| the same hypothetical field at the top level of `result` | ok | ok | ok |

## How to read this
- qdrant-client's own compatibility check accepts a client and server only within one minor version
  (`qdrant_client/common/version_check.py`: `abs(server.minor - client.minor) <= 1`) and warns
  otherwise. Clients 1.12 and 1.16 against a 1.20 server are outside that window, so their failures
  are expected under Qdrant's stated policy, not bugs. What Codevow adds is precision: which fields
  break which versions, for example that 1.16 already tolerates a missing `wal_config` and 1.12 does not.
- The finding inside the window is the useful one: 1.20.1 rejects unknown fields in nested objects
  such as `quantization_config`. If a 1.21 server adds a field there, 1.20 clients, which the policy
  says are compatible, would fail to read the collection. This is a forward-compatibility risk, not
  an observed incident.
- A spec observation: the response wrapper marks `result` optional; every client correctly refuses
  a response without it. The spec is looser than the real contract.

## Limitations
- Responses are generated from the spec, not captured from a real server. Codevow shows what the spec
  allows and how clients react; it does not show how often a real 1.20 server sends, for example, a
  `memory` field (that depends on collection configuration).
- The spec is generated from Rust and uses `{"nullable": true}` alone to mean "null"; read literally,
  OpenAPI 3.0.3 would allow any value. Codevow reads it as null and lists each place (21) in the
  report's interpretation notes.
- Map-valued fields (for example `payload_schema`) receive a synthetic key, `x_codevow_extra`.
- One endpoint and three client versions; other endpoints and the async client were not tested.

## What this case study changed in Codevow
Running a large real spec exposed problems the synthetic examples did not:
- **Signature noise from unions.** pydantic reports errors for every union branch it tried; one cause
  became dozens of findings (183 in the first run). The default signature now keeps only the closest
  branch, and runs show a **root causes** table across findings and versions.
- **Cost.** The first run took 20.5 minutes (40,953 executions), mostly reducing and writing regression
  tests for every finding. `execution.max_reductions` (default 20) spends that work on the most
  severe, widest findings: 2 minutes, 4,101 executions.
- **Formats.** `date-time` is not asserted by jsonschema without an extra package, so generated
  strings like `"sample"` passed validation. Fields with a known format now only get well-formed values.
- **OpenAPI 3.0 `nullable` idiom.** See limitations.
