# Historical setup through phase 7

For the current version, see the root README.

# Job Offer Check

Phase 5 combines job-ad text, screenshot OCR and company-domain verification into a provisional risk score from 0 to 100. The results show each point contribution, evidence excerpts and verification coverage. The packaged baseline runs locally.

## Run the packaged demo in VS Code on macOS

Open the project folder. The Phase 5 ZIP includes the built React frontend. With the backend requirements and English Tesseract installed, one terminal serves both the app and the API. In the existing project environment:

```sh
/opt/anaconda3/bin/python -m uvicorn backend.demo:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. To reproduce the synthetic demo, paste the following text, attach `docs/phase-3/fee-request.png`, enter `https://example.com/jobs` in the URL field, and submit.

```text
Company: Anthropic
Official domain: example.com
Act now!
```

With the packaged model and English OCR the example produced **High, 86/100**. The text model contributed 16 points, the screenshot fee request 35, the domain mismatch 25 and urgency 10. With live lookups disabled, the domain registration check shows unavailable.

## Provisional score

| Scoring input | Prototype points |
|---|---:|
| Job-ad model | `round(40 × text_fraud_score)`, nearest integer with ties to even |
| Clear upfront payment request | 35 |
| Confirmed company-domain mismatch | 25 |
| Pressure to act | 10 |

Each rule contributes once per submission across pasted text and OCR. The sum is capped at 100. Low covers 0–29, Medium 30–59, and High 60–100. These weights and thresholds are prototype choices. The score has no measured probability interpretation.

The API returns `score_kind=heuristic`, the integer total, the band and a component breakdown. Unavailable components have null points. A scored text model, a triggered weighted rule or a resolved domain comparison can supply a score. A matched domain alone contributes zero with limited coverage. An unknown URL alone is unscored. An unscored response has null band, score and score kind. Off-platform contact and a fee mention without a clear request remain contextual evidence.

Results carry “Provisional score, limited evidence” unless the company domain and vacancy both match and there is no unresolved recruiter identity check. The notice describes corroboration separately from the band.

## Development setup

Use Python 3.11 or later and Node.js 22.12 or later. Run the API from the repository root.

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, run the frontend.

```sh
cd frontend
npm ci
npm run dev
```

