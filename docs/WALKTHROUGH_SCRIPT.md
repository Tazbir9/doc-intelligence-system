# 5-Minute Recorded Walkthrough Script

1. **Architecture Overview (0:00 - 0:45):** Show `docs/ARCHITECTURE.md` and `docker-compose.yml` running Postgres+pgvector, Redis, FastAPI, Celery worker, and Next.js.
2. **Multi-Format Upload (0:45 - 1:45):** Upload a digital PDF, a scanned image, and an Excel/CSV ledger simultaneously in the UI; show live progress updates.
3. **Validation & Manual Correction (1:45 - 2:45):** Open an invoice flagged `needs_review` (math mismatch or missing field), edit the value inline, click *Save Manual Correction*, and show the status flip to `completed`.
4. **PDF-to-Excel Cross-Verification (2:45 - 3:30):** Select a PDF and an Excel file in the Cross-Verification panel and show matched vs. mismatched totals.
5. **Hybrid Search & Failed Job Reprocessing (3:30 - 4:15):** Run a semantic search query and retry a corrupted test file.
6. **Tests & Metrics (4:15 - 5:00):** Run `pytest -v` and `python eval/evaluate.py` in the terminal to display measured accuracy and latency.
