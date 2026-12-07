# Phase 5 — RAG Evidence Bank

Do **only this phase**. Core rule is already applied.

## Read first
1. `course-reference/explanations/06-rag-pipeline.md`
2. `examples/ex05_rag_chroma.py`
3. Course templates: `course-reference/m06/rag_load_utils.py`, `cmdguide/e04_rag_building_blocks.py`, `project/support_app_solution/app/retrieval.py`, `tests/test_retrieval.py`.
   Use the space check from `open_vector_store` in `m06/rag_load_utils.py`.

## Spec (`app/rag/`, design doc §10)
- Ingest `data/profile/**` (CV, project READMEs, achievements, skills matrix): extract → **`hebrew_nlp.analyze` for Hebrew text** → normalize → structure-aware chunking (project/role/achievement as a unit; `RecursiveCharacterTextSplitter` ≈ `RAG_CHUNK_TOKENS` / `RAG_CHUNK_OVERLAP` for long units) → metadata: stable `evidence_id` (hash of content + source), `doc_type`, `section`, `skills`, `nlp_source`.
- Chroma persistent collection with **cosine** space. Re-index only changed chunks (hash compare) → ingest is **idempotent**.
- Embeddings via `create_embeddings(settings)` from Phase 1; the offline hash embedding (labelled "not AI") for tests and `offline:demo`.
- Retrieval per requirement: LangChain retriever with MMR, `k=RAG_K`, drop below `RAG_SIMILARITY_THRESHOLD`; nothing above threshold ⇒ requirement `missing`.
- Wire `evidence_validator`: every cited id must be in the **current run's retrieved set**.
- MCP tool `evidence_search` returns `content_and_artifact` (text for the model, ids/scores for the app).
- `scripts/seed.py` gains an indexing step (still idempotent: second run re-indexes 0 changed chunks).
- The sample profile must be **anonymous and fictional**; never put real personal data into the repo.

## Checklist
- [ ] `data/profile/` (anonymous, fictional): `cv.md`, `projects/*.md`, `achievements.md`, `skills_matrix.csv`.
- [ ] `rag/{ingest,chunking,store,retriever}.py`.
- [ ] Seed indexing + `evidence_search` MCP tool (not a stub).

## Acceptance
Ingest twice → second run re-indexes 0 chunks (show counts); Hebrew chunks are normalized before indexing; retrieval returns `evidence_id`s; below-threshold ⇒ `missing`; validator rejects an unknown id.
**Show:** ingest logs, 2 retrieval examples (Hebrew and English requirement), pytest output.

Then **STOP** and wait for "Continue".
