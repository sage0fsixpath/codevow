# Interview guide (20-30 minutes)

Ask about their past, not your product. Listen for specifics: dates, versions, costs. Do not pitch
until the last five minutes, and only if they described the problem themselves.

## Context (3 min)
- What do you maintain? Which languages? How many SDK versions do you support right now?
- How is the SDK built: generated (which generator) or hand-written? What do you use for models
  (pydantic, dataclasses, attrs, marshmallow...)?

## The last time (10 min)
- Tell me about the last time an API change or a dependency upgrade broke an SDK for users.
  - When was it? What changed? Which versions were affected?
  - How did you find out? (customer ticket, monitoring, CI, by accident)
  - How long until it was fixed and released? Who worked on it?
  - What did it cost: support load, customer escalation, hotfix releases?
- How often does something like that happen? Can you think of another one?

## Today's safeguards (5 min)
- What runs before an API change ships? Schema diff (oasdiff?), contract tests, SDK test suites?
- Do you test old SDK versions against new API responses? How?
- Did your generator's forward-compatibility features (open enums, lenient parsing) remove the problem?
- What would have caught the last incident? Why didn't it?

## Priorities and buying (5 min)
- Where does this rank against your other problems this quarter?
- Have you tried to solve it? What did you build or buy? What did it cost?
- If something caught these before release, who would decide to use it, and who would pay?

## Only if they described real pain (5 min)
- Show the [demo](demo-script.md). Then: "Would this have caught your last incident?"
- "Would you run it on your SDK this week, on your machine, with me helping write the adapter?"
- Ask for the next release date and permission to follow up then.

## After the call (same day, in tracker.csv)
Record: versions supported, incidents and dates, current tools, whether they would try it, exact
quotes for any strong statement, and next step with a date. Mark compliments as compliments.

Questions from the spec that every interview must answer:
1. Do they support multiple SDK versions?
2. Are compatibility regressions a recurring problem?
3. Do current tools already solve it?
4. Would Codevow save meaningful engineering time?
5. Would they run it on successive releases?
6. Would they pay for team functionality?
