import re
import unicodedata
from urllib.parse import urlsplit

# Keep punctuation within email addresses, domains, abbreviations and amounts.
BOUNDARY = re.compile(
    r"\n(?=\s*(?:pay|send|deposit|transfer|submit|remit|act now|contact|message|no interview|registration|processing|application fee)\b)|\n\s*\n|\n(?=(?:company|employer|recruiter)(?: name)?\s*:)|(?<=[!?;])\s+|(?<!\bRs\.)(?<=\.)\s+",
    re.I,
)
FEE = re.compile(
    r"\b(?:registration|application|processing|training|onboarding|interview|placement|upfront|security|refundable cash|refundable)"
    r"\s+(?:fees?|deposit|payment)\b|\b(?:upfront|advance)\s+payment\b|"
    r"\b(?:pay|send|transfer|deposit|remit)\s+(?:(?:us|a|the)\s+)?(?:a\s+fee\b|fees?\b|₹|rs\.?\s*\d|inr\s*\d)",
    re.I,
)
NEGATIVE_FEE = re.compile(
    r"\b(?:no|without|never|cannot|needn.t|waive[ds]?|waiver|do\s+not|don.t|not\s+(?:have|need|required)\s+to)"
    r"(?:\s+[\w'-]+){0,5}\s*$",
    re.I,
)
WAIVED = re.compile(
    r"^\s*(?:(?:is|are|has been|will be)\s+)?(?:not\s+(?:required|applicable|charged)|waived|waiver|optional|free)\b",
    re.I,
)
PRESSURE = re.compile(
    r"\b(?:act now|last chance|(?:pay|transfer|send (?:money|payment)|accept (?:this|the) offer)"
    r"\s+(?:now|immediately|within \d+ (?:minutes?|hours?))|(?:or |otherwise )(?:you(?:.ll| will) )?"
    r"(?:lose|forfeit) (?:your|the) (?:offer|slot|position))\b",
    re.I,
)
CONTACT = re.compile(
    r"\b(?:contact|message|ping|text|reach|join|switch|move|chat|apply|send)\b"
    r"(?:\s+[\w'-]+){0,6}\s+(?:whatsapp|telegram|signal)\b|"
    r"\b(?:whatsapp|telegram)\s+(?:me|us)\b",
    re.I,
)

ENTITIES = {
    "roles": re.compile(
        r"(?im)^\s*(?:role|position|job title|designation)\s*[:=]\s*([^\n;]{1,100})"
    ),
    "locations": re.compile(
        r"(?im)^\s*(?:location|city|job location)\s*[:=]\s*([^\n;]{1,90})"
    ),
    "job_ids": re.compile(
        r"(?im)^\s*(?:job|vacancy|requisition)\s*(?:id|no\.?|code|number)\s*[:=#]\s*([\w-]{1,60})"
    ),
    "salaries": re.compile(
        r"(?i)(?:\b(?:salary|stipend|earn|ctc|compensation)\s*(?:of|is|[:=])?\s*)((?:(?:INR|Rs\.?|₹|\$)\s*)?[\d,]+(?:\.\d+)?(?:\s*(?:per\s+|/)?(?:year|month|day|hour|annum|LPA|lakh|week)s?)?)"
    ),
    "emails": re.compile(r"(?<![\w.%+-])[\w.%+-]+@[\w.-]+\.[a-z]{2,}\b", re.I),
    "domains": re.compile(r"\b(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}\b", re.I),
    "phone_numbers": re.compile(r"(?<!\w)(?:\+?91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\d)"),
    "rupee_amounts": re.compile(
        r"(?:₹\s*|\b(?:INR|Rs\.?)\s*)\d[\d,]*(?:\.\d{1,2})?|\b\d[\d,]*(?:\.\d{1,2})?\s+rupees\b",
        re.I,
    ),
    "company_names": re.compile(
        r"\b(?:company|employer)(?: name)?\s*[:=]\s*([^\n,;.!?]+)", re.I
    ),
    "recruiter_names": re.compile(
        r"\brecruiter(?: name)?\s*[:=]\s*([^\n,;.!?]+)", re.I
    ),
}


def fragment_key(excerpt):
    normalized = (
        unicodedata.normalize("NFKC", excerpt).casefold().strip().rstrip(".!?;")
    )
    return " ".join(normalized.split())