Open [the app](http://127.0.0.1:5173). The [API documentation](http://127.0.0.1:8000/docs) shows the request and response schema. Use `FRONTEND_ORIGIN` on the backend and `VITE_API_BASE_URL` on the frontend to override the defaults together.

## Verify the app

```sh
.venv/bin/python -m pytest -q
npm --prefix frontend run build
curl -fsS http://127.0.0.1:8000/health
curl -fsS -F 'text=Sample job offer' -F 'url=https://example.com/jobs' \
  http://127.0.0.1:8000/api/analyze
```

Expected health response is `{"status":"ok"}`. Recognized text with the packaged baseline returns `score_kind=heuristic` and `analysis_status=partial`. Uploaded data is processed for the request without adding it to application logs or saving it in an application store. Submitted URLs are parsed locally.


## Reproduce the baseline

Download the [EMSCAD CSV](https://www.kaggle.com/datasets/shivamb/real-or-fake-fake-jobposting-prediction) to `data/raw/fake_job_postings.csv`. From the project root run:

```sh
.venv/bin/python -m ml.train_baseline --data data/raw/fake_job_postings.csv --out artifacts/baseline
```

The command exports the trained model, split manifest and held-out metrics. Duplicate normalized text stays within a single partition. The training set fits the vocabulary and model. Validation selects the threshold maximizing fraud F1. The test set measures performance once at that threshold. Counts and confusion matrix use label order genuine, fraudulent. The report includes trapezoidal PR-AUC and average precision. Only load model files from a trusted local training run. The score measures patterns in historical job-ad text. Chat messages, screenshots, and recruiter identity require separate evaluation.

## Screenshot OCR

Install Tesseract with English language data and make the executable available on the API process's PATH. On macOS use `brew install tesseract`. On Debian or Ubuntu use `sudo apt install tesseract-ocr tesseract-ocr-eng`. Check for `eng` with `tesseract --list-langs`.

Run the local screenshot-to-API smoke test from the project root.

```sh
RUN_TESSERACT_SMOKE=1 .venv/bin/python -m pytest -q tests/test_ocr.py::test_live_tesseract
```

With the API running, submit the synthetic fee request included in the project.

```sh
curl -fsS -F 'screenshot=@docs/phase-3/fee-request.png' http://127.0.0.1:8000/api/analyze
```

The recorded Phase 3 response is in `docs/phase-3/fee-request-response.json`. Evidence includes a code, excerpt, explanation, primary source and all matching sources. The app sends screenshots to Tesseract in memory with a 10-second timeout. It accepts PNG and JPEG up to 5 MB, 25 megapixels and 12,000 pixels per side. OCR processes up to 20,000 recognized characters. Unreadable screenshots leave pasted text available for analysis.

Extraction recognizes emails, domains, Indian mobile numbers, rupee amounts and explicitly labeled company and recruiter names. A submitted URL contributes its hostname. Extracted names and domains are unverified. Rules and OCR can miss paraphrases, poor-quality images and unsupported languages.

## Company and vacancy verification

Submit an application URL, or paste labeled details such as the following. The same labels work in English screenshots.

```text
Company: Anthropic
Application URL: https://www.anthropic.com/careers/jobs
```

The five reviewed companies are listed in `data/registry/companies.json` with their official domains, careers links, aliases, source and review date. The app compares registrable domains using an offline Public Suffix List snapshot. It recognizes a registered Greenhouse board only on its reviewed host and tenant path. Company-domain and email-domain checks describe affiliation at the domain level. Individual recruiter identity remains unverified.

Use `Official domain:` when the offer explicitly claims company ownership of a domain. An unfamiliar application or agency URL alone stays unverified. For eligible vacancies, supply `Job ID:` or both `Role:` and `Location:` on separate lines. Matching uses the board's numeric job ID or exact case-insensitive role and location. A missing or closed vacancy stays unverified.

Local checks work offline. To enable the optional live requests, start the backend with the following command from the project folder after installing the updated backend requirements.

```sh
VERIFY_JOB_BOARDS=1 VERIFY_RDAP=1 .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Vacancy lookup currently supports the Anthropic Greenhouse board. RDAP looks up .com and .net domains through Verisign and shows the registration date when available. Both services use fixed HTTPS destinations, response-size limits, timeouts and disabled redirects. The backend never requests the submitted URL. Each check shows the observed value and source when available.

## Phase 6 — DistilBERT text scoring

The default API uses the packaged TF-IDF baseline. To select the transformer, install its optional dependencies into the same Python environment as the backend, then launch the demo:

```sh
python -m pip install -r ml/requirements-distilbert.txt
TEXT_MODEL=distilbert python -m uvicorn backend.demo:app --host 127.0.0.1 --port 8000
```

The CPU adapter loads a trusted local export from `artifacts/distilbert`. Set `DISTILBERT_MODEL_PATH` to use another export directory. Every analysis returns `text_model_used` as `baseline`, `distilbert` or null. The text-analysis check identifies fallback when the optional export cannot load. The overall score still uses the Phase 5 heuristic.

### Reproduce training in Colab

Select a GPU runtime. Upload the project ZIP and the original `fake_job_postings.csv` into `/content`. Run the following notebook cells. Adjust the archive filename if needed.

```python
!unzip -q /content/Job-Scam-Detector-Phase-6.zip -d /content/job-check
%cd /content/job-check
%pip install -q -r backend/requirements.txt -r ml/requirements-distilbert.txt
```

```python
!python -m ml.train_distilbert --data /content/fake_job_postings.csv --baseline artifacts/baseline --out /content/phase6-export --checkpoint /content/phase6-restart.pt --device cuda
```

The first run downloads the pinned DistilBERT revision. For offline training, pass `--local-pretrained` pointing to the corresponding trusted snapshot. Run the same command to resume from the checkpoint after interruption. For checkpoints that must survive a Colab runtime reset, use a mounted persistent path. The output directory must be new. The final export is published after evaluation succeeds.

```python
from google.colab import files
!cd /content/phase6-export && zip -qr /content/phase6-export.zip .
files.download("/content/phase6-export.zip")
```

The trainer verifies the dataset and frozen split, fine-tunes all layers on training rows, chooses the fraud F1 threshold on validation rows and compares both models on the same held-out ads. `comparison.json` records per-split truncation, configuration, fraud precision, recall, F1, trapezoidal PR-AUC, average precision, confusion matrices and CPU latency. Latency includes tokenization or vectorization and single-ad inference, with three warm-ups and the same 64 seeded test ads for both models. Labels in the matrices are ordered genuine, fraudulent.

The pretrained encoder and tokenizer originate from [DistilBERT base uncased](https://huggingface.co/distilbert/distilbert-base-uncased), revision `12040accade4e8a0f71eabdb258fecc2e7e948be`. The project adds a binary classification head and fine-tunes the encoder on EMSCAD. The upstream Apache 2.0 license is included in `docs/licenses/Apache-2.0.txt`.

## Phase 7 — Multimodal evaluation

Run `python -m ml.evaluate_fusion` from the project root for offline replay and the evidence-gap report. The manifest includes two sourced real cases and five synthetic fixtures. The live app continues to report heuristic points. The collection rubric, comparison protocol and reviewed explanations are in [the Phase 7 report](docs/phase-7.md).

## Engineering checks

Run from the project root in a development environment with both dependency sets installed. Full static analysis includes the optional transformer training code.

```sh
python -m pip install -r backend/requirements-dev.txt -r ml/requirements-distilbert.txt
python -m ruff check backend ml tests
python -m mypy backend ml
RUN_TESSERACT_SMOKE=1 python -m pytest -q
npm --prefix frontend run build
```

With the baseline demo running on port 8000, English Tesseract installed and external lookups disabled, run `RUN_DEMO_HTTP=1 python -m pytest -q tests/test_demo_browser.py -k live_multipart`. The separate browser test requires Playwright and Chromium.
