# Single sign-on (OpenID Connect)

One identity provider per organization: Okta, Microsoft Entra ID, Google Workspace, Auth0, Keycloak
or any OpenID Connect provider. Status: alpha. Tested against a fake provider (automated) and the
development provider in `scripts/dev-oidc-provider.py` (in a browser); not yet against a real vendor.

## Setup
1. Server: set `CODEVOW_SECRET_KEY` to a Fernet key (client secrets are stored encrypted with it):
   `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
   Keep it secret and stable: changing it makes stored client secrets unreadable.
2. At your identity provider, create a web application (confidential client, authorization code
   flow) with the redirect URI shown in Codevow: `<CODEVOW_PUBLIC_URL>/api/v1/auth/sso/callback`,
   scopes `openid email profile`.
3. In Codevow, Settings > Single sign-on (owners): issuer URL, client ID and secret. Codevow reads the
   provider's discovery document and keys and refuses to save if they are inconsistent.
4. Members: existing members link their account from their account page. New people are invited
   by email as usual and can accept by signing in with SSO.
5. Optional: "Require single sign-on". Members then reach the organization only through a session
   that came from its provider. Owners keep password access, so a provider outage cannot lock
   everyone out.

## Trust rules
- **Matched by subject, never by email.** A provider user maps to a Codevow user only through a
  stored link (provider, `sub`). A provider cannot sign in as an existing Codevow account by
  claiming its email; linking an existing account requires its owner to be signed in.
- **Invitation-gated sign-up.** A first SSO sign-in creates an account only when this organization
  has a pending invitation for the provider's verified email and no account uses that email yet.
  Automatic joining by email domain is not available: it needs domain ownership verification.
- **Token checks.** Authorization code flow with PKCE (S256), `state` bound to the browser with a
  cookie, `nonce`, single-use sign-in attempts valid 10 minutes. ID tokens must be RS256, PS256 or
  ES256 signed by a key from the provider's JWKS (`none` and HMAC refused), with matching issuer,
  audience (and `azp`), unexpired. Keys are re-fetched once when an unknown key id appears (rotation).
- **Server-side requests are guarded.** Provider URLs must be HTTPS and resolve to public addresses;
  redirects are not followed; responses are capped at 1 MiB. `CODEVOW_ALLOW_INSECURE_IDP=true`
  relaxes this for local development only.
- **Audited.** Connection changes, sign-ins, rejections (with reason), links and unlinks.

## Not included yet
SAML, SCIM provisioning, domain verification and automatic domain joining, signing out at the
provider (RP-initiated logout), and per-organization session lifetimes.
