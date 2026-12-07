"""Render claim documents as PDFs (and degraded "scans"), with field-level ground truth
for evaluating extraction in M2.

Each claim gets a claim form, one invoice per billing provider, and a police or medical
report where the loss calls for one. Realistic mess is built in: several layouts, mixed
date formats, missing optional fields, and scan noise. Fraud leaves document traces too:
inflated claims whose invoice total is lower than the amount claimed, ring invoices with
near-identical line items, and billing-mill invoices from one template.
"""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen.canvas import Canvas

from claimsintel.domain.enums import DocumentType, LossType, ProviderType
from claimsintel.domain.schemas import Claim, ClaimDocument, Provider
from claimsintel.synth.world import Rand, World

CENT = Decimal("0.01")
DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%B %d, %Y", "%d %b %Y")

LINE_ITEMS: dict[ProviderType, tuple[tuple[str, float], ...]] = {
    ProviderType.REPAIR_SHOP: (
        ("Body labor", 0.35),
        ("Paint and materials", 0.15),
        ("Replacement parts", 0.40),
        ("Frame alignment", 0.10),
    ),
    ProviderType.TOWING: (("Tow service", 0.8), ("Storage fee", 0.2)),
    ProviderType.CLINIC: (
        ("Office visit, established patient (99213)", 0.3),
        ("Diagnostic imaging", 0.3),
        ("Therapeutic exercise (97110)", 0.4),
    ),
    ProviderType.PHARMACY: (("Prescription medication", 1.0),),
    ProviderType.ATTORNEY: (("Legal services, case preparation", 1.0),),
    ProviderType.CONTRACTOR: (
        ("Demolition and removal", 0.2),
        ("Materials", 0.4),
        ("Installation labor", 0.4),
    ),
}

MILL_ITEMS = (
    ("Comprehensive evaluation (99205)", 0.45),
    ("Manual therapy (97140) x4", 0.35),
    ("Therapeutic procedure (97530) x3", 0.20),
)

DIAGNOSES: dict[LossType, tuple[tuple[str, str], ...]] = {
    LossType.BODILY_INJURY: (
        ("S13.4XXA", "Sprain of ligaments of cervical spine"),
        ("S33.5XXA", "Sprain of ligaments of lumbar spine"),
        ("S40.012A", "Contusion of left shoulder"),
    ),
    LossType.MEDICAL_VISIT: (
        ("J20.9", "Acute bronchitis, unspecified"),
        ("I10", "Essential hypertension"),
        ("S93.401A", "Sprain of right ankle"),
        ("M54.50", "Low back pain"),
        ("Z00.00", "General adult medical examination"),
    ),
}


@dataclass
class RenderedDoc:
    claim_id: UUID
    doc_type: DocumentType
    fields: dict[str, str]
    lines: list[tuple[str, str]]  # (label, value) in display order
    title: str
    issuer: str
    layout: int
    items: list[tuple[str, Decimal]] = field(default_factory=list)


def money(x: Decimal) -> str:
    return f"${x.quantize(CENT):,.2f}"


def fmt_date(d: date, style: int) -> str:
    return d.strftime(DATE_FORMATS[style % len(DATE_FORMATS)])


def _stable(key: str) -> int:
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16)


def split_amount(
    rnd: Rand, total: Decimal, weights: tuple[tuple[str, float], ...]
) -> list[tuple[str, Decimal]]:
    chosen = [w for w in weights if rnd.chance(0.85)] or [weights[0]]
    raw = [w * float(rnd.np.uniform(0.7, 1.3)) for _, w in chosen]
    s = sum(raw)
    parts = [(total * Decimal(r / s)).quantize(CENT, ROUND_HALF_UP) for r in raw]
    parts[-1] = total - sum(parts[:-1], Decimal(0))
    return [(name, amt) for (name, _), amt in zip(chosen, parts, strict=True)]


def _name(world: World, pid: UUID) -> str:
    p = world.parties[pid]
    return f"{p.first_name} {p.last_name}"


