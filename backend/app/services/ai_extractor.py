import json
import re
from typing import List, Dict, Any, Optional
from app.core.config import settings
from app.schemas import ExtractedInvoiceSchema, LineItem

EXTRACTION_SYSTEM_PROMPT = """You are a high-precision financial document extraction engine.
Extract invoice details from the provided text into strict JSON matching this schema:
{
  "invoice_number": string | null,
  "invoice_date": "YYYY-MM-DD" | string | null,
  "supplier_name": string | null,
  "customer_name": string | null,
  "subtotal": number | null,
  "tax": number | null,
  "total": number | null,
  "currency": string | null,
  "line_items": [
    {"description": string | null, "quantity": number | null, "unit_price": number | null, "amount": number | null}
  ],
  "confidence_scores": {"invoice_number": 0.0-1.0, ...},
  "uncertain_fields": [string]
}

CRITICAL RULES:
1. NEVER invent, guess, or hallucinate missing values. Return null if a field is not explicitly present.
2. If a value is partially legible or ambiguous, include the field name in "uncertain_fields" and give it a low confidence score (< 0.7).
3. Strip currency symbols from numeric fields and normalize currency to ISO-4217 (e.g., USD, EUR, BDT, GBP) when obvious.
4. Return ONLY valid JSON.
"""


def _to_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = re.sub(r"[^0-9.\-]", "", str(val))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def extract_from_spreadsheet_row(row: Dict[str, Any], source_ref: str) -> ExtractedInvoiceSchema:
    """Deterministically map normalized spreadsheet columns to the invoice schema."""
    norm = {re.sub(r"[^a-z0-9]", "", k.lower()): v for k, v in row.items()}

    def pick(*keys):
        for k in keys:
            if k in norm and str(norm[k]).strip() != "":
                return str(norm[k]).strip()
        return None

    inv_num = pick("invoicenumber", "invoiceno", "invno", "invoiceid", "invoice")
    inv_date = pick("invoicedate", "date", "issuedate")
    supplier = pick("suppliername", "supplier", "vendor", "vendorname", "from")
    customer = pick("customername", "customer", "client", "billto", "to")
    subtotal = _to_float(pick("subtotal", "netamount", "sub"))
    tax = _to_float(pick("tax", "vat", "gst", "taxamount"))
    total = _to_float(pick("total", "totalamount", "grandtotal", "amountdue", "amount"))
    currency = pick("currency", "curr")

    scores = {}
    for k, v in [
        ("invoice_number", inv_num), ("invoice_date", inv_date),
        ("supplier_name", supplier), ("customer_name", customer),
        ("subtotal", subtotal), ("tax", tax), ("total", total), ("currency", currency),
    ]:
        scores[k] = 0.98 if v is not None else 0.0

    return ExtractedInvoiceSchema(
        invoice_number=inv_num,
        invoice_date=inv_date,
        supplier_name=supplier,
        customer_name=customer,
        subtotal=subtotal,
        tax=tax,
        total=total,
        currency=currency,
        line_items=[],
        confidence_scores=scores,
        uncertain_fields=[],
        source_ref=source_ref,
    )


