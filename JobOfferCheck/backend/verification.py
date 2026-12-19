"""Compare submitted claims locally and query only configured registry services."""

import json
import re
from datetime import datetime, timezone
from backend import india
from os import getenv
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

import httpx
import idna
import tldextract

REGISTRY = json.loads(
    (Path(__file__).resolve().parents[1] / "data/registry/companies.json").read_text()
)
PSL = tldextract.TLDExtract(
    suffix_list_urls=(), cache_dir=None, include_psl_private_domains=True
)
LABELS = {
    "company_registration": "Indian company registration",
    "lei": "Live legal entity record",
    "agency": "Recruiting agency",
    "signatory": "Historical signatory",
    "url_verification": "Company and domain",
    "vacancy": "Vacancy",
    "rdap": "Domain registration",
    "recruiter": "Recruiter identity",
}


def check(code, status, detail, source=None, observed=None):
    return dict(
        code=code,
        label=LABELS[code],
        status=status,
        detail=detail,
        source_url=source,
        observed_value=observed,
    )


def domain(host):
    try:
        ascii_host = idna.encode(host.rstrip("."), uts46=True).decode()
    except idna.IDNAError:
        return ""
    parts = PSL(ascii_host)
    return parts.registered_domain if parts.suffix and parts.domain else ""


def field(text, label):
    match = re.search(rf"(?im)^\s*(?:{label})\s*[:=]\s*([^\n;]+)", text)
    return match[1].strip().rstrip(".") if match else ""


def fetch_json(endpoint):
    # No redirects, implicit proxy settings, request bodies, or user-selected destinations.
    started = monotonic()
    with httpx.Client(
        timeout=8,
        follow_redirects=False,
        trust_env=False,
        proxy=getenv("VERIFICATION_HTTPS_PROXY") or None,
    ) as client:
        with client.stream(
            "GET", endpoint, headers={"Accept-Encoding": "identity"}
        ) as response:
            response.raise_for_status()
            data = bytearray()
            if response.headers.get("content-encoding", "identity") != "identity":
                raise ValueError("Unexpected compressed response")
            for chunk in response.iter_raw():
                if len(data) + len(chunk) > 2_000_000 or monotonic() - started > 9:
                    raise ValueError("Provider response exceeded lookup limits")
                data.extend(chunk)
    value = json.loads(data)
    if isinstance(value, list) and endpoint.startswith(
        "https://api.lever.co/v0/postings/"
    ):
        return {"jobs": value}
    if not isinstance(value, dict):
        raise ValueError("Unexpected provider response")
    return value


def board_path(company, parts):
    if parts.hostname not in company["provider_hosts"]:
        return None
    if company.get("lever_board"):
        tenant = re.escape(company["lever_board"])
        return re.fullmatch(
            rf"/{tenant}(?:/(?P<job>[0-9a-f]{{8}}-(?:[0-9a-f]{{4}}-){{3}}[0-9a-f]{{12}})(?:/apply)?)?/?",
            parts.path,
        )
    if company.get("smart_board"):
        tenant = re.escape(company["smart_board"])
        return re.fullmatch(
            rf"/{tenant}(?:/(?P<job>[0-9]{{10,20}})(?:-[^/]+)?)?/?", parts.path
        )
    if not company["greenhouse_board"]:
        return None
    tenant = re.escape(company["greenhouse_board"])
    return re.fullmatch(rf"/{tenant}(?:/jobs/(?P<job>\d+))?/?", parts.path)


def listings(company, endpoint, job):
    data = fetch_json(endpoint)
    if company.get("smart_board"):
        items = [data] if job else data["content"]
        for item in items:
            if item["company"]["identifier"] != company["smart_board"] or (
                job and item["active"] is not True
            ):
                continue
            yield str(item["id"]), item["name"], item["location"]["city"]
    elif company.get("lever_board"):
        for item in data["jobs"]:
            m = board_path(company, urlsplit(item["hostedUrl"]))
            if m and m["job"] == item["id"]:
                yield item["id"], item["text"], item["categories"]["location"]
    else:
        for item in data["jobs"]:
            yield str(item["id"]), item["title"], item["location"]["name"]


