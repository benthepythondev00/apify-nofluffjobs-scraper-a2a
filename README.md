# No Fluff Jobs Scraper A2A Agent

An [Agent-to-Agent (A2A) protocol v1.0](https://a2a-protocol.org/latest/) Agent Card, `agents.json` catalog and JSON-RPC 2.0 server for the public [No Fluff Jobs Scraper Apify Actor](https://apify.com/benthepythondev/nofluffjobs-scraper). AI agents discover the card at `/.well-known/agent-card.json`, read its skills, and send tasks to `POST /a2a`. The server runs the Apify Actor, maps the response to A2A task artifacts, and returns No Fluff Jobs tech job listings or a deterministic hiring and salary summary.

No Fluff Jobs is a European tech job board known for transparent salary ranges and structured technology tags. The wrapper uses only the Python standard library (Python 3.9 or newer) and has no third-party dependencies.

## What is in this repository

| File | Purpose |
| --- | --- |
| `server.py` | A2A v1.0 HTTP server: `GET /.well-known/agent-card.json`, `GET /.well-known/agents.json`, `POST /a2a` (JSON-RPC 2.0), `GET /health`. |
| `agent-card.json` | Committed A2A v1.0 Agent Card for the No Fluff Jobs Scraper agent. |
| `agents.json` | `agents.json` catalog entry (array format) with the agent's two capabilities and JSON Schemas. |
| `data/nofluffjobs-actor.json` | Snapshot of the live Apify Store metadata used to build the card. |
| `scripts/generate_card.py` | Regenerates the card, catalog and snapshot from the public Apify Store API (`--write`, `--check`). |
| `tests/test_server.py` | Offline test suite: card schema, JSON-RPC methods, task lifecycle, cancellation, auth, salary parsing and a local mock of the Apify API. |
| `Dockerfile` | Container entry point for the server. |

## Quick start

```bash
git clone https://github.com/benthepythondev00/apify-nofluffjobs-scraper-a2a.git
cd apify-nofluffjobs-scraper-a2a
python3 -m unittest discover -s tests -v

export APIFY_TOKEN=<your Apify API token>
export A2A_PUBLIC_URL=https://your-agent-host.example
python3 server.py --host 127.0.0.1 --port 8787
```

`GET /health` returns `{"status": "healthy"}`. The Agent Card is served at `http://127.0.0.1:8787/.well-known/agent-card.json`.

Environment variables:

| Variable | Required | Purpose |
| --- | --- | --- |
| `APIFY_TOKEN` | yes for searches | Apify API token used to run `benthepythondev/nofluffjobs-scraper`. |
| `A2A_PUBLIC_URL` | recommended | Public HTTPS origin baked into the served card and catalog URLs. |
| `A2A_BEARER_TOKEN` | when exposed publicly | When set, `POST /a2a` requires `Authorization: Bearer <token>` and the served card declares the bearer scheme. |
| `APIFY_BASE_URL` | no | Override the Apify API base (default `https://api.apify.com`). |
| `A2A_ACTOR_ID` | no | Override the Actor id (default `benthepythondev~nofluffjobs-scraper`). |
| `A2A_RUN_TIMEOUT` | no | Seconds to wait for one Actor run (default `240`). |

The committed `agent-card.json` and `agents.json` use the RFC 2606 reserved host `https://apify-nofluffjobs-scraper-a2a.example.com` as the deployment placeholder. The server replaces that origin at request time with `A2A_PUBLIC_URL` (or the request `Host` header), so the card served at `/.well-known/agent-card.json` always advertises the real endpoint. If you deploy the server at `https://agent.example.org`, set `A2A_PUBLIC_URL=https://agent.example.org` and the served interface URL becomes `https://agent.example.org/a2a`.

## Agent Card

The card at `GET /.well-known/agent-card.json` follows the A2A v1.0 AgentCard shape:

- `supportedInterfaces`: one JSON-RPC interface (`protocolBinding: "JSONRPC"`, `protocolVersion: "1.0"`) at `/a2a`.
- `provider`: `benthepythondev`, `https://apify.com/benthepythondev`.
- `documentationUrl` and skill links: the live product page on apify.com.
- `capabilities`: `streaming`, `pushNotifications` and `extendedAgentCard` are `false`.
- `skills`: `nofluffjobs.search_jobs` and `nofluffjobs.hiring_summary`.
- Caching headers: `Cache-Control: public, max-age=3600` and an `ETag` (conditional `If-None-Match` returns 304).

The same server serves `GET /.well-known/agents.json`, an array-based multi-agent catalog entry with each capability's `input_schema` and `output_schema` (see [agents.json spec](https://www.a2a-registry.org/resources/agents-json-spec)).

## Skills

### `nofluffjobs.search_jobs`

Searches No Fluff Jobs and returns normalized tech job rows. The input maps directly to the Apify Actor input:

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `searchUrls` | array | actor default search | Up to 20 No Fluff Jobs search URLs such as `https://nofluffjobs.com/jobs/python?criteria=python`. Apply filters such as technology, city, seniority or salary on the site, then paste the URL. Host must be `nofluffjobs.com`. |
| `keyword` | string | none | Optional keyword used to build a No Fluff Jobs search URL, such as `python`, `java`, `devops` or `data engineer`. |
| `maxResults` | integer | `50` | 1 to 500. |

Output artifact: JSON with `skill`, `input`, `count`, `items` (job rows with `id`, `title`, `company`, `location`, `salary`, `tags`, `is_remote`, `job_url`, `source_url`, `source`) and the `runId`, `datasetId` and `source` (the apify.com product URL), plus a plain-text summary part.

### `nofluffjobs.hiring_summary`

Runs the same search and computes aggregates from the returned rows only:

- `job_count`, `remote_count` and `remote_share`
- `by_company`: job count and remote count per company
- `by_location`: job count per location text
- `by_tag`: job count per technology tag
- `salary`: parsed salary ranges grouped by currency and pay period, with lower and upper min, max, mean and median

Salary figures are parsed from the visible salary strings returned by the Actor. Currencies and periods are kept separate and are never converted, normalized by working time, or tax-adjusted. Rows whose salary text has no numeric amount, such as `Undisclosed`, are counted in `rows_with_salary_text` but not in `rows_with_parsed_amounts`. No figure is estimated or invented.

## JSON-RPC endpoint

Send JSON-RPC 2.0 requests to `POST /a2a` with the A2A `A2A-Version: 1.0` header. Methods implemented: `SendMessage`, `GetTask`, `ListTasks`, `CancelTask`. Unsupported capabilities return the A2A error codes: `-32004` for streaming and extended card requests, `-32003` for push notification configuration, `-32001` for unknown tasks, `-32002` for canceling a finished task, `-32009` for an unsupported `A2A-Version`.

Search example:

```bash
curl -s -X POST http://127.0.0.1:8787/a2a \
  -H 'Content-Type: application/json' \
  -H 'A2A-Version: 1.0' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "SendMessage",
    "params": {
      "message": {
        "messageId": "msg-1",
        "role": "ROLE_USER",
        "parts": [
          {"data": {"keyword": "python", "maxResults": 25}}
        ]
      }
    }
  }'
```

The response is `{"result": {"task": {...}}}` with `status.state` set to `TASK_STATE_COMPLETED` and the rows in `artifacts[0].parts[0].data`. A plain-text part also works: `"Find python jobs, 25 results"` maps to `keyword=python` and `maxResults=25`. A URL in the text such as `https://nofluffjobs.com/jobs/devops?criteria=devops` is passed through as `searchUrls`. Add `configuration.returnImmediately: true` to return the task before the Actor finishes, then poll `GetTask` or call `CancelTask`.

Summary example: include `"skill": "nofluffjobs.hiring_summary"` in the data part, or write a request such as `"Summarize Python salaries by company and location"`.

A task is kept in process memory (last 500 tasks) and is not persisted across restarts. Use `historyLength` and `includeArtifacts` on `GetTask` and `ListTasks` to control response size.

## Deploying

Run behind an HTTPS reverse proxy and set `A2A_PUBLIC_URL` to the public origin. Set `A2A_BEARER_TOKEN` whenever the endpoint is reachable from the public internet, because every successful search runs the paid Apify Actor on the server's Apify account.

```bash
docker build -t nofluffjobs-a2a .
docker run --rm -p 8787:8787 \
  -e APIFY_TOKEN=<your Apify token> \
  -e A2A_PUBLIC_URL=https://your-agent-host.example \
  -e A2A_BEARER_TOKEN=<random token> \
  nofluffjobs-a2a
```

## Registry discovery

- Agent Card: `https://<your-host>/.well-known/agent-card.json`
- Multi-agent catalog: `https://<your-host>/.well-known/agents.json`
- Public A2A registries can index the card URL once the server is reachable; the A2A protocol discovery guide lists well-known URI and registry mechanisms: https://a2a-protocol.org/latest/topics/agent-discovery/

## Keeping the card current

```bash
python3 scripts/generate_card.py --check   # compares live Apify Store metadata with the committed files
python3 scripts/generate_card.py --write   # refreshes data/nofluffjobs-actor.json, agent-card.json and agents.json
```

The generator reads the public Apify Store API and needs no key. `--check` exits non-zero if the Actor title, description, version, icon, categories, pricing model or example input drifts from the committed snapshot.

## FAQ

**What does this agent return?** It returns structured No Fluff Jobs tech job listings (title, company, location, salary range, technology tags, remote flag, direct job URL and source URL) and deterministic hiring and salary summaries computed from the returned rows.

**Who is it for?** Recruiters, talent teams, salary researchers, sales and market researchers, and AI agents that need European tech hiring and salary data through an A2A interface or an Apify Actor run.

**How much does it cost?** The underlying Apify Actor uses pay-per-event pricing: on the Apify Free tier, `$0.003` per returned job result plus a `$0.00005` actor start event, with lower per-event prices on paid Apify plans. The live prices and terms are always on the product page: https://apify.com/benthepythondev/nofluffjobs-scraper

**Does it require a No Fluff Jobs account or browser?** No. The Actor reads public No Fluff Jobs search pages with plain HTTP.

**Can I filter by city, seniority or salary?** Yes. Apply filters on the No Fluff Jobs website, copy the resulting search URL, and pass it in `searchUrls`. The Actor preserves that search context and returns the visible results.

**Does it include full job descriptions?** No. This version focuses on search result cards for speed and reliability.

**How often should I run it?** Daily is good for monitoring new roles. Weekly is enough for salary and hiring research.

**How do I avoid duplicates?** Use `id` or `job_url` as the stable deduplication key.

## Pricing and terms

The No Fluff Jobs Scraper Actor is pay-per-event on Apify; the live prices, limits and terms are on the product page:
https://apify.com/benthepythondev/nofluffjobs-scraper

This project is an independent A2A wrapper around the public Apify Actor. It is not endorsed by Apify or by No Fluff Jobs. The Actor page on apify.com is the authoritative source for pricing and terms.

## License

MIT. See `LICENSE`.
