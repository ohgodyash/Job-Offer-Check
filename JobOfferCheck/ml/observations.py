"""Recompute private case observations offline to compare protocols without OCR drift."""

import json
from pathlib import Path
from ml.replication import design, fingerprint, SOURCE, EXTERNAL, ROOT, VERSIONS
from ml.study import observe

CACHE = ROOT / ".local/observations.json"


def load(rows, test, path: Path = CACHE):
    tag = {"input": fingerprint(), "versions": VERSIONS}
    if path.is_file():
        stored = json.loads(path.read_text())
        if stored["tag"] == tag:
            return stored["obs"]
    obs = observe(rows, SOURCE.parent)
    obs.update(observe(test, EXTERNAL.parent))
    path.parent.mkdir(mode=0o700, exist_ok=True)
    path.write_text(json.dumps(dict(tag=tag, obs=obs)))
    return obs


if __name__ == "__main__":
    rows, test, _ = design()
    print(len(load(rows, test)))
