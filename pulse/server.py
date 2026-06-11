"""
server.py — FastAPI backend server for the Review Pulse Web Dashboard.
Serves the static frontend files and exposes API endpoints for run management.
"""
from __future__ import annotations

import logging
import os
import threading
from typing import Dict, Any, List, Optional
from pydantic import BaseModel

from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from pulse.ledger.store import LedgerStore
from pulse.ledger.models import RunRecord
from pulse.agent.orchestrator import Orchestrator
from pulse.agent.mcp_client import GmailClient
from pulse.render.email_teaser import build_email_teaser

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("pulse.server")

app = FastAPI(
    title="Review Pulse Dashboard API",
    description="Backend API for managing weekly product review analyses.",
    version="1.0.0",
)

# Enable CORS for development ease
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPORTS_DIR = os.path.join(PROJECT_ROOT, "data", "reports")
os.makedirs(REPORTS_DIR, exist_ok=True)

# ─── API Models ────────────────────────────────────────────────────────────────

class TriggerRequest(BaseModel):
    product: str = "groww"
    iso_week: Optional[str] = None  # Defaults to previous complete week

class SendEmailRequest(BaseModel):
    recipient: Optional[str] = None  # Override recipient if provided

# ─── Background Orchestration Runner ───────────────────────────────────────────

def _run_pipeline_in_background(product: str, iso_week: Optional[str]):
    """Invokes the orchestrator run in a background task."""
    logger.info(f"[Server Background Task] Starting run for {product} ({iso_week or 'default week'})")
    try:
        orch = Orchestrator()
        result = orch.run(product=product, iso_week=iso_week)
        logger.info(f"[Server Background Task] Run completed successfully: {result.get('run_id')}")
    except Exception as e:
        logger.exception(f"[Server Background Task] Run failed: {e}")

# ─── API Endpoints ─────────────────────────────────────────────────────────────

def get_last_3_completed_weeks() -> List[str]:
    from datetime import date, timedelta
    today = date.today()
    weeks = []
    # Go back to last Monday of the previous complete week
    last_monday = today - timedelta(days=today.weekday() + 7)
    for i in range(3):
        target_monday = last_monday - timedelta(weeks=i)
        iso_cal = target_monday.isocalendar()
        weeks.append(f"{iso_cal[0]}-W{iso_cal[1]:02d}")
    return weeks

@app.get("/api/runs")
def list_runs(product: Optional[str] = "groww") -> List[Dict[str, Any]]:
    """Returns a list of all historical runs."""
    try:
        store = LedgerStore()
        runs = store.list_runs(product=product, limit=50)
        
        allowed_weeks = get_last_3_completed_weeks()
        logger.info(f"Enforcing dashboard sliding window. Allowed weeks: {allowed_weeks}")
        
        result = []
        for run in runs:
            # Skip runs that do not fall in the last 3 completed weeks
            if run.iso_week not in allowed_weeks:
                continue
                
            # Check if report JSON exists
            report_path = os.path.join(REPORTS_DIR, f"{run.run_id}.json")
            has_report = os.path.exists(report_path)
            
            # Get deliveries
            deliveries = store.get_deliveries(run.run_id)
            delivery_list = [d.model_dump() for d in deliveries]
            
            run_data = run.model_dump()
            run_data["has_report"] = has_report
            run_data["deliveries"] = delivery_list
            result.append(run_data)
            
        store.close()
        return result
    except Exception as e:
        logger.exception(f"Failed to list runs: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/runs/{run_id}")
