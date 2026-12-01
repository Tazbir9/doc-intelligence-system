import hashlib
import os
import uuid
from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, BackgroundTasks, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.db.models import Document, ExtractedInvoice, ValidationError, ProcessingHistory
from app.schemas import ManualCorrectionRequest, SearchRequest, CrossVerifyRequest
from app.services.document_processor import detect_file_type
from app.services.validator import validate_invoice, cross_verify_documents
from app.services.search_service import search_documents
from app.workers.pipeline import run_document_pipeline

router = APIRouter(prefix="/api/v1", tags=["documents"])


def _enqueue_processing(document_id: str, background_tasks: BackgroundTasks):
    if settings.USE_CELERY:
        from app.workers.celery_app import process_document_task
        process_document_task.delay(document_id)
    else:
        background_tasks.add_task(run_document_pipeline, document_id)


@router.post("/documents/upload")
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    uploaded = []

    for f in files:
        try:
            file_type = detect_file_type(f.filename)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        content = await f.read()
        if len(content) > settings.MAX_FILE_SIZE_MB * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"{f.filename} exceeds max size limit.")

        content_hash = hashlib.sha256(content).hexdigest()
        doc_id = str(uuid.uuid4())
        safe_name = f"{doc_id}_{Path(f.filename).name}"
        dest_path = os.path.join(settings.UPLOAD_DIR, safe_name)
        with open(dest_path, "wb") as out:
            out.write(content)

        doc = Document(
            id=doc_id,
            filename=f.filename,
            file_type=file_type,
            mime_type=f.content_type,
            file_path=dest_path,
            file_size_bytes=len(content),
            content_hash=content_hash,
            status="queued",
            progress_pct=0,
        )
        db.add(doc)
        db.add(ProcessingHistory(document_id=doc_id, event="UPLOADED", details=f"Size: {len(content)} bytes"))
        db.commit()

        _enqueue_processing(doc_id, background_tasks)
        uploaded.append({"document_id": doc_id, "filename": f.filename, "status": "queued"})

    return {"uploaded": uploaded}


@router.get("/documents")
def list_documents(
    status: Optional[str] = Query(None),
    needs_review: Optional[bool] = Query(None),
    db: Session = Depends(get_db),
):
    q = db.query(Document)
    if status:
        q = q.filter(Document.status == status)
    if needs_review is not None:
        q = q.filter(Document.needs_review == needs_review)
    docs = q.order_by(Document.created_at.desc()).all()
    return [
        {
            "id": d.id,
            "filename": d.filename,
            "file_type": d.file_type,
            "status": d.status,
            "progress_pct": d.progress_pct,
            "page_count": d.page_count,
            "needs_review": d.needs_review,
            "error_message": d.error_message,
            "processing_time_ms": d.processing_time_ms,
            "invoices_count": len(d.invoices),
            "validation_errors_count": len([e for e in d.validation_errors if not e.resolved]),
            "created_at": d.created_at.isoformat(),
        }
        for d in docs
    ]


