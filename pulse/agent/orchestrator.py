"""
orchestrator.py — End-to-end run coordinator for the Weekly Review Pulse.

Flow
----
1.  Ledger idempotency check (skip if already completed).
2.  Ingest reviews from Google Play Store (with cache).
3.  PII scrub → embed → cluster → LLM summarise → quote validate.
4.  Build Doc blocks and email teaser.
5.  Docs MCP: find_section_by_anchor → append_section (idempotent).
6.  Gmail MCP: check_idempotency → create_draft | send_email.
7.  Record delivery details in the ledger; mark run completed.
"""
from __future__ import annotations

import json
import logging
import os
import uuid
import yaml
from datetime import datetime, date, timezone, timedelta
from typing import Any, Dict, List, Optional

from pulse.ingestion.play_store import fetch_play_store_reviews
from pulse.ingestion.normalizer import normalize_reviews
from pulse.ingestion.cache import ReviewCache
from pulse.ingestion.models import Review

from pulse.pipeline.scrubber import scrub_pii
from pulse.pipeline.embeddings import generate_embeddings
from pulse.pipeline.clustering import cluster_reviews
from pulse.pipeline.summarizer import summarize_clusters
from pulse.pipeline.quote_validator import validate_quotes

from pulse.render.doc_section import build_doc_blocks
from pulse.render.email_teaser import build_email_teaser

from pulse.ledger.store import LedgerStore
from pulse.ledger.models import RunRecord, DeliveryRecord

from pulse.agent.mcp_client import DocsClient, GmailClient

logger = logging.getLogger(__name__)

_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


# ─── Config helpers ────────────────────────────────────────────────────────────

