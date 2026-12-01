# AI Prompts & Development Disclosure

## Production Extraction System Prompt
Located in `backend/app/services/ai_extractor.py` (`EXTRACTION_SYSTEM_PROMPT`):
- Enforces strict JSON output matching the Pydantic `ExtractedInvoiceSchema`.
- Explicitly prohibits hallucination (`null` for missing values).
- Requires `confidence_scores` and `uncertain_fields` so ambiguous OCR values automatically trigger `needs_review`.

## AI-Assisted Development Disclosure
AI coding assistants were used to accelerate boilerplate scaffolding (FastAPI route skeletons, Tailwind UI layout, and test fixtures). All architecture decisions, validation logic, cross-verification rules, and evaluation benchmarks were reviewed, tested, and verified manually.
