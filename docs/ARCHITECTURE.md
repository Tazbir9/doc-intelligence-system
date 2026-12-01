# System Architecture & Database Schema

## High-Level Architecture
```mermaid
flowchart LR
    UI[Next.js Frontend] -->|REST API| API[FastAPI Backend]
    API -->|Enqueue Job| Redis[(Redis Queue)]
    Redis --> Worker[Celery Workers]
    Worker --> T1[Doc Processor: PyMuPDF / OpenCV+Tesseract / Pandas]
    T1 --> T2[AI Extractor: LLM Structured JSON]
    T2 --> T3[Validation & Cross-Verification Engine]
    T3 --> DB[(PostgreSQL + pgvector)]
    API --> DB
```

## Scaling for ~1,000-Page PDFs
- **Streaming Page Processing:** `process_pdf_file()` iterates page-by-page with PyMuPDF (`fitz`), rendering and freeing each `Pixmap` immediately so RAM usage remains flat even on 1,000-page PDFs.
- **Selective OCR:** Pages with >= 30 digital text characters skip OCR completely, cutting processing time by >10x on hybrid PDFs.
- **Horizontal Workers:** Celery workers run with `worker_prefetch_multiplier=1` and `task_acks_late=True` for fault-tolerant parallel processing.

## Database Schema (ERD)
```mermaid
erDiagram
    DOCUMENTS ||--o{ EXTRACTED_INVOICES : contains
    DOCUMENTS ||--o{ VALIDATION_ERRORS : flags
    DOCUMENTS ||--o{ PROCESSING_HISTORY : logs

    DOCUMENTS {
        uuid id PK
        string filename
        string file_type
        string content_hash
        string status
        int progress_pct
        int page_count
        bool needs_review
        text raw_text
        json embedding_json
        int processing_time_ms
    }
    EXTRACTED_INVOICES {
        uuid id PK
        uuid document_id FK
        string invoice_number
        string invoice_date
        string supplier_name
        string customer_name
        float subtotal
        float tax
        float total
        string currency
        json line_items
        json confidence_scores
        bool manually_corrected
    }
    VALIDATION_ERRORS {
        uuid id PK
        uuid document_id FK
        uuid invoice_id
        string rule_code
        string severity
        string field
        text message
        bool resolved
    }
    PROCESSING_HISTORY {
        uuid id PK
        uuid document_id FK
        string event
        text details
        datetime created_at
    }
```
