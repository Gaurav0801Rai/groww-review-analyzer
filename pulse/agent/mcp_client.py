"""
mcp_client.py — HTTP client wrapper that calls the external FastAPI MCP server
deployed on Railway (or running locally).

The orchestrator calls these helpers instead of importing Google API clients
directly, keeping Google OAuth entirely inside the remote FastAPI server.

Server endpoints:
  POST /append_to_doc      — appends text to a Google Doc
  POST /create_email_draft — creates a Gmail draft
"""
from __future__ import annotations

import json
import logging
import os
import urllib.request
import urllib.error
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ─── Server URL ─────────────────────────────────────────────────────────────────
# Set via environment variable or config; defaults to local dev
MCP_SERVER_URL = os.environ.get(
    "MCP_SERVER_URL",
    "http://127.0.0.1:8000",
).rstrip("/")


def _http_post(endpoint: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Make a POST request to the FastAPI MCP server.
    Uses stdlib urllib so we don't add a `requests` dependency.
    """
    url = f"{MCP_SERVER_URL}{endpoint}"
    data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    logger.info(f"[MCP HTTP] POST {url}")
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            body = response.read().decode("utf-8")
            return json.loads(body)
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8", errors="replace")
        logger.error(f"[MCP HTTP] {e.code} from {url}: {error_body}")
        raise RuntimeError(
            f"MCP server returned HTTP {e.code}: {error_body}"
        ) from e
    except urllib.error.URLError as e:
        logger.error(f"[MCP HTTP] Connection error to {url}: {e.reason}")
        raise RuntimeError(
            f"Cannot reach MCP server at {url}: {e.reason}. "
            f"Set MCP_SERVER_URL env var to your Railway URL."
        ) from e


# ─── Public helpers (called by orchestrator) ───────────────────────────────────

class DocsClient:
    """Wraps the Google Docs operations via the FastAPI MCP server."""

    def find_section(self, document_id: str, anchor: str) -> Dict[str, Any]:
        """
        The FastAPI server doesn't have a find_section endpoint,
        so we return found=False and let append_section always run.
        The Google Docs API will simply append — idempotency is handled
        by the orchestrator's ledger.
        """
        logger.info(f"[DocsClient] find_section_by_anchor: {anchor} (delegated to ledger)")
        return {"found": False, "heading_id": "", "url_fragment": ""}

    def append_section(
        self, document_id: str, anchor: str, blocks: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """
        Converts structured blocks into a formatted text string and calls
        the FastAPI /append_to_doc endpoint.
        """
        logger.info(f"[DocsClient] append_section: {anchor} ({len(blocks)} blocks)")

        # Convert structured blocks to formatted text for the append_to_doc endpoint
        text_parts: List[str] = []
        for block in blocks:
            btype = block.get("type", "paragraph")
            btext = block.get("text", "")

            if btype == "heading1":
                text_parts.append(f"\n{'=' * 60}")
                text_parts.append(btext)
                text_parts.append(f"{'=' * 60}")
            elif btype == "heading2":
                text_parts.append(f"\n--- {btext} ---")
            elif btype == "bullet":
                text_parts.append(f"  • {btext}")
            else:  # paragraph
                text_parts.append(btext)

        content = "\n".join(text_parts) + "\n\n"

        result = _http_post("/append_to_doc", {
            "doc_id": document_id,
            "content": content,
        })

        # Build response matching what the orchestrator expects
        heading_id = f"heading={anchor}"
        doc_url = f"https://docs.google.com/document/d/{document_id}#{heading_id}"

        return {
            "heading_id": heading_id,
            "revision_id": "",
            "url": doc_url,
            "server_response": result,
        }

    def get_url(self, document_id: str, heading_id: Optional[str] = None) -> str:
        base = f"https://docs.google.com/document/d/{document_id}"
        return f"{base}#{heading_id}" if heading_id else base


class GmailClient:
    """Wraps the Gmail operations via the FastAPI MCP server."""

    def check_idempotency(self, idempotency_key: str) -> Dict[str, Any]:
        """
        Idempotency is handled by the orchestrator's ledger (LedgerStore),
        not by the FastAPI server. Always returns not-yet-sent.
        """
        logger.info(f"[GmailClient] check_idempotency: {idempotency_key} (delegated to ledger)")
        return {"already_sent": False}

    def create_draft(
        self,
        to: List[str],
        subject: str,
        html_body: str,
        text_body: str,
        idempotency_key: str,
    ) -> Dict[str, Any]:
        """
        Calls the FastAPI /create_email_draft endpoint.
        The FastAPI server expects: { to, subject, body }
        We send the plain-text body since the server uses EmailMessage.set_content().
        """
        logger.info(f"[GmailClient] create_draft: key={idempotency_key}")

        # The FastAPI server accepts a single 'to' string, not a list
        # Send to the first recipient (server limitation)
        recipient = to[0] if to else ""

        result = _http_post("/create_email_draft", {
            "to": recipient,
            "subject": subject,
            "body": text_body,
        })

        draft_id = ""
        if isinstance(result, dict):
            data = result.get("data", {})
            draft_id = data.get("id", "") if isinstance(data, dict) else ""

        return {"draft_id": draft_id, "server_response": result}

    def send_email(
        self,
        to: List[str],
        subject: str,
        html_body: str,
        text_body: str,
        idempotency_key: str,
    ) -> Dict[str, Any]:
        """
        The FastAPI server only supports create_draft, not direct send.
        We fall back to creating a draft and logging it.
        """
        logger.warning(
            f"[GmailClient] send_email requested but FastAPI server only supports drafts. "
            f"Creating draft instead for key={idempotency_key}"
        )
        result = self.create_draft(to, subject, html_body, text_body, idempotency_key)
        return {"message_id": result.get("draft_id", ""), "fell_back_to_draft": True}
