import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Integer, Float, Boolean, DateTime, Text, ForeignKey, JSON, Index
)
from sqlalchemy.orm import relationship
from app.db.session import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class Document(Base):
    __tablename__ = "documents"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    filename = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=False)  # pdf, image, excel, csv
    mime_type = Column(String(100), nullable=True)
    file_path = Column(String(512), nullable=False)
    file_size_bytes = Column(Integer, nullable=False, default=0)
    content_hash = Column(String(64), nullable=False, index=True)

    status = Column(String(32), nullable=False, default="queued", index=True)
    # queued | processing | completed | failed | needs_review
    progress_pct = Column(Integer, nullable=False, default=0)
    page_count = Column(Integer, nullable=False, default=0)
    needs_review = Column(Boolean, nullable=False, default=False, index=True)
    error_message = Column(Text, nullable=True)

    raw_text = Column(Text, nullable=True)
    embedding_json = Column(JSON, nullable=True)  # Portable vector storage (works in SQLite & Postgres)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    processing_time_ms = Column(Integer, nullable=True)

    invoices = relationship("ExtractedInvoice", back_populates="document", cascade="all, delete-orphan")
    validation_errors = relationship("ValidationError", back_populates="document", cascade="all, delete-orphan")
    history = relationship("ProcessingHistory", back_populates="document", cascade="all, delete-orphan")


class ExtractedInvoice(Base):
    __tablename__ = "extracted_invoices"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    source_ref = Column(String(100), nullable=True)  # e.g. "pages 1-2" or "Sheet1:row 4"

    invoice_number = Column(String(128), nullable=True, index=True)
    invoice_date = Column(String(32), nullable=True, index=True)
    supplier_name = Column(String(255), nullable=True, index=True)
    customer_name = Column(String(255), nullable=True)
    subtotal = Column(Float, nullable=True)
    tax = Column(Float, nullable=True)
    total = Column(Float, nullable=True)
    currency = Column(String(16), nullable=True)
    line_items = Column(JSON, nullable=False, default=list)
    confidence_scores = Column(JSON, nullable=False, default=dict)
    uncertain_fields = Column(JSON, nullable=False, default=list)
    manually_corrected = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    document = relationship("Document", back_populates="invoices")

    __table_args__ = (
        Index("ix_invoice_supplier_num", "supplier_name", "invoice_number"),
    )


class ValidationError(Base):
    __tablename__ = "validation_errors"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    invoice_id = Column(String(36), nullable=True)
    rule_code = Column(String(64), nullable=False)
    severity = Column(String(16), nullable=False, default="error")  # error | warning
    field = Column(String(64), nullable=True)
    message = Column(Text, nullable=False)
    resolved = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    document = relationship("Document", back_populates="validation_errors")


class ProcessingHistory(Base):
    __tablename__ = "processing_history"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    event = Column(String(64), nullable=False)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    document = relationship("Document", back_populates="history")
