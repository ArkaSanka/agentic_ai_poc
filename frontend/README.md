# frontend

Next.js chat dashboard: login, per-user account balances, and the CopilotKit chat sidebar.

## Business logic

- **Real login/signup**, not a hardcoded demo account. `lib/auth.tsx` calls the backend's `/auth/login`/`/users`, and the dashboard fetches the logged-in user's actual accounts from `/users/me/accounts` rather than a fixed list of account IDs.
- **Session token forwarded into the chat.** `<CopilotKit properties={{ sessionToken: token }}>` forwards the token into `RunAgentInput.forwardedProps`, which `copilotkit_runtime` reads to scope the chat session and authenticate banking actions as the logged-in user (see `copilotkit_runtime/README.md`).
- **Balance auto-refresh after a chat-driven transfer.** `TransferWatcher` subscribes to the CopilotKit agent's `onRunFinalized` lifecycle event and bumps a `refreshKey` that `AccountBalance` includes in its fetch dependencies. Without this, the dashboard and the chat sidebar are two independent React trees with no shared data flow, and a transfer completed in chat would never be reflected in the balance card until a manual page reload.

## Resiliency / security posture

- **Session token held in memory only** (`useState` in `AuthProvider`), never persisted to `localStorage`/`sessionStorage`. A banking session token is exactly what an XSS payload would go looking for — the accepted tradeoff is that a page refresh logs the user out.
- **Every account-data fetch sends `Authorization: Bearer <token>`** — `AccountBalance` and the dashboard's account-list fetch both require it, so the backend's per-user ownership check (`require_service_or_user`) is actually exercised rather than bypassed by an anonymous request.
- **CopilotKit's debug inspector is disabled** (`enableInspector={false}`) — it's on by default and renders a floating debug overlay, which has no place in a production-facing banking UI.

## Known gaps

- No automated tests yet (`find frontend -iname "*test*"` turns up nothing) — the account-balance rendering path is exercised only via manual/agent-driven browser checks during development, not CI.
