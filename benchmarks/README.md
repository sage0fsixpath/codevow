# Seeded-defect benchmark

```powershell
.venv\Scripts\codevow benchmark benchmarks/manifest.yaml
```

`sdk/v1` and `sdk/v2` are two versions of a synthetic, standard-library-only SDK. Each scenario in
`scenarios/` has a baseline and candidate JSON Schema and a config; `manifest.yaml` lists every
finding the engine should produce. The command exits 0 only if every expected finding is matched,
no unexpected finding appears, every recommendation matches, and every generated regression test
fails exactly where its reduced response failed.

| Scenario | Seeded behaviour | Expected |
|---|---|---|
| s01 | integer id where 1.0 requires a string | confirmed regression in 1.0.0 |
| s02 | field becomes nullable | confirmed regression in 1.0.0 |
| s03 | new enum value | confirmed regression in 1.0.0 |
| s04 | nested object may become a string | confirmed regression in 1.0.0 |
| s05 | integer becomes number; 1.0 silently truncates | potential behavioural difference |
| s06 | default for missing field changes usd → eur | potential behavioural difference |
| s07 | SDK fails to install | environment failure, never a regression |
| s08 | 2.0 fails on every second call | flaky |
| s09 | same as s06, declared expected | intentional change, safe |
| s10 | passing control | no findings |
| s11 | SDK breaks only on contract-invalid input | no findings |
| s12 | required field becomes optional | confirmed regression in 1.0.0 |
| s13 | bug in both versions on baseline-valid input | existing baseline failure ×2 |

Limitations: the defects were written by the same people who wrote the engine, so a perfect score
shows the engine handles these known patterns, not how it performs on unseen real-world SDKs.
False negatives here are only measured against seeded defects. No comparison against other
generation strategies yet.
