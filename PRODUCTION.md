# Private team deployment

Use one isolated Compose project and database per team. All dashboard accounts can read all traces and use configured providers. The ingestion key can submit spans and OTLP only. Basic auth uses browser-managed credentials. Close the private browser session to sign out. Rotate credentials by replacing them and recreating the app. Existing streams close on restart.

1. Point a DNS name to a Docker host with ports 80 and 443 available. Keep the app and database ports private. Use a firewall or VPN to limit access.
2. Create a private .env file in the repository root. Set LENS_HOST to the bare DNS name, DB_PASSWORD and LENS_INGEST_KEY to separate random hex strings, and LENS_USERS to a comma-separated list like `alice:secret1,bob:secret2`. Replace each secret with a distinct output of `openssl rand -hex 32`. Restrict file access to the operator.
3. Run `docker compose -p lens-prod -f compose.production.yaml up -d --build`. Check `/readyz` over HTTPS and verify that anonymous requests to /api/runs receive 401. Open the root URL to sign in.
4. On the sending application set CONTEXTLENS_URL to the HTTPS origin and CONTEXTLENS_API_KEY to the ingestion key. For OTLP HTTP protobuf use /v1/traces with an Authorization header containing Bearer followed by a space and the key. Keep credentials out of URLs and browser code.

The stack runs a single worker for live events and shared per-minute quotas. Caddy limits requests to 2 MB. Keep the default local Compose stack separate. No provider credentials are forwarded by default. Add only the required provider environment variables to app and set upstream spending limits. Localhost inside the container refers to the container itself.

## Operations

Monitor /healthz for process availability and /readyz for database access. Alert on repeated 503s, 429s and disk usage. Retention is manual. Plan database capacity and remove expired traces according to team policy. Exclude sensitive text before export.

Before upgrades run `docker compose -p lens-prod -f compose.production.yaml exec -T db pg_dump -U lens -Fc lens` from a binary-safe shell into encrypted storage outside the checkout. Test pg_restore into a separate empty database before promoting a release. For rollback redeploy the previous tested commit against a compatible schema. Never remove the database volume during upgrades.
