# Legal Drafting Core (Advocate-Facing AI Drafting Module)

## What This Project Does
This project provides the **core backend module** for an evidence-grounded legal drafting workflow. It is designed for advocates/lawyers to move from raw case files to a controlled draft with traceability.

Current scaffold includes:
- multi-file upload endpoint
- ingestion service with duplicate hash detection
- text extraction fallback abstraction
- chunk creation and local in-memory evidence store
- matter brief creation from uploaded file ids
- missing-info question generation
- template-driven draft generation
- validation report generation
- modular service interfaces for extraction, retrieval, drafting, validation, export, and LLM adapters

## What This Project Does Not Do (Yet)
- authentication, billing, CRM, multi-tenant SaaS
- production OCR and advanced parser infrastructure
- cloud-scale vector database
- autonomous legal reasoning or legal advice
- full production frontend

## Folder Structure
```text
legal_drafting_core/
  .env.example
  requirements.txt
  README.md
  app/
    __init__.py
    config.py
    main.py
    api/
      __init__.py
      routes_health.py
      routes_upload.py
      routes_matter.py
      routes_draft.py
      routes_export.py
      routes_ui.py
    models/
      __init__.py
      schemas.py
    llm/
      __init__.py
      provider_factory.py
      providers/
        __init__.py
        base.py
        openai_compatible.py
        ollama.py
    services/
      __init__.py
      interfaces.py
      store.py
      dependencies.py
      ingestion_service.py
      extraction_service.py
      retrieval_service.py
      question_service.py
      contradiction_service.py
      drafting_service.py
      validation_service.py
      export_service.py
      llm_service.py
      llm_extraction_adapter.py
      parser_service.py
    prompts/
      extraction_prompt.txt
      contradiction_prompt.txt
      followup_prompt.txt
      drafting_prompt.txt
      validation_prompt.txt
    templates/
      generic_petition.j2
      complaint.j2
      affidavit.j2
      legal_notice.j2
      base.html
      index.html
      matter_review.html
      draft_review.html
      debug_view.html
      partials/
        _flash.html
        _uploaded_files.html
        _matter_summary.html
        _missing_info.html
        _contradictions.html
        _assertions.html
        _questions_form.html
        _draft_form.html
        _validation_panel.html
        _debug_json.html
    static/
      style.css
    storage/
      uploads/
      generated/
      db/
  tests/
    __init__.py
```

## Architecture Overview
- **FastAPI API layer**: route skeletons for upload, matter workflow, draft generation, health checks.
- **FastAPI UI layer**: minimal server-rendered advocate review console for end-to-end demo workflow.
- **Pydantic schema layer**: canonical contracts for evidence refs, extracted fields, assertions, contradictions, missing-info items, matter brief, draft output, and validation report.
- **Service layer**:
  - `parser_service`: MIME-aware parser abstraction with OCR fallback hooks
  - `ingestion_service`: store files, detect duplicates, parse normalized text, create chunks
  - `llm_extraction_adapter`: mockable extraction adapter (LLM structured call + deterministic fallback)
  - `extraction_service`: build initial `MatterBrief` from uploaded evidence with evidence refs
  - `question_service`: produce targeted follow-up questions
  - `contradiction_service`: deterministic contradiction checks across names/dates/references
  - `drafting_service`: controlled template rendering with `[TBD - confirm ...]` placeholders
  - `validation_service`: flags unresolved placeholders, contradictions, unsupported claims, and template compliance
  - `retrieval_service`: local lexical retrieval baseline
  - `export_service`: JSON/markdown/text/docx export methods
  - `llm_service`: provider-agnostic LLM service delegating to pluggable providers
  - `llm/provider_factory`: routes requests to provider implementations without business-layer coupling
  - `llm/providers/openai_compatible`: supports OpenAI API and vLLM OpenAI-compatible endpoints
  - `llm/providers/ollama`: supports local Ollama runtime endpoints
  - Future legal-domain model providers can be added under `app/llm/providers/` without touching business services

