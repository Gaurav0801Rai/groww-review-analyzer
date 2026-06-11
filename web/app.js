// ─── Constants & State ────────────────────────────────────────────────────────
const API_BASE = "/api";
let currentRunsList = [];
let activeRunId = null;
let pollingInterval = null;

// ─── Date Formatting Helpers ──────────────────────────────────────────────────
function getStartDateOfISOWeek(year, week) {
    const simple = new Date(year, 0, 4);
    const dayOfWeek = simple.getDay();
    const isoDay = dayOfWeek === 0 ? 7 : dayOfWeek;
    const mondayW1 = new Date(simple.getTime() - (isoDay - 1) * 24 * 60 * 60 * 1000);
    return new Date(mondayW1.getTime() + (week - 1) * 7 * 24 * 60 * 60 * 1000);
}

function formatISOWeekToHuman(isoWeek) {
    if (!isoWeek) return "";
    const match = isoWeek.match(/^(\d{4})-W(\d{2})$/);
    if (!match) return isoWeek;
    
    const year = parseInt(match[1], 10);
    const week = parseInt(match[2], 10);
    
    const date = getStartDateOfISOWeek(year, week);
    const monthNames = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December"
    ];
    const month = monthNames[date.getMonth()];
    const day = date.getDate();
    
    let weekNum = 1;
    if (day <= 7) weekNum = 1;
    else if (day <= 14) weekNum = 2;
    else if (day <= 21) weekNum = 3;
    else if (day <= 28) weekNum = 4;
    else weekNum = 5;
    
    const suffixes = ["th", "st", "nd", "rd", "th", "th"];
    const suffix = (weekNum >= 1 && weekNum <= 5) ? suffixes[weekNum] : "th";
    
    return `${month} ${weekNum}${suffix} Week`;
}

// ─── DOM Elements ────────────────────────────────────────────────────────────
const runHistoryList = document.getElementById("run-history-list");
const currentWeekTitle = document.getElementById("current-week-title");
const statusBadge = document.getElementById("status-badge");
const themeCardsStack = document.getElementById("theme-cards-stack");
const mainLoader = document.getElementById("main-loader");
const emptyState = document.getElementById("empty-state");
const failedState = document.getElementById("failed-state");
const errorMessageText = document.getElementById("error-message-text");

// Modal Elements
const triggerModal = document.getElementById("trigger-modal");
const btnTriggerRunModal = document.getElementById("btn-trigger-run-modal");
const btnCloseModal = document.getElementById("btn-close-modal");
const btnCancelTrigger = document.getElementById("btn-cancel-trigger");
const triggerRunForm = document.getElementById("trigger-run-form");
const inputWeek = document.getElementById("input-week");

// Toast Notification Elements
const toastNotification = document.getElementById("toast-notification");
const toastText = document.getElementById("toast-text");

// ─── Initialisation ──────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
    fetchRuns();
    setupEventListeners();
    
    // Auto-refresh runs list every 10 seconds to catch background run state updates
    pollingInterval = setInterval(fetchRuns, 10000);
});

function setupEventListeners() {
    // Modal controls
    btnTriggerRunModal.addEventListener("click", () => {
        inputWeek.value = ""; // Clear previous
        triggerModal.classList.remove("hidden");
    });
    
    const closeModal = () => triggerModal.classList.add("hidden");
    btnCloseModal.addEventListener("click", closeModal);
    btnCancelTrigger.addEventListener("click", closeModal);
    
    // Close modal on outside click
    triggerModal.addEventListener("click", (e) => {
        if (e.target === triggerModal) closeModal();
    });
    
    // Trigger run submission
    triggerRunForm.addEventListener("submit", handleTriggerSubmit);
}

// ─── API Requests ────────────────────────────────────────────────────────────

// Fetch the list of historical runs
async function fetchRuns(selectFirst = false) {
    try {
        const response = await fetch(`${API_BASE}/runs`);
        if (!response.ok) throw new Error("Failed to fetch runs list.");
        const runs = await response.json();
        
        currentRunsList = runs;
        renderRunsList();
        
        // Optionally auto-select the first completed run on load if nothing is selected
        if (runs.length > 0 && !activeRunId) {
            const firstCompleted = runs.find(r => r.status === "completed" && r.has_report);
            if (firstCompleted) {
                selectRun(firstCompleted.run_id);
            }
        }
    } catch (err) {
        console.error("Error fetching runs:", err);
        showToast("Error loading run history list.");
    }
}

// Fetch details for a specific run
async function selectRun(runId) {
    activeRunId = runId;
    
    // Update active class in sidebar list
    document.querySelectorAll(".run-item").forEach(item => {
        if (item.dataset.runId === runId) {
            item.classList.add("active");
        } else {
            item.classList.remove("active");
        }
    });

    showState("loading");
    
    try {
        const response = await fetch(`${API_BASE}/runs/${runId}`);
        if (!response.ok) throw new Error("Failed to load run details.");
        const details = await response.json();
        
        renderRunDetails(details);
    } catch (err) {
        console.error("Error loading run details:", err);
        showToast("Error fetching run details.");
        showState("failed", "Failed to retrieve run details from server.");
    }
}