def claim_form(world: World, rnd: Rand, claim: Claim) -> RenderedDoc:
    party = world.parties[claim.claimant_id]
    policy = world.policies[claim.policy_id]
    style = int(rnd.np.integers(0, len(DATE_FORMATS)))
    fields = {
        "claim_number": claim.claim_number,
        "policy_number": policy.policy_number,
        "claimant_name": _name(world, claim.claimant_id),
        "date_of_birth": party.date_of_birth.isoformat(),
        "phone": party.phone,
        "email": party.email,
        "claimant_address": f"{party.address.line1}, {party.address.city}, "
        f"{party.address.state} {party.address.postal_code}",
        "loss_date": claim.loss_date.isoformat(),
        "loss_type": claim.loss_type.value,
        "loss_location": f"{claim.loss_location.line1}, {claim.loss_location.city}, "
        f"{claim.loss_location.state}",
        "description": claim.description,
        "claimed_amount": str(claim.claimed_amount),
    }
    if party.bank_account:
        fields["payout_account"] = party.bank_account
    # Real forms arrive incomplete.
    for optional in ("email", "phone", "payout_account"):
        if optional in fields and rnd.chance(0.05):
            del fields[optional]
    shown = {
        "date_of_birth": fmt_date(party.date_of_birth, style),
        "loss_date": fmt_date(claim.loss_date, style),
        "loss_type": claim.loss_type.value.replace("_", " ").title(),
        "claimed_amount": money(claim.claimed_amount),
    }
    labels = {
        "claim_number": "Claim No.",
        "policy_number": "Policy Number",
        "claimant_name": "Claimant",
        "date_of_birth": "Date of Birth",
        "phone": "Phone",
        "email": "Email",
        "claimant_address": "Mailing Address",
        "loss_date": "Date of Loss",
        "loss_type": "Type of Loss",
        "loss_location": "Location of Loss",
        "description": "Description of Loss",
        "claimed_amount": "Amount Claimed",
        "payout_account": "Direct Deposit Account",
    }
    lines = [(labels[k], shown.get(k, v)) for k, v in fields.items()]
    return RenderedDoc(
        claim.id,
        DocumentType.CLAIM_FORM,
        fields,
        lines,
        "PROOF OF LOSS / CLAIM FORM",
        "Synthetic Mutual Insurance Co.",
        layout=int(rnd.np.integers(0, 3)),
    )


def invoice(
    world: World, rnd: Rand, claim: Claim, provider: Provider, total: Decimal, invoice_number: str
) -> RenderedDoc:
    truth = world.truth[claim.id]
    style = _stable(provider.tax_id) % len(DATE_FORMATS)
    layout = _stable(provider.name) % 3
    if truth.scenario == "provider_billing_mill" and provider.provider_type == ProviderType.CLINIC:
        items = split_amount(rnd, total, MILL_ITEMS)
    else:
        items = split_amount(rnd, total, LINE_ITEMS[provider.provider_type])
    inv_date = claim.loss_date + timedelta(days=int(rnd.np.integers(0, 21)))
    fields = {
        "invoice_number": invoice_number,
        "provider_name": provider.name,
        "provider_tax_id": provider.tax_id,
        "invoice_date": inv_date.isoformat(),
        "bill_to": _name(world, claim.claimant_id),
        "total": str(total),
        "payee_account": provider.bank_account,
    }
    if rnd.chance(0.7):
        fields["claim_number"] = claim.claim_number
    lines = [
        ("Invoice #", invoice_number),
        ("Date", fmt_date(inv_date, style)),
        ("Bill To", fields["bill_to"]),
        ("Tax ID", provider.tax_id),
    ]
    if "claim_number" in fields:
        lines.append(("Insurance Claim", claim.claim_number))
    lines.append(("Remit To Account", provider.bank_account))
    return RenderedDoc(
        claim.id, DocumentType.INVOICE, fields, lines, "INVOICE", provider.name, layout, items
    )


def police_report(world: World, rnd: Rand, claim: Claim) -> RenderedDoc:
    report_no = f"PR-{rnd.np.integers(10**6, 10**7)}"
    fields = {
        "report_number": report_no,
        "incident_date": claim.loss_date.isoformat(),
        "incident_location": f"{claim.loss_location.line1}, {claim.loss_location.city}",
        "reporting_party": _name(world, claim.claimant_id),
        "narrative": claim.description,
    }
    lines = [
        ("Report Number", report_no),
        ("Date of Incident", fmt_date(claim.loss_date, 0)),
        ("Location", fields["incident_location"]),
        ("Reporting Party", fields["reporting_party"]),
        ("Narrative", claim.description),
    ]
    dept = f"{claim.loss_location.city} Police Department"
    return RenderedDoc(
        claim.id, DocumentType.POLICE_REPORT, fields, lines, "INCIDENT REPORT", dept, 0
    )


