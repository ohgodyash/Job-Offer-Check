"""Read-only public registry snapshots. An identifier alone never authenticates a sender."""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from os import getenv

import httpx

ROOT = Path(__file__).resolve().parents[1] / "data/registry"
COMPANIES = json.loads((ROOT / "cin.json").read_text())
AGENTS = json.loads((ROOT / "agents.json").read_text())
CIN = {key: (name, p) for key, name, p in COMPANIES["records"]}
RA = {key: (agency, token, p) for key, agency, token, p in AGENTS["records"]}
BY_NAME: dict[str, set[str]] = defaultdict(set)
BY_AGENCY: dict[str, set[str]] = defaultdict(set)
CIN_PATTERN = r"[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}"


def norm(name):
    return " ".join(name.casefold().strip(" .").split())


def legal(name):
    return re.sub(r"\bltd$", "limited", norm(name))


for key, (name, _) in CIN.items():
    BY_NAME[legal(name)].add(key)
for key, (name, _, _) in RA.items():
    BY_AGENCY[legal(name)].add(key)


def registration(text, company, entities, fetch, check, live=False):
    names = {legal(n) for n in entities.get("company_names", [])}
    claims = set(
        re.findall(
            r"(?im)^\s*(?:cin|corporate (?:identity|identification) number)\s*[:=]\s*([^\s;,]+)",
            text.upper(),
        )
    )
    claims.update(re.findall(r"\b" + CIN_PATTERN + r"\b", text.upper()))
    ids = set().union(*(BY_NAME.get(n, set()) for n in names))
    if company and company.get("cin"):
        ids.add(company["cin"])
    if not (claims or names or ids):
        return

    def record(status, detail, source=None, value=None):
        return check("company_registration", status, detail, source, value)

    if len(claims) > 1 or len(ids) > 1 or (len(names) > 1 and not company):
        yield record(
            "unverified", "Multiple companies or CINs supplied. Check each separately."
        )
        return
    cin = next(iter(claims or ids), None)
    if not cin or cin not in CIN:
        yield record(
            "unverified",
            "No unique match in the limited Indian company snapshot. Confirm the legal name and CIN with MCA.",
            "https://www.mca.gov.in/content/mca/global/en/mca/master-data/MDS.html",
        )
        return
    name, page = CIN[cin]
    source = COMPANIES["source"] + "#page=" + str(page)
    if (names or ids) and cin not in ids:
        yield record(
            "mismatch" if ids else "unverified",
            "The supplied name and CIN could not be matched together. The CIN is listed under "
            + name
            + ".",
            source,
            cin,
        )
        return
    yield record(
        "matched" if names else "read",
        f"NFRA provisional list from MCA data as of {COMPANIES['as_of']}. This confirms a historical record only.",
        source,
        f"{name} · {cin}",
    )
    if not live and getenv("VERIFY_COMPANIES") != "1":
        return
    endpoint = (
        "https://api.gleif.org/api/v1/lei-records?filter%5Bentity.registeredAs%5D="
        + cin
    )
    status, detail = "unavailable", "Could not retrieve the legal entity record."
    try:
        response = fetch(endpoint)
        records = response["data"]
        status, detail = (
            "unverified",
            "No unique active LEI confirmed for this CIN. Many companies have no LEI.",
        )
        if len(records) == 1 and response["meta"]["pagination"]["total"] == 1:
            item = records[0]["attributes"]
            entity = item["entity"]
            if (
                entity["registeredAt"]["id"] == "RA000394"
                and entity["registeredAs"] == cin
                and entity["jurisdiction"] == "IN"
                and legal(entity["legalName"]["name"]) == legal(name)
                and entity["status"] == "ACTIVE"
                and item["registration"]["status"] == "ISSUED"
            ):
                status, detail = (
                    "matched",
                    "GLEIF reports an active entity and issued LEI matching the legal name and CIN. This is not a live MCA status certificate.",
                )
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        httpx.HTTPError,
        RecursionError,
    ):
        pass
    yield check("lei", status, detail, endpoint, cin)


def agency(text, entities, check):
    agencies = {
        legal(a)
        for a in re.findall(
            r"(?im)^\s*(?:recruiting |recruitment )?agency\s*[:=]\s*([^\n;]+)", text
        )
    }
    ids = set(re.findall(r"\bRA[0-9]{3,10}\b", text.upper()))
    if not agencies and not ids:
        return []
    if not ids:
        ids = set().union(*(BY_AGENCY.get(a, set()) for a in agencies))
    if len(ids) != 1 or not ids.issubset(RA) or len(agencies) > 1:
        return [
            check(
                "agency",
                "unverified",
                "No unique recruiting agency record in this historical directory.",
            )
        ]
    ident = next(iter(ids))
    name, token, page = RA[ident]
    source = AGENTS["source"] + "#page=" + str(page)
    if agencies and legal(name) not in agencies:
        return [
            check(
                "agency",
                "mismatch",
                "The agency name differs from the name listed under this RA ID.",
                source,
                name,
            )
        ]
    checks = [
        check(
            "agency",
            "read",
            f"Indian overseas recruiting agent listed on {AGENTS['as_of']}. Confirm current authorization on eMigrate.",
            source,
            f"{ident} · {name}",
        )
    ]
    names, emails = entities.get("recruiter_names", []), entities.get("emails", [])
    if len(names) == len(emails) == 1:
        pair = "|".join(
            [ident, " ".join(names[0].casefold().split()), emails[0].casefold()]
        )
        if hashlib.sha256(pair.encode()).hexdigest() == token:
            checks.append(
                check(
                    "signatory",
                    "read",
                    "The name and agency email match the 2022 authorized signatory record. Current affiliation and sender identity remain unverified.",
                    source,
                    ident,
                )
            )
    return checks