## Drafting Guardrails
- The system is a drafting assistant, not a legal decision-maker.
- It does not fabricate legal sections, case law, police references, dates, names, survey numbers, property identifiers, or prior proceedings.
- Unsupported facts are treated as unresolved and represented as placeholders (for example, `[TBD - confirm exact date]`).
- Factual drafting prioritizes evidence-backed assertions and internal evidence citations.
- Architecture remains extensible for India-specific template packs and multilingual case materials.

## Local Setup
1. Open a terminal in `legal_drafting_core/`.
2. Create and activate a Python 3.11+ virtual environment.
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Copy env template:
   ```bash
   cp .env.example .env
   ```
   On PowerShell:
   ```powershell
   Copy-Item .env.example .env
   ```
5. Run the API:
   ```bash
   uvicorn app.main:app --reload
   ```

## API Base
- Default base: `/api/v1`

## Implemented Endpoints
- `GET /` (review console home/upload)
- `POST /ui/upload`
- `POST /ui/matter/create`
- `GET /ui/matter/{matter_id}`
- `POST /ui/matter/{matter_id}/answers`
- `POST /ui/matter/{matter_id}/draft`
- `GET /ui/matter/{matter_id}/draft`
- `GET /ui/matter/{matter_id}/debug`
- `GET /api/v1/health`
- `POST /api/v1/upload`
- `POST /api/v1/matter/create-from-upload`
- `GET /api/v1/matter/{matter_id}`
- `POST /api/v1/matter/{matter_id}/questions`
- `POST /api/v1/matter/{matter_id}/answers`
- `POST /api/v1/matter/{matter_id}/draft`
- `GET /api/v1/matter/{matter_id}/export/json`
- `GET /api/v1/matter/{matter_id}/export/markdown`
- `GET /api/v1/matter/{matter_id}/export/docx`

## Running The Review UI
1. Start the app from `legal_drafting_core/`:
   ```bash
   uvicorn app.main:app --reload
   ```
2. Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) for the review console.
3. Use the workflow: upload files -> create matter -> answer questions -> generate draft -> review and export.
4. Static assets are served from `/static` and templates from `app/templates` (wired in `app/main.py`).

## Evidence Grounding Approach (Current MVP Scaffold)
- Uploaded files are stored with SHA-256 hash.
- Duplicate content is flagged.
- Extracted text is split into chunks and linked to file metadata.
- Factual assertions are created with `EvidenceRef`.
- Draft generation is template-constrained and keeps unresolved placeholders.
- Validation highlights unresolved placeholders and unsupported assertions.

## Environment Variables
See `.env.example` for all values:
- app/runtime: `APP_NAME`, `APP_ENV`, `DEBUG`, `API_PREFIX`, `LOG_LEVEL`
- storage/db: `STORAGE_ROOT`, `UPLOAD_DIR_NAME`, `GENERATED_DIR_NAME`, `DB_DIR_NAME`, `SQLALCHEMY_DATABASE_URI`
- ingestion: `MAX_UPLOAD_FILES`, `MAX_FILE_SIZE_MB`, `CHUNK_SIZE`, `CHUNK_OVERLAP`
- LLM core: `LLM_PROVIDER`, `LLM_MODEL`, `LLM_REQUEST_TIMEOUT_SEC`
- LLM generic/openai-compatible: `LLM_API_KEY`, `LLM_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`
- LLM local: `OLLAMA_BASE_URL`, `OLLAMA_MODEL`

## Current Limitations
- PDF and image OCR parsing are placeholders in this scaffold (DOCX and text parsing are functional).
- In-memory store is used for MVP development (not persistent across restarts).
- LLM service is intentionally conservative and returns deterministic fallbacks unless configured/implemented.
- JSON/Markdown/DOCX exports are local-file based and not yet integrated with external storage.

## Next Implementation Steps
1. Add robust parser adapters (production PDF extraction and OCR engine integration).
2. Add persistence layer (SQLite via SQLAlchemy models + repositories).
3. Add contradiction detection pipeline (rules + structured LLM calls).
4. Add comprehensive automated tests using mocked LLM responses.
5. Add role-aware legal template packs and court-format variants.
