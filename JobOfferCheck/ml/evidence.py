"""Eight SRS features. No label, acquisition URL, device ID or reviewer fields as inputs."""

from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
import hashlib
import math
from ml.baseline import normalize
from backend.verification import domain

# Independent CC0 domain inventory. Never infer abuse from a public mailbox
# provider merely appearing in multiple records.
MAIL_LIST = Path(__file__).resolve().parents[1] / "data/registry/disposable-domains.txt"
DISPOSABLE = (
    frozenset(MAIL_LIST.read_text().splitlines())
    if MAIL_LIST.is_file()
    else frozenset()
)

FIELDS = (
    "distilbert",
    "rule_indicators",
    "company_verification",
    "domain_email_conflict",
    "ocr_text_conflict",
    "payment_behaviour",
    "infrastructure_reuse",
    "entity_conflict",
)


def hosts(body):
    return {
        d for h in body["extracted_entities"].get("domains", []) if (d := domain(h))
    }


def digest(value):
    return hashlib.sha256(
        value if isinstance(value, bytes) else value.encode()
    ).hexdigest()


def build_reuse(records):
    """Training groups only. Exclude shared hosts, providers and all genuine overlaps."""
    counts = defaultdict(set)
    exclude = set()
    for group, label, body in records:
        for host in hosts(body):
            if label == "fraudulent":
                counts[host].add(group)
            else:
                exclude.add(host)
    return sorted(
        digest(h)
        for h, groups in counts.items()
        if h not in exclude
        and len(groups) >= 2
        and h
        not in {
            "gmail.com",
            "outlook.com",
            "hotmail.com",
            "yahoo.com",
            "google.com",
            "linkedin.com",
            "greenhouse.io",
            "lever.co",
            "whatsapp.com",
            "t.me",
            "live.com",
            "icloud.com",
            "proton.me",
            "yahoo.in",
            "microsoft.com",
            "bit.ly",
            "forms.gle",
            "youtu.be",
            "github.com",
            "smartrecruiters.com",
        }
    )


def disagreement(a, b):
    # Sørensen-Dice distance on token multisets, ignoring punctuation.
    left = Counter(normalize(a).split())
    right = Counter(normalize(b).split())
    if not left or not right:
        return 0.0
    return 1 - 2 * sum((left & right).values()) / (
        sum(left.values()) + sum(right.values())
    )


def vector(body, text, reuse=(), as_of=None):
    from backend.context import canonical

    p = body.get("text_fraud_score")
    if (
        body.get("text_model_used") != "distilbert"
        or p is None
        or not math.isfinite(p)
        or not 0 <= p <= 1
    ):
        raise ValueError("The evidence model requires an actual DistilBERT prediction")
    checks = {c["code"]: c for c in body["checks"]}
    codes = {e["code"] for e in body["evidence"]}
    rules = (
        len(
            codes
            & {
                "urgency",
                "off_platform_contact",
                "no_interview",
                "salary_context",
                "identity_request",
                "secret_request",
            }
        )
        / 6
    )
    company = (
        sum(
            checks.get(k, {}).get("status") == "matched"
            for k in ("company", "vacancy", "recruiter")
        )
        / 3
    )
    mismatch = any(
        c["status"] == "mismatch"
        for c in checks.values()
        if c["code"] in ("url_verification", "official_domain")
        or c["code"].startswith("email_domain_")
    )
    contact = bool(codes & {"company_domain_mismatch", "contact_conflict"}) or mismatch
    pay = "upfront_fee" in codes
    reuse_set = set(reuse)
    infra = (
        any(digest(h) in reuse_set for h in hosts(body))
        or "historical_warning" in codes
    )
    # Only an actual contact mailbox is evidence of disposable infrastructure.
    # A link or mention of the same domain in the body is insufficient.
    if any(
        email.rpartition("@")[2].casefold() in DISPOSABLE
        for email in body["extracted_entities"].get("emails", ())
    ):
        infra = True
    reg = checks.get("rdap", {})
    if reg.get("status") == "read":
        try:
            age = (
                (as_of or date.today()) - date.fromisoformat(reg["observed_value"])
            ).days
            infra = infra or 0 <= age < 90
        except (ValueError, TypeError, KeyError):
            pass
    sources = body.get("sources", {})
    comparisons = []
    for key in (
        "company_names",
        "recruiter_names",
        "roles",
        "locations",
        "job_ids",
        "salaries",
        "emails",
        "phone_numbers",
        "domains",
    ):
        values = [
            {canonical(key, v) for v in fields.get(key, ())}
            for fields in sources.values()
            if fields.get(key)
        ]
        for i, a in enumerate(values):
            for b in values[i + 1 :]:
                comparisons.append(a.isdisjoint(b))
    conflicts = sum(comparisons) / len(comparisons) if comparisons else 0.0
    return [
        float(x)
        for x in (
            p,
            rules,
            company,
            contact,
            disagreement(text, body.get("ocr_text") or ""),
            pay,
            infra,
            conflicts,
        )
    ]
