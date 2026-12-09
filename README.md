# Clinical Trial Prescreening Workspace

A research and learning project for exploring public clinical trial records with fictional profiles. The prototype searches for recruiting studies on ClinicalTrials.gov and assesses their structured age bounds. Use fictional profiles only. The project is for research and education and should never be used for clinical or enrollment decisions.

## Local setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands from the repository root:

```sh
uv python install
uv run --locked pytest
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy
```

`uv` reads Python 3.12 from `.python-version`. The check commands sync the local environment using `uv.lock` and fail if the lockfile needs updating. By default, the tests use synthetic data and make no requests to ClinicalTrials.gov. GitHub Actions runs these checks on pushes and pull requests. To apply formatting locally, run `uv run --locked ruff format .`.

## Try a search in your browser

Start the API from the repository root:

```sh
uv run --locked uvicorn trial_prescreening.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

1. Open [the interactive API docs](http://127.0.0.1:8000/docs).
2. Expand **POST /search** and click **Try it out**.
3. Paste the fictional example below and click **Execute**.

```json
{
  "condition": "breast cancer",
  "age": 45,
  "limit": 1
}
```

A successful response returns the fictional profile once, followed by the candidate studies, registry links, retrieval timestamps, and age assessments. The search needs internet access because results come from ClinicalTrials.gov. To check whether the local server is running, open [the health endpoint](http://127.0.0.1:8000/health). Stop the server with Ctrl+C.

## Save and retrieve searches locally

Search works without PostgreSQL and returns `"run_id": null` in that mode. To save searches, start a local PostgreSQL 17 instance with Docker using the example credentials below. The database port is bound to loopback.

```sh
docker run -d --name trial-prescreening-db \
  -e POSTGRES_USER=prescreening \
  -e POSTGRES_PASSWORD=local-dev-only \
  -e POSTGRES_DB=prescreening \
  -p 127.0.0.1:5433:5432 \
  -v trial-prescreening-data:/var/lib/postgresql/data \
  postgres:17
docker exec trial-prescreening-db pg_isready -h 127.0.0.1 -U prescreening -d prescreening
```

Once `pg_isready` reports that PostgreSQL is accepting connections, run the migration and start the API from the same shell:

```sh
export DATABASE_URL='postgresql+psycopg://prescreening:local-dev-only@127.0.0.1:5433/prescreening'
uv run --locked alembic upgrade head
uv run --locked uvicorn trial_prescreening.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

Submit the fictional example above and copy its `run_id`. In `/docs`, open **GET /search/{run_id}**, click **Try it out**, paste the ID, and click **Execute**. The saved result includes its creation time and original result limit. Retrieval reads PostgreSQL and makes no registry request.

### Retention and deletion

Saved runs contain the fictional search input, result limit, candidate assessments, and selected public registry fields and provenance. They remain in the local Docker volume until you delete them. `docker stop trial-prescreening-db` stops the database, and `docker start trial-prescreening-db` starts it again with the same data.

To permanently remove this development database and all its saved runs, stop the API and run:

```sh
docker stop trial-prescreening-db
docker rm trial-prescreening-db
docker volume rm trial-prescreening-data
```

### PostgreSQL integration test

On a disposable database with the migrations applied, set `TEST_DATABASE_URL` to its connection URL and run `uv run --locked pytest tests/test_search_runs.py`. The test is skipped when the variable is absent.

### Live registry smoke test

Run this optional check to verify search and age assessment against the live ClinicalTrials.gov API:

```sh
uv run --locked pytest --live-registry tests/test_live_registry.py
```

It requires internet access, requests one recruiting study, and assesses its age bounds locally using a fictional profile. It writes no snapshots and is skipped in required CI.

## Trial data

The [fixture manifest](m0-fixtures.json) contains public study references and wholly synthetic test cases. To download the selected structured fields from ClinicalTrials.gov for local review, run:

```sh
uv run --locked python -m trial_prescreening.fetch_trial_snapshots
```

Snapshots are historical and stored in the Git-ignored `.local-trial-snapshots/` directory. Keep them local and follow the [ClinicalTrials.gov terms](https://clinicaltrials.gov/terms-conditions). Keep real patient information out of the project, including fixtures, issues, and logs.

## License

The project's original software and documentation are available under the [MIT License](LICENSE).
