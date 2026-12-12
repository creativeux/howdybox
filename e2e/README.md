# Browser tests

One Playwright test of the whole first-run journey, in Chromium, against
the app with the VoIP.ms mock (`docs/voipms/mock-server.md`):

sign up → confirm the email (the link read from Mailpit) → setup wizard on
the full path → Home showing the new phone. On the way it opens each of
the hardware guide's five parts, and checks the adapter settings against
the line the wizard made at the mock (copying them with "Copy all" and
reading the clipboard back).

Nothing reaches VoIP.ms or sends real email.

## Running it

From the repository root, start a fresh mock stack. Each run buys a number
in the app's database, which keeps one owner per number, so a database
lasts three runs (the scenario's three Denver numbers):

```bash
docker compose -f docker-compose.yml -f docker-compose.mock.yml down -v
docker compose -f docker-compose.yml -f docker-compose.mock.yml up -d --build --wait
```

Then:

```bash
cd e2e
pnpm install
pnpm exec playwright install chromium
pnpm test
```

`down -v` deletes the mock stack's database only (its own Compose project);
the plain stack's is untouched.

| Variable | Default | |
|---|---|---|
| `E2E_BASE_URL` | `http://localhost:3000` | the app (`http://localhost:5173` against the hot-reload loop in the README) |
| `E2E_MOCK_URL` | `http://localhost:8100` | the mock (reset to `fresh-account` before the test) |
| `MAILPIT_URL` | `http://127.0.0.1:8025` | Mailpit's API |
| `E2E_SLOW_MO` | `0` | milliseconds added to each action; with `--headed`, to watch it (`E2E_SLOW_MO=1500 pnpm exec playwright test --headed`) |

A failed run keeps a trace: `pnpm exec playwright show-trace
test-results/<test>/trace.zip`. CI (`e2e` job, pull requests to `main`)
uploads it with the stack's logs.

Checks: `pnpm exec prettier --check '**/*.ts'` and `pnpm exec tsc --noEmit`.
The pre-commit hook runs both on changed files here, so run `pnpm install`
in `e2e/` before committing to it.
