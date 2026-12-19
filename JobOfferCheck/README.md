# Job Offer Check

Group 43 · Evidence-Grounded Multimodal AI for Job Scam Detection and Company Verification  
Local research application · Version 2.2 · 18 December 2026

## Start on this Mac

Double-click **Launch.command** in Finder or run the following command in Terminal.

```sh
cd /Users/ohgodyash/FYGPdocs/JobOfferCheck
./Launch.command
```

The launcher serves the packaged React app and FastAPI on the same origin and opens the default browser. It uses 127.0.0.1 port 8000 or prints a free local port if 8000 is occupied. Stop with Control-C. For a local self-test without a server, use `./Launch.command --check`. To keep the browser closed use `./Launch.command --no-browser`.

The local launcher selects DistilBERT and the reviewed grouped model. The standalone API defaults to the baseline. Under **Analysis settings**, the **Text model** selector also supports DistilBERT and the combined text classifier. Open **Score breakdown** or **Analysis details** to see the actual model used. If a requested export cannot load, the baseline can still run.

Use **Check offer** or press Command-Enter or Control-Enter. **Edit offer** restores the submitted inputs. **New check** clears them and resets options. Choose the help button for the verification guide.

## Demonstration

1. Choose **Try an example** and **Fee request**. Submit. Check the payment, urgency, contact-domain and interview warnings and their excerpts.
2. Choose **New check**. Upload `data/phase7/flyer.png`. English OCR recovered the salary and registration fee in the local check. The baseline gave 83 points, including 35 for the fee and 12 for bypassing the interview. OCR builds may vary.
3. Choose **Edit offer**. Add the message below while retaining that screenshot. Expand the warning signs and open **Original offer and extracted details** to see the highlighted text and extracted fields.

```text
Company: Infosys
Role: Data Entry Operator
Salary: INR 75,000 per month
No application fee.
```

4. Choose **New check**, then select **Published listing** from the examples. The Wipro example matches a recorded job page. A listing on record cannot establish that the job remains open or that the sender owns it.
5. Submit an unknown domain alone, such as example.com. The app can abstain. A recognized domain by itself displays “Domain match only”. For compatibility the API still reports zero provisional points on an isolated domain match.
6. Enable summary saving under **Analysis settings**, submit one offer and open History. Inspect or delete the saved summary. **Export JSON** downloads a redacted summary. Print full report includes submitted details, extracted text and contact information.

The two sample offers with warning signs are fictional. Do not enter real passwords or payment codes. Crop unrelated personal information from screenshots.

## Interpretation

The result shows the most urgent warning and its recommended action first. **Verification** distinguishes a recorded job listing from a current match. An employer record alone cannot verify a recruiter. Use **Restore draft** to recover the previous message, link and screenshot after trying an example. Drafts stay in memory and are lost on reload.

The API returns a user-facing `verdict` and `summary` separately from the raw point band. A direct request for money, private codes or bank details takes priority over the band. The English-language context check skips model scoring for greetings and unrelated text. It uses job terms and extracted fields and may miss legitimate descriptions with unfamiliar wording. Explicit warnings remain available even in short messages. Domain-only results omit the provisional score in the interface, exports and new history entries.

When the pinned grouped model is compatible, the checker shows an estimated fraud probability for the study population and low, medium or high risk. The grouped model uses learned thresholds of approximately 20.96% and 35.09%. A direct warning always takes precedence. The fallback breakdown uses fixed points, capped at 100. Low covers 0–29, medium 30–59, and high 60–100. A rule contributes at most once even if it appeared in several sources. A missing check contributes no points. A low score does not authenticate a job.

| Signal | Points |
| --- | ---: |
| Text classifier | 0–40 |
| Explicit hiring payment | 35 |
| Claimed official domain contradicts registry | 25 |
| Immediate pressure | 10 |
| Guaranteed hiring or skipped interview | 12 |
| Identity or bank data request | 15 |
| Password or payment code request | 60 |
| Conflicting fields across inputs | 15 |
| Published recruitment email policy conflict | 15 |

The entry-level pay prompt uses a simple INR threshold and has no point weight. It is not a wage benchmark. Private messaging, ambiguous fee mentions and historical advisories are contextual. Unknown recruitment agencies do not automatically count as impersonation. Entity extraction uses labels, patterns and an employer dictionary. It can miss or misinterpret names and context. Local English OCR scores Tesseract readings by confidence after OpenCV contrast, denoising, sharpening and threshold passes. Small inputs use a dedicated smoothing and Otsu path. Only text visible to OCR enters the models.

## Verification and source coverage