def vacancy(company, parts, text, live=False):
    code = "vacancy"
    job = field(text, r"(?:vacancy|job|requisition) (?:id|code|number)")
    role, location = (
        field(text, "role|job title|designation"),
        field(text, "location|city"),
    )
    board_match = board_path(company, parts) if company else None
    url_id = board_match["job"] if board_match else None
    if job and url_id and job != url_id:
        return check(code, "unverified", "The submitted vacancy IDs disagree.")
    job = job or url_id
    if not (job or role or location):
        return check(code, "not_applicable", "No vacancy details supplied.")
    if not company or not any(
        company.get(k + "_board") for k in ("greenhouse", "smart", "lever")
    ):
        return check(code, "unverified", "No registered job board for this claim.")
    if company.get("lever_board"):
        endpoint = (
            f"https://api.lever.co/v0/postings/{company['lever_board']}?mode=json"
        )
    elif company.get("smart_board"):
        if job and not re.fullmatch(r"[0-9]{10,20}", job):
            return check(
                code, "unverified", "Use the numeric SmartRecruiters vacancy ID."
            )
        base = f"https://api.smartrecruiters.com/v1/companies/{company['smart_board']}/postings"
        endpoint = base + ("/" + job if job else "?country=in&limit=100")
    else:
        endpoint = f"https://boards-api.greenhouse.io/v1/boards/{company['greenhouse_board']}/jobs"
    if not job and not (role and location):
        return check(
            code,
            "unverified",
            "A vacancy ID or both role and location are needed.",
            endpoint,
        )
    if not live and getenv("VERIFY_JOB_BOARDS") != "1":
        return check(code, "unavailable", "Live vacancy lookup is disabled.", endpoint)
    try:
        for identifier, title, place in listings(company, endpoint, job):
            if job and identifier != job:
                continue
            if not all(
                isinstance(val, str) and val.strip()
                for val in (identifier, title, place)
            ):
                continue
            observed = f"{identifier} · {title} · {place}"
            if (role and india.norm(role) != india.norm(title)) or (
                location
                and india.norm(location)
                not in {india.norm(place), india.norm(place.split(",")[0])}
            ):
                if job:
                    return check(
                        code,
                        "mismatch",
                        "The vacancy ID exists but its title or location differs. Confirm the details with the employer.",
                        endpoint,
                        observed,
                    )
                continue
            return check(
                code,
                "matched",
                "Found on the registered public job board.",
                endpoint,
                observed,
            )
    except (
        httpx.HTTPError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RecursionError,
    ):
        return check(
            code, "unavailable", "Could not read the public job board.", endpoint
        )
    return check(
        code,
        "unverified",
        "No match in the listings checked. Coverage may be partial.",
        endpoint,
    )


# HTTPS registry bases from the IANA DNS bootstrap. No response-directed redirects.
RDAP = {
    "xyz": "https://rdap.centralnic.com/xyz/",
    **{tld: "https://rdap.radix.host/rdap/" for tld in ("tech", "online")},
    "in": "https://rdap.nixiregistry.in/rdap/",
    "com": "https://rdap.verisign.com/com/v1/",
    "net": "https://rdap.verisign.com/net/v1/",
    "org": "https://rdap.publicinterestregistry.org/rdap/",
    **{
        tld: "https://rdap.identitydigital.services/rdap/"
        for tld in ("ai", "info", "careers")
    },
    **{tld: "https://pubapi.registry.google/rdap/" for tld in ("dev", "app")},
}


def registration(host, live=False):
    name = domain(host) if host else ""
    if not host:
        return check("rdap", "not_applicable", "No application domain supplied.")
    suffix = name.rpartition(".")[2]
    if (not live and getenv("VERIFY_RDAP") != "1") or suffix not in RDAP:
        return check(
            "rdap",
            "unavailable",
            "RDAP is disabled or this suffix has no configured service.",
        )
    endpoint = RDAP[suffix] + "domain/" + name
    try:
        record = fetch_json(endpoint)
        if (
            record["ldhName"].casefold() != name
            or record.get("objectClassName", "domain") != "domain"
        ):
            raise ValueError("Unexpected RDAP domain")
        for event in record["events"]:
            if event["eventAction"] == "registration":
                stamp = datetime.fromisoformat(
                    event["eventDate"].replace("Z", "+00:00")
                )
                if (
                    stamp.tzinfo is None
                    or stamp > datetime.now(timezone.utc)
                    or stamp.year < 1985
                ):
                    raise ValueError("Invalid registration date")
                date = stamp.astimezone(timezone.utc).date()
                return check(
                    "rdap",
                    "read",
                    f"Registry registration date for {name}.",
                    endpoint,
                    str(date),
                )
    except (
        httpx.HTTPError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
    ):
        pass
    return check(
        "rdap", "unavailable", "No usable registration date was returned.", endpoint
    )


