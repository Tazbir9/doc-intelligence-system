import time
from app.db.session import SessionLocal
from app.db.models import Document, ExtractedInvoice, ValidationError, ProcessingHistory
from app.services.document_processor import process_document
from app.services.ai_extractor import extract_invoices_from_chunks
from app.services.validator import validate_invoice
from app.services.search_service import compute_embedding


def _log_event(db, document_id: str, event: str, details: str = ""):
    db.add(ProcessingHistory(document_id=document_id, event=event, details=details))
    db.commit()


def run_document_pipeline(document_id: str):
    db = SessionLocal()
    start = time.perf_counter()
    try:
        doc = db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            return

        # Clear previous extracted data on reprocess
        db.query(ExtractedInvoice).filter(ExtractedInvoice.document_id == document_id).delete()
        db.query(ValidationError).filter(ValidationError.document_id == document_id).delete()

        doc.status = "processing"
        doc.progress_pct = 5
        doc.error_message = None
        db.commit()
        _log_event(db, document_id, "STARTED", f"Processing {doc.filename}")

        def on_progress(pct: int):
            doc.progress_pct = pct
            db.commit()

        # Task 1: Document Ingestion / OCR / Spreadsheet Parsing
        processed = process_document(doc.file_path, doc.filename, progress_callback=on_progress)
        doc.page_count = processed.page_count
        doc.raw_text = processed.raw_text
        doc.progress_pct = 65
        db.commit()
        _log_event(db, document_id, "PARSED", f"Parsed {processed.page_count} page(s)/sheet(s), {len(processed.chunks)} chunk(s).")

        # Task 2: AI Information Extraction
        extracted_list = extract_invoices_from_chunks(processed.chunks, processed.file_type)
        doc.progress_pct = 85
        db.commit()

        any_errors = False
        for ext in extracted_list:
            inv = ExtractedInvoice(
                document_id=doc.id,
                source_ref=ext.source_ref,
                invoice_number=ext.invoice_number,
                invoice_date=ext.invoice_date,
                supplier_name=ext.supplier_name,
                customer_name=ext.customer_name,
                subtotal=ext.subtotal,
                tax=ext.tax,
                total=ext.total,
                currency=ext.currency,
                line_items=[li.model_dump() for li in ext.line_items],
                confidence_scores=ext.confidence_scores,
                uncertain_fields=ext.uncertain_fields,
            )
            db.add(inv)
            db.flush()

            # Task 3: Validation
            errs = validate_invoice(inv, db)
            for err in errs:
                if err["severity"] == "error":
                    any_errors = True
                db.add(ValidationError(
                    document_id=doc.id,
                    invoice_id=inv.id,
                    rule_code=err["rule_code"],
                    severity=err["severity"],
                    field=err["field"],
                    message=err["message"],
                ))

        # Task 5: Semantic Embedding
        doc.embedding_json = compute_embedding(f"{doc.filename} {doc.raw_text or ''}")
        doc.needs_review = any_errors or len(processed.warnings) > 0
        doc.status = "needs_review" if doc.needs_review else "completed"
        doc.progress_pct = 100
        doc.processing_time_ms = int((time.perf_counter() - start) * 1000)
        db.commit()
        _log_event(db, document_id, "COMPLETED", f"Extracted {len(extracted_list)} invoice(s) in {doc.processing_time_ms}ms.")

    except Exception as exc:
        db.rollback()
        doc = db.query(Document).filter(Document.id == document_id).first()
        if doc:
            doc.status = "failed"
            doc.needs_review = True
            doc.error_message = str(exc)
            doc.processing_time_ms = int((time.perf_counter() - start) * 1000)
            db.commit()
            _log_event(db, document_id, "FAILED", str(exc))
    finally:
        db.close()
