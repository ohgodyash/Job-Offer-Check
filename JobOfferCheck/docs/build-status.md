> Historical record through 14 December 2026. See the project README for the current build and evaluation.

# Build status

## Phase 1 — App shell and API contract

The FastAPI health and multipart analysis endpoints and the React form are implemented. The API accepts offer text, a PNG or JPEG screenshot, a URL, or any combination. It validates each supplied input and responds with the analysis contract, applicable checks, and null risk fields.

| Check | Command or method | Outcome |
|---|---|---|
| API tests | `/opt/anaconda3/bin/python -m pytest -q` | 18 passed on Python 3.13 |
| Health endpoint | FastAPI TestClient in `tests/test_api.py` | HTTP 200 with `{"status":"ok"}` |
| Frontend production build | `npm --prefix frontend run build` | Passed on Node 26 |
| Form-to-API integration | Built React bundle in a DOM harness with multipart requests passed to the FastAPI ASGI app | Text, PNG screenshot, and URL returned HTTP 200 and rendered the assessment |
| Live browser and TCP smoke test | `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000` plus Chromium | Pending. The workspace blocked local socket binding and Chromium launch |

The API tests used preinstalled Python dependencies because network access prevented a clean install in the workspace. Frontend dependencies were installed offline, and the npm lockfile is included. The README documents the normal local setup.

At the end of Phase 1 the project was unscored. OCR, domain verification, and risk scoring begin in later phases. The next phase is the EMSCAD TF-IDF and logistic regression baseline.

## Phase 2 — Completed

Trained the text baseline on 17,880 EMSCAD ads using the README command. Training used 10,437 rows, validation 3,625 and testing 3,818. The validation-selected threshold was 0.644117. Held-out fraud precision was 0.9397, recall 0.8166, F1 0.8738 and average precision 0.9267. The API loads the local artifact and scores recognizable text. The next phase adds OCR and rule-based evidence.

### Phase 2 verification

| Check | Outcome |
|---|---|
| `/opt/anaconda3/bin/python -m ml.train_baseline --data data/raw/fake_job_postings.csv --out artifacts/baseline` | Reproduced the frozen split manifest byte for byte and matched every previously reported metric. Trapezoidal PR-AUC was 0.9264. |
| `/opt/anaconda3/bin/python -m pytest -q` | 19 tests passed, including training on synthetic ads, keeping normalized duplicates together, loading the export through the API, and handling unfamiliar vocabulary. |
| `npm --prefix frontend run build` | Vite production build passed. |
| FastAPI TestClient multipart POST to `/api/analyze` with the retrained EMSCAD model | “Software engineer with Python experience” returned HTTP 200, score kind `text_model`, and score 0.1859. |

The held-out set contained 229 fraudulent and 3,589 genuine ads. The model flagged 187 fraudulent and 12 genuine ads. It missed 42 fraudulent ads. These measurements apply to EMSCAD job advertisements. Phase 2 has no evaluation on private recruiter messages or screenshots.

## Phase 3 — Screenshot OCR and explainable indicators

The API applies English Tesseract OCR to validated screenshots, merges normalized-identical fragments and preserves their sources. Payment, urgency and off-platform contact indicators include the triggering excerpt. The results panel shows evidence sources and extracted entities. When OCR fails, the API retains usable pasted text and reports the OCR check outcome.

| Check | Outcome |
|---|---|
| `RUN_TESSERACT_SMOKE=1 /opt/anaconda3/bin/python -m pytest -q` | 29 passed with Tesseract 5.5.3, including the screenshot-only fee gate, waiver, ordinary deadline, multi-source evidence, size limit and timeout fallback. |
| `npm --prefix frontend run build` | Production build passed. |

The synthetic input and measured API response are under `docs/phase-3/`. The smoke test verifies one clear English screenshot. Real-world OCR accuracy and indicator precision remain unmeasured. Phase 4 adds company, domain and vacancy verification.

## Phase 4 — Company, domain and vacancy verification

The reviewed registry covers Anthropic, Cloudflare, MongoDB, GitLab and Atlassian. The Anthropic careers page links to its Greenhouse tenant. Other entries have official-domain coverage. Each entry records its source URL and review date. Local checks use the bundled Public Suffix List. Vacancy and RDAP lookups are independently opt-in. The assessment displays the observed value, lookup outcome and source.

| Check | Outcome |
|---|---|
| `RUN_TESSERACT_SMOKE=1 /opt/anaconda3/bin/python -m pytest -q` | 47 passed. Fictional registry and mocked provider cases cover official domains, authorized providers, cross-tenant links, explicit mismatches, unknown employers, unlisted recruiters, role and location, closed or absent listings, missing registration dates and unavailable lookups. |
| `npm --prefix frontend run build` | Production build passed. |
| FastAPI TestClient POST to `/api/analyze` for each packaged careers URL | All five official domains matched. The reviewed Anthropic provider URL matched its tenant. |
| Optional live-service smoke check with both lookup flags enabled | Greenhouse and RDAP returned unavailable from this environment. Successful provider responses were verified with mocks. |

