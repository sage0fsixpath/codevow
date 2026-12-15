# Outreach

## Who to contact
A good candidate team:
- publishes a Python SDK and supports at least two major versions at once (check the PyPI release
  history and their support policy);
- publishes an OpenAPI spec, or generates the SDK from one;
- has changelog entries or issues about SDK breakage after API changes (search their issues for
  "ValidationError", "unknown enum", "breaking change", "deserialize");
- is small enough that you can reach the SDK maintainers directly.

Companies the spec lists as prospects to investigate (Stripe, Supabase, Qdrant, Pinecone, PostHog,
Resend, Sentry, Cohere, ElevenLabs) are examples, not contacts or customers. Large companies are
slow to say yes; include mid-size API companies and open-source maintainers.

Find the person: the SDK repository's top recent committers, the maintainers listed in the repo, or
a developer-relations contact. Use their public professional channels only.

## Rules
- Personal messages only, at most 15 at a time, each mentioning something specific about their SDK.
- Never open GitHub issues or pull requests just to promote Codevow.
- No follow-up more than once. Stop if someone says no.
- Say plainly that this is an early project by a solo developer.

## Template: first message (email or LinkedIn, under 120 words)
> Subject: How do you catch SDK breakage before an API change ships?
>
> Hi {name}, I saw that {SDK} supports {versions} and that {specific issue or changelog entry}.
>
> I'm building an open-source tool that runs real SDK versions against API responses the new
> contract allows, and reports which versions break, with a minimal failing response and a
> regression test. It also catches breaks a schema diff can't, like a dependency upgrade with no
> contract change.
>
> I'm not selling anything yet. I'd value 20 minutes to hear how you handle this today, including
> if the answer is "it's solved". Would next week work?
>
> {your name}, {link to the repository}

## Template: one follow-up (after 5-7 days)
> Hi {name}, one follow-up on this. If it's not a problem for {SDK}, a one-line "not an issue for
> us" is genuinely useful to me. Thanks either way.

## Template: after a good call
> Thanks for the time today. As discussed, here is how to run it against {SDK} on your machine:
> {steps}. I can pair on the adapter on {date}. Your code and responses stay on your machine;
> nothing is uploaded unless you choose to.
