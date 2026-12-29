# Deployment guide

The project has been built and run with Docker Compose on one machine. It has not been deployed to a public server.

## Docker Compose

Needs Docker with Compose, and Ollama on the host unless a hosted AI provider is configured.

```bash
cp .env.example .env        # set JWT_SECRET, POSTGRES_PASSWORD and the password in DATABASE_URL
docker compose up -d --build
```

Open http://localhost:8080. The start order is: database and Redis, then migrations, then the API and worker, then the web server.

| Service | Role | Health check |
|---|---|---|
| `db` | PostgreSQL 17 with pgvector | `pg_isready` |
| `redis` | Queue and rate limits, saved to disk | `redis-cli ping` |
| `migrate` | Runs `alembic upgrade head` once and exits | exit code |
| `api` | FastAPI on port 8000, internal only | `GET /api/health` |
| `worker` | Celery, two jobs at a time | restarts on failure |
| `web` | nginx with the built app, proxies `/api` | |

`/api/health` returns 503 when the database is down. When only the queue is down it still returns 200 and reports `"queue": false`, because reading and chat keep working.

### Builds that fail with a certificate error

Some antivirus programs and company proxies replace HTTPS certificates. Save their CA certificate as a PEM file such as `docker/extra-ca.pem` (ignored by git) and set `EXTRA_CA_FILE=./docker/extra-ca.pem` in `.env`. It is a build secret and is not kept in the images.

## On a server

1. Set these in `.env`:

   ```ini
   ENVIRONMENT=production
   JWT_SECRET=<48 random bytes>
   POSTGRES_PASSWORD=<random>
   DOCKER_FRONTEND_URL=https://docs.example.com
   SMTP_HOST=...
   ```

2. Put a TLS proxy in front of `127.0.0.1:8080`. With Caddy:

   ```
   docs.example.com {
     reverse_proxy 127.0.0.1:8080
   }
   ```

3. Rate limits count by client address, and nginx uses the address of whoever connects to it. Behind another proxy that is always the proxy, so everyone would share one limit. Add this inside `server` in `frontend/nginx.conf.template`, with the address range your proxy connects from:

   ```nginx
   set_real_ip_from 172.16.0.0/12;
   real_ip_header X-Forwarded-For;
   ```

4. Choose the AI provider. A server without a GPU is too slow for local answers; use a hosted provider there, and `EMBEDDING_PROVIDER=openai` if Ollama is not available. Changing the embedding provider means reprocessing all documents.

## Managed services

| Part | Replace with | Setting |
|---|---|---|
| `db` | Any PostgreSQL 15 or later with pgvector 0.8 or later | `DATABASE_URL` in the compose file |
| `redis` | Managed Redis with the `noeviction` policy | `REDIS_URL` |
| `storage` volume | S3, R2 or MinIO | `STORAGE_BACKEND=s3` and `S3_*` |

Once files are in object storage the API and worker keep no state, so both can be scaled:

```bash
docker compose up -d --scale worker=3
```

## Updating

```bash
git pull
docker compose up -d --build     # runs new migrations before the API starts
```

## Backups

Back up the database and the files together.

```bash
docker compose exec -T db sh -c 'pg_dump -U $POSTGRES_USER -Fc $POSTGRES_DB' > documind.dump
docker compose cp api:/data/storage ./storage-backup
```

Restore into an empty database:

```bash
docker compose exec -T db sh -c 'pg_restore -U $POSTGRES_USER -d $POSTGRES_DB --clean --if-exists' < documind.dump
```

## Logs

Production logs are JSON, one object per line, with a request id that is also returned as `X-Request-ID`. They contain paths but not query strings, questions or document text.

```bash
docker compose logs -f api worker
```