- The 20 domain profiles in `data/registry/companies.json` are separate from the company registration index. A domain match cannot authenticate a sender.
- Enter the legal name on a Company line and identifier on a CIN line. The [NFRA provisional list](https://cdnbbsr.s3waas.gov.in/s3e2ad76f2326fbc6b56a45a56c59fafdb/uploads/2026/05/202605082039076900.pdf) supplies 7,433 indexed name and CIN pairs from MCA records dated 31 March 2025. Online checks can corroborate a known CIN with a matching GLEIF record, jurisdiction, registration authority, active entity and issued LEI. This does not establish current MCA standing. Missing or ambiguous records are unverified.
- The [High Commission directory](https://www.hcikl.gov.in/pdf/download_1_pdf.pdf) supplies 1,231 historical overseas recruiting agent records as of 29 August 2022. Supply Agency, RA ID, Recruiter and email. The index stores a digest for the signatory and email pair. Only historical matches are reported. To rebuild both indexes, save the PDFs as `mst.pdf` and `hci.pdf` in a private directory and run `python tools/index_india.py DIRECTORY` with pypdf installed. Source hashes and page numbers are included.
- The 16 named entries in `data/registry/recruiters.json` come from the [Virginia Tech](https://www.hr.vt.edu/talent_acquisition/team.html) and [Children’s Mercy](https://www.cmh.edu/careers/meet-our-talent-recruitment-team/) employer pages. The local review window expires after 90 days. A directory match cannot prove the author controls the listed address or represents the employer for this job.
- Four archived vacancies have dated sources. Eight configured boards cover Greenhouse, Lever and SmartRecruiters. For SmartRecruiters, use a listing ID for the exact record or role and city to check the first 100 Indian listings. A miss is inconclusive.
- Online checks are off by default. Enable **Check public records online** under **Analysis settings** in the launcher. A standalone API operator can enable per-request opt-in with `ALLOW_LIVE_CHECKS=1` and form field `live=true`. Independent always-on options are `VERIFY_JOB_BOARDS=1`, `VERIFY_RDAP=1` and `VERIFY_COMPANIES=1`. Only configured providers receive the registrable application domain, known CIN, board or numeric listing ID. No submitted page is fetched. RDAP bases follow the [IANA DNS bootstrap](https://data.iana.org/rdap/dns.json). Set `VERIFICATION_HTTPS_PROXY` only for an explicitly trusted network proxy. An unavailable service cannot verify a claim.
- Saving allows a comparison against up to 100 of the same device’s reports from the previous 30 days. Keyed fingerprints compare normalized ads, word triples, image bytes, visual similarity and repeated contacts across employer names. No fingerprints are returned to history or staff. Deleting a report removes its fingerprints. Shared providers are excluded from domain reuse checks. Repeated content alone is neutral.

- Public warning evidence uses the [Ministry of Education notice](https://www.pib.gov.in/Pressreleaseshare.aspx?PRID=1803647). The historical warning says nothing about current domain ownership. Email checks draw on [TCS](https://www.tcs.com/careers/india/recruitment-fraud-alert) and [Infosys](https://www.infosys.com/careers/apply/recruitment-fraud-alert.html). Employer profiles are a limited reviewed sample, not a corporate register.

## Model evaluation

Both original models trained on the same 10,437 EMSCAD training advertisements. The corpus contains 17,880 ads including 866 labeled frauds. The combined model uses logistic regression on the two frozen model logits. It fit 2,698 rows from the original validation partition and selected its threshold on 927 separate validation ads. Groups use normalized text to avoid exact duplicate leakage. All three rows below use the same historical 3,818-ad test partition, including 229 frauds. It has been evaluated before, so this is a comparison on a reused benchmark.

| Text model | Precision | Recall | F1 | Fraud found | False positives |
| --- | ---: | ---: | ---: | ---: | ---: |
| TF-IDF logistic regression | 93.97% | 81.66% | 87.38% | 187 | 12 |
| DistilBERT | 90.48% | 82.97% | 86.56% | 190 | 20 |
| Combined | 92.89% | 85.59% | 89.09% | 196 | 15 |

The portable NumPy implementation reproduced the saved DistilBERT confusion matrix on this partition. The training run used Apple Accelerate for linear matrix multiplies. The portable script uses the local NumPy BLAS implementation. See `artifacts/fusion/text-stack.json` for coefficients, thresholds and results. Refit with `python -m ml.train_stack` using the supplied exports and original CSV. The original dataset and training instructions are in [earlier setup](docs/earlier-setup.md).

### Multimodal research

The current internal evaluation uses 154 eligible cases in 80 groups, with 77 cases per class and 82 original image pairs. Five outer folds hold out whole groups. The high-risk classification had 62 true positives, 10 false positives and 15 missed frauds. F1 was 0.832 and calibrated Brier score was 0.1339 compared with 0.1507 before calibration. These estimates do not establish fraud rates among Indian applicants. Grouped validation is internal. An independent population-level test remains outstanding.

Run `python -m ml.cross_validate --out DIRECTORY` to reproduce the grouped experiment. Review gates, metrics, version hashes and the frozen split before replacing the pinned artifact. The earlier pilot and lab outputs remain research-only.

The older expanded coverage file contains seven sourced records from six groups and six fictional fixtures. It includes archived reference data and a historical warning also present in the checker. It is for regression and coverage checks only. It is too small for a trustworthy learned multimodal classifier.

Run the two existing replays from the project root.

```sh
python -m ml.evaluate_fusion
python -m ml.evaluate_fusion --manifest data/phase7/coverage.jsonl --out artifacts/fusion/coverage.json --split artifacts/fusion/coverage-groups.json
```

For an independent study, use fresh, authorized, redacted cases with independent labels and campaign groups. Keep each offer and all its variants in one group. Exclude any cases used to create the registry or rules. See [collection protocol](docs/phase-7.md). Use fresh output and split paths. `ml/fusion.py` defines the features shared between evaluation and inference. A completed research report can be inspected with `FUSION_REPORT=/absolute/path/to/report.json TEXT_MODEL=baseline ./Launch.command`. Model, registry and rule fingerprints must match. Its secondary research estimate never replaces the provisional points. That older experiment is separate from the internally evaluated grouped model used by the launcher.

## Storage and staff review

The standard launcher retains SQLite and existing browser history. The separate `Launch-MySQL.command` starts MySQL on a local loopback port and opens the same application with its own database. It stops the server on exit. The first interactive MySQL launch creates an administrator named after the local operator and displays the personal key once in Terminal. Save the key privately.

This Mac has an isolated MySQL Community 8.0.26 build under `.local/mysql/server26`. This older release is for local testing only. For another deployment install `backend/requirements-mysql.txt`, point `DATABASE_URL` at a maintained MySQL instance with an empty application schema using `mysql+pymysql://` and run the standard launcher. The two launchers use separate histories. Migration upgrades the selected database in place. It never transfers records between stores.

### Operator commands

Run these commands from the project directory with the API dependencies installed. Replace the sample name with the individual staff account name. Use a single command at a time for the bundled MySQL server.

```sh
python -m backend.admin migrate
python -m backend.admin create-admin teamlead
python mysql_local.py -m backend.admin migrate
python mysql_local.py -m backend.admin create-admin teamlead
python mysql_local.py test -m pytest -q tests/test_admin.py
```

The first two commands target the configured database or SQLite. The next two target the private MySQL application database. The test command clears only the dedicated test schema’s application rows. The server stores random local database credentials in a private, ignored file. Never distribute the .local directory. No default staff key ships with the application.

### Administration

Enter a personal key on the Review tab. Account keys are randomly generated, displayed once, checked by digest and held in the page only until sign-out or navigation. Administrators with account management permission can issue and rotate keys, enable or disable accounts, select roles and grant individual capabilities. They cannot change their own account. A local operator can create a recovery administrator through the CLI. Legacy ADMIN_TOKEN and REVIEWER_TOKEN remain available for compatibility. Leave both unset to require named accounts.

The seven permissions cover queue access, evidence, decisions, accounts, models, rules and audits. Reviewer accounts support the first three. Only shared summaries appear in the queue. Evidence permission grants additional source and feature details, with case-local labels in place of entity values. Reviewers record a status and a predefined reason. The audit log records the actor, role, action and time. Review access, decisions and changes are logged. Saved records and audit events expire on access after 30 days. Deleting a report cascades to the related evidence, entities, verification links and decisions.

Rule managers can adjust points and enabled states, create literal phrase checks, remove custom checks and restore earlier versions. Critical warnings have a minimum weight and stay enabled. Changes affect subsequent checks. The calibrated model only runs with its original rule set. Restoring default rules restores eligibility. Model managers can verify and activate installed classifiers. The application stores a SHA-256 manifest for each activation and runs a test prediction. Rollback verifies that the original files are installed. Model files are never accepted through the web interface. A replacement deployment must retain its previous trusted artifacts separately.

### Migration history

The application applies ordered migrations at first database access. The ledger records each successful step. SQLite serializes upgrades with BEGIN IMMEDIATE. MySQL uses a named lock and restartable table creation. Back up a database before upgrading. Recovery to an older schema requires restoring that backup.

1. Preserve assessments, settings and audit records from the original store.
2. Add input_records, evidence_features, extracted_entities, verification_results, entity_verifications and risk_assessments. Existing summaries supply the available warning codes, scores and statuses. No lost private values are reconstructed.
3. Add staff_accounts, staff_permissions, audit_principals, policy_revisions and review_decisions.

## Clean setup and checks

Python 3.11–3.13, Tesseract with English data, and the bundled exports are needed for the complete demo. React is built already. Rebuilding the client requires a compatible Node release and npm. Training DistilBERT with PyTorch requires the separate ML requirements. The packaged portable scorer works without PyTorch.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements-dev.txt
python launch.py --check
python launch.py
```

```sh
RUN_TESSERACT_SMOKE=1 python -m pytest -q -rs
python -m ruff check backend ml tests launch.py
python -m mypy --config-file mypy-runtime.ini backend ml launch.py
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend test
```

For full training-environment type checking install `ml/requirements-distilbert.txt` and run `python -m mypy backend ml`. The runtime profile accommodates optional packages without installed type metadata. For HTTP and browser checks, run the baseline app on port 8000 with external lookups disabled. In another terminal use `RUN_DEMO_HTTP=1 RUN_DEMO_BROWSER=1 python -m pytest tests/test_demo_browser.py` with Playwright and Chromium installed. No public deployment is configured.
