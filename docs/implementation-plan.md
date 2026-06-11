# Implementation Plan: Weekly Product Review Pulse

This document outlines the phase-wise build plan and exit criteria for implementing the **Weekly Product Review Pulse** system. The implementation is broken down into ten structured phases (Phase 0 to Phase 9) to ensure systematic development, testing, and deployment.

---

## Open Questions

> [!IMPORTANT]
> **Open Question 1**: For the Google Workspace authentication, do you have an existing Google Cloud Console Project with OAuth 2.0 Client credentials set up, or should creating one be part of Phase 5/Phase 6 guide?
> 
> **Open Question 2**: In Phase 6 (Gmail MCP Server), should we store the local email idempotency ledger as a SQLite database inside the server directory itself, or should we route that check back to the main Pulse Orchestrator's ledger database? (Currently proposed: SQLite inside the Gmail MCP server for complete server self-containment).
> 
> **Open Question 3**: For clustering embeddings (Phase 3), is a local SentenceTransformers model preferred for testing/offline scenarios, or should we default exclusively to OpenAI's `text-embedding-3-small` API as described in the architecture?

---

## Proposed Phases (0 to 9)

### Phase 0: Project Initialization & Environment Setup

#### Goals
Initialize the repository directory structures, configure language runtime environments (Python for the orchestrator/pipeline and Node.js/TypeScript for custom MCP servers), and verify library dependency installs.

#### Proposed Changes
##### [NEW] [groww.yaml](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/config/products/groww.yaml)
##### [NEW] [pipeline.yaml](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/config/pipeline.yaml)
##### [NEW] [docs-mcp.env.example](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/config/mcp/docs-mcp.env.example)
##### [NEW] [gmail-mcp.env.example](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/config/mcp/gmail-mcp.env.example)

* Set up Python virtual environment (or Poetry configuration) and install: `google-play-scraper`, `numpy`, `scikit-learn`, `umap-learn`, `hdbscan`, `google-genai`, `openai`, `pyyaml`, `pydantic`, `pytest`.
* Set up Node.js project environment inside `mcp-servers/` with TypeScript compilation support and install: `@modelcontextprotocol/sdk`, `@googleapis/docs`, `@googleapis/gmail`, `google-auth-library`, `dotenv`.

#### Exit Criteria
* Successful compilation of TypeScript configuration in `mcp-servers/`.
* Python dependencies resolve without conflict on local OS.
* Product configuration loaded correctly via local YAML parsing tests.

---

### Phase 1: Play Store Ingestion & Normalization

#### Goals
Implement the Google Play reviews scraper, the criteria-based filter normalizer (word count, language checks), and cache mechanics.

#### Proposed Changes
##### [NEW] [models.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/ingestion/models.py)
##### [NEW] [play_store.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/ingestion/play_store.py)
##### [NEW] [normalizer.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/ingestion/normalizer.py)
##### [NEW] [cache.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/ingestion/cache.py)

* Create scraper logic that paginates reviews based on rolling date windows.
* Build filters: check for English-only, word count $\ge 8$, and remove emojis/formatting noise.
* Implement the cache system to dump raw JSON payloads and normalized datasets inside `data/cache/{product}/{date}/`.

#### Exit Criteria
* Ingestion unit tests pass utilizing mock scraper HTML/JSON page responses.
* Cache reader/writer verifies deduplication of reviews using content hashes.

---

### Phase 2: Security & Safety (PII Scrubbing & Quote Validation)

#### Goals
Build safeguards to redact personally identifiable information (PII) before any LLM ingestion or publishing, and write quote validators to verify model output.

#### Proposed Changes
##### [NEW] [scrubber.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/pipeline/scrubber.py)
##### [NEW] [quote_validator.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/pipeline/quote_validator.py)

* Write high-precision regex rules to redact:
  * Emails (`[EMAIL]`)
  * Indian standard telephone numbers (`[PHONE]`)
  * Numeric ID layouts (`[ID]`)
  * Tokens/Queries in URLs
* Build quote validation substring matching (case-insensitive, normalized punctuation, handles ellipsis `...` truncation) against the scrubbed review database.

#### Exit Criteria
* Unit tests successfully redact sample dataset containing synthetic phone numbers, emails, and PAN IDs.
* Quote validation tests successfully match exact matches, ignore capitalization/spacing differences, and reject mock hallucinated quotes.

---

### Phase 3: Embeddings & Clustering Pipeline

#### Goals
Integrate embeddings extraction and apply unsupervised clustering (UMAP + HDBSCAN) to identify underlying product feedback topics.

#### Proposed Changes
##### [NEW] [embeddings.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/pipeline/embeddings.py)
##### [NEW] [clustering.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/pipeline/clustering.py)

* Integrate local `BAAI/bge-small-en-v1.5` embedder using `sentence-transformers` with batch compilation.
* Implement UMAP projection for dimensionality reduction and HDBSCAN for density clustering.
* Apply cluster ranking based on: `score = size * (6 - average_rating)`.
* Wire fallback operations (scaling `min_cluster_size` when noise matches 100%, handling massive clusters, and filtering noise).

#### Exit Criteria
* Validation threshold test: verify execution aborts if review volume < 20.
* Integration test runs UMAP and HDBSCAN on static mock vectors and produces expected cluster groups without exceptions.

---
### Phase 4: LLM Summarization & Theme Extraction

#### Goals
Call the Groq API (`llama-3.3-70b-versatile`) to generate theme titles, descriptions, and action ideas from review clusters.

#### Proposed Changes
##### [NEW] [summarizer.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/pipeline/summarizer.py)

