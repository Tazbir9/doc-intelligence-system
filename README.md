# AI-Powered Document Intelligence System

End-to-end automated pipeline for ingesting high-volume business documents (digital & scanned PDFs up to 1,000+ pages, JPG/PNG/TIFF images, Excel, CSV), extracting structured invoice JSON via LLM, validating financial math & duplicates, cross-verifying PDF-to-PDF and PDF-to-Excel records, and searching via hybrid keyword + semantic search.

## Quick Start (Docker Compose)
```bash
cp .env.example .env
# Add your OPENAI_API_KEY in .env (or set LLM_PROVIDER=fallback for offline testing)
docker compose up --build
```
- **Frontend UI:** http://localhost:3000
- **Backend API & Swagger Docs:** http://localhost:8000/docs

## Quick Start (Local Without Docker)
```bash
# 1. Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload

# 2. Frontend
cd frontend
npm install && npm run dev
```

## Running Tests & Evaluation
```bash
cd backend
pytest -v

# Run labeled evaluation benchmark
python ../eval/evaluate.py
```

## API Endpoints
| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/documents/upload` | Multi-file upload (PDF, JPG, PNG, TIFF, XLSX, XLS, CSV) |
| `GET` | `/api/v1/documents` | List documents with status/review filters |
| `GET` | `/api/v1/documents/{id}/status` | Live processing progress & status |
| `GET` | `/api/v1/documents/{id}` | Extracted invoices, validation flags, audit history |
| `PATCH` | `/api/v1/documents/{id}/correct` | Manual correction + automatic re-validation |
| `POST` | `/api/v1/documents/{id}/reprocess` | Re-queue failed jobs |
| `POST` | `/api/v1/search` | Keyword, semantic, and hybrid search |
| `POST` | `/api/v1/cross-verify` | PDF-to-PDF and PDF-to-Excel cross-verification |
