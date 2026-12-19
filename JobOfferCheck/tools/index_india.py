"""Build local, exact-match indices from the two public government PDFs."""

import hashlib
import json
from pathlib import Path
import re
import sys
from collections import Counter

import pypdf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/registry"
SOURCES = [
    "https://cdnbbsr.s3waas.gov.in/s3e2ad76f2326fbc6b56a45a56c59fafdb/uploads/2026/05/202605082039076900.pdf",
    "https://www.hcikl.gov.in/pdf/download_1_pdf.pdf",
]


def index_pdfs(folder):
    for i, (src, filename, as_of) in enumerate(
        zip(SOURCES, ["mst", "hci"], ["2025-03-31", "2022-08-29"], strict=True)
    ):
        pdf = folder / (filename + ".pdf")
        doc = pypdf.PdfReader(pdf)
        rows = []
        for page_num, page in enumerate(doc.pages, 1):
            text = page.extract_text()
            if i == 0:
                if "3). Provisional" in text:
                    break
                for m in re.finditer(
                    r"(?m)^\d+\s+([^\n]+(?:\n(?!\d+ )[^\n]+){0,2}?)\s+([LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6})\s*$",
                    text,
                ):
                    name = " ".join(m[1].split())
                    if 3 < len(name) < 125 and not re.search(
                        r"[LU]\d{5}|^\d+\s+\d+ ", name
                    ):
                        rows.append([m[2], name, page_num])
            else:
                for item in re.split(r"(?m)^\d+ (?=RA\d+\b)", text)[1:]:
                    m = re.match(
                        r"(RA\d+)\s+(.+?)\s*;\s*AUTH-\s*SIGN:\s*(.+?)\n(?:ANDHRA|ARUNACHAL|ASSAM|BIHAR|CHANDIGARH|CHHATTISGARH|DELHI|GOA|GUJARAT|HARYANA|HIMACHAL|JAMMU|JHARKHAND|KARNATAKA|KERALA|MADHYA|MAHARASHTRA|MANIPUR|MEGHALAYA|MIZORAM|NAGALAND|ODISHA|ORISSA|PUDUCHERRY|PUNJAB|RAJASTHAN|SIKKIM|TAMIL|TELANGANA|TRIPURA|UTTAR|UTTARAKHAND|WEST)\b",
                        item,
                        re.S,
                    )
                    emails = re.findall(
                        r";\s*([\w.+-]+@[\w.-]+\.[a-zA-Z]{2,})\s*;", item
                    )
                    if not m or len(emails) != 1 or "Active" not in item:
                        continue
                    agency, name = (" ".join(s.split()) for s in m.groups()[1:])
                    if len(agency) > 95 or not re.fullmatch(
                        r"[A-Za-z. '-]{3,65}", name
                    ):
                        continue
                    # Do not redistribute signatories' names, email addresses or phone numbers.
                    key = "|".join([m[1], name.casefold(), emails[0].casefold()])
                    rows.append(
                        [
                            m[1],
                            agency,
                            hashlib.sha256(key.encode()).hexdigest(),
                            page_num,
                        ]
                    )
        counts = Counter(row[0] for row in rows)
        rows = [r for r in rows if counts[r[0]] == 1]
        print(filename, len(rows), rows[:1])
        assert len(rows) > (6800 if not i else 800)
        (OUT / ("agents.json" if i else "cin.json")).write_text(
            json.dumps(
                dict(
                    source=src,
                    as_of=as_of,
                    sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
                    records=rows,
                ),
                ensure_ascii=False,
            )
            + "\n"
        )


if __name__ == "__main__":
    index_pdfs(Path(sys.argv[1]))
