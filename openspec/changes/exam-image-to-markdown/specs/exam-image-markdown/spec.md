## ADDED Requirements

### Requirement: Local web service
The system SHALL provide a single-user local web service implemented with FastAPI on uvicorn, running inside a Docker container (Linux x86-64) whose port is published to the host loopback only, requiring no authentication.

#### Scenario: Service reachable from host loopback only
- **WHEN** the container is started
- **THEN** the system SHALL publish its port to `127.0.0.1` on the host and print a Chinese ready message with the access URL, and SHALL NOT be reachable from non-loopback host interfaces

#### Scenario: Single page UI served
- **WHEN** the user opens the access URL in a browser on the host
- **THEN** the system SHALL serve a single-page interface for uploading an exam image and viewing the Markdown result

#### Scenario: No external upload
- **WHEN** any image is processed
- **THEN** the system SHALL process it locally inside the container and SHALL NOT transmit the image to any external network service

### Requirement: Image upload and validation
The system SHALL accept an exam image upload and validate it before processing.

#### Scenario: Supported image accepted
- **WHEN** the user uploads a `.jpg`, `.jpeg`, or `.png` file within the configured size limit
- **THEN** the system SHALL store it in a temporary work area and create a processing task

#### Scenario: Unsupported type rejected
- **WHEN** the user uploads a file whose type is not a supported image
- **THEN** the system SHALL reject it with a Chinese actionable error and SHALL NOT create a task

#### Scenario: Oversized file rejected
- **WHEN** the uploaded file exceeds the configured maximum size
- **THEN** the system SHALL reject it with a Chinese actionable error stating the limit

### Requirement: PP-StructureV3 document parsing
The system SHALL parse the uploaded exam image using the PaddleOCR 3.x PP-StructureV3 pipeline, which embeds PP-OCRv5 text recognition.

#### Scenario: Layout-aware parsing
- **WHEN** a valid exam image is processed
- **THEN** the system SHALL produce layout elements with reading order, recognized text, table structures, and formula regions

#### Scenario: Handwriting recognition
- **WHEN** the exam image contains handwritten answers
- **THEN** the system SHALL recognize handwritten text via PP-OCRv5 and include it in the parsed result

#### Scenario: Parsing failure isolation
- **WHEN** the pipeline fails on the image
- **THEN** the system SHALL mark the task as failed with a Chinese diagnostic message and SHALL NOT crash the service

### Requirement: OpenVINO CPU inference backend
The system SHALL run inference on CPU and SHALL enable the PaddleOCR high-performance inference safe auto-configuration mode (`enable_hpi=True`), under which convertible sub-models run on the OpenVINO backend.

#### Scenario: HPI auto-configuration enabled
- **WHEN** the PP-StructureV3 pipeline is constructed
- **THEN** the system SHALL set `enable_hpi=True` so the pipeline auto-selects an optimal CPU backend (Paddle / OpenVINO) per sub-model

#### Scenario: OpenVINO backend used for convertible sub-models
- **WHEN** a sub-model is convertible and OpenVINO is optimal on CPU
- **THEN** the system SHALL run that sub-model on the OpenVINO backend, and this selection SHALL be observable in the pipeline backend report/log

#### Scenario: Safe fallback for non-convertible sub-models
- **WHEN** a sub-model cannot run on the OpenVINO backend
- **THEN** the system SHALL fall back to the Paddle CPU backend for that sub-model and continue processing

#### Scenario: No GPU dependency
- **WHEN** the container runs on a machine without a GPU
- **THEN** the system SHALL complete inference using CPU only

### Requirement: Markdown generation for LLM grading
The system SHALL serialize the parsed result into a single Markdown file suitable as input for a downstream large language model.

#### Scenario: Reading-order Markdown
- **WHEN** parsing succeeds
- **THEN** the system SHALL emit one `.md` file whose content follows the document reading order

#### Scenario: Tables as Markdown
- **WHEN** the parsed result contains tables
- **THEN** the system SHALL render them as Markdown or HTML tables within the `.md` file

#### Scenario: Formulas as LaTeX
- **WHEN** the parsed result contains mathematical formulas
- **THEN** the system SHALL render them as LaTeX within the `.md` file

#### Scenario: Image regions referenced
- **WHEN** the parsed result contains figure or image regions
- **THEN** the system SHALL save each region as a separate asset and reference it from the `.md` file with a relative path

#### Scenario: Grading not in scope
- **WHEN** the Markdown file is produced
- **THEN** the system SHALL make it available for download/preview and SHALL NOT call any grading model

### Requirement: Asynchronous processing with progress
The system SHALL process images asynchronously and expose task progress so the UI does not block during multi-second CPU inference.

#### Scenario: Task progress query
- **WHEN** the client queries a task by id
- **THEN** the system SHALL return the current status among at least `pending`, `processing`, `succeeded`, and `failed`

#### Scenario: Result retrieval
- **WHEN** a task has succeeded
- **THEN** the system SHALL allow the client to retrieve the generated Markdown content and any referenced assets

#### Scenario: Non-blocking UI
- **WHEN** inference is in progress
- **THEN** the UI SHALL display progress and remain responsive

#### Scenario: Single concurrent task
- **WHEN** a task is already in `processing` and the client submits another upload
- **THEN** the system SHALL reject the new submission with HTTP `409` and a Chinese message, running at most one PP-StructureV3 prediction at a time

### Requirement: Model initialization and readiness
The system SHALL initialize PP-StructureV3 sub-models on first use and provide a readiness self-check.

#### Scenario: First-run model preparation
- **WHEN** the user runs initialization
- **THEN** the system SHALL download and cache required sub-models and print a Chinese success or actionable failure message

#### Scenario: Readiness check before serving
- **WHEN** the service starts without cached models
- **THEN** the system SHALL report that models are not ready with an actionable Chinese message rather than failing silently

### Requirement: iOS 18 glassmorphism interface
The system SHALL present a frontend built with native HTML, CSS, and JavaScript that exhibits an iOS 18 visual style.

#### Scenario: Glass visual treatment
- **WHEN** the interface is rendered
- **THEN** it SHALL apply frosted-glass blur via `backdrop-filter`, a dynamic gradient background, and fine shadows

#### Scenario: Upload and preview flow
- **WHEN** the user selects an image
- **THEN** the interface SHALL show an upload affordance, processing progress, and a Markdown preview with a download action

#### Scenario: No build step required
- **WHEN** the frontend is served
- **THEN** it SHALL run as static HTML/CSS/JS without a bundler or framework build step
