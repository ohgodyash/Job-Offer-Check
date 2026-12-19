"""Fine-tune DistilBERT and compare the two exports on the frozen Phase 2 test set."""
import argparse
import csv
import hashlib
import json
import platform
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import joblib
import numpy as np
from sklearn.metrics import (auc, average_precision_score, confusion_matrix, f1_score,
                             precision_recall_curve, precision_score, recall_score)

from ml.baseline import normalize, score_text
from ml.distilbert import score_export
from ml.train_baseline import FIELDS, SEED

MODEL = "distilbert/distilbert-base-uncased"
REVISION = "12040accade4e8a0f71eabdb258fecc2e7e948be"
PHASE2_SPLIT = "7dc76541cb00f26c4b909a5e80eaa0a3927b42df2b6df0c14186a9e069e5d31b"


def frozen_data(data, baseline):
    metrics = json.loads((baseline / "metrics.json").read_text())
    manifest = baseline / "splits.csv"
    if hashlib.sha256(data.read_bytes()).hexdigest() != metrics["dataset_sha256"]:
        raise ValueError("CSV differs from the Phase 2 training data")
    if hashlib.sha256(manifest.read_bytes()).hexdigest() != PHASE2_SPLIT:
        raise ValueError("Manifest differs from the frozen Phase 2 split")
    with data.open(encoding="utf-8-sig", newline="") as stream:
        rows = {row["job_id"]: row for row in csv.DictReader(stream)}
    partitions: dict[str, list[tuple[str, int]]] = {name: [] for name in ("train", "validation", "test")}
    with manifest.open(newline="") as stream:
        for item in csv.DictReader(stream):
            row = rows.pop(item["job_id"])
            text = " ".join(row.get(f) or "" for f in FIELDS)
            if hashlib.sha256(normalize(text).encode()).hexdigest() != item["group_hash"]:
                raise ValueError("Text differs from the frozen split")
            partitions[item["split"]].append((text, int(row["fraudulent"])))
    if rows:
        raise ValueError("Unassigned dataset rows")
    return partitions, metrics


def metrics(labels, scores, threshold):
    predictions = np.asarray(scores) >= threshold
    p, r, _ = precision_recall_curve(labels, scores)
    return dict(threshold=float(threshold), precision=float(precision_score(labels, predictions, zero_division=0)),
                recall=float(recall_score(labels, predictions)), f1=float(f1_score(labels, predictions)),
                pr_auc=float(auc(r, p)), average_precision=float(average_precision_score(labels, scores)),
                confusion_matrix=confusion_matrix(labels, predictions, labels=[0, 1]).tolist())


def threshold_for(labels, scores):
    p, r, thresholds = precision_recall_curve(labels, scores)
    f1 = 2 * p[:-1] * r[:-1] / np.maximum(p[:-1] + r[:-1], 1e-12)
    return float(thresholds[np.argmax(f1)])


def latency(predict, examples):
    for text in examples[:3]:
        predict(text)
    elapsed = []
    for text in examples:
        start = perf_counter()
        predict(text)
        elapsed.append((perf_counter() - start) * 1000)
    return dict(samples=len(elapsed), median_ms=float(np.median(elapsed)), p95_ms=float(np.percentile(elapsed, 95)))