def parse_target(value):
    try:
        parts = urlsplit(value if "://" in value else "//" + value)
        if (
            parts.scheme not in {"", "https", "http"}
            or parts.username is not None
            or parts.port not in {None, 80, 443}
            or "\\" in value
            or not parts.hostname
        ):
            return urlsplit("")
        return parts
    except ValueError:
        return urlsplit("")


def aliases(company):
    return {name.casefold() for name in [company["name"], *company["aliases"]]}


def domain_check(company, parts, explicit, supplied):
    host = (parts.hostname or "").lower().rstrip(".")
    if not supplied:
        return check(
            "url_verification",
            "not_applicable",
            "No company or application domain supplied.",
        )
    if not company:
        return check(
            "url_verification",
            "unverified",
            "No unique reviewed company matches the submission.",
        )
    source, name = company["source_url"], company["name"]
    registered = domain(host) if host else ""
    if not registered:
        return check(
            "url_verification",
            "unverified",
            "No comparable public domain supplied.",
            source,
        )
    if registered in company["official_domains"]:
        return check(
            "url_verification", "matched", f"Official domain for {name}.", source, host
        )
    if explicit:
        return check(
            "url_verification",
            "mismatch",
            f"The claimed official domain differs from the reviewed domains for {name}.",
            source,
            host,
        )
    if host in company.get("hiring_hosts", []):
        return check(
            "url_verification",
            "matched",
            f"Reviewed recruitment host for {name}.",
            company["hiring_source"],
            host,
        )
    if board_path(company, parts):
        return check(
            "url_verification",
            "matched",
            f"Reviewed hiring provider and board for {name}.",
            company.get("board_source", source),
            host + parts.path,
        )
    return check(
        "url_verification",
        "unverified",
        "This domain has no reviewed hiring authorization for the company.",
        source,
        host,
    )


def verify(text, url, entities, live=False):
    official = field(text, "official (?:company )?(?:website|domain)")
    # A labeled application link can also come from OCR.
    application = url or field(text, "application (?:url|link)")
    links = re.findall(r"https?://[^\s<>]+", text, re.I)
    if not application and not official and len(links) == 1:
        application = links[0].rstrip(".,;!)")
    official_parts = parse_target(official)
    parts = parse_target(application or official)
    names = {n.casefold() for n in entities.get("company_names", [])}
    if names:
        companies = [c for c in REGISTRY if names <= aliases(c)]
    else:
        registered = domain(parts.hostname or "")
        companies = [
            c
            for c in REGISTRY
            if registered in c["official_domains"]
            or board_path(c, parts)
            or parts.hostname in c.get("hiring_hosts", [])
        ]
    company = companies[0] if len(companies) == 1 else None
    explicit = bool(official and parts.hostname == official_parts.hostname)
    result = domain_check(
        company, parts, explicit, bool(names or application or official)
    )
    checks = [result]
    if company:
        checks.append(
            dict(
                code="company",
                label="Employer record",
                status="matched",
                detail="The employer appears in the reviewed registry. This alone cannot confirm a job offer.",
                observed_value=company["name"],
                source_url=company["source_url"],
            )
        )
    if official and application and parts.hostname != official_parts.hostname:
        extra = domain_check(company, official_parts, True, True)
        extra.update(code="official_domain", label="Claimed official domain")
        checks.append(extra)
    checks.extend(
        [
            archived_post(company, parts, text, vacancy(company, parts, text, live)),
            registration(parts.hostname, live),
        ]
    )
    for index, email_host in enumerate(
        dict.fromkeys(
            email.rpartition("@")[2].casefold() for email in entities.get("emails", [])
        )
    ):
        if company and domain(email_host) in company["official_domains"]:
            status, detail = (
                "matched",
                f"Email domain matches a reviewed domain for {company['name']}.",
            )
        else:
            status, detail = (
                "unverified",
                "No reviewed company affiliation for this email domain.",
            )
        checks.append(
            dict(
                code=f"email_domain_{index}",
                label="Email domain",
                status=status,
                detail=detail,
                observed_value=email_host,
                source_url=company["source_url"] if company else None,
            )
        )
    checks.extend(india.registration(text, company, entities, fetch_json, check, live))
    checks.extend(india.agency(text, entities, check))
    checks.extend(recruiter_checks(company, entities))
    return checks


