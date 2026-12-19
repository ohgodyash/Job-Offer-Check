"""Source-aware checks and actionable guidance for a single recruitment offer."""

import json
from pathlib import Path
import re
from backend import verification as v
from ml.entities import extract as predict_entities
from backend.indicators import extract_entities, fee_request, text_fragments

# Order by the action a reader needs to take, independently of point values.
WARNINGS = json.loads(
    (Path(__file__).resolve().parents[1] / "data/warnings.json").read_text()
)
STEPS = {code: action for code, _, action in WARNINGS}
TITLES = {code: title for code, title, _ in WARNINGS}
PRIORITY = {code: index for index, code in enumerate(STEPS)}
JOB_CONTEXT = re.compile(
    r"\b(?:jobs?|roles?|positions?|offer[s]?|hir(?:e|ing)|recruit\w*|vacanc(?:y|ies)|"
    r"opportunit(?:y|ies)|career[s]?|employment|interviews?|applic(?:ant|ation)s?|"
    r"apply|onboarding|qualifications?|responsibilities|experience|salary|stipend|"
    r"compensation|intern(?:ship)?|engineer(?:ing)?|developer|analyst|manager|"
    r"designer|executive|assistant|operator|accountant|nurse|teacher|technician|consultant|driver|sales|marketing|work|registration fee|full.time|part.time)\b",
    re.I,
)


def assessable(text, response):
    """Keep short warnings actionable, but abstain on greetings and unrelated text."""
    if response.evidence:
        return True
    words = set(re.findall(r"[^\W\d_]+", text.casefold()))
    fields = response.extracted_entities
    return len(words) >= 2 and bool(
        JOB_CONTEXT.search(text)
        or fields.get("roles")
        or fields.get("job_ids")
        or fields.get("salaries")
    )


def verdict(response):
    if response.evidence:
        first = response.evidence[0]
        return TITLES.get(first.code, "Warning signs found"), response.actions[0]
    if response.domain_only:
        return (
            "Domain match only",
            "Only the website matched. The vacancy and sender still need independent confirmation.",
        )
    if response.risk_score is None:
        if any(
            c.code == "screenshot_ocr" and c.status == "unavailable"
            for c in response.checks
        ):
            return (
                "Insufficient evidence",
                "Paste the wording from the screenshot or try a clearer image.",
            )
        return (
            "Insufficient evidence",
            "Add the original job description, recruiter message or a clearer screenshot.",
        )
    if (
        any(
            c.code == "screenshot_ocr" and c.status == "unavailable"
            for c in response.checks
        )
        and not response.model_flagged
        and response.risk_band == "low"
    ):
        return (
            "Partial check",
            "Only the pasted text could be assessed. Verify the offer independently.",
        )
    if response.model_flagged or response.risk_band in {"medium", "high"}:
        return (
            "Review this offer carefully",
            (
                "The evidence model raised concerns."
                if response.score_kind == "learned_fusion"
                else "The text model raised concerns."
            )
            + " Check the job and recruiter directly with the employer.",
        )
    return (
        "No warning signs detected",
        "This check cannot confirm that the offer is genuine. Verify the sender independently.",
    )


def details(text, image, url):
    records = {}
    for name, contents in (("text", text), ("screenshot", image)):
        if not contents:
            continue
        fields = extract_entities(text_fragments(contents, ""), "")
        if not fields.get("company_names"):
            # Restrict implicit names to the reviewed employer dictionary and recruiting language.
            for company in v.REGISTRY:
                for alias in [company["name"], *company["aliases"]]:
                    n = re.escape(alias)
                    if re.search(
                        rf"(?i)(?:\b(?:at|with|from|join|for|company|employer)\s+{n}\b|^\s*{n}\s*$|\b{n}\s+(?:is hiring|hiring|recruitment|careers|job offer)\b)",
                        contents,
                        re.M,
                    ):
                        fields.setdefault("company_names", []).append(company["name"])
                        break
        if not fields.get("roles"):
            m = re.search(
                r"(?im)(?:selected as (?:an? )?|hiring (?:for )?(?:an? )?)([a-z][a-z /+-]{2,56}?)(?: at | in |[.,!\n]|$)",
                contents,
            )
            if m:
                fields["roles"] = [m[1].strip()]
        if not fields.get("recruiter_names"):
            m = re.search(
                r"(?im)^(?:regards|best regards|thanks)[,!]?\s*\n([a-z][a-z'-]+ [a-z][a-z'-]+)\s*(?:\n|$)",
                contents,
            )
            if m:
                fields["recruiter_names"] = [m[1]]
        for key, values in predict_entities(contents).items():
            if not fields.get(key):
                fields[key] = values
        records[name] = fields
    if url:
        records["url"] = extract_entities([], url)
    return records


def canonical(key, value):
    norm = " ".join(value.strip(" .").casefold().split())
    if key == "company_names":
        for co in v.REGISTRY:
            if norm in v.aliases(co):
                return co["name"].casefold()
    if key == "phone_numbers":
        return re.sub(r"\D", "", norm)[-10:]
    if key == "salaries":
        return re.sub(r"[, /]|inr|₹|rs\.?|per", "", norm)
    return norm