def split_fragments(content, other_sentences):
    for sentence in BOUNDARY.split(content):
        pending: list[str] = []
        for line in sentence.splitlines():
            if fragment_key(line) in other_sentences:
                if pending:
                    yield "\n".join(pending)
                    pending.clear()
                yield line
            else:
                pending.append(line)
        if pending:
            yield "\n".join(pending)


def text_fragments(text, screenshot):
    fragments: dict[str, tuple[str, list[str]]] = {}
    for source, content, other in (
        ("text", text, screenshot),
        ("screenshot", screenshot, text),
    ):
        other_sentences = {
            fragment_key(part) for part in BOUNDARY.split(other) if part.strip()
        }
        for excerpt in split_fragments(content, other_sentences):
            excerpt = excerpt.strip()
            key = fragment_key(excerpt)
            if key:
                record = fragments.setdefault(key, (excerpt, []))
                if source not in record[1]:
                    record[1].append(source)
    return fragments.values()


def mentions_fee(excerpt):
    clauses = re.split(r"[,;!?]|\b(?:but|however|instead)\b", excerpt, flags=re.I)
    for clause in clauses:
        for match in FEE.finditer(clause):
            if NEGATIVE_FEE.search(clause[: match.start()]) or WAIVED.search(
                clause[match.end() :]
            ):
                continue
            return True
    return False


def fee_request(excerpt):
    for clause in re.split(r"[,;!?]|\b(?:but|however|instead)\b", excerpt, flags=re.I):
        if not mentions_fee(clause):
            continue
        # Exclude descriptions of wages paid to candidates and general advice.
        if re.search(
            r"\b(?:we|employer|company)\s+(?:will\s+)?pay\b|\b(?:beware|avoid|scammers?)\b",
            clause,
            re.I,
        ):
            continue
        if re.search(
            r"\b(?:pay|send|transfer|submit|remit)\b|\bdeposit\s+(?:₹|rs\.?|inr|the fee)",
            clause,
            re.I,
        ) and not re.search(
            r"\b(?:salary|wages|per (?:hour|month|year))\b", clause, re.I
        ):
            return True
        if re.search(
            r"\b(?:required|mandatory|must be paid|payable|due|expected to make|should be deposited)\b",
            clause,
            re.I,
        ):
            return True
    return False


def indicators(excerpt):
    if fee_request(excerpt):
        yield "upfront_fee", "The offer requests a hiring-related payment."
    elif mentions_fee(excerpt):
        yield (
            "fee_mention",
            "The text mentions a fee or payment without a clear request.",
        )
    if re.search(r"\b(?:never|do not|don't|avoid|beware|scammers?)\b", excerpt, re.I):
        return
    if re.search(
        r"\b(?:no interviews?(?: required| needed)?|without (?:an? )?interview|guaranteed (?:placement|selection|job)|selection guaranteed)\b",
        excerpt,
        re.I,
    ):
        yield "no_interview", "The sender promises selection or skips an interview."
    if re.search(
        r"\b(?:share|give|send|submit|upload|provide|confirm|enter|tell)\b.{0,54}\b(?:otp|one.time password|password|cvv|upi pin|pin code for payment)\b",
        excerpt,
        re.I,
    ):
        yield "secret_request", "The sender asks for a private login or payment code."
    elif re.search(
        r"\b(?:share|send|submit|upload|provide)\b.{0,54}\b(?:aadhaa?r|pan card|bank (?:details|account)|passport|credit card)\b",
        excerpt,
        re.I,
    ):
        yield "identity_request", "The sender requests identity or banking information."
    if PRESSURE.search(excerpt) or re.search(
        r"\bwithin \d+ (?:minutes?|hours?)\b.{0,40}(?:pay|confirm|slot|position)|\b(?:pay|deposit|transfer)\b.{0,64}\bwithin \d+ (?:minutes?|hours?)",
        excerpt,
        re.I,
    ):
        yield "urgency", "The wording pressures the applicant to act immediately."
    if CONTACT.search(excerpt):
        yield (
            "off_platform_contact",
            "The message directs the applicant to a private messaging service.",
        )


def extract_entities(fragments, url):
    values: dict[str, list[str]] = {}
    seen = set()

    def add(kind, value):
        key = kind, value.casefold()
        if key not in seen and len(values.get(kind, [])) < 25:
            seen.add(key)
            values.setdefault(kind, []).append(value)

    for excerpt, _ in fragments:
        for kind, pattern in ENTITIES.items():
            for match in pattern.finditer(excerpt):
                add(kind, match.group(match.lastindex or 0).strip())
    if url:
        add("domains", urlsplit(url).hostname or "")
    return values