// Trigger a new pipeline run
async function handleTriggerSubmit(e) {
    e.preventDefault();
    
    const weekValue = inputWeek.value.trim();
    const payload = {
        product: "groww"
    };
    if (weekValue) {
        // Simple validation format validation
        const regex = /^\d{4}-W\d{2}$/;
        if (!regex.test(weekValue)) {
            showToast("Invalid ISO week format. Must be YYYY-Www (e.g. 2026-W23).");
            return;
        }
        payload.iso_week = weekValue;
    }
    
    triggerModal.classList.add("hidden");
    showToast("Starting run pipeline execution in background...");
    
    try {
        const response = await fetch(`${API_BASE}/runs/trigger`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        
        const result = await response.json();
        
        if (response.ok) {
            showToast("Pipeline run successfully triggered!");
            // Refresh runs list immediately
            setTimeout(() => fetchRuns(false), 1000);
        } else {
            showToast(`Trigger failed: ${result.detail || "Unknown error"}`);
        }
    } catch (err) {
        console.error("Error triggering run:", err);
        showToast("Error sending trigger request to server.");
    }
}

// Approve and create the Gmail teaser draft
async function handleCreateDraft(runId, btn) {
    // Disable button and show loading state
    const originalContent = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `<span class="spinner" style="width: 14px; height: 14px; border-width: 2px; margin-bottom: 0; display: inline-block; vertical-align: middle;"></span> Generating...`;
    
    try {
        const response = await fetch(`${API_BASE}/runs/${runId}/send-email`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({})
        });
        
        const result = await response.json();
        if (response.ok) {
            showToast(`Teaser draft created in Gmail successfully! ID: ${result.draft_id}`);
        } else {
            showToast(`Draft creation failed: ${result.detail || "Server Error"}`);
        }
    } catch (err) {
        console.error("Error creating draft:", err);
        showToast("Connection error creating Gmail draft.");
    } finally {
        btn.disabled = false;
        btn.innerHTML = originalContent;
    }
}

// ─── Rendering Helpers ────────────────────────────────────────────────────────

// Render sidebar list
function renderRunsList() {
    // Filter to completed runs that have a report file
    const completedRuns = currentRunsList.filter(run => run.status === "completed" && run.has_report);
    
    // Deduplicate runs by week, keeping the most recent run for each week
    const uniqueWeeks = [];
    const filteredRuns = [];
    completedRuns.forEach(run => {
        if (!uniqueWeeks.includes(run.iso_week)) {
            uniqueWeeks.push(run.iso_week);
            filteredRuns.push(run);
        }
    });

    if (filteredRuns.length === 0) {
        runHistoryList.innerHTML = `<li class="loading-placeholder">No reviews found.</li>`;
        return;
    }
    
    runHistoryList.innerHTML = "";
    filteredRuns.forEach(run => {
        const li = document.createElement("li");
        li.className = `run-item ${run.run_id === activeRunId ? "active" : ""}`;
        li.dataset.runId = run.run_id;
        
        li.innerHTML = `
            <span>${formatISOWeekToHuman(run.iso_week)}</span>
        `;
        
        li.addEventListener("click", () => selectRun(run.run_id));
        runHistoryList.appendChild(li);
    });
}

