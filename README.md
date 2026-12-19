<div align="center">
  <img src="JobOfferCheck/frontend/public/mark.svg" width="64" height="64" alt="">
  <h1>Job Offer Check</h1>
  <p><strong>Check a job offer before you pay a fee or share personal details.</strong></p>
  <p>Paste a recruiter’s message, upload a screenshot or add an application link.<br>
  See which claims match public records, which conflict and what still needs checking.</p>
  <p>
    <a href="#quick-start">Quick start</a> ·
    <a href="#try-an-offer">Try an offer</a> ·
    <a href="#research-results">Results</a> ·
    <a href="Final_Report_Job_Scam_Detection_Formatted.pdf">Report</a> ·
    <a href="Job_Scam_Detection_Final_PPT_Updated%20%281%29.pdf">Slides</a>
  </p>
</div>

![A fictional offer triggers a payment warning. The company record matches, but the website conflicts and the recruiter remains unverified.](JobOfferCheck/docs/screenshots/assessment.jpg)

_Fictional demo using the research models. The ₹500 fee appears only in the screenshot. The employer name matches a record, but the website belongs to a different domain._

## What the checker looks for

| Question | Evidence the app checks |
| --- | --- |
| **Are they asking for money or private details?** | Payment demands, requests for passwords or OTPs, pressure to act and skipped interviews. Each warning points to its source. |
| **Does the message agree with the screenshot?** | English OCR extracts text from the image. The app compares names, contact details, locations, amounts and job identifiers across inputs. |
| **Does the sender represent the employer?** | Company records, recruitment email policies, recruiter directories and vacancy listings provide separate checks. A company match alone cannot establish who sent the offer. |
| **Has this appeared before?** | With saving enabled, the app compares fingerprints of ads, screenshots and contact details against saved reports. Repetition alone does not trigger a fraud verdict. |

## Quick start

Use **Python 3.11–3.13** and **Node.js 22.12+** with npm. Install **Tesseract** with English language data for screenshot analysis. On macOS with Homebrew, run `brew install tesseract`.

From a macOS or Linux terminal, with a supported `python3` on your path, run the following commands.

```sh
git clone https://github.com/ohgodyash/Job-Offer-Check.git
cd Job-Offer-Check/JobOfferCheck

python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt

npm --prefix frontend ci
npm --prefix frontend run build
python launch.py
```

