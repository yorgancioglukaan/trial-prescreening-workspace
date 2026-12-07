# Clinical Trial Prescreening Workspace

A research and learning project for exploring public clinical trial records with fictional profiles. The prototype currently includes a snapshot downloader and synthetic examples for the planned structured age assessment. Use fictional profiles only. The project is for research and education and should never be used for clinical or enrollment decisions.

## Local setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands from the repository root:

```sh
uv python install
uv run --locked pytest
```

`uv` reads Python 3.12 from `.python-version`. The test command syncs the local environment using `uv.lock` and fails if the lockfile needs updating. The tests use synthetic data and make no requests to ClinicalTrials.gov. GitHub Actions runs the same test command on pushes and pull requests.

## Trial data

The [fixture manifest](m0-fixtures.json) contains public study references and wholly synthetic test cases. To download the selected structured fields from ClinicalTrials.gov for local review, run:

```sh
uv run --locked python fetch_trial_snapshots.py
```

Snapshots are historical and stored in the Git-ignored `.local-trial-snapshots/` directory. Keep them local and follow the [ClinicalTrials.gov terms](https://clinicaltrials.gov/terms-conditions). Keep real patient information out of the project, including fixtures, issues, and logs.

## License

The project's original software and documentation are available under the [MIT License](LICENSE).