def medical_report(world: World, rnd: Rand, claim: Claim, clinic: Provider | None) -> RenderedDoc:
    code, label = rnd.choice(DIAGNOSES[claim.loss_type])
    if world.truth[claim.id].scenario == "ring_staged_collision":
        code, label = DIAGNOSES[LossType.BODILY_INJURY][0]  # rings bill the same soft-tissue dx
    fields = {
        "patient_name": _name(world, claim.claimant_id),
        "visit_date": claim.loss_date.isoformat(),
        "diagnosis_code": code,
        "diagnosis": label,
        "provider_name": clinic.name if clinic else "Walk-in clinic",
    }
    lines = [
        ("Patient", fields["patient_name"]),
        ("Date of Service", fmt_date(claim.loss_date, 1)),
        ("Diagnosis", f"{code} - {label}"),
        ("Attending Provider", fields["provider_name"]),
    ]
    issuer = clinic.name if clinic else "Walk-in clinic"
    return RenderedDoc(
        claim.id, DocumentType.MEDICAL_REPORT, fields, lines, "MEDICAL REPORT", issuer, 1
    )


class InvoiceNumbers:
    """Per-provider invoice sequences. Legit providers bill many customers, so numbers
    jump; a ring's captive shop issues near-consecutive numbers to its members."""

    def __init__(self, rnd: Rand) -> None:
        self.rnd = rnd
        self.next: dict[UUID, int] = {}

    def issue(self, provider: Provider, captive: bool) -> str:
        n = self.next.get(provider.id, int(self.rnd.np.integers(1000, 90000)))
        n += 1 if captive else int(self.rnd.np.integers(5, 120))
        self.next[provider.id] = n
        prefix = provider.name.split()[0][:3].upper()
        return f"{prefix}-{n}"


def documents_for_claim(
    world: World, rnd: Rand, claim: Claim, numbers: InvoiceNumbers
) -> list[RenderedDoc]:
    docs = [claim_form(world, rnd, claim)]
    truth = world.truth[claim.id]
    providers = [world.providers[p] for p in claim.provider_ids]
    true_amount = Decimal(
        str(world.notes.get(claim.id, {}).get("true_amount", claim.claimed_amount))
    )
    if providers:
        shares = split_amount(
            rnd,
            true_amount,
            tuple((str(p.id), 1.0 if i == 0 else 0.25) for i, p in enumerate(providers)),
        )
        by_id = {UUID(k): v for k, v in shares}
        for p in providers:
            captive = truth.ring_id is not None
            docs.append(
                invoice(
                    world, rnd, claim, p, by_id.get(p.id, Decimal(0)), numbers.issue(p, captive)
                )
            )
    if claim.loss_type in {LossType.COLLISION, LossType.THEFT} and rnd.chance(0.7):
        docs.append(police_report(world, rnd, claim))
    if claim.loss_type in {LossType.BODILY_INJURY, LossType.MEDICAL_VISIT}:
        clinic = next((p for p in providers if p.provider_type == ProviderType.CLINIC), None)
        docs.append(medical_report(world, rnd, claim, clinic))
    return docs


# ---------------------------------------------------------------------------- rendering


def render_pdf(doc: RenderedDoc) -> bytes:
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=LETTER, invariant=1)
    width, height = LETTER
    left = (54, 72, 90)[doc.layout]
    font = ("Helvetica", "Times-Roman", "Courier")[doc.layout]
    y = height - 60
    c.setFont(font + ("-Bold" if font != "Times-Roman" else ""), 15)
    c.drawString(left, y, doc.issuer)
    y -= 22
    c.setFont(font, 12)
    c.drawString(left, y, doc.title)
    y -= 30
    label_w = (130, 160, 150)[doc.layout]
    for label, value in doc.lines:
        c.setFont(font, 10)
        c.drawString(left, y, f"{label}:")
        for chunk in _wrap(value, 70):
            c.drawString(left + label_w, y, chunk)
            y -= 15
        y -= 3
    if doc.items:
        y -= 10
        c.drawString(left, y, "Description")
        c.drawRightString(width - 72, y, "Amount")
        y -= 6
        c.line(left, y, width - 72, y)
        y -= 14
        for name, amount in doc.items:
            c.drawString(left, y, name)
            c.drawRightString(width - 72, y, money(amount))
            y -= 15
        c.line(left, y + 8, width - 72, y + 8)
        y -= 6
        c.drawString(left, y, "TOTAL DUE")
        c.drawRightString(width - 72, y, money(sum((a for _, a in doc.items), Decimal(0))))
    c.showPage()
    c.save()
    return buf.getvalue()


