## 1. Docker runtime and project scaffold

- [x] 1.1 Create `Dockerfile` (Linux x86-64 base, Python 3.11) installing pinned `paddlepaddle` CPU, `paddleocr` 3.x, Paddle2ONNX plugin, CPU HPI plugin, OpenVINO runtime
- [x] 1.2 Create `docker-compose.yml` publishing the service to host `127.0.0.1:<port>` and mounting a named volume for the model cache (`/root/.paddlex`)
- [x] 1.3 Create Python 3.11 `pyproject.toml` with `src/` layout and console scripts `exam-md init` / `exam-md serve`
- [x] 1.4 Pin exact dependency set with a constraints/lock file; freeze transitive deps; document the tested version matrix
- [x] 1.5 Create package modules: `web` (app/routes), `upload`, `tasks` (orchestrator), `ocr` (adapter), `markdown` (serializer), `models` (init/readiness), `config`
- [x] 1.6 Configure pytest + Hypothesis under `tests/` and a single source-of-truth version

## 2. Model init and HPI/OpenVINO

- [x] 2.1 Implement `exam-md init`: construct `PPStructureV3(enable_hpi=True)` once to trigger sub-model download/cache and HPI engine build, with Chinese success/failure output
- [x] 2.2 Implement readiness self-check backing `GET /api/ready` (models cached, pipeline constructable) returning Chinese actionable message when not ready
- [x] 2.3 Capture and expose the per-sub-model backend report (which ran on OpenVINO vs Paddle CPU) for verification and result `meta.backend`
- [ ] 2.4 Verify on first run (inside container) that at least the convertible sub-models select the OpenVINO backend; record any Paddle CPU fallbacks

## 3. OCR adapter (PP-StructureV3)

- [x] 3.1 Wrap a singleton `PPStructureV3(enable_hpi=True)` behind an adapter (input image path → structured result), constructed once at startup
- [x] 3.2 Run `predict()` inside the single-worker thread pool; never on the event loop
- [x] 3.3 Emit stage progress callbacks (`model_loading/layout/ocr/table/formula/markdown`) into the task record
- [x] 3.4 Isolate any pipeline exception into a task-failed result with a Chinese diagnostic; keep the service alive
- [x] 3.5 Add adapter test with a small fixture image (or mocked pipeline) asserting structured output shape

## 4. Markdown serializer

- [x] 4.1 Use built-in `save_to_markdown()` (and `save_to_json()` for meta) as the primary export
- [x] 4.2 Post-process: normalize image references to POSIX relative paths under `assets/`, copy/rename region assets deterministically
- [x] 4.3 Validate output contract: tables present as Markdown/HTML, formulas as LaTeX (`$...$`/`$$...$$`), reading order preserved, no absolute paths
- [x] 4.4 If built-in export fails a contract case, add a thin custom serializer for that element type only
- [x] 4.5 Add serializer tests covering table, formula, figure-asset, reading-order, and absolute-path-absence cases

## 5. FastAPI service and task orchestrator

- [x] 5.1 Implement FastAPI app on uvicorn bound to `0.0.0.0` inside the container; print Chinese ready message with host access URL on startup (lifespan)
- [x] 5.2 Serve the static single-page UI and locally vendored JS/CSS assets (no CDN)
- [x] 5.3 Implement `POST /api/tasks`: validate type (`.jpg/.jpeg/.png`), byte size limit, and decodability; reject with `400/413/415` + Chinese message
- [x] 5.4 Implement in-memory task table + single-worker `ThreadPoolExecutor`; create exactly one task per accepted upload inside its own task directory
- [x] 5.5 Reject a second submission while one task is `processing` with HTTP `409` + Chinese message
- [x] 5.6 Implement `GET /api/tasks/{id}` (status/progress), `/result` (JSON markdown+assets+meta), `/download` (attachment), `/assets/{relpath}` (sanitized path, no traversal)
- [x] 5.7 Enforce result/download only for `succeeded`; never serve another task's output
- [x] 5.8 Verify no external network call occurs in the processing path
- [x] 5.9 Add API tests for upload validation, 409 concurrency, task lifecycle, result/asset retrieval, and path-traversal rejection

## 6. iOS 18 glassmorphism frontend

- [x] 6.1 Build static single-page UI (HTML/CSS/JS, no build step) served by FastAPI
- [x] 6.2 Apply frosted-glass blur (`backdrop-filter` + `-webkit-backdrop-filter`), dynamic gradient background, fine shadows; guard with `@supports` and a high-opacity fallback
- [x] 6.3 Implement upload affordance, stage-based progress (polling 800/1500/3000ms bands), and cancel/disabled states
- [x] 6.4 Render Markdown preview with locally vendored markdown-it + KaTeX (texmath) + DOMPurify; rewrite image URLs to `/api/tasks/{id}/assets/...`; sanitize HTML/table output
- [x] 6.5 Respect `prefers-reduced-motion`; keep UI responsive during multi-second inference; never infer success from percent alone
- [x] 6.6 Provide Markdown download action serving the file-fidelity `.md` (not the mutated preview)

## 7. Validation and docs

- [x] 7.1 Run `openspec validate exam-image-to-markdown --strict` and fix issues
- [x] 7.2 Implement Hypothesis property tests for the 10 PBT invariants in design.md
- [ ] 7.3 End-to-end manual check inside container: upload a sample exam image → receive `.md` with text/table/LaTeX in reading order; confirm OpenVINO backend used for convertible sub-models on CPU
- [x] 7.4 Add README: build image, `init` (warm models), `serve`, host access URL, scope note (Markdown only, no grading)
