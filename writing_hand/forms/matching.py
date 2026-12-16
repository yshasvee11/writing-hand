"""Conservative, local label and transaction matching. Never infer an approval."""

import re
from collections import defaultdict

ALIASES = {
    "name": [
        "student name",
        "student's name",
        "name of student",
        "applicant name",
        "full name",
        "your name",
        "name",
    ],
    "roll": [
        "roll number",
        "roll no",
        "roll #",
        "student id",
        "enrollment number",
        "enrolment no",
        "registration no",
        "roll",
    ],
    "semester": ["year/sem", "year/semester", "semester", "sem"],
    "branch": [
        "programme/branch",
        "program/branch",
        "programme",
        "program",
        "branch",
        "course",
        "department",
    ],
    "gender": ["gender", "sex"],
    "room": [
        "hostel/room no",
        "hostel and room",
        "room no",
        "room number",
        "hostel room",
    ],
    "phone": [
        "mobile number",
        "mobile no",
        "phone number",
        "contact number",
        "contact no",
        "phone",
        "mobile",
        "telephone",
    ],
    "email": ["email address", "email id", "e-mail", "email"],
    "address": ["postal address", "residential address", "address"],
    "dob": ["date of birth", "dob"],
    "city": ["city", "town"],
    "state": ["state", "province"],
    "pin": ["postal code", "zip code", "pin code", "pincode"],
    "method": ["payment method", "payment mode", "mode of payment", "method", "mode"],
    "amount": [
        "amount paid",
        "paid amount",
        "transaction amount",
        "amount",
        "total paid",
        "total amount",
    ],
    "transaction": [
        "utr/transaction no",
        "utr no",
        "utr number",
        "transaction id",
        "txn id",
        "transaction number",
        "transaction no",
        "upi ref no",
        "reference no",
        "reference number",
        "utr",
        "transaction",
        "txn",
    ],
    "date": ["payment date", "transaction date", "date of payment", "paid on", "date"],
}
METHODS = [
    "UPI",
    "NEFT",
    "RTGS",
    "IMPS",
    "Debit card",
    "Credit card",
    "CANARA online payment",
    "Net banking",
    "Cash",
    "Cheque",
]
PROTECTED = re.compile(
    r"signatur|signedby|signhere|^sign$|declar|certif(?:y|ication)|consent|iagree|attest|authori[sz]|undertaking|scholarship|eligib|officialuse|officeuse|thumbimpression|guardianapproval",
    re.IGNORECASE,
)


def norm(value):
    return re.sub("[^a-z0-9]", "", value.lower())


LOOKUP = {
    norm(alias): key for key, aliases in ALIASES.items() for alias in [key, *aliases]
}


def canonical(label):
    raw = norm(re.sub(r"^\s*(?:\d+[.)]|[a-z]\))\s*", "", label, flags=re.IGNORECASE))
    if raw.startswith("amountpaid"):
        return "amount"
    if raw.startswith("utrtransaction"):
        return "transaction"
    return LOOKUP.get(raw, raw)


def protected(label):
    return bool(PROTECTED.search(norm(label)))


def category(text):
    found = [s for s in ("tuition", "hostel", "mess") if s in norm(text)]
    return found[0] if len(found) == 1 else ""


def payment_method(text):
    return [
        name
        for name in METHODS
        if re.search(
            r"(?<![A-Za-z])" + re.escape(name) + r"(?![A-Za-z])", text, re.IGNORECASE
        )
    ]


def clean(value):
    return value.strip(" \t,;:").strip().rstrip(".")