A registry match establishes consistency with a reviewed domain. Recruiter identity and ownership of an individual posting remain separate. In Phase 5, the project will combine the existing signals into a provisional score.

## Phase 5 — Provisional score and local demo

The scoring API combines four prototype components, counts repeated rules once and exposes unavailable components as null. The results panel shows the provisional band and score, contributions, sourced evidence, analysis coverage and verification results. The Phase 5 ZIP includes the model and built frontend.

| Check | Outcome |
|---|---|
| `RUN_TESSERACT_SMOKE=1 /opt/anaconda3/bin/python -m pytest -q` | 59 passed, including band boundaries at 29, 30, 59 and 60, the 100-point cap, conflicting domains, screenshot-only scoring, repeated fees and unavailable lookups. The live browser test is opt-in. |
| `npm --prefix frontend run build` | Production build passed. |
| Built React form exercised in jsdom with multipart requests routed to the FastAPI app in-process | The simultaneous text, screenshot and URL submission used real OCR and the packaged model. The rendered result showed High, 86/100, a screenshot fee excerpt, a domain mismatch, the limited-evidence notice and an unavailable registration check. |
| Live browser gate | Pending. The workspace denied loopback socket binding and Chromium could not launch. |

The README documents the one-terminal demo. For the browser gate on a machine with Playwright and its Chromium binary installed, start the packaged demo with optional live providers disabled, then run `RUN_DEMO_BROWSER=1 python -m pytest -q tests/test_demo_browser.py` with the same Python environment. The next phase compares DistilBERT with the text baseline using the frozen split.

## Phase 6 — DistilBERT text-model comparison

Both models used the frozen Phase 2 split, with 10,437 training ads, 3,625 validation ads and 3,818 test ads. The held-out set contained 229 fraudulent ads. The reported metrics describe the text classifiers before the Phase 5 heuristic.

| Held-out measure | TF-IDF baseline | DistilBERT |
|---|---:|---:|
| Fraud precision | 0.9397 | 0.9048 |
| Fraud recall | 0.8166 | 0.8297 |
| Fraud F1 | 0.8738 | 0.8656 |
| PR-AUC (trapezoidal) | 0.9264 | 0.9175 |
| Average precision | 0.9267 | 0.9178 |
| Median CPU latency | 0.33 ms | 23.90 ms |
| 95th-percentile CPU latency | 0.72 ms | 24.86 ms |
| True negatives | 3577 | 3569 |
| False positives | 12 | 20 |
| False negatives | 42 | 39 |
| True positives | 187 | 190 |

DistilBERT used 256 tokens, batch size 16, two epochs, AdamW at 2e-5, seed 43 and four CPU threads. The thresholds selected on validation were 0.644117 for the baseline and 0.311144 for DistilBERT. Token truncation affected 9,112 training, 3,086 validation and 2,933 test ads.

The original CPU run stopped before an export. The completed run used periodic restart checkpoints. The training entry point is `python -m ml.train_distilbert --checkpoint artifacts/phase6-training.pt`. The README includes Colab instructions, the offline snapshot option and the CPU deployment command.

With optional training dependencies and English OCR installed, 62 tests passed. The opt-in live browser test was skipped. The frontend build passed. A multipart API smoke test loaded the trained local export, returned `text_model_used=distilbert` and produced a heuristic score. Baseline-only and fallback paths were also tested. The default deployment uses the baseline. Phase 7 covers multimodal evaluation and fusion.

## Phase 7 — Evidence-limited evaluation

Implemented the case manifest, offline replay, group freezing, validation-only threshold selection, learned fusion, paired evaluation and calibration reporting. The runtime still uses heuristic points. Two confirmed public cases from two source groups cannot support independent train, validation and test partitions. Five synthetic fixtures exercise supported scenarios. Real-case learned metrics remain pending.

| Check | Outcome |
|---|---|
| `/opt/anaconda3/bin/python -m ml.evaluate_fusion` | Replayed seven cases. All annotated verification checks agreed. One real case scored and one abstained. |
| `RUN_TESSERACT_SMOKE=1 /tmp/phase6-env/bin/python -m pytest -q` | 66 passed, one opt-in live browser test skipped. Synthetic tests exercised fitting, threshold selection, calibration and paired metrics. |
| `npm --prefix frontend run build` | Production build passed with the explicit heuristic-point label. |

See [the case review and evidence gap](phase-7.md). Phase 8 covers the final demo and hand-in materials.
