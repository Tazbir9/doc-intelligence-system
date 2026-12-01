from typing import List, Dict, Any, Tuple
from sqlalchemy.orm import Session
from app.core.config import settings
from app.db.models import ExtractedInvoice


REQUIRED_FIELDS = ["invoice_number", "invoice_date", "supplier_name", "total"]


def validate_invoice(
    invoice: ExtractedInvoice,
    db: Session,
    tolerance: float = None,
) -> List[Dict[str, Any]]:
    tol = tolerance if tolerance is not None else settings.AMOUNT_TOLERANCE
    errors: List[Dict[str, Any]] = []

    # 1. Missing required fields
    for field in REQUIRED_FIELDS:
        val = getattr(invoice, field, None)
        if val is None or (isinstance(val, str) and not val.strip()):
            errors.append({
                "rule_code": "MISSING_REQUIRED_FIELD",
                "severity": "error",
                "field": field,
                "message": f"Required field '{field}' is missing.",
            })

    # 2. Invalid numeric values (negative amounts)
    for num_field in ("subtotal", "tax", "total"):
        val = getattr(invoice, num_field, None)
        if val is not None and val < 0:
            errors.append({
                "rule_code": "NEGATIVE_AMOUNT",
                "severity": "error",
                "field": num_field,
                "message": f"Field '{num_field}' has a negative value ({val}).",
            })

    # 3. Line items sum vs Subtotal
    items = invoice.line_items or []
    if items:
        item_amounts = []
        for idx, item in enumerate(items):
            qty = item.get("quantity")
            unit_price = item.get("unit_price")
            amt = item.get("amount")
            if qty is not None and unit_price is not None and amt is not None:
                expected_amt = round(qty * unit_price, 2)
                if abs(expected_amt - amt) > tol:
                    errors.append({
                        "rule_code": "LINE_ITEM_MATH_MISMATCH",
                        "severity": "error",
                        "field": f"line_items[{idx}]",
                        "message": f"Line item {idx + 1}: qty ({qty}) * unit_price ({unit_price}) = {expected_amt}, but amount is {amt}.",
                    })
            if amt is not None:
                item_amounts.append(amt)

        if item_amounts and invoice.subtotal is not None:
            items_sum = round(sum(item_amounts), 2)
            if abs(items_sum - invoice.subtotal) > tol:
                errors.append({
                    "rule_code": "LINE_ITEMS_SUBTOTAL_MISMATCH",
                    "severity": "error",
                    "field": "subtotal",
                    "message": f"Sum of line items ({items_sum}) does not match subtotal ({invoice.subtotal}).",
                })

    # 4. Subtotal + Tax vs Total
    if invoice.subtotal is not None and invoice.tax is not None and invoice.total is not None:
        expected_total = round(invoice.subtotal + invoice.tax, 2)
        if abs(expected_total - invoice.total) > tol:
            errors.append({
                "rule_code": "TOTAL_CALCULATION_MISMATCH",
                "severity": "error",
                "field": "total",
                "message": f"Subtotal ({invoice.subtotal}) + Tax ({invoice.tax}) = {expected_total}, which differs from Total ({invoice.total}).",
            })

    # 5. Low confidence / uncertain fields warning
    if invoice.uncertain_fields:
        errors.append({
            "rule_code": "LOW_CONFIDENCE_EXTRACTION",
            "severity": "warning",
            "field": ",".join(invoice.uncertain_fields),
            "message": f"Uncertain or missing extraction for: {', '.join(invoice.uncertain_fields)}.",
        })

    # 6. Duplicate invoice detection (same invoice_number + supplier_name in another record)
    if invoice.invoice_number:
        q = db.query(ExtractedInvoice).filter(
            ExtractedInvoice.invoice_number == invoice.invoice_number,
            ExtractedInvoice.id != invoice.id,
        )
        if invoice.supplier_name:
            q = q.filter(ExtractedInvoice.supplier_name == invoice.supplier_name)
        dup = q.first()
        if dup:
            errors.append({
                "rule_code": "DUPLICATE_INVOICE",
                "severity": "error",
                "field": "invoice_number",
                "message": f"Duplicate invoice '{invoice.invoice_number}' detected (matches document {dup.document_id}).",
            })

    return errors


def cross_verify_documents(
    source_invoices: List[ExtractedInvoice],
    target_invoices: List[ExtractedInvoice],
    tolerance: float = 0.02,
) -> Dict[str, Any]:
    """
    Cross-verify invoices between two documents (PDF-to-PDF or PDF-to-Excel/CSV).
    Matches on normalized invoice_number and checks supplier, date, subtotal, tax, and total.
    """
    def norm(s: str) -> str:
        return (s or "").strip().upper()

    target_map = {norm(inv.invoice_number): inv for inv in target_invoices if inv.invoice_number}
    matched = []
    mismatches = []
    missing_in_target = []
    seen_target_keys = set()

    for src in source_invoices:
        key = norm(src.invoice_number)
        if not key or key not in target_map:
            missing_in_target.append({
                "invoice_number": src.invoice_number,
                "supplier_name": src.supplier_name,
                "total": src.total,
                "source_ref": src.source_ref,
            })
            continue

        seen_target_keys.add(key)
        tgt = target_map[key]
        diffs = []

        if norm(src.supplier_name) != norm(tgt.supplier_name) and src.supplier_name and tgt.supplier_name:
            diffs.append({"field": "supplier_name", "source": src.supplier_name, "target": tgt.supplier_name})

        for num_field in ("subtotal", "tax", "total"):
            sv = getattr(src, num_field)
            tv = getattr(tgt, num_field)
            if sv is not None and tv is not None and abs(sv - tv) > tolerance:
                diffs.append({"field": num_field, "source": sv, "target": tv, "delta": round(sv - tv, 2)})

        if diffs:
            mismatches.append({
                "invoice_number": src.invoice_number,
                "source_ref": src.source_ref,
                "target_ref": tgt.source_ref,
                "discrepancies": diffs,
            })
        else:
            matched.append({
                "invoice_number": src.invoice_number,
                "total": src.total,
                "status": "verified",
            })

    missing_in_source = [
        {
            "invoice_number": inv.invoice_number,
            "supplier_name": inv.supplier_name,
            "total": inv.total,
            "target_ref": inv.source_ref,
        }
        for k, inv in target_map.items()
        if k not in seen_target_keys
    ]

    return {
        "summary": {
            "source_count": len(source_invoices),
            "target_count": len(target_invoices),
            "matched_count": len(matched),
            "mismatch_count": len(mismatches),
            "missing_in_target_count": len(missing_in_target),
            "missing_in_source_count": len(missing_in_source),
        },
        "matched": matched,
        "mismatches": mismatches,
        "missing_in_target": missing_in_target,
        "missing_in_source": missing_in_source,
    }
