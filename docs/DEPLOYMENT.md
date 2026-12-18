# VibeWealth production

Run one Docker web service and one persistent PostgreSQL database. The image
builds React with Node 24 and serves the compiled files and FastAPI routes
from one HTTPS origin. No Vite, Node runtime, external AI or API key is needed.
Keep one replica and worker because rate limits are in memory. Development
still uses the separate servers in the README.

## Configuration

Use the repository root as build context. The image sets
`APP_ENVIRONMENT=production` and runs `python -m app.serve` on
`0.0.0.0:$PORT` (default 8000). Keep the Docker CMD. Set these runtime values
using the host's secret manager. See [production.env.example](../production.env.example).

- `ALLOWED_FRONTEND_ORIGINS` is a JSON array with the exact public HTTPS origin,
  including any nonstandard port and no trailing slash.
- `CSRF_SIGNING_SECRET` needs at least 32 random characters. Generate it once
  and keep it stable across restarts.
- `DATABASE_URL` accepts postgresql or postgresql+psycopg URLs. Use a direct
  endpoint with percent-encoded credentials, sslmode=verify-full and
  sslrootcert=system for a publicly trusted certificate. Keep any required
  channel binding. Use a restricted runtime role with access to application
  tables. The assistant uses short direct connections with session options,
  so transaction poolers are unverified. The main pool allows 3 plus 2 overflow.
- Optional settings include `PORT`, `AUTH_LOGIN_IP_LIMIT`,
  `AUTH_LOGIN_IDENTITY_LIMIT`, `AUTH_LOGIN_WINDOW_SECONDS`,
  `AUTH_REGISTRATION_IP_LIMIT`, `AUTH_REGISTRATION_IDENTITY_LIMIT` and
  `AUTH_REGISTRATION_WINDOW_SECONDS`. Keep `ALLOW_INSECURE_COOKIES` unset.

Terminate HTTPS upstream, preserve Host and Origin, enforce HTTPS there and
block public access to the HTTP backend. Forwarded headers are ignored.
Clients behind one proxy may share an IP rate limit. Check this before launch.
Use **/health** for recurring checks. Probe **/health/db** manually to avoid
keeping a sleeping database awake. Keep query strings, bodies and headers
out of proxy logs. Never put secrets in VITE variables or build arguments.

## Build, migrate and start

Use private Docker env files outside the checkout, mode 600. The migration
file uses the same names with a direct schema-owner DATABASE_URL. Apply once
from a trusted machine with database access before releasing the image.

```sh
docker build -t vibewealth:local .
docker run --rm --env-file "$HOME/vw-migrate.env" vibewealth:local alembic upgrade head
docker run --rm --env-file "$HOME/vw.env" -p 127.0.0.1:8000:8000 vibewealth:local
```

If Docker stalls reading a large WSL checkout, this Bash equivalent sends
only the build inputs. Use it in place of the first command above.

```sh
tar --exclude=__pycache__ -cf - Dockerfile .dockerignore \
  frontend/{src,public,package*.json,tsconfig*.json,index.html,vite.config.ts} \
  backend/{app,requirements-runtime.lock,alembic,alembic.ini} | docker build -t vibewealth:local -
```

Back up and test recovery first. Verify `alembic current` reports
`ab71ca8e1042`. Never point local tests at the live database. Retain the last
image and roll it back only with a compatible schema. Otherwise restore the
backup to a separate database and reconcile intervening writes before switching.
Refresh backend/requirements-runtime.lock from a clean Python 3.12 runtime
when changing backend dependencies, excluding pytest and httpx.

## Disposable local HTTPS check

After building, run in Bash with Docker, OpenSSL and Node 24. Use unused
names and ports. This creates a fresh database with no published database
port. Only the test containers share its loopback interface.

```sh
set -eu
export POSTGRES_PASSWORD="$(openssl rand -hex 24)"
export CSRF_SIGNING_SECRET="$(openssl rand -hex 32)"
export DATABASE_URL="postgresql://postgres:$POSTGRES_PASSWORD@127.0.0.1:5432/postgres"
export ALLOWED_FRONTEND_ORIGINS='["https://localhost:8449"]'
docker run -d --rm --name vw-smoke-db -e POSTGRES_PASSWORD -p 127.0.0.1:18091:8000 postgres:17
until docker exec vw-smoke-db pg_isready -h 127.0.0.1 -U postgres >/dev/null; do sleep 1; done
opts=(--network container:vw-smoke-db -e DATABASE_URL -e CSRF_SIGNING_SECRET -e ALLOWED_FRONTEND_ORIGINS)
docker run --rm "${opts[@]}" vibewealth:local alembic upgrade head
docker run -d --rm --name vw-smoke-web "${opts[@]}" vibewealth:local
unset POSTGRES_PASSWORD DATABASE_URL CSRF_SIGNING_SECRET
cd "$(mktemp -d)"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost -addext subjectAltName=DNS:localhost -keyout key -out cert
node <<'JS'
const fs = require('fs')
require('https').createServer({key:fs.readFileSync('key'),cert:fs.readFileSync('cert')}, (req,res) => {
  const upstream = require('http').request({host:'127.0.0.1',port:18091,
    path:req.url,method:req.method,headers:req.headers}, r => {
    res.writeHead(r.statusCode,r.headers)
    r.pipe(res)
  })
  upstream.on('error', () => res.writeHead(502).end())
  req.pipe(upstream)
}).listen(8449,'127.0.0.1')
JS
```

Open https://localhost:8449/health and /health/db using the temporary
certificate only for this local test. Register with synthetic data, refresh
/transactions, create an account and transaction, check the dashboard and
ask the assistant about spending. Verify /api/unknown and /assets/missing.js
return 404. Stop the proxy with Ctrl+C and run
`docker stop vw-smoke-web && docker stop vw-smoke-db`.

## External steps still unverified

Confirm Render Free and Neon Free availability, limits, region, sleep behavior,
backups and zero billing commitment before proceeding. Check that the host
preserves the public Host even for health checks. Obtain a direct database
endpoint, configure secrets, migrate explicitly, then use the root Dockerfile
and /health. Verify cold starts, TLS, cookie sessions, CSRF, assistant deadlines
and persistence with synthetic users. Rotate any previously disclosed credentials
before reuse. No external deployment or pricing verification was performed.
