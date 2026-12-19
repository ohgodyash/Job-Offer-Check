"""Offline CPU inference for the bundled uncased, float32 DistilBERT export."""

import json
import re
import string
import unicodedata
from functools import lru_cache

import numpy as np
from scipy.special import ndtr, softmax


def wordpieces(text, vocab, limit):
    result = [vocab["[CLS]"]]
    for section in re.split(r"(\[(?:CLS|PAD|SEP|MASK|UNK)\])", text):
        if section in {"[CLS]", "[PAD]", "[SEP]", "[MASK]", "[UNK]"}:
            words = [section]
        else:
            plain = []
            for c in section:
                cat = unicodedata.category(c)
                if c in "\t\n\r" or cat == "Zs":
                    plain.append(" ")
                elif cat.startswith("C") or c == "\ufffd":
                    continue
                elif (
                    c in string.punctuation
                    or cat.startswith("P")
                    or "CJK UNIFIED" in unicodedata.name(c, "")
                ):
                    plain.extend((" ", c, " "))
                else:
                    plain.append(c)
            normalized = unicodedata.normalize("NFD", "".join(plain).lower())
            words = "".join(
                c for c in normalized if unicodedata.category(c) != "Mn"
            ).split()
        for word in words:
            parts = []
            if len(word) > 100:
                parts = [vocab["[UNK]"]]
            else:
                start = 0
                while start < len(word):
                    for end in range(len(word), start, -1):
                        key = ("##" if start else "") + word[start:end]
                        if key in vocab:
                            parts.append(vocab[key])
                            start = end
                            break
                    else:
                        parts = [vocab["[UNK]"]]
                        break
            result.extend(parts)
            if len(result) >= limit - 1:
                return result[: limit - 1] + [vocab["[SEP]"]]
    return result + [vocab["[SEP]"]]


@lru_cache(maxsize=1)
def load(path, stamp):
    cfg = json.loads((path / "config.json").read_text())
    if (
        cfg["model_type"],
        cfg["n_heads"],
        cfg["dim"],
        cfg["n_layers"],
        cfg["id2label"],
    ) != ("distilbert", 12, 768, 6, {"0": "genuine", "1": "fraudulent"}):
        raise ValueError("Unsupported portable export")
    weights = path / "model.safetensors"
    with weights.open("rb") as stream:
        size = int.from_bytes(stream.read(8), "little")
        if not 0 < size <= 1_000_000:
            raise ValueError("Invalid header")
        header = json.loads(stream.read(size))
    raw = np.memmap(weights, dtype="<f4", mode="r", offset=size + 8)
    tensors = {}
    for k, record in header.items():
        if k == "__metadata__":
            continue
        a, b = record["data_offsets"]
        if record["dtype"] != "F32" or a % 4 or b % 4 or not 0 <= a < b <= raw.nbytes:
            raise ValueError("Invalid tensor")
        tensors[k] = raw[a // 4 : b // 4].reshape(record["shape"])
    vocab = json.loads((path / "tokenizer.json").read_text())["model"]["vocab"]
    return tensors, vocab, json.loads((path / "screening.json").read_text())


def score(text, path):
    w, vocab, meta = load(path, (path / "model.safetensors").stat().st_mtime_ns)
    ids = wordpieces(text, vocab, meta["max_length"])

    def linear(x, key):
        return x @ w[key + ".weight"].T + w[key + ".bias"]

    def norm(x, key):
        centered = x - x.mean(-1, keepdims=True)
        unit = centered / np.sqrt((centered**2).mean(-1, keepdims=True) + 1e-12)
        return unit * w[key + ".weight"] + w[key + ".bias"]

    key = "distilbert.embeddings."
    x = norm(
        w[key + "word_embeddings.weight"][ids]
        + w[key + "position_embeddings.weight"][: len(ids)],
        key + "LayerNorm",
    )
    for index in range(6):
        block = f"distilbert.transformer.layer.{index}."
        att = block + "attention."
        q, k, v = [
            linear(x, att + c + "_lin").reshape(-1, 12, 64).transpose(1, 0, 2)
            for c in "qkv"
        ]
        attention = softmax((q / 8) @ k.transpose(0, 2, 1), axis=-1)
        out = (attention @ v).transpose(1, 0, 2).reshape(-1, 768)
        x = norm(x + linear(out, att + "out_lin"), block + "sa_layer_norm")
        z = linear(x, block + "ffn.lin1")
        x = norm(
            x + linear(z * ndtr(z), block + "ffn.lin2"), block + "output_layer_norm"
        )
    prediction = float(
        softmax(linear(np.maximum(0, linear(x[0], "pre_classifier")), "classifier"))[1]
    )
    if not np.isfinite(prediction):
        raise ValueError("Invalid prediction")
    return prediction, prediction >= meta["threshold"]
