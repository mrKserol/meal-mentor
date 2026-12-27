# Session resilience and local meal drafts

## Scope

Fix the observed 401 in an open editor: an access token expires after 15 minutes, while refreshing the whole page had previously renewed the session. No backend token lifetimes, nutrition files, database schema, AI models, or deployment settings change.

## Behavior

- Protected API calls read the current token rather than relying on a stale React prop. Only a protected HTTP 401 triggers refresh and a single retry; public authentication requests, HTTP 403, network failures and 5xx are not automatically replayed. A refresh request times out after 15 seconds. The API's authentication dependencies reject unauthorized requests before executing their handlers. No arbitrary retry of a possibly completed save.
- Concurrent calls share a refresh promise. Web Locks coordinate refresh-token rotation across tabs when available. A stale request for another account is rejected, and an in-flight refresh cannot restore a session after logout.
- If refresh actually expires or is revoked, the login view explains that the user should return to the same account. Temporary errors do not discard credentials.
- Unsaved composition and scheduled time are recoverable from local, account/meal-scoped drafts within 24 hours. An existing meal restores when reopened; new text and photo drafts can be resumed from the Add Meal menu. Photos retain the existing IndexedDB storage; the composition draft does not contain image bytes or URLs. A successful save, explicit discard, or explicit logout clears local composition drafts; a session-expiry redirect keeps them. No automatic server-side save on recovery.

## Verification

- `npm --prefix frontend test`: 12 tests, including six auth regressions and two draft-store regressions. `npm --prefix frontend run build`: TypeScript and Vite compile successfully.
- Backend suite: 711 tests pass against isolated SQLite with dummy credentials, no live AI requests.
- Local Chrome on a temporary SQLite database: issue an access token valid for 9 seconds; open editor, change rice weight, wait for expiry, search products without reloading. Exactly one successful refresh. Revoke refresh token in test DB, wait for expiry; verify login notice; issue a new same-user token, reopen the meal, restore and save the edited 220 g dry rice and zucchini (818 kcal), only one meal, draft removed.
- Two tabs with the same expired access token and deliberately delayed refresh: one successful refresh, both lookups continue. Temporarily failing refresh keeps the old credentials, does not re-execute a mutation, and succeeds after connectivity returns. A second 401 stops after one retry. Logout during refresh does not restore tokens.
- Text and photo recognition tested using fixed model JSON on local fixture server: edit weight, reload the page, reopen the draft, confirm restored values. No real photo/AI service calls or production credentials used.

## Deployment

Branch `feature/session-resilience` is based on staging v4 commit `5375907`. Publish/deploy only after user approval. Existing staging and production services remain unchanged until then. No new migration or environment variable is needed.
