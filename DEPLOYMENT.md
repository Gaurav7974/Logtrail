# Railway deployment guide

Use the Dockerfile and a dedicated MySQL 8 database. Keep the writable Compose lab on localhost. The web service serves synthetic data with no sign-in. Set a spending limit or usage alerts and configure request throttling at the public edge before sharing broadly.

## 1. Provision the database privately

Create a Railway project with MySQL and persistent storage. Use private networking between services. Remove any public database proxy once provisioning is complete. Use a new schema exclusively for LogTrail. The commands below assume a schema named `railway`.

Run the setup commands in a **one-off private container** built from the Dockerfile, on the same network as MySQL. For a separate Railway initialization service, set its config file path to `/railway-init.toml` before deploying. This selects the setup command below instead of the web launcher. Give it no public domain, no restart policy and no web health check. Supply these variables through the environment. Use the actual private hostname and schema shown by the database service.

| Variable | Initialization job | Web service |
|---|---|---|
| `DB_HOST` | Private MySQL hostname | Same |
| `DB_PORT` | Internal MySQL port, usually 3306 | Same |
| `DB_NAME` | railway | Same |
| `DB_USER` | Provisioning user with schema and data write privileges | logtrail_reader |
| `DB_PASSWORD` | Provisioning password | Separate reader password |
| `APP_MODE` | portfolio | portfolio |
| `LOG_TARGET` | stdout | stdout |

```sh
sh -ec 'python -m db.init && python -m db.seed && python -m db.validate && python -m scripts.portfolio_case'
```

Expect 50,000 seed stays followed by `Confirmed 50001`. The script temporarily enables writes inside its own test client process. It serves no network requests. The seed refuses existing inventory. Never put these commands in the recurring web start command. Remove the job and its credentials after success.

Create the reader using an administrative MySQL session. Replace the password placeholder with an independent generated secret and adjust the schema name if needed.

```sql
CREATE USER 'logtrail_reader'@'%' IDENTIFIED BY '<generated-reader-password>';
GRANT SELECT ON railway.* TO 'logtrail_reader'@'%';
SHOW GRANTS FOR 'logtrail_reader'@'%';
```

## 2. Start the web service

Connect the repository root to a Railway web service. [railway.toml](railway.toml) selects Dockerfile builds, starts `python -m scripts.serve_portfolio` and checks `/health`. Set only the web variables above. The launcher enforces portfolio mode and stdout, checks for the resolved case, then binds to the injected `PORT`. The default Dockerfile command belongs to the local lab.

For local verification with an initialized private database, build the same image and pass a private environment file containing the reader settings. The host must resolve from the container.

```sh
docker build -t logtrail .
docker run --rm --env-file /path/to/reader.env -p 127.0.0.1:18022:8000 logtrail python -m scripts.serve_portfolio
```

## 3. Verify before sharing

- `GET /health` returns 200 and database status `ok`. The existing API reports all read-only modes as `demo`.
- `/traces?rid=case-charge` shows the recorded 504. `/payments/50001` shows the successful settlement. `/investigations` stores drafts in the viewer's browser only.
- `POST /api/reservations` with an empty JSON body returns 403. `/docs` and `/openapi.json` return 404.
- Generate an HTTPS domain for the web service only. Confirm the same checks over HTTPS. Keep credentials out of Git, screenshots and logs.

`APP_MODE=demo` remains the restricted version without diagnostics. `APP_MODE=portfolio` reads only [the bundled capture](app/portfolio.jsonl). Visitor traffic never populates the diagnostic pages. The seeded inventory uses relative dates and will eventually age out of the overview window. Provision a fresh database before switching to a newer dataset.

References · [Railway configuration](https://docs.railway.com/config-as-code/reference) · [MySQL](https://docs.railway.com/guides/mysql)
