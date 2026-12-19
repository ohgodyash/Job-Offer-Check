"""Device-scoped comparison of opted-in reports. Never search other owners."""

from datetime import date
from hashlib import sha256
import hmac
from io import BytesIO
import re
import unicodedata

from PIL import Image, ImageOps
from backend.context import canonical
from backend.verification import domain, REGISTRY
from ml.evidence import DISPOSABLE

SHARED = {
    "gmail.com",
    "google.com",
    "yahoo.com",
    "hotmail.com",
    "outlook.com",
    "live.com",
    "icloud.com",
    "proton.me",
    "microsoft.com",
    "linkedin.com",
    "greenhouse.io",
    "lever.co",
    "smartrecruiters.com",
    "whatsapp.com",
    "wa.me",
    "forms.gle",
    "t.me",
    "bit.ly",
    "indeed.com",
    "naukri.com",
    "myworkdayjobs.com",
    "workday.com",
    "facebook.com",
    "youtu.be",
    "instagram.com",
    "youtube.com",
} | {d for row in REGISTRY for d in row["official_domains"]}


def infrastructure(entities, checks):
    for email in entities.get("emails", []):
        host = email.rpartition("@")[2].lower()
        if host in DISPOSABLE or domain(host) in DISPOSABLE:
            yield (
                "disposable_email",
                host,
                "The contact uses a disposable email service. Verify the sender through the employer.",
            )
            break
    for c in checks:
        if (
            c.code == "rdap"
            and c.status == "read"
            and 0 <= (date.today() - date.fromisoformat(c.observed_value)).days < 90
        ):
            yield (
                "recent_domain",
                c.observed_value,
                "This domain was registered less than 90 days ago. Age alone cannot establish fraud.",
            )


def signature(token, text, image, entities):
    key = token.encode()

    def tag(field, value):
        return hmac.new(key, (field + "\0" + value).encode(), sha256).hexdigest()[:32]

    data: dict = {}
    words = re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())
    if len(words) >= 6:
        data["ad"] = tag("ad", " ".join(words))
        if len(words) >= 16:
            grams = {
                tag("gram", " ".join(words[i : i + 3])) for i in range(len(words) - 2)
            }
            data["grams"] = sorted(grams)[:80]
    if image:
        data["file"] = hmac.new(key, image, sha256).hexdigest()
        with Image.open(BytesIO(image)) as im:
            gray = (
                ImageOps.exif_transpose(im)
                .convert("L")
                .resize((17, 16), Image.Resampling.LANCZOS)
            )
            pixels = list(gray.getdata())
            bits = "".join(
                "1" if pixels[i] > pixels[i + 1] + 2 else "0"
                for i in range(271)
                if i % 17 != 16
            )
            if 20 <= bits.count("1") <= 236:
                mask = hmac.new(key, b"perceptual-v1", sha256).hexdigest()
                data["visual"] = hex(int(bits, 2) ^ int(mask, 16))
                data["aspect"] = round(im.width / im.height, 3)
    names = {canonical("company_names", v) for v in entities.get("company_names", [])}
    if len(names) == 1:
        data["company"] = tag("company", names.pop())
        for field in ["emails", "phone_numbers", "domains"]:
            values = {canonical(field, x) for x in entities.get(field, [])}
            if field == "domains":
                values = {d for x in values if (d := domain(x)) and d not in SHARED}
            data[field] = sorted(tag(field, v) for v in values)
    return data


def compare(current, history):
    flags = set()
    for old in history:
        if current.get("ad") and current["ad"] == old.get("ad"):
            flags.add("same_ad")
        elif current.get("grams") and old.get("grams"):
            a, b = set(current["grams"]), set(old["grams"])
            if len(a & b) >= 9 and len(a & b) / len(a | b) >= 0.67:
                flags.add("similar_ad")
        if current.get("file") and current["file"] == old.get("file"):
            flags.add("same_image")
        elif (
            current.get("visual")
            and old.get("visual")
            and abs(current["aspect"] - old["aspect"]) <= 0.02
        ):
            if (int(current["visual"], 16) ^ int(old["visual"], 16)).bit_count() <= 8:
                flags.add("similar_image")
        if (
            old.get("company")
            and current.get("company")
            and old["company"] != current["company"]
        ):
            for field in ("emails", "phone_numbers", "domains"):
                if set(current[field]).intersection(old[field]):
                    flags.add(field)
    return flags
