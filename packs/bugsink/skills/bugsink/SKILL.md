---
name: bugsink
description: Read and triage errors in a Bugsink (Sentry-compatible) error tracker via its REST API or UI. Use when asked to check, list, triage or analyse Bugsink / Sentry-DSN issues or events in any project (local `make bugsink`, docker compose, or a hosted instance), to decide which errors are real bugs, or to find the events behind a `request_id`. Read-only by default.
---

# Bugsink triage

Bugsink is a self-hosted Sentry-compatible tracker. Hierarchy: team > project > issue (grouped errors, `friendly_id` like `STORK-3`) > event (one occurrence).

## Rules

- **Read-only.** Never resolve, mute, reopen, delete issues or post comments unless the user explicitly asks. Allowed: `GET` only.
- Only the instance the user named or the project config points to. A local instance may hold production-like data: no writes anywhere else (v3/DBs), no copying event payloads into reports beyond what a finding needs.
- **No secrets in reports**: mask tokens, DSN keys, cookies, emails of real people, passwords. Events already filter some; still check `request.headers` and `extra`.
- Keep the API token in a file under the scratchpad (`chmod 600`), never echo it or commit it.

## 1. Find the instance and credentials

Look in this order (first hit wins):

```bash
rg -n 'BUGSINK_URL|SENTRY_DSN' .env .env.local docker-compose*.yml 2>/dev/null   # URL is the browser address; DSN host may be a docker-internal name (bugsink:8000)
rg -n -i 'bugsink' Makefile README.md docs/ | head -20                              # make target, port, default login
docker ps --format '{{.Names}} {{.Ports}}' | rg -i bugsink                          # actual running container + host port
```

Typical local layout (example, Stork): `make bugsink` starts the container, UI `http://localhost:5562`, login in README (`admin@stork.local` / `admin`), DSN and URL written to `.env.local`. Mule: same layout on `http://localhost:5572`. The URL the browser uses is `BUGSINK_URL`; use it for the API too.

If the instance is not up: `make bugsink` (check `make help`). Do not start anything pointing at production.

## 2. Get an API token

API base: `$URL/api/canonical/0/`, auth `Authorization: Bearer <token>`. OpenAPI schema (no auth): `curl -s $URL/api/canonical/0/schema/`.

Local container (creates a token in the local Bugsink DB, the one allowed write; tell the user):

```bash
C=$(docker ps --format '{{.Names}}' | rg -i bugsink | head -1)
docker exec "$C" bugsink-manage create_auth_token | tail -1 > $SCRATCH/tok && chmod 600 $SCRATCH/tok
```

Hosted instance: ask the user for a token (UI: avatar menu > Auth tokens). Never log in with guessed passwords.

## 3. Query

```bash
URL=http://localhost:5562; H="Authorization: Bearer $(cat $SCRATCH/tok)"; B=$URL/api/canonical/0
curl -s -H "$H" $B/projects/                                     # id, slug, digested_event_count, stored_event_count
curl -s -H "$H" "$B/issues/?project=1&sort=last_seen&order=desc" # sort: digest_order | digested_event_count | last_seen
curl -s -H "$H" "$B/events/?issue=<issue-uuid>&order=desc"       # list is slim (id, timestamp)
curl -s -H "$H" $B/events/<event-uuid>/                          # full: .data.exception.values[], .tags, .request, .breadcrumbs, .extra, .environment, .release
curl -s -H "$H" $B/events/<event-uuid>/stacktrace/               # readable trace
```

Lists are cursor-paginated (`next` URL, follow it until null). Issue fields: `friendly_id`, `calculated_type`, `calculated_value`, `digested_event_count` (total seen), `stored_event_count` (kept; may be lower), `first_seen`, `last_seen`, `is_resolved`, `is_muted`.

Handy extraction (python3, one line per issue):

```bash
curl -s -H "$H" "$B/issues/?project=1" | python3 -c "import json,sys
for i in json.load(sys.stdin)['results']: print(i['friendly_id'],i['calculated_type'],i['calculated_value'][:100].replace('\n',' '),i['digested_event_count'],i['first_seen'][:16],i['last_seen'][:16],'res' if i['is_resolved'] else 'open')"
```

For an event: the innermost-cause frames are the **last** items of `exception.values[*].stacktrace.frames`; `breadcrumbs.values` holds the log lines before the error; `tags.request_id` links to the server log and to companion events (search `request_id:<id>` in the UI, or compare tags via the API).

UI fallback: `$URL/` > project > issue list; filter/search box supports `request_id:<id>`.

## 4. Triage routine

1. List all projects, then all issues per project (sorted by `last_seen`). Note the instance clock: compare `last_seen` to `date -u`.
2. Per issue: pull the latest event (and the first if `first_seen` differs a lot); read exception chain, top app frame (ignore `vendor/`), `request.url`, `environment`, `release`, breadcrumbs.
3. **Group duplicates**: same root cause under different issues (e.g. the Messenger wrapper issue + the Console exception issue) and companion events (browser network log tied by `request_id`) = one finding.
4. Frequency shape: events per minute/day (list events ascending, bucket `timestamp`). Burst after deploy/boot vs steady vs one-off. Compare `last_seen` to now: still happening or dead since a fix.
5. Verify before judging: reproduce cheaply and read-only (`rg` the message in code, `docker logs`, the console command list, the config value). A claim "still happens" needs a recent event or a reproduction.
6. Classify each group:
   - **BUG** real defect in project code or its kit/library: fix.
   - **CONFIG** local/environment setup (missing env value, unreachable service, VPN, empty `.env.local`): fix the setup, or make the app handle it quietly.
   - **EXPECTED** correct reaction to a user/client error or a deliberate demo/test (4xx, validation, "fails on purpose" pages): ignore, or tell the project to stop reporting it.
   - **NOISE** companion/diagnostic events, test runs, deprecations: ignore.
   - Verdict: **fix now** (user-visible, recurring or data risk) / **later** (real but rare or harmless) / **ignore**, one sentence of reason.

## 5. Report

Chat: first line = result and status, 3-6 bullets, one thought per line. Full table to a file the user named (or the project's working-notes folder):

| Issue | What | Events | First / last seen | Class | Verdict | Reason |

Below the table: per group the evidence (exception, top app frame as `path:function`, request URL, tags), what was verified and how, what could not be verified. Say which instance/project it came from. Never include secrets.
