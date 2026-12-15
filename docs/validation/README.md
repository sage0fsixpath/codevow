# 14-day validation experiment

Goal: find out, with evidence rather than compliments, whether SDK maintainers have this problem
often enough to run Codevow on successive releases and pay for team features. Spec section 53.

## What is already built (technical requirements of the experiment)
| Requirement | Status |
|---|---|
| One synthetic API contract | `examples/payment-api` |
| Two real Python SDK environments | payment example (pydantic-based SDK builds) and `benchmarks/real-packages` (pydantic 1.10/2.14, marshmallow 3.26/4.4 from PyPI) |
| Reproducible compatibility difference | 6/6 expected findings in the real-package benchmark, 12/12 in the seeded benchmark |
| Schema-valid inputs, reduced failing response, executable regression test, HTML report | every run |
| Documented reproduction | README "Five-minute example" |
| Benchmark on licensed public packages | `benchmarks/real-packages` (MIT libraries, installed from PyPI, nothing vendored) |

## Hypotheses (each can be wrong)
1. **Problem:** teams that ship and support several SDK versions get broken by API or dependency
   changes often enough to care (at least once a quarter).
2. **Gap:** their current checks (schema diff such as oasdiff, contract tests, SDK-generator
   forward-compatibility features) miss a meaningful part of it, especially breaks a schema diff
   cannot see: dependency upgrades with an unchanged contract (r5), "safe" additions that strict
   decoders reject (r3), and silent data changes (r2).
3. **Usage:** a maintainer who tries it on their own SDK will run it again on the next release.
4. **Value:** a team would pay for shared history, CI gating and exceptions; $99/month is a guess.

## Success and stop criteria (decide before talking to anyone)
| Signal by day 14 | Continue | Rethink |
|---|---|---|
| Conversations with maintainers who support 2+ SDK versions | >= 8 | < 5 after honest effort |
| Of those, report a compatibility break reaching users in the last 6 months | >= 4 | <= 1 |
| Try Codevow on their own SDK (with your help) | >= 3 | 0 |
| Found something their existing checks did not | >= 1 | 0 across all trials |
| Run it again on a later release without being asked | >= 2 | 0 |
| Agree to a paid pilot or sign a letter of intent | >= 1 | 0 and "too expensive" is not the reason |

If most answers are "our generator's open enums and oasdiff already cover it", that is the
experiment working: narrow the product to what they miss (dependency upgrades, silent changes,
cross-version evidence) or stop. Do not count "this is cool" as a signal.

## Plan
| Days | Work |
|---|---|
| 1-2 | Build a list of 30 candidate SDKs with [target-criteria](outreach.md#who-to-contact). For each, note supported versions, SDK generator, public OpenAPI spec. Fill `tracker.csv`. |
| 2-4 | Send 15 personal messages ([templates](outreach.md)). No mass mail, no unsolicited GitHub issues. |
| 3-10 | 20-30 minute conversations with the [interview guide](interview-guide.md). Show the [demo](demo-script.md) only after hearing their story. |
| 5-12 | For willing teams: run Codevow on their SDK, on their machine or CI, with an adapter you write together. Their code never leaves their machine. |
| 10-14 | Ask for the second run on their next release. Offer the [pilot](pilot-offer.md) to teams that found value. |
| 14 | Score against the table above. Write down what you learned, including negative results. |

## Budget (target: $25 or less, excluding your time)
| Item | Cost |
|---|---|
| Codevow CLI, benchmarks, CI (GitHub Actions on a public repo) | $0 |
| Video calls (Google Meet / Zoom free tier) | $0 |
| Optional: domain for a contact address and landing page | about $10-15/year |
| Optional: hosting the web app for pilots | $0 if run locally or by the pilot team; do not buy hosting before a pilot asks for it |

## Evidence collected so far
See [evidence.md](evidence.md): public reports of the problem, existing tools, and what the
real-package benchmark shows.

## Rules
- Never imply that a company uses, endorses or pays for Codevow. Prospects are prospects.
- Do not run customers' SDK code on your machines; run it on theirs.
- Payment: no provider is set up. Confirm which provider can serve a Bangladesh-based business,
  and the tax position, before taking money; a pilot can start with a letter of intent.