def context(records, text, image, url):
    a, b = records.get("text", {}), records.get("screenshot", {})
    for key in (
        "company_names",
        "job_ids",
        "roles",
        "locations",
        "salaries",
        "recruiter_names",
        "emails",
        "phone_numbers",
    ):
        left, right = a.get(key, []), b.get(key, [])
        left_values = {canonical(key, x) for x in left}
        right_values = {canonical(key, x) for x in right}
        if left_values and right_values and left_values.isdisjoint(right_values):
            yield (
                "source_conflict",
                ["text", "screenshot"],
                f"Text · {', '.join(left[:3])[:120]} | Screenshot · {', '.join(right[:3])[:120]}",
                f"Different {key.replace('_', ' ')} appear across the two sources. Check whether they describe the same vacancy.",
            )
    for label in (
        "application (?:url|link)",
        "official (?:company )?(?:domain|website)",
    ):
        first, second_host = [
            v.domain(v.parse_target(v.field(body, label)).hostname or "")
            for body in (text, image)
        ]
        if first and second_host and first != second_host:
            yield (
                "source_conflict",
                ["text", "screenshot"],
                f"{first} | {second_host}",
                "The two sources specify different website domains. Confirm the intended destination.",
            )
    if url:
        parts = v.parse_target(url)
        for company in v.REGISTRY:
            match = v.board_path(company, parts)
            if not match:
                continue
            for src, fields in [("text", a), ("screenshot", b)]:
                employers = fields.get("company_names", [])
                if employers and not {x.casefold() for x in employers}.intersection(
                    v.aliases(company)
                ):
                    yield (
                        "source_conflict",
                        [src, "url"],
                        f"{employers[0]} | {company['name']}",
                        "The registered board belongs to another employer.",
                    )
                ids = fields.get("job_ids", [])
                if match["job"] and ids and match["job"] not in ids:
                    yield (
                        "source_conflict",
                        [src, "url"],
                        f"{ids[0]} | {match['job']}",
                        "The job ID differs from the registered board link.",
                    )
    for src, other, body, second in [
        ("text", "screenshot", text, image),
        ("screenshot", "text", image, text),
    ]:
        if not body:
            continue
        for line in body.splitlines():
            if re.search(
                r"\b(?:free recruitment|no (?:registration |application )?(?:fees?|payments?)|never (?:ask|charge)|no charges)\b",
                line,
                re.I,
            ) and any(fee_request(part) for part in second.splitlines()):
                yield (
                    "source_conflict",
                    [src, other],
                    line[:180],
                    "One source says there is no fee and the other requests payment.",
                )
                break
        if re.search(
            r"data entry|freshers?|no experience|no interview|simple tasks?|typing work",
            body,
            re.I,
        ):
            for value in records[src].get("salaries", []):
                m = re.search(
                    r"(?:₹|INR|Rs\.?)\s*([\d,]+)\s*(?:per\s*|/)?(month|day|week|hour)\b",
                    value,
                    re.I,
                )
                if (
                    m
                    and len(m[1]) < 18
                    and int(m[1].replace(",", "") or "0")
                    >= {"month": 40000, "day": 2000, "week": 11000, "hour": 500}[
                        m[2].lower()
                    ]
                ):
                    yield (
                        "salary_context",
                        [src],
                        value,
                        "The pay and entry-level language merit a closer look. This is a screening rule, not a market salary estimate.",
                    )
                    break
        declared = v.field(body, "application (?:url|link)")
        if declared and url:
            first, second_host = [
                v.domain(v.parse_target(x).hostname or "") for x in (declared, url)
            ]
            if first and second_host and first != second_host:
                yield (
                    "source_conflict",
                    [src, "url"],
                    f"{first} | {second_host}",
                    "The application links use different domains. A hiring partner could explain the difference.",
                )


def actions(response):
    codes = {x.code for x in response.evidence}
    steps = [msg for code, msg in STEPS.items() if code in codes]
    if any(
        c.code == "screenshot_ocr" and c.status == "unavailable"
        for c in response.checks
    ):
        steps.append("Paste the visible wording or submit a clearer screenshot.")
    if not any(c.code == "vacancy" and c.status == "matched" for c in response.checks):
        steps.append(
            "Find the role on the employer’s careers page and compare its job ID, title and location."
        )
    if not any(
        c.code == "recruiter" and c.status == "matched" for c in response.checks
    ):
        steps.append(
            "Confirm the recruiter through a contact you find independently on the employer’s website."
        )
    if response.risk_score is None or not response.text_model_used:
        steps.append(
            "Include the original job description or message for a fuller assessment."
        )
    return list(dict.fromkeys(steps)) or [
        "Confirm the sender independently before sharing personal information."
    ]


def email_conflict(checks, entities, text):
    employer = next((c for c in checks if c.code == "company"), None)
    if (
        employer
        and employer.observed_value in ("TCS", "Infosys")
        and not re.search(
            r"\b(?:recruitment agency|staffing agency|third[ -]party recruiter|agency recruiter)\b",
            text,
            re.I,
        )
    ):
        for c in checks:
            if c.code.startswith("email_domain_") and c.status == "unverified":
                return (
                    c.observed_value,
                    "The email domain differs from the employer’s published recruitment domain. Check whether this is an authorized intermediary.",
                )
    return None
