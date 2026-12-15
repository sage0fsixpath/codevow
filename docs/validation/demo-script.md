# Five-minute demo

Prepare: environments cached (run both commands once beforehand), terminal font large, report open.

1. **The question (30 s).** "If you release this API change today, which SDK versions break?"
2. **The change (30 s).** Show `examples/payment-api/openapi-old.yaml` vs `openapi-new.yaml`:
   `payment_id` may now be an integer; `status` gains `refunded`. Both look harmless.
3. **The run (60 s).** `codevow run examples/payment-api/codevow.yaml`. Point at: 200 generated
   responses, each one checked against the contract, both SDK versions executed for real.
4. **The evidence (60 s).** Open the report. Matrix: 1.0.0 fails every response the new contract
   adds. Finding: the reduced response `{"amount":1,"payment_id":2,"status":"failed"}`, the regression
   test that fails on 1.0.0 and passes on 2.0.0. "What changed in the contract" shows both changes
   were exercised.
5. **What a schema diff cannot see (60 s).** `codevow benchmark benchmarks/real-packages/manifest.yaml`.
   r5: the contract did not change at all, and upgrading pydantic 1 to 2 still breaks integer ids.
   r3: adding an optional field, rated safe, breaks marshmallow-based clients.
6. **How it fits (30 s).** Runs on their machine or CI; GitHub Action; policy with expiring
   exceptions. Ask: "Would this have caught your last incident?"

Do not show the web app unless they ask about teams; do not show AI explanations unless asked
(they are optional and not the point).