def get_run_details(run_id: str) -> Dict[str, Any]:
    """Returns details and the parsed theme report for a given run ID."""
    try:
        store = LedgerStore()
        run = store.get_run(run_id)
        if not run:
            store.close()
            raise HTTPException(status_code=404, detail=f"Run {run_id} not found in database.")
            
        deliveries = store.get_deliveries(run_id)
        store.close()
        
        # Load theme report if exists
        report_data = None
        report_path = os.path.join(REPORTS_DIR, f"{run_id}.json")
        if os.path.exists(report_path):
            import json
            try:
                with open(report_path, "r", encoding="utf-8") as f:
                    report_data = json.load(f)
            except Exception as e:
                logger.error(f"Failed to read report file {report_path}: {e}")
                
        return {
            "run": run.model_dump(),
            "deliveries": [d.model_dump() for d in deliveries],
            "report": report_data,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Failed to fetch run details for {run_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/runs/trigger")
def trigger_run(req: TriggerRequest, background_tasks: BackgroundTasks) -> Dict[str, str]:
    """Triggers the orchestrator pipeline for a product and ISO week."""
    try:
        # Check if there is already a running job for this week
        store = LedgerStore()
        existing = store.get_completed_run(req.product, req.iso_week or "")
        store.close()
        
        if existing and req.iso_week:
            raise HTTPException(
                status_code=400, 
                detail=f"Run for {req.product}/{req.iso_week} is already completed in ledger."
            )
            
        background_tasks.add_task(_run_pipeline_in_background, req.product, req.iso_week)
        return {"status": "triggered", "message": "Pipeline run started in the background."}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Failed to trigger run: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/runs/{run_id}/send-email")
def send_email_draft(run_id: str, req: SendEmailRequest) -> Dict[str, Any]:
    """Creates a Gmail teaser draft for the themes generated in a completed run."""
    try:
        # Load the run report
        report_path = os.path.join(REPORTS_DIR, f"{run_id}.json")
        if not os.path.exists(report_path):
            raise HTTPException(
                status_code=404, 
                detail=f"Theme report not found for run {run_id}. Run must be completed."
            )
            
        import json
        with open(report_path, "r", encoding="utf-8") as f:
            report = json.load(f)
            
        # Get run info from database
        store = LedgerStore()
        run = store.get_run(run_id)
        if not run:
            store.close()
            raise HTTPException(status_code=404, detail=f"Run {run_id} not found in database.")
            
        # Load doc URL from deliveries
        deliveries = store.get_deliveries(run_id)
        store.close()
        
        doc_url = ""
        for d in deliveries:
            if d.channel == "google_doc":
                doc_url = d.url or ""
                break
                
        # Resolve recipient
        recipient = req.recipient
        if not recipient:
            # Fall back to product config
            from pulse.agent.orchestrator import _load_product_config
            product_cfg = _load_product_config(run.product)
            recipients = product_cfg.get("delivery", {}).get("email", {}).get("recipients", [])
            recipient = recipients[0] if recipients else ""
            
        if not recipient:
            raise HTTPException(
                status_code=400, 
                detail="No recipient configured in groww.yaml or supplied in request."
            )
            
        # Build email teaser content
        window_weeks = run.window_weeks or 10
        email_content = build_email_teaser(report, run.iso_week, window_weeks, doc_url)
        
        # Create draft via GmailClient
        gmail = GmailClient()
        email_key = f"{run.product}-{run.iso_week}-email-manual-{run_id[:6]}"
        
        draft_result = gmail.create_draft(
            to=[recipient],
            subject=email_content["subject"],
            html_body=email_content["html_body"],
            text_body=email_content["text_body"],
            idempotency_key=email_key,
        )
        
        return {
            "status": "success",
            "message": "Gmail teaser draft created successfully.",
            "recipient": recipient,
            "draft_id": draft_result.get("draft_id"),
            "server_response": draft_result.get("server_response"),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Failed to create email draft: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ─── Serve Static Frontend Files ───────────────────────────────────────────────

# Mount the static web folder at root.
# Make sure the 'web' folder exists first.
web_dir = os.path.join(PROJECT_ROOT, "web")
os.makedirs(web_dir, exist_ok=True)

# Mount the static directory
app.mount("/", StaticFiles(directory=web_dir, html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    # Use port 8000 by default
    uvicorn.run("pulse.server:app", host="127.0.0.1", port=8000, reload=True)
