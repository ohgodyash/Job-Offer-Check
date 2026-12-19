import argparse
import csv
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (auc, average_precision_score, confusion_matrix, f1_score,
                             precision_recall_curve, precision_score, recall_score)
from sklearn.model_selection import StratifiedGroupKFold

from ml.baseline import normalize

FIELDS = ["title", "company_profile", "description", "requirements", "benefits"]
SEED = 43


def train(data, out):
    with data.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    texts = [" ".join(row.get(field) or "" for field in FIELDS) for row in rows]
    labels = np.array([int(row["fraudulent"]) for row in rows])
    if set(labels) != {0, 1}:
        raise ValueError("Expected genuine and fraudulent labels encoded as 0 and 1.")
    groups = np.array([hashlib.sha256(normalize(t).encode()).hexdigest() for t in texts])
    def split(indices, folds):
        splitter = StratifiedGroupKFold(folds, shuffle=True, random_state=SEED)
        left, right = next(splitter.split(indices, labels[indices], groups[indices]))
        return indices[left], indices[right]

    development, test = split(np.arange(len(rows)), 5)
    training, validation = split(development, 4)
    vectorizer = TfidfVectorizer(preprocessor=normalize, ngram_range=(1, 2),
                                 min_df=2, max_features=100_000, sublinear_tf=True)
    def features(indices):
        return vectorizer.transform(texts[i] for i in indices)

    classifier = LogisticRegression(class_weight="balanced", solver="liblinear", random_state=SEED)
    classifier.fit(vectorizer.fit_transform(texts[i] for i in training), labels[training])
    precision, recall, thresholds = precision_recall_curve(
        labels[validation], classifier.predict_proba(features(validation))[:, 1])
    f1 = 2 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1] + recall[:-1], 1e-12)
    threshold = float(thresholds[np.argmax(f1)])
    scores = classifier.predict_proba(features(test))[:, 1]
    predictions = scores >= threshold
    actual = labels[test]
    test_precision, test_recall, _ = precision_recall_curve(actual, scores)
    splits = {"train": training, "validation": validation, "test": test}
    report = dict(seed=SEED, fields=FIELDS, threshold=threshold,
                  preprocessing="NFKC, casefold, word tokens, normalized whitespace",
                  dataset_sha256=hashlib.sha256(data.read_bytes()).hexdigest(),
                  counts={k: np.bincount(labels[v], minlength=2).tolist() for k, v in splits.items()},
                  precision=precision_score(actual, predictions), recall=recall_score(actual, predictions),
                  f1=f1_score(actual, predictions), pr_auc_average_precision=average_precision_score(actual, scores),
                  pr_auc=auc(test_recall, test_precision),
                  confusion_matrix=confusion_matrix(actual, predictions, labels=[0, 1]).tolist())
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as temp:
        stage = Path(temp)
        with (stage / "splits.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["job_id", "group_hash", "split"])
            for name, indices in splits.items():
                writer.writerows((rows[i]["job_id"], groups[i], name) for i in indices)
        (stage / "metrics.json").write_text(json.dumps(report, indent=2))
        joblib.dump(dict(vectorizer=vectorizer, classifier=classifier, threshold=threshold),
                    stage / "model.joblib", compress=3)
        for name in ["splits.csv", "metrics.json", "model.joblib"]:
            (stage / name).replace(out / name)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    train(args.data, args.out)
