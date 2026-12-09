# Clinical Trial Prescreening Workspace

A research and learning project for exploring public clinical trial records with fictional profiles. The prototype currently includes a snapshot downloader and synthetic examples for the planned structured age assessment. Use fictional profiles only. The project is for research and education and should never be used for clinical or enrollment decisions.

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