def train(args):
    import torch
    import transformers
    from torch.utils.data import DataLoader, Dataset
    from transformers import DistilBertForSequenceClassification, DistilBertTokenizerFast, set_seed

    if args.out.exists():
        raise FileExistsError(f"Choose a new export directory: {args.out}")
    parts, previous = frozen_data(args.data, args.baseline)
    set_seed(SEED)
    torch.set_num_threads(args.cpu_threads)
    device = torch.device(args.device or ("cuda" if torch.cuda.is_available() else
                                         "mps" if torch.backends.mps.is_available() else "cpu"))
    source = str(args.local_pretrained or MODEL)
    local = args.local_pretrained is not None
    revision = "main" if local else REVISION
    tokenizer = DistilBertTokenizerFast.from_pretrained(source, local_files_only=local, revision=revision)
    model = DistilBertForSequenceClassification.from_pretrained(
        source, local_files_only=local, revision=revision, use_safetensors=True, id2label={0: "genuine", 1: "fraudulent"},
        label2id={"genuine": 0, "fraudulent": 1}).to(device)

    class TokenizedAds(Dataset):
        def __init__(self, examples):
            self.examples = examples

        def __len__(self):
            return len(self.examples)

        def __getitem__(self, index):
            return self.examples[index]

    truncated, datasets = {}, {}
    for split, rows in parts.items():
        examples, cut = [], 0
        for start in range(0, len(rows), 128):
            batch = rows[start:start + 128]
            tokens = tokenizer([text for text, _ in batch], truncation=False, verbose=False)["input_ids"]
            for ids, (_, label) in zip(tokens, batch):
                if len(ids) > args.max_length:
                    cut += 1
                    ids = ids[:args.max_length - 1] + [tokenizer.sep_token_id]
                examples.append({"input_ids": ids, "labels": label})
        datasets[split], truncated[split] = TokenizedAds(examples), cut

    def collate(items):
        padded = tokenizer.pad(items, return_tensors="pt")
        return padded.to(device)

    def loader(split, shuffle=False):
        return DataLoader(datasets[split], batch_size=args.batch_size, shuffle=shuffle, collate_fn=collate)

    def predict(split):
        scores = []
        model.eval()
        with torch.inference_mode():
            for batch in loader(split):
                batch.pop("labels")
                scores.extend(model(**batch).logits.softmax(-1)[:, 1].cpu().tolist())
        return scores

    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=0.01)
    checkpoint = args.checkpoint
    signature = (PHASE2_SPLIT, previous["dataset_sha256"], source, str(device), args.max_length,
                 args.batch_size, args.learning_rate, args.epochs, SEED, str(torch.__version__))
    completed = 0
    if checkpoint and checkpoint.exists():
        saved = torch.load(checkpoint, map_location="cpu", weights_only=True)
        if tuple(saved["signature"]) != signature:
            raise ValueError("Checkpoint configuration differs from this run")
        model.load_state_dict(saved["model"])
        optimizer.load_state_dict(saved["optimizer"])
        completed = saved["completed"]
        torch.set_rng_state(saved["rng"])
        if device.type == "cuda":
            torch.cuda.set_rng_state_all(saved["device_rng"])
        elif device.type == "mps":
            torch.mps.set_rng_state(saved["device_rng"])
        del saved
    for epoch in range(args.epochs):
        model.train()
        epoch_start = perf_counter()
        generator = torch.Generator().manual_seed(SEED + epoch)
        batches = DataLoader(datasets["train"], batch_size=args.batch_size, shuffle=True,
                             collate_fn=collate, generator=generator)
        for step, batch in enumerate(batches, 1):
            ordinal = epoch * len(batches) + step
            if ordinal <= completed:
                continue
            optimizer.zero_grad(set_to_none=True)
            loss = model(**batch).loss
            loss.backward()
            optimizer.step()
            if checkpoint and (step % 100 == 0 or step == len(batches)):
                checkpoint.parent.mkdir(parents=True, exist_ok=True)
                device_rng: torch.Tensor | list[torch.Tensor] | None = None
                if device.type == "cuda":
                    device_rng = torch.cuda.get_rng_state_all()
                elif device.type == "mps":
                    device_rng = torch.mps.get_rng_state()
                temporary = checkpoint.with_suffix(".partial")
                torch.save(dict(signature=signature, completed=ordinal, model=model.state_dict(),
                                optimizer=optimizer.state_dict(), rng=torch.get_rng_state(),
                                device_rng=device_rng), temporary)
                temporary.replace(checkpoint)
            if step == 1 or step % 50 == 0:
                print(f"epoch={epoch + 1} step={step} elapsed_s={perf_counter() - epoch_start:.1f}", flush=True)

    validation_labels = [label for _, label in parts["validation"]]
    threshold = threshold_for(validation_labels, predict("validation"))
    test_text, labels = zip(*parts["test"])
    transformer_metrics = metrics(labels, predict("test"), threshold)
    baseline_path = args.baseline / "model.joblib"
    bundle = joblib.load(baseline_path)
    baseline_scores = bundle["classifier"].predict_proba(bundle["vectorizer"].transform(test_text))[:, 1]
    baseline_metrics = metrics(labels, baseline_scores, bundle["threshold"])
    examples = [test_text[i] for i in np.random.default_rng(SEED).choice(len(labels), size=64, replace=False)]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out.parent) as temp:
        stage = Path(temp) / "export"
        model.cpu().save_pretrained(stage, safe_serialization=True)
        tokenizer.save_pretrained(stage)
        (stage / "screening.json").write_text(json.dumps(dict(threshold=threshold, max_length=args.max_length)))
        transformer_metrics["cpu_latency"] = latency(lambda t: score_export(t, stage), examples)
        baseline_metrics["cpu_latency"] = latency(lambda t: score_text(t, baseline_path), examples)
        report = dict(model=MODEL, pretrained_source=source, revision=None if args.local_pretrained else REVISION,
                      seed=SEED, max_length=args.max_length, learning_rate=args.learning_rate,
                      optimizer="AdamW", weight_decay=0.01, epochs=args.epochs, batch_size=args.batch_size,
                      train_device=str(device), cpu_threads=args.cpu_threads, hardware=platform.machine(),
                      torch=str(torch.__version__), transformers=transformers.__version__,
                      split_sha256=PHASE2_SPLIT, dataset_sha256=previous["dataset_sha256"],
                      rows={k:len(v) for k,v in parts.items()}, truncated_rows=truncated,
                      baseline=baseline_metrics, distilbert=transformer_metrics)
        (stage / "comparison.json").write_text(json.dumps(report, indent=2))
        stage.rename(args.out)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/raw/fake_job_postings.csv"))
    parser.add_argument("--baseline", type=Path, default=Path("artifacts/baseline"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/distilbert"))
    parser.add_argument("--local-pretrained", type=Path)
    parser.add_argument("--checkpoint", type=Path, help="Trusted local restart file, saved every 100 steps")
    parser.add_argument("--device", choices=["cuda", "mps", "cpu"])
    parser.add_argument("--cpu-threads", type=int, default=4)
    parser.add_argument("--max-length", type=int, default=256)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--learning-rate", type=float, default=2e-5)
    parser.add_argument("--epochs", type=int, default=2)
    args = parser.parse_args()
    if not 2 <= args.max_length <= 512 or min(args.batch_size,args.epochs,args.cpu_threads,args.learning_rate) <= 0:
        parser.error("Invalid training configuration")
    train(args)