* Build sequential request runner to Groq API with structured spacing interval delays ($\ge 2$ seconds spacing to respect 30 RPM).
* Compile per-cluster prompt formats isolating reviews inside XML boundary tags to defend against prompt injection.
* Enforce output JSON schema parsing.
* Hook summarization loop to quote verification; trigger single-retry prompts or drop themes when validation fails.

##### Groq Llama-3.3-70b-versatile Limits:
| Limit Type | Limit Value | System Mitigation Strategy |
| :--- | :--- | :--- |
| **Request per minute (RPM)** | 30 | Apply sequential request spacing ($\ge 2$ seconds between calls) |
| **Requests per Day (RPD)** | 1K | Log metrics per run, budget for $\le 10$ calls per execution |
| **Tokens per minute (TPM)** | 12K | Truncate sample context length per call to stay under 10K input tokens |
| **Tokens per day (TPD)** | 100K | Set hard token counting cap per execution run to block runaway requests |

#### Exit Criteria
* Unit tests mock the Groq API client to return valid theme JSON structures.
* Pre-flight token counting correctly truncates input size when exceeding limits.---

### Phase 5: Google Docs MCP Server Implementation

#### Goals
Create the custom Google Docs MCP server as a stdio-based node sub-process, enabling OAuth integration and structured section writes.

#### Proposed Changes
##### [NEW] [mcp-servers/google-docs-mcp/src/index.ts](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/mcp-servers/google-docs-mcp/src/index.ts)

* Implement tool `find_section_by_anchor` looking up heading anchor configurations.
* Implement tool `append_section` translating layout requests (headings, paragraphs, bullet lists) into structured Google Docs API `batchUpdate` requests.
* Implement tool `get_document_url` parsing URL links targeting heading IDs.
* Setup local OAuth token management lifecycle.

#### Exit Criteria
* Google Docs MCP server initializes successfully as an MCP server.
* Scripted mock requests compile Google Docs REST payloads properly.

---

### Phase 6: Gmail MCP Server Implementation

#### Goals
Develop the custom Gmail MCP server providing stakeholder email routing, staging draft containment, and server-side idempotency keys.

#### Proposed Changes
##### [NEW] [mcp-servers/gmail-mcp/src/index.ts](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/mcp-servers/gmail-mcp/src/index.ts)

* Implement tool `check_idempotency` verifying if an email key (`{product}-{iso_week}-email`) has been logged.
* Implement tool `create_draft` for development/staging.
* Implement tool `send_email` for production deliveries.
* Integrate local server-side SQLite tracking ledger for email idempotency.

#### Exit Criteria
* Gmail MCP server starts up and responds to standard MCP protocol discovery requests.
* Staging parameters default to generating drafts without direct dispatch.

---

### Phase 7: State Ledger Management

#### Goals
Set up the central SQLite run history and audit log database on the orchestrator host to maintain a system record.

#### Proposed Changes
##### [NEW] [store.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/ledger/store.py)
##### [NEW] [pulse/ledger/models.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/ledger/models.py)

* Define schemas for tables `runs` and `deliveries`.
* Apply database-level unique constraints preventing multiple successful status outputs for the same product and week.
* Develop audit query helpers.

#### Exit Criteria
* Unit tests successfully verify constraints: duplicate runs fail database writes.
* Ledger records compile start times, end times, review count totals, and delivery URLs correctly.

---

### Phase 8: Output Rendering & Orchestrator Integration

#### Goals
Assemble the render modules, set up the MCP client wrapper, and code the end-to-end orchestrator run loop.

#### Proposed Changes
##### [NEW] [doc_section.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/render/doc_section.py)
##### [NEW] [email_teaser.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/render/email_teaser.py)
##### [NEW] [mcp_client.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/agent/mcp_client.py)
##### [NEW] [orchestrator.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/agent/orchestrator.py)

* Create formatting adapters translating report objects to Docs content arrays and HTML teaser templates.
* Implement the stdio MCP client runner to invoke tools from child subprocesses.
* Write the `Orchestrator` flow coordinating Layer 1 through Layer 4.

#### Exit Criteria
* Successful run output rendering (HTML and markdown blocks) validated in tests.
* Integration test executes the entire pipeline using mock/dry-run MCP wrappers and verifies correct sequencing.

---

### Phase 9: CLI Interface & End-to-End Verification

#### Goals
Implement the CLI entry point commands, tie environment controls together, and validate runs end-to-end against staging targets.

#### Proposed Changes
##### [NEW] [cli.py](file:///c:/Users/Gaurav%20Kumar/Desktop/Review%20Pulse/pulse/cli.py)

* Build CLI commands: `run`, `backfill`, `dry-run`, and `status`.
* Verify credentials and system configuration profiles.
* Run end-to-end execution resulting in staging drafts and appended document sections in test environments.

#### Exit Criteria
* CLI options compile correctly on terminal startup.
* Dry-run flows parse reviews, cluster themes, call LLM, and log outputs without updating Workspace environments.
* End-to-end execution correctly creates Gmail draft with deep links pointing to the appended Google Doc section.

---

## Verification Plan

### Automated Tests
* Run unit tests on all core modules:
  ```bash
  pytest tests/
  ```
* Run type checks and linting on TypeScript servers:
  ```bash
  npm run test --prefix mcp-servers/google-docs-mcp/
  npm run test --prefix mcp-servers/gmail-mcp/
  ```

### Manual Verification
* Run CLI dry-runs to inspect LLM response formats:
  ```bash
  python pulse/cli.py dry-run --product groww
  ```
* Run a staging verification run checking resulting Google Doc outputs and Gmail draft folders:
  ```bash
  python pulse/cli.py run --product groww --iso-week 2026-W23
  ```