def _load_product_config(product: str) -> Dict[str, Any]:
    path = os.path.join(_PROJECT_ROOT, "config", "products", f"{product}.yaml")
    if not os.path.exists(path):
        raise FileNotFoundError(f"Product config not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _load_pipeline_config() -> Dict[str, Any]:
    path = os.path.join(_PROJECT_ROOT, "config", "pipeline.yaml")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_iso_week_range_datetimes(iso_week: str) -> tuple[datetime, datetime]:
    """Return timezone-aware UTC start and end datetimes for a given ISO week string."""
    import re
    pattern = re.compile(r"(\d{4})-W(\d{2})")
    m = pattern.match(iso_week)
    if not m:
        raise ValueError(f"Invalid ISO week format: {iso_week!r}. Expected YYYY-Www.")
    year, week = int(m.group(1)), int(m.group(2))
    
    # Monday of that week
    start_date = date.fromisocalendar(year, week, 1)
    # Sunday of that week
    end_date = date.fromisocalendar(year, week, 7)
    
    start_dt = datetime(start_date.year, start_date.month, start_date.day, 0, 0, 0, tzinfo=timezone.utc)
    end_dt = datetime(end_date.year, end_date.month, end_date.day, 23, 59, 59, 999999, tzinfo=timezone.utc)
    return start_dt, end_dt


# ─── Orchestrator ──────────────────────────────────────────────────────────────

class Orchestrator:
    """Coordinates the full Review Pulse pipeline for a given product + ISO week."""

    def __init__(self, dry_run: bool = False, email_mode: Optional[str] = None):
        """
        Parameters
        ----------
        dry_run    : Skip all MCP writes; log outputs only.
        email_mode : Override product config email mode ('draft' | 'send').
        """
        self.dry_run = dry_run
        self.email_mode_override = email_mode
        self.ledger = LedgerStore()
        self.docs_client = DocsClient()
        self.gmail_client = GmailClient()

    def run(self, product: str, iso_week: str) -> Dict[str, Any]:
        """
        Execute the full pipeline for (product, iso_week).
        Returns an audit dict summarising the run.
        """
        product_cfg = _load_product_config(product)
        pipeline_cfg = _load_pipeline_config()

        display_name: str = product_cfg.get("display_name", product.capitalize())
        ingestion_cfg: Dict[str, Any] = product_cfg.get("ingestion", {})
        delivery_cfg: Dict[str, Any] = product_cfg.get("delivery", {})
        email_cfg: Dict[str, Any] = delivery_cfg.get("email", {})

        window_weeks: int = ingestion_cfg.get("window_weeks", 10)
        app_id: str = product_cfg.get("play_store", {}).get("app_id", "")
        doc_id: str = delivery_cfg.get("google_doc_id", "")
        recipients: List[str] = email_cfg.get("recipients", [])
        email_mode: str = (
            self.email_mode_override
            or os.environ.get("PULSE_EMAIL_MODE", "")
            or email_cfg.get("default_mode", "draft")
        )

        # Pipeline params
        umap_params: Dict[str, Any] = pipeline_cfg.get("clustering", {}).get("umap", {})
        hdbscan_params: Dict[str, Any] = pipeline_cfg.get("clustering", {}).get("hdbscan", {})
        max_themes: int = pipeline_cfg.get("summarization", {}).get("max_themes", 5)
        max_samples: int = pipeline_cfg.get("summarization", {}).get("max_samples_per_cluster", 8)

        # ── 1. Ledger idempotency check ──────────────────────────────────────
        existing = self.ledger.get_completed_run(product, iso_week)
        if existing:
            logger.info(
                f"Run for {product}/{iso_week} already completed (run_id={existing.run_id}). Skipping."
            )
            deliveries = self.ledger.get_deliveries(existing.run_id)
            return {
                "run_id": existing.run_id,
                "status": "skipped",
                "reason": "already_completed",
                "deliveries": [d.model_dump() for d in deliveries],
            }

        run_id = f"{product}-{iso_week}-{uuid.uuid4().hex[:8]}"
        run_record = RunRecord(
            run_id=run_id,
            product=product,
            iso_week=iso_week,
            status="pending",
            started_at=datetime.now(timezone.utc).isoformat(),
        )
        self.ledger.create_run(run_record)
        logger.info(f"Starting run {run_id} for {product}/{iso_week}")

        try:
            # ── 2. Ingest ─────────────────────────────────────────────────────
            logger.info("Phase 1: Ingesting reviews…")
            raw_reviews = fetch_play_store_reviews(app_id, window_weeks)
            normalized = normalize_reviews(raw_reviews)

            cache = ReviewCache()
            cache.save(
                product=product,
                date_str=iso_week,
                raw_reviews=raw_reviews,
                normalized_reviews=normalized,
            )
            logger.info(f"Ingested {len(raw_reviews)} raw → {len(normalized)} normalized reviews.")

            # Filter normalized reviews to only those belonging to the target ISO week
            start_dt, end_dt = get_iso_week_range_datetimes(iso_week)
            logger.info(f"Filtering reviews for week {iso_week} ({start_dt} to {end_dt})")
            filtered_normalized = []
            for r in normalized:
                if not r.at:
                    continue
                try:
                    r_dt = datetime.fromisoformat(r.at)
                    if r_dt.tzinfo is None:
                        r_dt = r_dt.replace(tzinfo=timezone.utc)
                    else:
                        r_dt = r_dt.astimezone(timezone.utc)
                    if start_dt <= r_dt <= end_dt:
                        filtered_normalized.append(r)
                except Exception as e:
                    logger.warning(f"Error parsing date {r.at}: {e}")
            normalized = filtered_normalized
            logger.info(f"Filtered to {len(normalized)} reviews for week {iso_week}")

            # ── 3. Scrub PII ──────────────────────────────────────────────────
            logger.info("Phase 2: Scrubbing PII…")
            scrubbed_reviews: List[Review] = [
                Review(text=scrub_pii(r.text), rating=r.rating) for r in normalized
            ]

            # ── 4. Embed + cluster ────────────────────────────────────────────
            logger.info("Phase 3: Embedding and clustering…")
            clusters = cluster_reviews(
                scrubbed_reviews,
                umap_params=umap_params,
                hdbscan_params=hdbscan_params,
                max_themes=max_themes,
                max_samples_per_cluster=max_samples,
            )
            logger.info(f"Formed {len(clusters)} clusters.")

            # ── 5. LLM summarise ──────────────────────────────────────────────
            logger.info("Phase 4: LLM summarization…")
            groq_api_key = os.environ.get("GROQ_API_KEY", "")
            if not groq_api_key:
                raise EnvironmentError("GROQ_API_KEY environment variable is not set.")
            
            summarization_cfg = pipeline_cfg.get("summarization", {})
            themes = summarize_clusters(
                clusters=clusters,
                groq_api_key=groq_api_key,
                model=summarization_cfg.get("model", "llama-3.3-70b-versatile"),
                max_tokens_per_run=summarization_cfg.get("max_tokens_per_run", 12000),
                max_output_tokens=summarization_cfg.get("max_output_tokens_per_theme", 800),
                max_samples_per_cluster=max_samples,
                request_interval_seconds=summarization_cfg.get("request_interval_seconds", 2),
                max_review_chars=pipeline_cfg.get("safety", {}).get("max_review_chars", 2000),
            )

            # ── 6. Validate quotes ────────────────────────────────────────────
            logger.info("Phase 4b: Validating quotes…")
            all_texts = [r.text for r in scrubbed_reviews]
            valid_themes = validate_quotes(themes, all_texts)

            report = {"product_display": display_name, "themes": valid_themes}

            # Save report to json file for the web server to access
            report_dir = os.path.join(_PROJECT_ROOT, "data", "reports")
            os.makedirs(report_dir, exist_ok=True)
            report_path = os.path.join(report_dir, f"{run_id}.json")
            with open(report_path, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
            logger.info(f"Saved run report to {report_path}")

            # ── 7. Render outputs ─────────────────────────────────────────────
            logger.info("Phase 3 (render): Building Doc blocks and email teaser…")
            anchor = f"{product}-{iso_week}"
            doc_blocks = build_doc_blocks(report, iso_week, window_weeks)

            # ── 8. Google Docs MCP ────────────────────────────────────────────
            doc_url = f"https://docs.google.com/document/d/{doc_id}"
            heading_id = ""

            if self.dry_run:
                logger.info("[DRY RUN] Skipping Docs MCP write.")
                logger.info(f"[DRY RUN] Would append {len(doc_blocks)} blocks to doc {doc_id}")
            else:
                if not doc_id:
                    raise ValueError("google_doc_id is not configured in product config.")

                # Idempotency: check if section already exists
                find_result = self.docs_client.find_section(doc_id, anchor)
                if find_result.get("found"):
                    logger.info(f"Section already exists for anchor {anchor}. Reusing heading_id.")
                    heading_id = find_result.get("heading_id", "")
                    doc_url = f"https://docs.google.com/document/d/{doc_id}#{heading_id}"
                else:
                    append_result = self.docs_client.append_section(doc_id, anchor, doc_blocks)
                    heading_id = append_result.get("heading_id", "")
                    doc_url = append_result.get("url", doc_url)
                    logger.info(f"Section appended. heading_id={heading_id}")

                self.ledger.record_delivery(
                    DeliveryRecord(
                        run_id=run_id,
                        channel="google_doc",
                        external_id=heading_id or doc_id,
                        url=doc_url,
                        idempotency_key=anchor,
                    )
                )

            # ── 9. Gmail MCP ──────────────────────────────────────────────────
            email_key = f"{product}-{iso_week}-email"
            email_content = build_email_teaser(report, iso_week, window_weeks, doc_url)
            message_id = ""
            draft_id = ""

            if self.dry_run:
                logger.info("[DRY RUN] Skipping Gmail MCP write.")
                logger.info(f"[DRY RUN] Subject: {email_content['subject']}")
            else:
                idem_result = self.gmail_client.check_idempotency(email_key)
                if idem_result.get("already_sent"):
                    logger.info(f"Email already sent for key {email_key}. Skipping.")
                    message_id = idem_result.get("message_id", "")
                    draft_id = idem_result.get("draft_id", "")
                else:
                    if email_mode == "send":
                        send_result = self.gmail_client.send_email(
                            to=recipients,
                            subject=email_content["subject"],
                            html_body=email_content["html_body"],
                            text_body=email_content["text_body"],
                            idempotency_key=email_key,
                        )
                        message_id = send_result.get("message_id", "")
                        logger.info(f"Email sent. message_id={message_id}")
                    else:
                        draft_result = self.gmail_client.create_draft(
                            to=recipients,
                            subject=email_content["subject"],
                            html_body=email_content["html_body"],
                            text_body=email_content["text_body"],
                            idempotency_key=email_key,
                        )
                        draft_id = draft_result.get("draft_id", "")
                        logger.info(f"Email draft created. draft_id={draft_id}")

                self.ledger.record_delivery(
                    DeliveryRecord(
                        run_id=run_id,
                        channel="gmail",
                        external_id=message_id or draft_id or "unknown",
                        url=None,
                        idempotency_key=email_key,
                    )
                )

            # ── 10. Mark completed ────────────────────────────────────────────
            if not self.dry_run:
                self.ledger.mark_completed(run_id, len(normalized), window_weeks)

            return {
                "run_id": run_id,
                "product": product,
                "iso_week": iso_week,
                "status": "dry_run" if self.dry_run else "completed",
                "review_count": len(normalized),
                "window_weeks": window_weeks,
                "themes_count": len(valid_themes),
                "doc_delivery": {
                    "document_id": doc_id,
                    "section_anchor": anchor,
                    "heading_id": heading_id,
                    "url": doc_url,
                },
                "email_delivery": {
                    "mode": email_mode,
                    "message_id": message_id,
                    "draft_id": draft_id,
                    "idempotency_key": email_key,
                },
            }

        except Exception as exc:
            logger.exception(f"Run {run_id} failed: {exc}")
            if not self.dry_run:
                self.ledger.mark_failed(run_id, str(exc))
            raise
        finally:
            try:
                deleted_run_ids = self.ledger.delete_runs_older_than_days(21)
                for deleted_id in deleted_run_ids:
                    report_path = os.path.join(_PROJECT_ROOT, "data", "reports", f"{deleted_id}.json")
                    if os.path.exists(report_path):
                        os.remove(report_path)
                        logger.info(f"Deleted outdated report file: {report_path}")
            except Exception as e:
                logger.error(f"Error during historical runs cleanup: {e}")
