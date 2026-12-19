import json

import numpy as np
import pytest

from ml.evaluate_fusion import (
    Case,
    FEATURES,
    ROOT,
    compare,
    evaluate,
    freeze,
    read_cases,
    thresholds,
)


def fixture(i):
    return Case(
        case_id=f"example-{i}",
        group_id=f"group-{i // 2}",
        origin="synthetic",
        label=["genuine", "fraudulent"][i % 2],
        text=f"fictional offer {i}",
        rationale="Designed test label",
        provenance="Generated in unit test",
        expected_checks={},
    )


def test_protocol_uses_only_training_groups(tmp_path):
    cases = [fixture(i) for i in range(100)]
    path = tmp_path / "groups.json"
    groups = freeze(cases, "unit-test", path)
    assert groups == freeze(cases, "unit-test", path)
    with pytest.raises(ValueError, match="Inputs changed"):
        freeze(cases, "changed", path)
    rng = np.random.default_rng(12)
    rows = {}
    for i, c in enumerate(cases):
        score = (i % 2 + float(rng.random())) / 2
        features = rng.normal(size=len(FEATURES)).tolist()
        features[0] = score
        rows[c.case_id] = dict(
            features=features, text=score, heuristic=round(100 * score)
        )
    test = [c for c in cases if groups[c.group_id] == "test"]
    rows[test[0].case_id]["text"] = None
    result = compare(cases, rows, groups, 0.5)
    assert result["coverage"]["paired"] == len(test) - 1
    assert all(m["cases"] == len(test) - 1 for m in result["metrics"].values())
    assert 0 <= result["threshold_low"] < result["threshold_high"] <= 1
    assert 0 <= result["metrics"]["learned"]["brier"] <= 1
    for c in test:
        c.label = "fraudulent" if c.label == "genuine" else "genuine"
    rerun = compare(cases, rows, groups, 0.5)
    for key in ("coefficients", "intercept", "threshold_low", "threshold_high"):
        assert result[key] == rerun[key]


def test_rejects_modified_split_assignments(tmp_path):
    cases = [fixture(i) for i in range(100)]
    path = tmp_path / "groups.json"
    freeze(cases, "unit-test", path)
    snapshot = json.loads(path.read_text())
    group = next(iter(snapshot["groups"]))
    current = snapshot["groups"][group]
    snapshot["groups"][group] = "test" if current == "train" else "train"
    path.write_text(json.dumps(snapshot))
    with pytest.raises(ValueError, match="Inputs changed"):
        freeze(cases, "unit-test", path)


def test_no_distinct_validation_bands():
    assert thresholds(np.array([0, 1, 1]), np.array([0.5, 0.5, 0.5])) is None


def test_duplicate_case_groups(tmp_path):
    first, other = fixture(0), fixture(2)
    other.text = first.text.upper()
    path = tmp_path / "cases.jsonl"
    path.write_text(first.model_dump_json() + "\n" + other.model_dump_json())
    with pytest.raises(ValueError, match="multiple groups"):
        read_cases(path)


def test_real_and_synthetic_separation(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.main.read_screenshot", lambda _: "Pay a registration fee of INR 500."
    )
    manifest = ROOT / "data/phase7/cases.jsonl"
    report = evaluate(manifest, tmp_path / "groups.json")
    assert report["confirmed_real_cases"] == 2 and report["synthetic_cases"] == 5
    assert report["real_coverage"] == {"text": 1, "heuristic": 1}
    assert report["comparison"] == {"status": "insufficient_independent_labeled_cases"}
    assert report["deployed_score_kind"] == "heuristic"
    assert not any(c["discrepancies"] for c in report["cases"])
    # Unknown ground truth remains excluded even when the input is real.
    unconfirmed = fixture(200).model_copy(
        update={"origin": "real", "label": "unconfirmed"}
    )
    path = tmp_path / "uncertain.jsonl"
    path.write_text(unconfirmed.model_dump_json())
    assert evaluate(path, tmp_path / "groups.json")["confirmed_real_cases"] == 0