@router.get("/documents/{document_id}/status")
def get_document_status(document_id: str, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return {
        "id": doc.id,
        "status": doc.status,
        "progress_pct": doc.progress_pct,
        "needs_review": doc.needs_review,
        "error_message": doc.error_message,
        "processing_time_ms": doc.processing_time_ms,
    }


@router.get("/documents/{document_id}")
def get_document_detail(document_id: str, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return {
        "id": doc.id,
        "filename": doc.filename,
        "file_type": doc.file_type,
        "status": doc.status,
        "progress_pct": doc.progress_pct,
        "page_count": doc.page_count,
        "needs_review": doc.needs_review,
        "error_message": doc.error_message,
        "processing_time_ms": doc.processing_time_ms,
        "raw_text_preview": (doc.raw_text or "")[:3000],
        "invoices": [
            {
                "id": i.id,
                "source_ref": i.source_ref,
                "invoice_number": i.invoice_number,
                "invoice_date": i.invoice_date,
                "supplier_name": i.supplier_name,
                "customer_name": i.customer_name,
                "subtotal": i.subtotal,
                "tax": i.tax,
                "total": i.total,
                "currency": i.currency,
                "line_items": i.line_items,
                "confidence_scores": i.confidence_scores,
                "uncertain_fields": i.uncertain_fields,
                "manually_corrected": i.manually_corrected,
            }
            for i in doc.invoices
        ],
        "validation_errors": [
            {
                "id": e.id,
                "invoice_id": e.invoice_id,
                "rule_code": e.rule_code,
                "severity": e.severity,
                "field": e.field,
                "message": e.message,
                "resolved": e.resolved,
            }
            for e in doc.validation_errors
        ],
        "history": [
            {"event": h.event, "details": h.details, "created_at": h.created_at.isoformat()}
            for h in doc.history
        ],
    }


@router.patch("/documents/{document_id}/correct")
def manual_correction(document_id: str, payload: ManualCorrectionRequest, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    inv = db.query(ExtractedInvoice).filter(
        ExtractedInvoice.id == payload.invoice_id,
        ExtractedInvoice.document_id == document_id,
    ).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice record not found")

    updates = payload.model_dump(exclude_unset=True, exclude={"invoice_id", "reviewer_note"})
    for k, v in updates.items():
        if k == "line_items" and v is not None:
            setattr(inv, k, [li.model_dump() if hasattr(li, "model_dump") else li for li in v])
        else:
            setattr(inv, k, v)
    inv.manually_corrected = True
    inv.uncertain_fields = []
    db.flush()

    # Re-run validation on this invoice
    db.query(ValidationError).filter(ValidationError.invoice_id == inv.id).delete()
    new_errors = validate_invoice(inv, db)
    for err in new_errors:
        db.add(ValidationError(
            document_id=doc.id,
            invoice_id=inv.id,
            rule_code=err["rule_code"],
            severity=err["severity"],
            field=err["field"],
            message=err["message"],
        ))

    remaining_errors = db.query(ValidationError).filter(
        ValidationError.document_id == doc.id,
        ValidationError.severity == "error",
        ValidationError.resolved == False,
    ).count()
    doc.needs_review = remaining_errors > 0
    doc.status = "needs_review" if doc.needs_review else "completed"
    db.add(ProcessingHistory(
        document_id=doc.id,
        event="MANUAL_CORRECTION",
        details=payload.reviewer_note or f"Updated fields: {', '.join(updates.keys())}",
    ))
    db.commit()

    return {"status": doc.status, "needs_review": doc.needs_review, "validation_errors": new_errors}


@router.post("/documents/{document_id}/reprocess")
def reprocess_document(document_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    doc.status = "queued"
    doc.progress_pct = 0
    doc.error_message = None
    db.add(ProcessingHistory(document_id=doc.id, event="REPROCESS_REQUESTED", details="Triggered via API"))
    db.commit()
    _enqueue_processing(doc.id, background_tasks)
    return {"document_id": doc.id, "status": "queued"}


@router.post("/search")
def search(payload: SearchRequest, db: Session = Depends(get_db)):
    results = search_documents(
        db=db,
        query=payload.query,
        mode=payload.mode,
        status=payload.status,
        supplier_name=payload.supplier_name,
        needs_review=payload.needs_review,
        limit=payload.limit,
    )
    return {"results": results, "count": len(results)}


@router.post("/cross-verify")
def cross_verify(payload: CrossVerifyRequest, db: Session = Depends(get_db)):
    src = db.query(Document).filter(Document.id == payload.source_document_id).first()
    tgt = db.query(Document).filter(Document.id == payload.target_document_id).first()
    if not src or not tgt:
        raise HTTPException(status_code=404, detail="Source or target document not found")

    report = cross_verify_documents(src.invoices, tgt.invoices, tolerance=payload.tolerance)
    return {
        "source_document": {"id": src.id, "filename": src.filename, "file_type": src.file_type},
        "target_document": {"id": tgt.id, "filename": tgt.filename, "file_type": tgt.file_type},
        "verification": report,
    }