DATA = Path(__file__).resolve().parents[1] / "data/registry"
POSTINGS = json.loads((DATA / "postings.json").read_text())
DIRECTORY = json.loads((DATA / "recruiters.json").read_text())


def archived_post(company, parts, text, live):
    if not company or live["status"] in {"matched", "mismatch"}:
        return live
    job = field(text, r"(?:vacancy|job|requisition) (?:id|code|number)")
    city = field(text, "city|location")
    role = field(text, "role|job title|designation")
    for post in POSTINGS:
        if company["name"] != post["company"]:
            continue
        u = urlsplit(post["source"])
        exact = (u.hostname, u.path.rstrip("/"), u.query) == (
            parts.hostname,
            parts.path.rstrip("/"),
            parts.query,
        )
        if not exact and not (job and post["id"].casefold() == job.casefold()):
            continue
        description = f"{post['id']} · {post['role']} · {', '.join(post['locations'])}"
        if (
            (job and job.casefold() != post["id"].casefold())
            or (
                city
                and city.split(",")[0].lower()
                not in [x.lower() for x in post["locations"]]
            )
            or (role and role.casefold() != post["role"].casefold())
        ):
            return check(
                "vacancy",
                "unverified",
                "The supplied details differ from an archived employer listing. Confirm the role and location.",
                post["source"],
                description,
            )
        return check(
            "vacancy",
            "read",
            f"A listing was recorded on {post['reviewed']}. Current availability and sender are unconfirmed.",
            post["source"],
            description,
        )
    return live


def recruiter_checks(company, entities):
    names = entities.get("recruiter_names", [])
    emails = entities.get("emails", [])
    if not (names or emails):
        return []
    results = []
    if company:
        for address in emails:
            if address.casefold() in company.get("contacts", []):
                results.append(
                    dict(
                        code="published_contact",
                        label="Published contact",
                        status="matched",
                        detail="Published recruitment enquiry address. This does not authenticate the message.",
                        source_url=company["source_url"],
                        observed_value=address,
                    )
                )
        if len(names) == len(emails) == 1:
            for entry in DIRECTORY:
                if (
                    entry["email"].casefold() == emails[0].casefold()
                    and entry["valid_until"] >= datetime.now().date().isoformat()
                    and (
                        entry["company"] != company["name"]
                        or india.norm(entry["name"]) != india.norm(names[0])
                    )
                ):
                    return results + [
                        check(
                            "recruiter",
                            "mismatch",
                            "The listed employer or recruiter name differs for this published work address. Confirm the sender independently.",
                            entry["source"],
                        )
                    ]
        for entry in DIRECTORY:
            if (
                entry["company"] == company["name"]
                and len(names) == len(emails) == 1
                and entry["name"].casefold() == names[0].casefold()
                and entry["email"].casefold() == emails[0].casefold()
                and entry["valid_until"] >= datetime.now().date().isoformat()
                and entry["source"].startswith("https://")
                and domain(urlsplit(entry["source"]).hostname or "")
                in company["official_domains"]
            ):
                return results + [
                    check(
                        "recruiter",
                        "matched",
                        "Name and email match the reviewed employer directory. The sender could still be impersonated.",
                        entry["source"],
                        names[0],
                    )
                ]
    return results + [
        check(
            "recruiter",
            "unverified",
            "No confirmed name and email pair in the local employer directory. A displayed address can be spoofed.",
            company["source_url"] if company else None,
        )
    ]