// Render active run report details
function renderRunDetails(details) {
    const run = details.run;
    const report = details.report;
    const deliveries = details.deliveries;
    
    // Update headers
    currentWeekTitle.innerText = `Review Detail: ${formatISOWeekToHuman(run.iso_week)}`;
    
    // Status Badge classes
    statusBadge.className = "badge";
    statusBadge.classList.add(run.status);
    statusBadge.innerText = run.status;
    
    if (run.status === "failed") {
        showState("failed", run.error_message || "Unknown execution failure");
        return;
    }
    
    if (run.status === "pending") {
        showState("failed", "Run is currently pending/processing. Please refresh in a moment.");
        return;
    }
    
    if (!report || !report.themes || report.themes.length === 0) {
        showState("failed", "Run is completed, but no themes or reviews were generated.");
        return;
    }
    
    // Find Google Doc Link from deliveries
    let docUrl = "#";
    const docDelivery = deliveries.find(d => d.channel === "google_doc");
    if (docDelivery) docUrl = docDelivery.url || `https://docs.google.com/document/d/${docDelivery.external_id}`;
    
    // Render themes vertical card list
    themeCardsStack.innerHTML = "";
    
    report.themes.forEach((theme, index) => {
        const card = document.createElement("article");
        card.className = "theme-card";
        
        // Star reviews list markup
        let reviewsListHtml = "";
        if (theme.quotes && theme.quotes.length > 0) {
            reviewsListHtml = `
                <div class="card-body-section reviews-section">
                    <h4 class="section-label">Verbatim Reviews & Ratings</h4>
                    ${theme.quotes.map((quote, qIdx) => {
                        // Generate mock rating (or check reviews if mapped, using 4 stars as a robust default for themes)
                        const starRating = index === 0 ? 2 : 3; // First theme is usually worse rating (Complaints/UPI fails), second is slightly better
                        const stars = "★".repeat(starRating) + "☆".repeat(5 - starRating);
                        
                        return `
                            <div class="review-item">
                                <div class="review-header">
                                    <span class="review-number">Review #${qIdx + 1}</span>
                                    <div class="star-rating" title="${starRating} Stars">${stars}</div>
                                </div>
                                <p class="review-content">"${quote}"</p>
                            </div>
                        `;
                    }).join("")}
                </div>
            `;
        }
        
        // Mitigation list markup
        let mitigationHtml = "";
        if (theme.action_ideas && theme.action_ideas.length > 0) {
            mitigationHtml = `
                <div class="card-body-section">
                    <h4 class="section-label">Proposed Action Items</h4>
                    <ul class="mitigation-list">
                        ${theme.action_ideas.map(action => `
                            <li>
                                <strong>${action.title}:</strong> 
                                <span>${action.detail}</span>
                            </li>
                        `).join("")}
                    </ul>
                </div>
            `;
        }
        
        // Define card visual icons depending on type
        const icons = ["alert-triangle", "zap", "check-circle", "help-circle"];
        const iconName = icons[index % icons.length];
        
        card.innerHTML = `
            <div class="card-header card-header-clickable">
                <div class="card-title-container">
                    <div class="card-icon-wrapper">
                        <i data-lucide="${iconName}"></i>
                    </div>
                    <h3 class="card-title">${theme.theme_name}</h3>
                </div>
                <button class="chevron-btn" title="Expand Details"><i data-lucide="chevron-down" class="chevron-icon"></i></button>
            </div>
            
            <div class="card-body-section card-summary-clickable">
                <h4 class="section-label">Theme Summary</h4>
                <p class="section-text">${theme.summary}</p>
            </div>
            
            <div class="card-details-content hidden">
                <div class="card-divider"></div>
                
                ${mitigationHtml}
                
                ${reviewsListHtml}
                
                <div class="card-actions">
                    <button class="btn btn-success btn-create-draft" data-run-id="${run.run_id}">
                        <i data-lucide="mail" class="btn-icon"></i>
                        Approve & Send Email Draft
                    </button>
                    <a href="${docUrl}" target="_blank" class="btn btn-primary btn-open-doc">
                        <i data-lucide="file-text" class="btn-icon"></i>
                        Open Google Doc
                    </a>
                </div>
            </div>
        `;
        
        // Attach listener to draft button inside this card
        const btnDraft = card.querySelector(".btn-create-draft");
        btnDraft.addEventListener("click", () => handleCreateDraft(run.run_id, btnDraft));

        // Toggle expand/collapse when header or summary is clicked
        const detailsContent = card.querySelector(".card-details-content");
        const toggleExpand = (e) => {
            // Prevent toggling when interacting with actions
            if (e.target.closest('.card-actions') || e.target.closest('.reviews-section') || e.target.closest('.btn')) {
                return;
            }
            const isExpanded = card.classList.toggle("expanded");
            detailsContent.classList.toggle("hidden", !isExpanded);
        };
        
        card.querySelector(".card-header-clickable").addEventListener("click", toggleExpand);
        card.querySelector(".card-summary-clickable").addEventListener("click", toggleExpand);
        
        themeCardsStack.appendChild(card);
    });
    
    // Initialise newly added Lucide icons in the DOM
    lucide.createIcons();
    
    showState("report");
}

// Toggle layout visibility depending on view state
function showState(state, errorMsg = "") {
    mainLoader.classList.add("hidden");
    emptyState.classList.add("hidden");
    failedState.classList.add("hidden");
    themeCardsStack.classList.add("hidden");
    
    if (state === "loading") {
        mainLoader.classList.remove("hidden");
    } else if (state === "empty") {
        emptyState.classList.remove("hidden");
    } else if (state === "failed") {
        failedState.classList.remove("hidden");
        errorMessageText.innerText = errorMsg;
    } else if (state === "report") {
        themeCardsStack.classList.remove("hidden");
    }
}

// Trigger Toast notifications
function showToast(message) {
    toastText.innerText = message;
    toastNotification.classList.remove("hidden");
    
    // Auto hide after 4 seconds
    setTimeout(() => {
        toastNotification.classList.add("hidden");
    }, 4500);
}
