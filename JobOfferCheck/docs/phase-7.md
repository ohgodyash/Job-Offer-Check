> Historical record through 14 December 2026. See the project README for the current build and evaluation.

# Multimodal evaluation and fusion

## Current evidence and decision

The deployed application uses the Phase 5 provisional heuristic. The reference manifest contains two independently documented real cases from two source groups. It also contains five fictional pipeline fixtures. One of the two real cases produced a text score and heuristic points. The other supplied only a historical URL and remained unscored. This is a coverage observation from a small starter set.

There are too few independent labeled groups to train, select thresholds and evaluate on separate cases. There is no real-case learned model, false-positive rate, calibration estimate or performance ranking for Phase 7. The earlier EMSCAD results in the Phase 6 report describe the text classifiers on job advertisements.

## Case review

| Case | Observed output | Explanation review |
|---|---|---|
| Wipro Developer L3, Pune, requisition 218546 | 9 heuristic points. The company-domain check stayed unverified. | The employer's own listing supports the genuine label for this posting. Wipro is outside the five-company registry. The low score only reflects the short job-title and location excerpt. [Employer listing](https://careers.wipro.com/job/Pune-DEVELOPER-L3-IND-411005/218546-en_US/) |
| Historical Ministry of Education impersonation | No score or domain match. | The Ministry identified the submitted URL as part of recruitment impersonation. Only the historical URL is available to the detector. The authority's warning and the fraud label were withheld from model input. The system abstained on a documented fraud. [Ministry clarification](https://www.pib.gov.in/Pressreleaseshare.aspx?PRID=1803647) |
| Fictional third-party recruiter | 12 points. Agency affiliation unverified. | The fictional employer engaged the agency. An absent registry relationship correctly produced no mismatch evidence. |
| Fictional stale vacancy | 13 points. Company and board matched, vacancy unverified. | The replayed board contained no current listing. Closure contributed no fraud penalty. |
| Fictional fee screenshot | 54 points, including 35 for a fee request. | OCR recovered “Pay a registration fee of INR 500.” The explanation identified the screenshot as its source. |
| Fictional company impersonation | 37 points, including 25 for domain mismatch. | The explicit official-domain claim conflicted with the fictional registry. The result identified the observed domain. |
| Fictional unknown link | Unscored. | The label remained unconfirmed. This case only exercises abstention. |

Public evidence was reviewed on 9 December 2026. The historical fraud label refers to the incident described in the notice. Neither historical domains nor user-submitted URLs are contacted during evaluation.

## Collection and labeling

The project plan sets a starting target of about 100 real cases. Collect multiple independent sources and campaigns for each class. Record the offer as received, including authentic agency offers, expired jobs, fee requests and impersonation. Redact personal phone numbers, email addresses, account details, access tokens, applicant identifiers and unrelated screenshot content. Preserve enough context to understand payment requests and negation.

Store one JSON object per line in `data/phase7/cases.jsonl`. Each case needs a unique `case_id`, a shared `group_id` for related material, `origin` (real or synthetic), `label` (genuine, fraudulent or unconfirmed), independent label `rationale`, `provenance`, and `expected_checks`. Supply at least one of `text`, `url` or a relative `screenshot` path inside the manifest directory. Record the source, review date and any transformations in provenance for new cases. Separate what the applicant saw from what the reviewer later discovered.

Label an offer genuine when the issuer or authorized recruiter corroborates that particular posting. Label fraud when an attributable authority, issuer or corroborated incident confirms the deception. Suspicious language, a model score, domain age, an expired vacancy or missing registry coverage alone leave the label unconfirmed. Do not reuse EMSCAD training ads as independent multimodal evaluation cases.

Give forwarded copies, screenshots of the same offer and related campaign variants the same group. Review near-duplicates manually. The harness rejects normalized-identical texts, identical screenshots and identical URL-only inputs assigned to different groups. For archived provider evidence, key `provider_responses` by the registered provider endpoint and store its actual redacted JSON response with provenance. A missing snapshot yields an unavailable lookup. Only synthetic cases can use the fictional registry.

## Reproduce the evaluation

From the project root with the backend requirements and English Tesseract installed:

```sh
python -m ml.evaluate_fusion --manifest data/phase7/cases.jsonl --split artifacts/fusion/groups.json --out artifacts/fusion/evaluation.json
```

The command replays each case through the local analysis endpoint. It selects the frozen Phase 2 baseline, disables live provider traffic and records the model hash. Expected checks are compared with observed checks after analysis. They never supply model features. The report distinguishes baseline scores, heuristic points and learned probabilities.

With sufficient eligible data, the command freezes five stratified group folds at seed 43, assigning three folds to training, one to validation and one to testing. The real labeled manifest and redacted images determine the split fingerprint. An existing split is reused only with the same inputs. New data requires a new split path and report version. Both classes must occur in each partition.

Logistic regression learns on training groups using the frozen text score, fee, urgency, private messaging, domain and vacancy signals, cross-source agreement and missingness indicators. On validation, the lower cutoff optimizes balanced accuracy for medium-or-higher and the higher cutoff optimizes fraud F1 jointly, requiring three populated bands. A constant or insufficiently varied validation output leaves threshold selection pending.

Coverage uses all held-out cases. Comparisons of precision, recall, F1, trapezoidal PR-AUC, average precision and false positives use the same held-out IDs where all methods score. Binary fraud cutoffs are the frozen baseline threshold, 60 heuristic points and the learned high threshold. The report includes learned coefficients, intercept, thresholds, held-out probabilities, a Brier score and five equal-width calibration bins with counts. A completed research comparison does not automatically deploy a model. Review group diversity, class counts, abstention, calibration and explanations before changing deployment.
