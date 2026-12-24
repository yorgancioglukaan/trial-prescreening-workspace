# Clinical Trial Prescreening Workspace

A research and learning project for exploring public clinical trial records with fictional profiles. The prototype searches for recruiting studies on ClinicalTrials.gov and assesses their structured age bounds. Use fictional profiles only. The project is for research and education and should never be used for clinical or enrollment decisions.

## Try the hosted demo

Open the [interactive Azure demo](https://trial-demo-staging.proudsea-ae101192.northeurope.azurecontainerapps.io/docs) and try **GET /demo/cases** to see three predefined fictional cases and their age assessments. The first request may take a few seconds while the app starts.

## Run the local stack

With Docker and Docker Compose running, start the stack from the repository root.

```sh
docker compose up --build --wait
```

Compose starts PostgreSQL, applies the database migrations, and starts the API on loopback. Open the [health endpoint](http://127.0.0.1:8000/health) to verify that the API is running. If port 8000 is in use, run `API_PORT=8001 docker compose up --build --wait` and use port 8001 in the URLs below.

## Open the local case workspace

With the local stack running, open [the case workspace](http://127.0.0.1:8000/workspace). Create a fictional case or reopen one from **Saved cases** or by entering its case ID, edit and save the profile, and select **Search saved profile** to look up recruiting studies. Searching requires access to ClinicalTrials.gov. After an edit, the page keeps the previous results visible and marks them out of date. The workspace URL remembers the case and the displayed search so you can reopen them against the same local database.

### Assess therapy evidence in the workspace

Start Ollama on the host and install `qwen3:4b`. Run PostgreSQL in Docker and the API on the host so it can use the local Ollama server. If the full Compose stack is running, stop it with `docker compose down` first. The local database volume retains your cases.

```sh
docker compose -f compose.yaml -f compose.therapy.yaml up -d --wait db
export DATABASE_URL=postgresql+psycopg://prescreening:local-dev-only@127.0.0.1:5433/prescreening
uv run --locked alembic upgrade head
uv run --locked uvicorn trial_prescreening.api:app --host 127.0.0.1 --port 8002 --no-access-log
```

Open [the workspace on port 8002](http://127.0.0.1:8002/workspace). Create or reopen a fictional case and save your therapy excerpts. For example, save `The infusion log confirms prior IV carboplatin administration.` as an excerpt. Open **Therapy assessment** and click **Assess saved evidence**. The result describes the experimental prior-platinum criterion for that case revision. An edit marks the result out of date. Results in this tab last until the page reloads or you open another case.

To review a published trial criterion, run a search from **Recruiting studies** and click **Inspect eligibility** on a study. The workspace opens **Therapy assessment** with the published eligibility text. If a supported prior-platinum inclusion criterion is available, select it and click **Assess selected criterion**. The result includes the trial link and registry retrieval time. The matcher recognizes a narrow set of standalone inclusion bullets, so many studies will show no selectable criterion. After editing a case, run a new search before assessing a trial.

Stop the host API with Ctrl+C. Run `docker compose -f compose.yaml -f compose.therapy.yaml down` to stop PostgreSQL while retaining the volume.

## Try a search in your browser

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

A successful response returns a `run_id`, the fictional profile, and the candidates with registry links, retrieval timestamps, and age assessments. The search needs internet access to reach ClinicalTrials.gov.

4. Copy the `run_id` from the response.
5. Expand **GET /search/{run_id}**, click **Try it out**, paste the ID, and click **Execute**. The saved result includes its creation time and original result limit. Retrieval reads PostgreSQL without calling the registry.

### Retention and deletion

Saved runs contain the fictional search input, result limit, candidate assessments, and selected public registry fields and provenance. They remain in the local Docker volume until you delete them. Run `docker compose down` to stop and remove the containers while retaining the volume. Start the stack again with `docker compose up --build --wait` to access the same saved runs.

To permanently remove this development database and all saved runs in it, run `docker compose down --volumes`.

## Review prior-therapy evidence in your browser

Start Ollama on your machine and install the local model with `ollama pull qwen3:4b`. In a terminal from the repository root, leave `DATABASE_URL` unset and start the API directly on the host so it can reach Ollama on loopback:

```sh
uv run --locked uvicorn trial_prescreening.api:app --host 127.0.0.1 --port 8002 --no-access-log
```

1. Open [the local evidence review docs](http://127.0.0.1:8002/docs). Expand **GET /demo/therapy/cases**, click **Try it out**, and execute to list the two fictional case IDs.
2. Expand **POST /demo/therapy/cases/{case_id}/review** and run it with `documented-treatment`. Compare the extracted quote with the supplied passage.
3. Run the same endpoint with `conflicting-history`. Compare `extraction`, `denial_verified`, `initial_assessment`, and `verified_assessment`. If the verifier rejects a denial from an extracted conflict, `review_required` is true and the final `assessment` stays `unknown`. Model responses can vary between runs.

An unknown case ID returns HTTP 404. If Ollama is unavailable or its output fails validation, the API returns HTTP 502 with `therapy_review_unavailable`. Press Ctrl+C to stop the API. The hosted Azure demo serves the age cases.

## Development checks

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run the checks from the repository root.

```sh
uv python install
uv run --locked pytest
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy
```

`uv` reads Python 3.12 from `.python-version` and uses the dependencies in `uv.lock`. To apply formatting locally, run `uv run --locked ruff format .`. The default suite uses synthetic data and makes no requests to ClinicalTrials.gov.

For an API-only run without PostgreSQL, leave `DATABASE_URL` unset and run `uv run --locked uvicorn trial_prescreening.api:app --host 127.0.0.1 --port 8000 --no-access-log`. Searches return `"run_id": null` in this mode.

### PostgreSQL integration test

GitHub Actions applies migrations to a disposable PostgreSQL database and runs the integration tests. To run them locally, apply the migrations to a disposable database with `DATABASE_URL` set, then set `TEST_DATABASE_URL` to its connection URL and run `uv run --locked pytest tests/test_search_runs.py`. The database tests are skipped when `TEST_DATABASE_URL` is absent.

### Live registry smoke test

Run this optional check to verify search and age assessment against the live ClinicalTrials.gov API:

```sh
uv run --locked pytest --live-registry tests/test_live_registry.py
```

It requires internet access, requests one recruiting study, and assesses its age bounds locally using a fictional profile. It writes no snapshots and is skipped in required CI.

### Optional local model

With [Ollama](https://ollama.com/download) running locally, download the default model with `ollama pull qwen3:4b`. From Python, pass `OllamaAssessmentModel()` to `assess_prior_therapy(evidence, model)` with a `TherapyAssessmentInput` containing fictional excerpts. The adapter connects to `127.0.0.1:11434`. The search API and default tests run without Ollama.

Run the five fictional baseline cases with `uv run --locked python -m trial_prescreening.evaluate_therapy`. Append `--model MODEL_TAG` to select another installed Ollama model or `--fixture tests/fixtures/prior_therapy_followup_cases.json` to run the two follow-up cases. The JSON report records the model tag, generation settings, per-case latency, schema, consistency, and citation checks, and label agreement for accepted responses. Review explanations and quotes for interpretation errors.

Append `--workflow extract-then-decide` to evaluate evidence extraction followed by the fixed decision rules. The report records the extracted quotes and whether the presence of support and denial matches the expected case. Use `--fixture tests/fixtures/prior_therapy_workflow_cases.json` for the two additional workflow cases.

### Optional hosted extraction comparison

Set `OPENAI_API_KEY` in your local environment and use a model ID that supports Structured Outputs. The OpenAI run submits the five bundled synthetic baseline cases to the hosted API and incurs token usage. Keep the key out of the command and repository.

```sh
uv run --locked python -m trial_prescreening.evaluate_therapy --workflow extract-then-decide
uv run --locked python -m trial_prescreening.evaluate_therapy --workflow extract-then-decide --provider openai --model YOUR_MODEL_ID
```

Both commands use the same excerpts, extraction prompt, citation checks, and decision rules. GitHub Actions runs mocked tests without credentials.

The hosted report records input, cached input, and output tokens for each case when the API supplies usage. Run totals include only cases with reported usage. To estimate cost, apply the selected model's input rate to input tokens minus cached input tokens, its cached input rate to the cached tokens, and its output rate to output tokens. [OpenAI API pricing](https://openai.com/api/pricing/)

One run per model on the five bundled synthetic cases produced the following results:

| Extractor | Correct assessments | Expected quote presence matched | Valid citations | Median case latency |
| --- | ---: | ---: | ---: | ---: |
| Ollama `qwen3:4b` | 4/5 | 4/5 | 5/5 | 0.91 s |
| OpenAI `gpt-4o-mini` | 3/5 | 3/5 | 5/5 | 1.64 s |
| OpenAI `gpt-4.1-mini` | 5/5 | 5/5 | 5/5 | 1.54 s |

Each hosted run used 1,278 input tokens with zero cached. `gpt-4o-mini` used 113 output tokens and `gpt-4.1-mini` used 93. Qwen and `gpt-4o-mini` treated undocumented treatment as an explicit denial in the embedded-instruction case, and `gpt-4o-mini` made the same error on the unspecified-regimen case. `gpt-4.1-mini` correctly left both quote fields empty in those cases and the rubric returned `unknown`.

### Prior-therapy evidence retrieval comparison

Run both retrievers on the same six labeled fictional profiles. The embedding run requires local Ollama and the `embeddinggemma-biomed` model (`ollama pull embeddinggemma-biomed`).

```sh
for k in 1 2; do
  uv run --locked python -m trial_prescreening.evaluate_therapy_retrieval --k "$k"
  uv run --locked python -m trial_prescreening.evaluate_therapy_retrieval --retriever embedding --k "$k"
done
```

The JSON report includes ranked passages and recall for support and denial separately. Recall is `null` when there are no labeled passages of that kind. For conflicting cases it also reports whether at least one passage from each side was found.

| Retriever | Budget | Supporting passages found | Denying passages found | Conflicts with both sides found |
| --- | ---: | ---: | ---: | ---: |
| Keyword | 1 | 2/3 | 0/2 | 0/1 |
| EmbeddingGemma Biomed | 1 | 2/3 | 1/2 | 0/1 |
| Keyword | 2 | 3/3 | 1/2 | 0/1 |
| EmbeddingGemma Biomed | 2 | 3/3 | 2/2 | 1/1 |

At `k=2`, EmbeddingGemma retrieved the explicit denial in the conflict case. The keyword ranker placed a planned treatment passage above that denial. Both rankers placed a planned regimen discussion above the paraphrased treatment history at `k=1`. These counts describe the six synthetic profiles and measure retrieval alone.

### Retrieval-to-assessment comparison

With Ollama running and `qwen3:4b` and `embeddinggemma-biomed` installed, run:

```sh
uv run --locked python -m trial_prescreening.evaluate_retrieval_assessment
```

For each fictional profile, the same extractor and decision rules use all passages, the keyword top two, and the embedding top two. The report lists the supplied passage IDs, extracted quotes, findings, and final assessment for each run. A quote counts as correct if it appears in a supplied passage labeled for that side. A missing quote counts as correct when the full profile has no label for that side. All three runs are scored against the full profile labels.

One local `qwen3:4b` run produced these results across six fictional profiles:

| Passages supplied | Correct support field | Correct denial field | Correct assessment |
| --- | ---: | ---: | ---: |
| All passages | 5/6 | 5/6 | 5/6 |
| Keyword top two | 5/6 | 4/6 | 4/6 |
| EmbeddingGemma top two | 5/6 | 4/6 | 5/6 |

EmbeddingGemma retained both passages in the conflict case, and the extractor returned both quotes, leading to the expected `unknown` assessment. In the planned-treatment case, the extractor treated a statement about missing history as a denial after embedding retrieval, producing `contradicted` where `unknown` was expected.

### Bounded workflow comparison

With local Ollama running and `qwen3:4b` installed, run:

```sh
uv run --locked python -m trial_prescreening.evaluate_retrieval_assessment --bounded
```

The evaluator computes one keyword ranking per fictional profile and uses it for all three workflows. It compares one extraction from up to two passages, one from up to three, and the LangGraph workflow that can add a third passage after the first extraction. The report records passage IDs, quote and assessment agreement, extraction calls, and elapsed time per case. Timing starts after ranking.

To repeat the bounded comparison with OpenAI, set `OPENAI_API_KEY` in the terminal and run:

```sh
uv run --locked python -m trial_prescreening.evaluate_retrieval_assessment \
  --bounded --provider openai --model gpt-4.1-mini
```

The hosted run accepts the bundled synthetic fixture and makes up to 19 billable requests. Keyword ranking runs locally.

One local `qwen3:4b` run on the six synthetic profiles produced:

| Workflow | Correct support field | Correct denial field | Correct assessment | Extraction calls | Median case latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fixed top two | 5/6 | 4/6 | 4/6 | 6 | 1.30 s |
| Fixed top three | 5/6 | 5/6 | 5/6 | 6 | 1.16 s |
| Bounded LangGraph | 5/6 | 5/6 | 5/6 | 7 | 1.15 s |

Only the conflicting profile had a third keyword match. Both workflows that saw it recovered the explicit denial and returned the expected `unknown`. The bounded workflow used one additional extraction and matched the fixed top-three results. All three workflows misread an explicit denial as supporting evidence in a separate profile. Latencies are descriptive measurements from a single local run.

One hosted `gpt-4.1-mini` run on the same profiles produced:

| Workflow | Correct support field | Correct denial field | Correct assessment | Extraction calls | Median case latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fixed top two | 6/6 | 5/6 | 5/6 | 6 | 1.40 s |
| Fixed top three | 6/6 | 6/6 | 6/6 | 6 | 1.41 s |
| Bounded LangGraph | 6/6 | 6/6 | 6/6 | 7 | 1.41 s |

All three hosted workflows handled the explicit-denial profile correctly. The conflicting profile still needed the third passage. For both models, fixed top three and the bounded workflow matched on assessment accuracy, and fixed top three used one fewer extraction call.

### Held-out prior-therapy evaluation

Run the fixed workflows on eight synthetic profiles kept separate from the development fixtures:

```sh
uv run --locked python -m trial_prescreening.evaluate_retrieval_assessment \
  --fixture tests/fixtures/prior_therapy_held_out_cases.json --k 3
```

The run compares all passages, up to three keyword matches, and the top three EmbeddingGemma matches with the same local extractor. When a quote field is wrong, check whether any passage labeled for that field reached the extractor. If none did, retrieval missed that evidence. If a labeled passage was available, or the profile had no evidence for that field, the error is in extraction.

One local `qwen3:4b` run produced the following results:

| Passages supplied | Correct assessments | Labeled passages omitted | Incorrect quote fields in accepted responses | Rejected responses |
| --- | ---: | ---: | ---: | ---: |
| All passages | 2/8 | 0 | 11 | 0 |
| Keyword top three | 4/8 | 0 | 7 | 0 |
| EmbeddingGemma top three | 3/8 | 0 | 5 | 1 |

Both rankers retained every labeled passage. The extractor missed treatment that had been stopped after administration and confused a denial limited to one drug with denial of the whole treatment class. It also swapped the support and denial quotes in some conflict responses while still yielding the expected `unknown` label. One EmbeddingGemma-input response was rejected because its quote did not match the supplied excerpts. The assessment counts include that rejection in the denominator.

To repeat the comparison with OpenAI, keep Ollama running for EmbeddingGemma, set `OPENAI_API_KEY`, and append `--provider openai --model gpt-4.1-mini` to the command above. The hosted run made 24 requests on the bundled synthetic profiles. The ordered passage IDs matched the local run in every case.

| Passages supplied | Correct assessments | Incorrect quote fields | Rejected responses | Median case latency |
| --- | ---: | ---: | ---: | ---: |
| All passages | 5/8 | 3 | 0 | 1.43 s |
| Keyword top three | 6/8 | 2 | 0 | 1.61 s |
| EmbeddingGemma top three | 6/8 | 2 | 0 | 1.36 s |

In all three input modes, `gpt-4.1-mini` read a denial of one platinum drug and a denial limited to the current treatment course as denials of any prior platinum therapy. With all passages present, it also treated a cancelled order as evidence of administration, yielding `unknown` when the expected assessment was `contradicted`.

### Evidence-scope prompt comparison

The scope comparison uses the eight previously reviewed profiles as regression cases and eight new synthetic profiles in `tests/fixtures/prior_therapy_scope_evaluation_cases.json`. Both prompt versions receive the same keyword top-three passages in the same order. The evaluator scores quote fields against the hand-labeled passages and final assessments against the full-profile labels. The baseline prompt is from commit `8a5fedb`, and the revised prompt is from `30dc601`.

One local `qwen3:4b` run per prompt and profile produced:

| Profile set | Prompt | Correct support field | Correct denial field | Correct assessment | Rejected responses |
| --- | --- | ---: | ---: | ---: | ---: |
| Regression | Baseline | 5/8 | 4/8 | 4/8 | 0 |
| Regression | Revised | 4/8 | 7/8 | 3/8 | 0 |
| Fresh | Baseline | 5/8 | 4/8 | 4/8 | 0 |
| Fresh | Revised | 6/8 | 5/8 | 4/8 | 1 |

Every labeled passage reached the extractor. The revised prompt improved denial-field agreement, but missed supporting evidence in both regression conflict cases and returned `contradicted` for them. It still overgeneralized some narrow denials in the fresh cases. The rejected response failed verbatim citation validation and is included in the denominators. This run provides no evidence of an improvement in final assessments with the revised prompt.

One hosted `gpt-4.1-mini` run per prompt and profile produced:

| Profile set | Prompt | Correct support field | Correct denial field | Correct assessment | Rejected responses |
| --- | --- | ---: | ---: | ---: | ---: |
| Regression | Baseline | 8/8 | 6/8 | 6/8 | 0 |
| Regression | Revised | 8/8 | 6/8 | 6/8 | 0 |
| Fresh | Baseline | 8/8 | 4/8 | 4/8 | 0 |
| Fresh | Revised | 8/8 | 5/8 | 5/8 | 0 |

The revised prompt stopped treating an unstarted future regimen as a denial of documented past treatment in one fresh case. Both prompts still overgeneralized denials limited to particular drugs or treatment periods, and both treated one cancelled order as denial of any prior platinum therapy. All 32 responses passed citation validation.

The baseline prompt remains the default. To compare both prompts on the fresh profiles in one run:

```sh
uv run --locked python -m trial_prescreening.evaluate_retrieval_assessment \
  --compare-prompts --fixture tests/fixtures/prior_therapy_scope_evaluation_cases.json
```

Use `prior_therapy_held_out_cases.json` for the regression profiles. To run either comparison with OpenAI, set `OPENAI_API_KEY` and append `--provider openai --model gpt-4.1-mini`. Each hosted comparison makes 16 extraction requests. Keyword ranking runs locally.

### Denial-verification comparison

Compare the baseline and verified assessments from one shared extraction per profile. The verifier makes one additional call only when the extractor proposes a denial quote. Both assessments use the same keyword top-three passages.

```sh
for suite in held_out scope_evaluation; do
  uv run --locked python -m trial_prescreening.evaluate_retrieval_assessment \
    --compare-denial-verification \
    --fixture "tests/fixtures/prior_therapy_${suite}_cases.json"
done
```

One local `qwen3:4b` run produced:

| Profile set | Correct assessments, baseline → verified | False contradicted labels, baseline → verified | Invalid denial quotes rejected | Valid denial quotes rejected | Extra calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Prior held-out profiles | 4/8 → 4/8 | 2 → 0 | 3/3 | 1/2 | 5 |
| Scope evaluation profiles | 4/8 → 2/8 | 2 → 1 | 3/4 | 2/2 | 6 |

Denial quote validity here means the proposed verbatim quote came from a passage labeled as denial. The median added latency was about 0.90 seconds on profiles that called the verifier. Rejecting valid denials turned two correct conflict assessments into `supported`. The verifier remains opt-in for evaluation.

With `OPENAI_API_KEY` set, append `--provider openai --model gpt-4.1-mini` to the command inside the loop. One hosted run on the same fixtures produced:

| Profile set | Correct assessments, baseline → verified | False contradicted labels, baseline → verified | Invalid denial quotes rejected | Valid denial quotes rejected | Extra calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Prior held-out profiles | 6/8 → 8/8 | 2 → 0 | 2/2 | 0/4 | 6 |
| Scope evaluation profiles | 4/8 → 8/8 | 3 → 0 | 4/4 | 0/3 | 7 |

The hosted verifier preserved all seven valid denial quotes, including denials in conflicting histories. It also removed a false denial based on an unstarted treatment plan, allowing the existing support quote to yield `supported`. Median added latency was 0.87 seconds on the prior held-out profiles and 0.82 seconds on the scope evaluation profiles that triggered verification. These are single-run results on previously reviewed synthetic fixtures.

The fresh denial-verification suite contains eight fictional profiles with two supported cases, two explicit denials, two conflicts, and two cases with incomplete history. To evaluate it with the same paired workflow:

```sh
uv run --locked python -m trial_prescreening.evaluate_retrieval_assessment \
  --compare-denial-verification \
  --fixture tests/fixtures/prior_therapy_denial_verification_cases.json
```

Append `--provider openai --model gpt-4.1-mini` for the optional hosted run on this bundled suite. It makes eight extraction requests and at most eight verification requests.

In one local `qwen3:4b` run, both workflows scored 5/8. Verification removed the one false `contradicted` label, rejected three of four invalid denial quotes, and discarded one of three valid denial quotes. It added seven calls.

In one hosted `gpt-4.1-mini` run on the same ordered passages, verification improved assessment accuracy from 4/8 to 7/8 and reduced false `contradicted` labels from two to zero. It rejected all four invalid denial quotes and one of four valid denial quotes. Rejecting that valid denial changed a correct conflict assessment from `unknown` to `supported`. Verification added eight calls with a median added latency of 0.81 seconds.

### Review policy for rejected denials

The denial-verification report includes a `review_policy` result. If extraction found both sides and rejecting the denial would change `unknown` to `supported`, the policy keeps `unknown` and flags the case for review. The report preserves the original quotes and verifier verdict. The policy adds no model calls.

Replaying the six saved reports produced these results across 24 synthetic profiles per model:

| Extractor | Baseline correct | Verification correct | Review policy correct | Flagged for review |
| --- | ---: | ---: | ---: | ---: |
| `qwen3:4b` | 13/24 | 11/24 | 15/24 | 7 |
| `gpt-4.1-mini` | 14/24 | 23/24 | 21/24 | 4 |

On the fresh OpenAI profiles, the policy kept one genuine conflict at `unknown` and also held two cases where verification correctly removed a narrow denial. The resulting accuracy was 6/8, compared with 7/8 for verification alone. This replay measures the trade-off on already reviewed fixtures.

## Local Azure demo image

Build the existing image and launch the read-only demo app on localhost:

```sh
docker build -t trial-prescreening-azure-demo:local .
docker run --rm -p 127.0.0.1:8001:8000 trial-prescreening-azure-demo:local \
  uvicorn trial_prescreening.azure_demo:app --host 0.0.0.0 --port 8000 --no-access-log
```

Open [the local API docs](http://127.0.0.1:8001/docs) to list and open the three fictional cases. Each shows an age assessment and its findings. The demo also exposes `/health`. It uses bundled synthetic data and needs no database, registry connection, or model credentials. Press Ctrl+C to stop it.

The demo allows 60 requests per rolling minute per process and responds with HTTP 429 and `Retry-After` above that limit. `/health` is exempt when running locally without a daily counter. The Azure demo is designed for one replica and one worker.

For the public deployment, configure `DEMO_QUOTA_TABLE_ENDPOINT` with the HTTPS Table service endpoint of an Azure Storage account and create the `DemoQuota` table. Give the app's managed identity the Storage Table Data Contributor role scoped to that table. For a user-assigned identity, also set `AZURE_CLIENT_ID` to its client ID. The public configuration shares a quota of 1,000 requests per rolling 24 hours across all visitors and stores timestamps in Azure Table Storage so scale-to-zero and restarts preserve the count. HTTP requests, including `/health`, use quota in this configuration. Use TCP probes on port 8000 so platform health checks leave the daily allowance available to visitors. If the quota store is unavailable, the API returns HTTP 503.

### Azure budget stop

Scope a $10 monthly Cost Management budget to the demo resource group and attach an Azure Monitor action group to an actual-cost alert at 100%. Configure the action group to invoke the [stop runbook](deploy/azure/stop-demo.ps1) in an Azure Automation account. Set its `DemoContainerAppResourceId` variable to the demo app's resource ID. Enable the Automation account's managed identity and grant it `Microsoft.App/containerApps/stop/action` on the demo app alone. Configure the runbook runtime with `Az.Accounts`. Test the action group while ingress is closed, verify the app stops, and restart it before enabling public ingress.

The rolling quota limits requests served by the API. Requests rejected by the app still reach Azure and can contribute to usage. Budget alerts use delayed cost data, and the stop action leaves the registry and storage account in place. [Azure budget automation](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/cost-management-budget-scenario)

## Trial data

The [fixture manifest](m0-fixtures.json) contains public study references and wholly synthetic test cases. To download the selected structured fields from ClinicalTrials.gov for local review, run:

```sh
uv run --locked python -m trial_prescreening.fetch_trial_snapshots
```

Snapshots are historical and stored in the Git-ignored `.local-trial-snapshots/` directory. Keep them local and follow the [ClinicalTrials.gov terms](https://clinicaltrials.gov/terms-conditions). Keep real patient information out of the project, including fixtures, issues, and logs.

## License

The project's original software and documentation are available under the [MIT License](LICENSE).
