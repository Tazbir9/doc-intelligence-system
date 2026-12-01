from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime


class LineItem(BaseModel):
    description: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None


class ExtractedInvoiceSchema(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    line_items: List[LineItem] = Field(default_factory=list)
    confidence_scores: Dict[str, float] = Field(default_factory=dict)
    uncertain_fields: List[str] = Field(default_factory=list)
    source_ref: Optional[str] = None


class ManualCorrectionRequest(BaseModel):
    invoice_id: str
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    line_items: Optional[List[LineItem]] = None
    reviewer_note: Optional[str] = None


class SearchRequest(BaseModel):
    query: str = ""
    mode: str = "hybrid"  # keyword | semantic | hybrid
    status: Optional[str] = None
    supplier_name: Optional[str] = None
    needs_review: Optional[bool] = None
    limit: int = 20


class CrossVerifyRequest(BaseModel):
    source_document_id: str
    target_document_id: str
    tolerance: float = 0.02
