# Groww Review Analyzer 🚀

Groww Review Analyzer is an automated weekly intelligence dashboard that retrieves, clusters, and analyzes Google Play Store reviews for the **Groww** platform. 

It generates structured, week-specific reports that are appended to a running Google Doc and compiles teaser notification drafts in Gmail. The project is built on clean architectural layers, utilizing local embeddings, semantic density clustering, LLM summarization, and a local visual dashboard SPA.

---

## 📺 Walkthrough & Demo

Below is the walkthrough video of the dashboard showing human-friendly weeks, card expansions, star ratings, and interactive Gmail teaser draft generation:
https://github.com/Gaurav0801Rai/groww-review-analyzer/blob/main/dashboard_interactive_demo.mp4
<video src="dashboard_interactive_demo.mp4" width="100%" controls autoplay loop muted></video>

---

## 🏗️ System Architecture

The project is structured into modular logical layers:

* **Layer 1: Ingestion & Normalizer** (`pulse/ingestion/`)
  * Scrapes public reviews from the Google Play Store for a rolling window of weeks.
  * Captures publication timestamps and filters reviews strictly by the target ISO week's date range (Monday to Sunday UTC) to ensure distinct, week-specific data outputs.
  * Normalizes and cleans reviews (checks language, minimum word counts, strips emojis, etc.).
* **Layer 2: Reasoning & Analysis** (`pulse/pipeline/`)
  * **Scrubber**: Redacts PII (Emails, Indian format phone numbers, Aadhaar/PAN sequences).
  * **Embeddings**: Generates embeddings locally using the fast `BAAI/bge-small-en-v1.5` SentenceTransformer model (eliminating external API overhead/costs).
  * **Clustering**: Groups feedback semantically using **UMAP** and **HDBSCAN**.
  * **LLM Summarization**: Uses Groq (`llama-3.3-70b-versatile`) to summarize themes, pull verbatim quotes, and propose action ideas.
  * **Quote Validator**: Cross-references quotes against source reviews to prevent LLM hallucinations.
* **Layer 3: Output Renderers** (`pulse/render/`)
  * Builds formatted document blocks for Google Docs and teasers for Gmail.
* **Layer 4: Delivery Client & MCP Servers** (`pulse/agent/` and `mcp-servers/`)
  * Communicates with dedicated Docs and Gmail Model Context Protocol (MCP) servers using stdio transport, keeping OAuth credentials secure.
* **Web Dashboard & API Server** (`pulse/server.py` and `web/`)
  * Built with FastAPI and Uvicorn. Exposes API endpoints for run management.
  * Hosts a premium, glassmorphism frontend single-page app (SPA) branded with the Groww green-and-blue circle.
  * Dynamically restricts sidebar history list to only show completed runs from the last 3 completed ISO weeks.
* **Ledger Store & Cleanup** (`pulse/ledger/`)
  * SQLite database (`data/pulse_ledger.db`) tracks run statuses and deliveries.
  * Automatically prunes database entries and JSON reports older than 21 days upon pipeline completion to maintain a tidy sliding window footprint.

---

## ⚙️ Quick Start

### 1. Requirements & Setup
Clone the repository and install the Python dependencies:
```bash
pip install -r requirements.txt
```

Create a `.env` file at the root with your API keys:
```env
GROQ_API_KEY="your_groq_api_key_here"
```

Configure your Docs and Gmail credentials in `config/mcp/` as per the `.env.example` configurations inside the provided MCP servers.

---

## 🚀 Running the System

### 1. Start the Web Dashboard
Launch the FastAPI server:
```bash
python -m pulse.server
```
Navigate to:
👉 **[http://127.0.0.1:8000](http://127.0.0.1:8000)**

From the dashboard, you can browse reports, expand cards to view action items and ratings, trigger runs, and click **"Approve & Send Email Draft"** to instantly push drafts to Gmail.

### 2. Run Pipeline via CLI
To manually trigger a pipeline run:
```bash
# Analyze the previous complete week
python -m pulse.cli run --product groww

# Analyze a specific ISO week
python -m pulse.cli run --product groww --iso-week 2026-W23

# Run a dry-run (skipping Docs & Gmail MCP writes)
python -m pulse.cli dry-run --product groww --iso-week 2026-W22
```

### 3. Running Tests
Run automated unit tests to verify stability:
```bash
python -m pytest tests/
```
