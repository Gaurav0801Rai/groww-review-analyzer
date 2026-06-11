# Problem Statement: Weekly Product Review Pulse

## Overview
We are building an automated weekly "pulse" system that compiles public Google Play Store reviews for the **Groww** platform into a structured one-page insight report. These reports are delivered to stakeholders through Google Workspace using the **Model Context Protocol (MCP)**. 

All writes to Google Docs and emails sent via Gmail will go through dedicated MCP servers rather than direct, ad hoc API calls embedded in the agent. **The MCP servers (Google Docs MCP and Gmail MCP) will be created, configured, and provided as part of this project codebase.**

### Supported Platform (Initial Scope)
* **Groww** (Google Play Store only)

---

## Objective
Provide product, support, and leadership teams with a repeatable, weekly snapshot of customer sentiment from Google Play Store reviews. The system identifies key themes, extracts representative quotes, and proposes actionable ideas, eliminating manual copy-pasting or maintaining custom spreadsheets.

---

## System Architecture & Concerns
The internal codebase is modularized according to the following concerns:

| Concern | Responsibility | Location |
| :--- | :--- | :--- |
| **Data Retrieval** | Google Play Store review scraper | Ingestion modules |
| **Reasoning** | Clustering + LLM summarization (naming themes, pulling quotes, proposing actions) | Analysis modules |
| **Output Generation** | Formatting reports for Docs and generating HTML/text for Gmail | Rendering modules |
| **Human Delivery** | Interfacing exclusively with Google Docs & Gmail MCP servers | MCP client integration |
| **Web Dashboard** | Local Groww Review Analyzer UI + FastAPI server | `web/` and `pulse/server.py` |

> [!IMPORTANT]
> The agent functions as an MCP host/client. It does not embed Google credentials or call the Docs/Gmail REST APIs directly for delivery; it communicates with the custom MCP servers developed and provided in this repository.

---

## What the System Does
1. **Ingest & Filter Reviews**: Pull public Google Play Store reviews for Groww from a rolling window and filter them strictly to the target ISO week's publication dates to prevent duplicate analysis across weeks.
2. **Analyze & Cluster**: Group feedback using embeddings and density-based clustering (e.g., UMAP + HDBSCAN). An LLM is then used to name themes, extract verbatim quotes, and propose action items.
3. **Validate Quotes**: Run strict validation to ensure that all extracted quotes appear exactly as verbatim text in the raw reviews.
4. **Deliver Outputs**:
   * **Google Docs MCP**: Append the weekly report as a new dated section to a single running document (e.g., *Weekly Review Pulse — Groww*). This document acts as the system of record.
   * **Gmail MCP**: Send a brief stakeholder email teaser containing a deep link directly to the new section in the Google Doc, avoiding duplicates of the full report in email.
5. **Web Dashboard SPA**: Expose a visual dashboard ("Groww Review Analyzer") to browse past runs, expand collapsible theme cards to view star ratings and action items, trigger runs, and manually generate draft emails.
6. **Auto-Cleanup**: Prune local database records and report files older than 3 weeks (21 days) upon pipeline completion to maintain a sliding window.

---

## Key Requirements

### 1. Project-Provided MCP Servers
The custom MCP servers for Google Docs and Gmail must be implemented and provided within this project, containing tools for:
* Google Docs: Creating/appending sections, writing headings, inserting bullet lists, and retrieving header links.
* Gmail: Creating drafts and sending emails with rich HTML/text formatting.

### 2. MCP-Based Delivery
All document updates and email drafting/sending must run exclusively via these project-provided MCP servers' tools (e.g., document batch update and draft creation flows).

### 3. Weekly Cadence & CLI
The system is designed to run once per week (e.g., scheduled Monday morning IST). A Command Line Interface (CLI) must be provided to backfill data for any specific ISO week.

### 4. Idempotent Runs
Re-running the tool for the same ISO week must not result in duplicate document sections or multiple email sends. This is enforced via stable section anchors in Google Docs and a run-scoped idempotency check on email.

### 5. Auditability
Each run must record delivery identifiers (such as the document heading link or email message IDs) and enough execution metadata to answer: *"What was sent when, for which week?"*

### 6. Safety & Quality
* **PII Scrubbing**: Perform PII (Personally Identifiable Information) scrubbing on review text before LLM analysis and before publication.
* **Prompt Injection Defense**: Treat review texts strictly as data, never as system instructions.
* **Token/Cost Limits**: Impose hard cost and token limits per run.

---

## Stakeholder Value Map

| Audience | Value / Use Case |
| :--- | :--- |
| **Product** | Prioritize roadmap from recurring feature requests and UX pain points. |
| **Support** | Spot repeating complaints, quality issues, and sudden spikes in bug reports. |
| **Leadership** | Get a fast, high-level health snapshot tied directly to the customer voice. |

---

## Non-Goals
* Building a generic Google Workspace integration product beyond the specific Doc append and Gmail send actions.
* Creating real-time streaming analytics (a local lightweight FastAPI web dashboard is provided to browse runs and trigger tasks, while the Google Doc remains the official system of record).
* Supporting Apple App Store or social media sources (Twitter, Reddit, etc.) in the initial scope.
* Storing Google OAuth secrets in the agent codebase—credentials belong in the configuration of the provided MCP servers.

---

## Sample Output (Illustrative)

### **Groww — Weekly Review Pulse**
* **Period**: Last 8–12 weeks (rolling window)

#### **Top Themes**
* **App performance & bugs**: Lag, crashes during trading hours; login/session timeouts.
* **Customer support friction**: Slow response times; unresolved tickets.
* **UX & feature gaps**: Confusing navigation for portfolio insights; missing advanced analytics.

#### **Real User Quotes**
* *"The app freezes exactly when the market opens, very frustrating."*
* *"Support takes days to reply and doesn't solve the issue."*
* *"Good for beginners but lacks detailed analysis tools."*

#### **Action Ideas**
* **Stabilize peak-time performance**: Scale infrastructure during market hours; improve crash visibility.
* **Improve support SLA visibility**: Show expected response times in-app; implement ticket status tracking.
* **Enhance power-user features**: Build advanced portfolio analytics; clarify navigation for investments.

---

## Delivery Expectations
* **Document Update**: Each execution adds a clearly labeled and dated section (e.g., ISO week labeled) to the running Groww Google Doc.
* **Teaser Email**: The email sent to stakeholders is a brief teaser summary containing the top themes and a **"Read full report"** link that points directly to the newly created section in the Google Doc.
* **Environment Configuration**: Staging and development environments will default to creating **draft-only** emails until explicit production send is enabled.
* **Dashboard Display**: The web dashboard sidebar is restricted via API to only show completed runs from the last 3 completed ISO weeks relative to the current local system date, matching the 21-day auto-cleanup policy.