The launcher opens [localhost:8000](http://127.0.0.1:8000). If the port is busy, use the address printed in the terminal. Press **Ctrl+C** to stop. On later runs, activate the environment and run `python launch.py` from `JobOfferCheck/`.

> [!IMPORTANT]
> **What runs from a fresh clone?** The checker can flag rule violations, read screenshots and compare local records. Git excludes the training CSV, model exports and built frontend. The commands above build the interface. Without compatible model files, the app can show provisional points or withhold a score. The percentage in the screenshot requires the reviewed research model.

<details>
<summary><strong>Enable the TF-IDF text classifier</strong></summary>

Download the [EMSCAD job posting dataset](https://www.kaggle.com/datasets/shivamb/real-or-fake-fake-jobposting-prediction). From `JobOfferCheck/`, create `data/raw/` and put the extracted CSV there as `fake_job_postings.csv`. With the virtual environment active, run the following commands.

```sh
python -m ml.train_baseline --data data/raw/fake_job_postings.csv --out artifacts/baseline
python launch.py --check
python launch.py
```

The self-check expects a working text classifier. Training the baseline enables text scoring. DistilBERT, entity tagging and calibrated fusion have separate training and review steps. See the [training notes](JobOfferCheck/docs/earlier-setup.md) and [model evaluation guide](JobOfferCheck/README.md#model-evaluation).

</details>

## Try an offer

1. Choose **Try an example → Fee request**, then **Check offer**.
2. Open **Why this was flagged** to see the request for money. Compare it with the separate **Verification** results.
3. Start a **New check** and upload the [sample fee screenshot](JobOfferCheck/docs/phase-3/fee-request.png) by itself. With English OCR installed, the warning should identify the screenshot as its source.

<details>
<summary><strong>Preview the checker and example offers</strong></summary>

![Job Offer Check input form with a message field, screenshot uploader, website field and three built-in examples.](JobOfferCheck/docs/screenshots/checker.jpg)

</details>

<details>
<summary><strong>Try the FastAPI endpoint</strong></summary>

With the app running on port 8000, submit a fictional offer from another terminal.

```sh
curl -sS http://127.0.0.1:8000/api/analyze \
  -F 'text=Company: Example Ltd. Role: Data Entry Operator. No interview required. Pay a registration fee of INR 500 today.'
```

Look for `"verdict":"Payment requested"` and inspect `evidence`, `checks` and `score_kind`. The endpoint also accepts `screenshot` and `url` as multipart fields. Explore the [interactive API docs](http://127.0.0.1:8000/docs).

</details>

### Privacy and verification

Saving and sharing are separate choices. Saved summaries have a 30-day retention period. Staff can review shared cases according to their permissions. A printed report can include submitted text and personal details.

Public lookups are off by default. When enabled, configured providers may receive a domain, company identifier or job listing reference. Remove personal details from screenshots before submitting them. A low score or missing record cannot confirm that an offer is genuine.

## Research results

**How much did the extra evidence help?** On the same 154 cases, fusion detected **35 more fraudulent offers** and flagged **4 more genuine offers** than DistilBERT. The evaluation kept related cases together across 80 campaign groups.

| Method | Fraud detected | False alarms | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| DistilBERT with available text and OCR | 27 / 77 | 6 / 77 | 81.82% | 35.06% | 49.09% |
| **Multimodal fusion** | **62 / 77** | 10 / 77 | **86.11%** | **80.52%** | **83.22%** |

In a separate test, 100 screenshots repeated the same text as the job posts. Both methods reached **64.10% F1**. The balanced research sample cannot establish the probability of fraud in everyday recruitment in India.

[Experimental results, pp. 38–42](Final_Report_Job_Scam_Detection_Formatted.pdf#page=38) · [Component metrics](JobOfferCheck/docs/evaluation/components.json) · [Paired comparison](JobOfferCheck/docs/evaluation/paired.json)

## Developer guide

| Area | Implementation |
| --- | --- |
| [Web interface](JobOfferCheck/frontend/src/) | React and Vite power the checker, history and staff review views. |
| [API and verification](JobOfferCheck/backend/) | FastAPI coordinates OpenCV, Tesseract, contextual rules and record checks. |
| [Machine learning](JobOfferCheck/ml/) | TF-IDF, logistic regression, DistilBERT, entity extraction and calibrated evidence fusion. |
| [Storage and administration](JobOfferCheck/README.md#storage-and-staff-review) | SQLAlchemy uses SQLite by default. MySQL is optional. Staff accounts control review, rules, model versions and audit access. |

### Run focused tests

From `JobOfferCheck/` with the virtual environment active, run the verdict, OCR and frontend tests. The OCR smoke test requires Tesseract with English data.

```sh
python -m pip install -r backend/requirements-dev.txt
RUN_TESSERACT_SMOKE=1 python -m pytest -q tests/test_verdict.py tests/test_ocr.py
npm --prefix frontend test
```

[Full setup and operator guide](JobOfferCheck/README.md) · [Design system](JobOfferCheck/DESIGN.md) · [Supporting materials](Group43_Supporting_Materials.zip)

---

**Evidence-Grounded Multimodal AI for Job Scam Detection and Company Verification**<br>
Final-year Computer Engineering project · Group 43 · International Institute of Information Technology, Pune

Ishita Bhadke, Siddhi Dhane, Srushti Patil and Yash Gaud<br>
Project guide: Prof. Kimi Ramteke