def _wrap(text: str, width: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return [*lines, cur] if cur else lines or [""]


def degrade(pdf: bytes, rnd: Rand, dpi: int = 120) -> bytes:
    """Rasterize and add scanner artifacts: skew, blur, speckle, JPEG compression."""
    page = pdfium.PdfDocument(pdf)[0]
    img = page.render(scale=dpi / 72).to_pil().convert("L")
    img = img.rotate(float(rnd.np.uniform(-2.0, 2.0)), expand=True, fillcolor=255)
    if rnd.chance(0.6):
        img = img.filter(ImageFilter.GaussianBlur(float(rnd.np.uniform(0.3, 1.0))))
    arr = np.asarray(img, dtype=np.int16)
    speckle = rnd.np.normal(0, float(rnd.np.uniform(6, 16)), arr.shape)
    img = Image.fromarray(np.clip(arr + speckle, 0, 255).astype(np.uint8))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=int(rnd.np.integers(45, 80)))
    png = io.BytesIO()
    Image.open(io.BytesIO(out.getvalue())).save(png, format="PNG", compress_level=3)
    return png.getvalue()


def select_claims(world: World, rnd: Rand, n: int) -> list[Claim]:
    """All fraud and hard-negative claims, plus a random sample of routine ones."""
    special = [c for cid, c in world.claims.items() if world.truth[cid].scenario != "legit_routine"]
    routine = [c for cid, c in world.claims.items() if world.truth[cid].scenario == "legit_routine"]
    rest = max(0, n - len(special))
    return special + rnd.sample(routine, rest)


def render_documents(
    world: World,
    out_dir: Path,
    *,
    n_claims: int = 1500,
    scan_rate: float = 0.4,
    seed: int | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> list[ClaimDocument]:
    """Render documents for a sample of claims. Writes files under ``out_dir/documents``,
    field truth to ``out_dir/truth/document_fields.jsonl``, and returns ClaimDocument
    records for loading into ``core``."""
    rnd = Rand(world.config.seed + 1 if seed is None else seed)
    numbers = InvoiceNumbers(rnd)
    doc_dir = out_dir / "documents"
    doc_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "truth").mkdir(parents=True, exist_ok=True)
    claims = sorted(select_claims(world, rnd, n_claims), key=lambda c: c.reported_at)
    records: list[ClaimDocument] = []
    with (out_dir / "truth" / "document_fields.jsonl").open("w") as truth_file:
        for i, claim in enumerate(claims):
            for doc in documents_for_claim(world, rnd, claim, numbers):
                pdf = render_pdf(doc)
                scanned = rnd.chance(scan_rate)
                data, ext = (degrade(pdf, rnd), "png") if scanned else (pdf, "pdf")
                digest = hashlib.sha256(data).hexdigest()
                path = doc_dir / claim.claim_number / f"{doc.doc_type.value}-{digest[:10]}.{ext}"
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(data)
                record = ClaimDocument(
                    claim_id=claim.id,
                    doc_type=doc.doc_type,
                    storage_uri=str(path.relative_to(out_dir)),
                    sha256=digest,
                    page_count=1,
                )
                records.append(record)
                line: dict[str, Any] = {
                    "document_id": str(record.id),
                    "claim_id": str(claim.id),
                    "doc_type": doc.doc_type.value,
                    "scanned": scanned,
                    "layout": doc.layout,
                    "fields": doc.fields,
                    "line_items": [[n, str(a)] for n, a in doc.items],
                }
                truth_file.write(json.dumps(line) + "\n")
            if progress:
                progress(i + 1, len(claims))
    return records