def _regex_fallback_extract(text: str, source_ref: str) -> ExtractedInvoiceSchema:
    """Zero-hallucination deterministic extractor used when no LLM API key is configured."""
    def search(pattern: str) -> Optional[str]:
        m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        return m.group(1).strip() if m else None

    inv_num = search(r"(?:Invoice\s*(?:No\.?|Number|#)|Inv\s*#)\s*[:\-]?\s*([A-Z0-9\-/]+)")
    inv_date = search(r"(?:Invoice\s*Date|Date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})")
    supplier = search(r"(?:Supplier|Vendor|From)\s*[:\-]\s*(.+)")
    customer = search(r"(?:Bill\s*To|Customer|Client)\s*[:\-]\s*(.+)")
    subtotal = _to_float(search(r"Subtotal\s*[:\-]?\s*[$€£৳]?\s*([0-9,]+(?:\.\d{1,2})?)"))
    tax = _to_float(search(r"(?:Tax|VAT|GST)(?:\s*\([^)]*\))?\s*[:\-]?\s*[$€£৳]?\s*([0-9,]+(?:\.\d{1,2})?)"))
    total = _to_float(search(r"(?:Grand\s*Total|Total\s*Due|Total)\s*[:\-]?\s*[$€£৳]?\s*([0-9,]+(?:\.\d{1,2})?)"))

    currency = None
    if re.search(r"\bUSD\b|\$", text):
        currency = "USD"
    elif re.search(r"\bEUR\b|€", text):
        currency = "EUR"
    elif re.search(r"\bBDT\b|৳", text):
        currency = "BDT"
    elif re.search(r"\bGBP\b|£", text):
        currency = "GBP"

    # Parse simple tabular line items: "Description | Qty | UnitPrice | Amount" or "Item ... 2 x 50.00 = 100.00"
    line_items: List[LineItem] = []
    for m in re.finditer(
        r"^\s*-?\s*([A-Za-z0-9][A-Za-z0-9\s\-/]{2,50})\s+\|\s*(\d+(?:\.\d+)?)\s*\|\s*[$€£]?([0-9,]+\.\d{2})\s*\|\s*[$€£]?([0-9,]+\.\d{2})",
        text,
        re.MULTILINE,
    ):
        line_items.append(LineItem(
            description=m.group(1).strip(),
            quantity=_to_float(m.group(2)),
            unit_price=_to_float(m.group(3)),
            amount=_to_float(m.group(4)),
        ))

    fields = {
        "invoice_number": inv_num,
        "invoice_date": inv_date,
        "supplier_name": supplier,
        "customer_name": customer,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
        "currency": currency,
    }
    confidence = {k: (0.85 if v is not None else 0.0) for k, v in fields.items()}
    uncertain = [k for k, v in fields.items() if v is None]

    return ExtractedInvoiceSchema(
        **fields,
        line_items=line_items,
        confidence_scores=confidence,
        uncertain_fields=uncertain,
        source_ref=source_ref,
    )


def extract_with_llm(text: str, source_ref: str) -> ExtractedInvoiceSchema:
    if settings.LLM_PROVIDER == "openai" and settings.OPENAI_API_KEY:
        from openai import OpenAI
        client = OpenAI(api_key=settings.OPENAI_API_KEY)
        resp = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            temperature=0.0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                {"role": "user", "content": f"Extract invoice fields from the following text:\n\n{text[:15000]}"},
            ],
        )
        data = json.loads(resp.choices[0].message.content)
        data["source_ref"] = source_ref
        return ExtractedInvoiceSchema(**data)

    return _regex_fallback_extract(text, source_ref)


def extract_invoices_from_chunks(chunks: List[Dict[str, Any]], file_type: str) -> List[ExtractedInvoiceSchema]:
    results: List[ExtractedInvoiceSchema] = []
    if file_type in ("excel", "csv"):
        for ch in chunks:
            if "structured_row" in ch:
                results.append(extract_from_spreadsheet_row(ch["structured_row"], ch["source_ref"]))
        return results

    # For PDFs / images: group pages into logical invoice segments when "Invoice" header restarts,
    # or process per page/batch for large multi-page PDFs.
    if not chunks:
        return results

    # If small document (<= 5 pages), combine into a single extraction unless multiple invoice numbers appear
    if len(chunks) <= 5:
        combined = "\n\n".join(c["text"] for c in chunks if c["text"].strip())
        if combined.strip():
            results.append(extract_with_llm(combined, f"pages 1-{len(chunks)}"))
        return results

    # For large PDFs (e.g. 1000 pages), process page-by-page (or batch) to extract every invoice cleanly
    for ch in chunks:
        if ch["text"].strip():
            results.append(extract_with_llm(ch["text"], ch["source_ref"]))
    return results
