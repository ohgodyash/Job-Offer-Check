# Engineering changelog

## 17 December 2026 · Job Offer Check 2.1

The writable project copy preserves the original working tree and both trained exports. It excludes the training restart checkpoint and the original virtual environment. The launcher uses the available local Python environment.

- The yellow flyer now produces 83 provisional points with English Tesseract and the baseline. The second OCR pass reads the salary. Negation from “No interview” no longer suppresses the next line’s payment demand.
- Expanded coverage to 13 employer entries, four archived listings and three configured Greenhouse boards. Public contacts and authenticated recruiter identity remain distinct. The individual directory ships empty.
- Added separate evidence by source, cross-source conflicts, action lists, report printing, redacted export, optional SQLite history, configurable MySQL storage, a review queue and an administrative model selector with audit records.
- Added offline DistilBERT inference and a trainable combined text model. The stored comparison on 3,818 historical test advertisements found 196 true positives, 33 false negatives, 15 false positives and 3,574 true negatives. This result applies to the combined text model.
- The multimodal coverage replay has seven sourced and six synthetic cases. All annotated status checks passed. These records include known references and cannot support independent validation.

### Release verification

The built client, Ruff, runtime mypy for 20 source files, launcher self-test and 88 tests passed. Three opt-in checks were skipped because the server and Chromium could not start in the execution environment and the optional PyTorch package was absent. The built JS bundle also passed an in-process jsdom workflow connected to FastAPI through TestClient. It exercised the example selector, mismatch, breakdown, history, deletion and the supplied screenshot. SQLite and simulated external provider responses were tested. MySQL, live services, browser layout and external deployment were not verified.


## 2026-12-09 · Remediation intake

The project workspace, the saved-file search and the Phase 7 distribution returned no matching ENGINEERING_AUDIT.md or REMEDIATION_PLAN.md. Approved issue IDs, priorities, acceptance criteria and scorecard weights are unavailable. No issue was marked resolved. The remediation plan has not been created or modified.

### Baseline verification

| Check | Command | Observed result |
|---|---|---|
| Backend and model tests, including English OCR | `RUN_TESSERACT_SMOKE=1 /tmp/phase6-env/bin/python -m pytest -q` | 66 passed, 1 opt-in live browser test skipped |
| Python lint | `ruff check backend ml tests --output-format concise` | Failed. F401 at tests/test_fusion.py line 1, unused import of json |
| Python static types | `/opt/anaconda3/bin/mypy --cache-dir=/tmp/fourthyearproject-audit-mypy backend ml` | Failed. 16 import diagnostics in 5 files across 14 checked source files. The checker used the base Anaconda environment, which lacks the optional torch and transformers packages. Other diagnostics concern missing joblib and scikit-learn type information. No project-specific mypy configuration was found. |
| Frontend production build | `npm --prefix frontend run build -- --outDir /tmp/fourthyearproject-audit-build` | Passed. Built 15 modules with Vite 8.1.5. Build output was directed outside the packaged frontend. |

### Decisions and release assessment

The only project file added was ENGINEERING_CHANGELOG.md. No application changes were made. The lint and type results are baseline observations, pending reconciliation with the approved plan. There is no code-change regression comparison for this entry. The prior numerical score and scoring rubric were unavailable. Production readiness is unverified. P0 and P1 disposition and live-browser verification remain open.

## 2026-12-09 · Verified follow-up

The user authorized remediation of all observed findings. REMEDIATION_PLAN.md records the reconstructed scope. Original audit priorities and numerical scoring remain unavailable.

- P1 static analysis. Updated mypy.ini to inspect untyped dependency sources and unannotated functions. Added development tools in backend/requirements-dev.txt and cache exclusions in .gitignore. Added collection types in backend/indicators.py and ml/evaluate_fusion.py. Corrected tokenizer arguments, dataset interface, timer and device-specific RNG typing in ml/train_distilbert.py. README.md documents full environment setup.
- P1 integration. Added an independently runnable loopback check in tests/test_demo_browser.py covering the built frontend, health endpoint, multipart OCR, domain mismatch and provisional score. The original browser test remains enabled by its own flag.
- P2 regression coverage. tests/test_fusion.py now uses the previously unused JSON import to verify rejection of an altered split assignment.

### Verification scorecard

| Check | Result |
|---|---|
| RUN_DEMO_HTTP=1 RUN_TESSERACT_SMOKE=1 /tmp/phase6-env/bin/python -m pytest -q | 68 passed, 1 opt-in browser test skipped |
| ruff check backend ml tests | Passed |
| /tmp/phase6-env/bin/python -m mypy --cache-dir=/tmp/offer-types backend ml | 14 files passed |
| npm --prefix frontend run build | Passed. Vite built 15 modules. npm warned about the host http-proxy environment setting. |
| Local Uvicorn multipart request and separate jsdom form replay | Both returned High, 86/100 with screenshot evidence |
| RUN_DEMO_BROWSER=1 pytest tests/test_demo_browser.py -k multimodal_demo | Chromium launch failed before assertions. The macOS process lacked Mach port permissions. |

Release assessment remains unverified. No new training run was performed. The full type check requires the optional ML dependencies.

## 2026-12-14 Company URL input

frontend/src/main.jsx and frontend/src/styles.css accept bare domains. backend/main.py defaults them to HTTPS and rejects email addresses. tests/test_api.py and tests/test_verification.py cover validation and matching. www.anthropic.com changed from HTTP 422 to matched. 69 passed, 4 skipped. Vite build and Ruff passed. Mypy reported two missing imports in ml/distilbert.py.