def personal(text, labels):
    """Accept natural clauses and labelled values. Preserve spelling and leading zeroes."""
    names = {a: k for k, aliases in ALIASES.items() for a in aliases}
    for label in labels:
        if label and not protected(label):
            names[label] = canonical(label)
    pattern = "|".join(re.escape(k) for k in sorted(names, key=len, reverse=True) if k)
    regex = re.compile(
        r"(?:^|[,;\n]|\s+and\s+|(?<=\.)\s+|\s+(?=my\s))\s*(?:my\s+)?("
        + pattern
        + r")\s*(?:is\b|=|:|#|\s+-\s+)\s*",
        re.IGNORECASE,
    )
    matches = list(regex.finditer(text))
    for i, m in enumerate(matches):
        val = clean(
            text[
                m.end() : matches[i + 1].start() if i + 1 < len(matches) else None
            ].split("\n")[0]
        )
        if val and len(val) <= 180:
            yield canonical(m[1]), val
    m = re.match(
        r"(?i)\s*(?:i am|i'm)\s+([^,\n;]{2,60}?)(?:,|;|\n|\.| and my |$)", text
    )
    if m:
        yield "name", m[1]
    # Label/value pairs separated by OCR whitespace or a line break.
    for line in text.splitlines():
        for alias in sorted(names, key=len, reverse=True):
            m = re.match(
                r"^" + re.escape(alias) + r"\s+([^,;:]{1,120})$",
                line.strip(),
                re.IGNORECASE,
            )
            if (
                m
                and not re.match(r"(?i)(?:is|number|no|id)\b", m[1])
                and not protected(alias)
            ):
                yield canonical(alias), clean(m[1])
                break
    for val in re.findall(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", text):
        yield "email", val
    for line in text.splitlines():
        m = re.match(r"^([\w /.'-]{2,45})\s*[:=]\s*([^,;]{1,180})$", line)
        if (
            m
            and not protected(m[1])
            and not re.search(r"\band my\b", m[2], re.IGNORECASE)
        ):
            yield canonical(m[1]), clean(m[2])


AMOUNT = r"(?:(?:₹|INR|Rs\.?)\s*)?([0-9][\d,]*(?:\.\d{1,2})?)"
DATE = r"\b(\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}|\d{1,2}[\s/.-]+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s/.,-]+\d{2,4})\b"
TXN = r"(?:UPI\s*)?(?:UTR|txn|transaction|reference|ref)(?:\s*(?:ID|no\.?|number|#))?\s*[:#=-]?\s*([A-Za-z0-9][A-Za-z0-9/-]{3,49})"


def transactions(text, source):
    # Keep separate receipts separate, even when the amount happens to be identical.
    blocks = re.split(
        r"(?im)(?:\n|;)\s*(?=(?:tuition|hostel|mess)(?:\s*fee)?\s*(?:[:=-]|paid|\d|₹|rs|inr))",
        text,
    )
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        kind = category(block)
        labels = list(
            re.finditer(
                r"(?i)(?:amount\s*paid|paid\s*amount|transaction\s*amount|amount|paid|total|tuition(?:\s*fee)?|mess(?:\s*fee)?|hostel(?:\s*fee)?)\s*(?:of|is)?\s*[:=-]?\s*"
                + AMOUNT,
                block,
            )
        )
        amounts = {m[1].rstrip(",") for m in labels}
        if not amounts:
            amounts = set(
                re.findall(r"(?i)(?:₹|INR|Rs\.?)\s*([0-9][\d,]*(?:\.\d{1,2})?)", block)
            )
        txns = {
            s
            for s in re.findall(TXN, block, re.IGNORECASE)
            if s.lower()
            not in {
                "date",
                "paid",
                "amount",
                "details",
                "successful",
                "success",
                "completed",
                "status",
                "receipt",
                "number",
                "reference",
                "mode",
                "failed",
            }
        }
        dates = set(re.findall(DATE, block, re.IGNORECASE))
        modes = payment_method(block)
        if not (amounts or txns) or not (kind or txns or modes):
            continue
        issues = []
        record = {
            "category": kind,
            "source": source,
            "method": modes[0] if len(modes) == 1 else "",
        }
        for key, values in [
            ("amount", amounts),
            ("transaction", txns),
            ("date", dates),
        ]:
            record[key] = next(iter(values)) if len(values) == 1 else ""
            if len(values) > 1:
                issues.append("multiple " + key + " values")
        if re.search(
            r"(?i)\b(failed|pending|reversed|refunded|cancelled|unsuccessful)\b", block
        ):
            issues.append("check payment status")
        record["warning"] = ", ".join(issues)
        yield record


def match(fields, notes, documents, payments=None):
    evidence = defaultdict(list)
    labels = [f["label"] for f in fields if f.get("kind") == "text"]
    warnings = []
    receipts = []
    for source, text in [("Your details", notes), *documents]:
        for key, value in personal(text, labels):
            if key:
                evidence[key].append((value, source))
        if payments is None:
            receipts.extend(transactions(text, source))
    if payments is not None:
        receipts = payments
    available = {canonical(f["label"]) for f in fields if not f.get("category")} | {
        "method"
    }
    choices = {}
    for key, items in evidence.items():
        if key not in available:
            continue
        if len({v for v, _ in items}) == 1:
            choices[key] = items[0]
        else:
            warnings.append(
                "Conflicting values for "
                + key
                + ". Enter the correct value in the field."
            )
    used = set()
    assignments = {}
    modes = set()
    for payment in receipts:
        if payment.get("warning"):
            warnings.append(
                payment["source"]
                + " — "
                + payment["warning"]
                + ". Check the receipt before applying."
            )
            continue
        txn = norm(payment.get("transaction", ""))
        if txn and txn in used:
            warnings.append(
                "Duplicate transaction skipped. Verify " + payment["source"] + "."
            )
            continue
        if txn:
            used.add(txn)
        kind = payment.get("category", "")
        if not kind:
            warnings.append("Choose a fee type for " + payment["source"] + ".")
            continue
        row = next(
            (
                f["row"]
                for f in fields
                if f.get("category") == kind
                and f.get("row")
                and not f.get("occupied")
                and f["row"] not in assignments
            ),
            None,
        )
        if not row:
            warnings.append("No free " + kind + " row for " + payment["source"] + ".")
            continue
        assignments[row] = payment
        if payment.get("method"):
            modes.add(norm(payment["method"]))
    if "method" in choices:
        modes.add(norm(choices["method"][0]))
    if len(modes) > 1:
        warnings.append(
            "Multiple payment methods found. Select the appropriate marks manually."
        )
    proposals = []
    for f in fields:
        key = canonical(f["label"])
        value, source = "", ""
        if f.get("occupied") or f.get("protected") or protected(f["label"]):
            continue
        if f.get("row") and f.get("category"):
            receipt = assignments.get(f["row"], {})
            value, source = receipt.get(key, ""), receipt.get("source", "")
        elif f.get("kind") == "tick":
            if modes == {norm(f["label"])}:
                value, source = "yes", "Payment method"
            elif key in choices and norm(choices[key][0]) in (
                "yes",
                "true",
                "checked",
                "x",
            ):
                value, source = "yes", choices[key][1]
        elif key in choices:
            value, source = choices[key]
        if value:
            proposals.append({"id": f["id"], "value": value, "source": source})
    return {"payments": receipts, "proposals": proposals, "warnings": warnings}
