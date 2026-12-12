import {
  apiRequest,
  escapeHtml,
  formatSalary,
  logout,
  renderFitRing,
  requireRoleGuard,
  showToast,
  spawnXpBurst,
} from "./api.js";
import {
  decryptDirectMessage,
  decryptVaultText,
  encryptDirectMessage,
  encryptVaultText,
  getPublicKeyFingerprint,
  hasUnlockedKeys,
  unlockUserKeys,
} from "./crypto.js";

const STAGES = [
  { id: "wishlist", label: "✨ Wishlist", color: "#9aa7c7" },
  { id: "applied", label: "🚀 Applied", color: "#00f0ff" },
  { id: "screening", label: "📞 Screening", color: "#9d5cff" },
  { id: "interview", label: "🔥 Interview", color: "#ff2bd6" },
  { id: "offer", label: "🏆 Offer", color: "#00ff9d" },
];

const FULL_TRACK_STEPS = ["wishlist", "applied", "screening", "interview", "offer", "accepted"];

let currentUser = null;
let applications = [];
let schedulesCache = [];
let momentum = null;
let jobsCache = [];
let contactsCache = [];
let activePeer = null;
let editingAppId = null;
let activeTrackAppId = null;

function refreshKeyBanner() {
  const unlocked = hasUnlockedKeys();
  const pill = document.getElementById("e2ee-status-pill");
  const banner = document.getElementById("unlock-banner");
  if (unlocked) {
    pill.className = "pill pill-emerald";
    pill.textContent = "🔐 E2EE Unlocked";
    banner.classList.add("hidden");
  } else {
    pill.className = "pill pill-amber";
    pill.textContent = "🔒 Vault Locked";
    banner.classList.remove("hidden");
  }
}

function relativeTimeLabel(isoStr) {
  const dt = new Date(isoStr);
  const diffHours = Math.round((dt.getTime() - Date.now()) / 3600000);
  if (diffHours < -24) return `${Math.abs(Math.round(diffHours / 24))}d ago`;
  if (diffHours < 0) return "Earlier today";
  if (diffHours < 24) return `In ${Math.max(1, diffHours)}h`;
  return `In ${Math.round(diffHours / 24)}d`;
}

async function loadApplications() {
  const res = await apiRequest("/api/applications");
  applications = res.applications || [];
  momentum = res.momentum;
  renderHud();
  await renderKanban();
  renderVelocity();
  populateScheduleAppDropdown();
}

async function loadSchedules() {
  const res = await apiRequest("/api/schedules");
  schedulesCache = res.schedules || [];
  renderSchedulesTab();
}

function populateScheduleAppDropdown() {
  const sel = document.getElementById("sched-app-id");
  if (!sel) return;
  if (!applications.length) {
    sel.innerHTML = `<option value="">Track an application first</option>`;
    return;
  }
  sel.innerHTML = applications
    .map((a) => `<option value="${a.id}">${escapeHtml(a.role_title)} — ${escapeHtml(a.company)}</option>`)
    .join("");
}

function renderHud() {
  if (!momentum) return;
  document.getElementById("hud-level").textContent = `Lv. ${momentum.level}`;
  document.getElementById("hud-xp").textContent = `${momentum.xp} / ${momentum.next_level_xp} XP`;
  document.getElementById("hud-streak").textContent = `${momentum.streak_days} Days 🔥`;
  document.getElementById("hud-weekly").textContent = `${momentum.weekly_progress} / ${momentum.weekly_goal} weekly goal`;
  document.getElementById("hud-interviews").textContent = momentum.interviews;
  document.getElementById("hud-schedules").textContent = `${momentum.upcoming_schedules || 0} upcoming sessions`;
  document.getElementById("hud-avg-fit").textContent = `${momentum.avg_fit}%`;
}

async function renderKanban() {
  const board = document.getElementById("kanban-board");
  const decryptedNotes = {};
  for (const app of applications) {
    decryptedNotes[app.id] = app.encrypted_notes ? await decryptVaultText(app.encrypted_notes) : "";
  }

  board.innerHTML = STAGES.map((stage) => {
    const colApps = applications.filter((a) => a.stage === stage.id);
    const cardsHtml = colApps
      .map((app) => {
        const idx = STAGES.findIndex((s) => s.id === app.stage);
        const nextStage = idx >= 0 && idx < STAGES.length - 1 ? STAGES[idx + 1] : null;
        const noteText = decryptedNotes[app.id];
        return `
          <div class="app-card" draggable="true" data-app-id="${app.id}">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
              <div>
                <div style="font-weight:700; font-size:0.92rem;">${escapeHtml(app.role_title)}</div>
                <div style="font-size:0.8rem; color:var(--neon-cyan);">${escapeHtml(app.company)}</div>
              </div>
              <span class="pill pill-emerald" style="font-size:0.7rem;">${app.fit_score}% Fit</span>
            </div>
            <div style="font-size:0.75rem; color:var(--text-secondary); margin:7px 0;">
              ${escapeHtml(app.work_mode)} • Target PKR ${Math.round(app.salary_target / 1000)}k/mo
            </div>
            <div style="display:flex; gap:5px; flex-wrap:wrap; margin-bottom:8px;">
              <span class="pill" style="font-size:0.68rem;">📍 ${app.timeline_count || 1} track steps</span>
              ${
                app.upcoming_schedules_count
                  ? `<span class="pill pill-magenta" style="font-size:0.68rem;">📅 ${app.upcoming_schedules_count} scheduled</span>`
                  : ""
              }
            </div>
            ${
              noteText
                ? `<div style="font-size:0.74rem; color:var(--text-primary); background:rgba(0,255,157,0.06); border:1px solid rgba(0,255,157,0.2); padding:6px 8px; border-radius:8px; margin-bottom:8px;">
                    🔐 ${escapeHtml(noteText.slice(0, 70))}${noteText.length > 70 ? "..." : ""}
                   </div>`
                : ""
            }
            <div style="display:flex; justify-content:space-between; align-items:center; gap:5px; flex-wrap:wrap; margin-top:8px;">
              <div style="display:flex; gap:5px;">
                <button class="btn btn-ghost btn-sm track-btn" data-id="${app.id}">📍 Full Track</button>
                <button class="btn btn-ghost btn-sm edit-note-btn" data-id="${app.id}" title="Edit E2EE Note">🔐</button>
              </div>
              <div style="display:flex; gap:5px;">
                ${
                  nextStage
                    ? `<button class="btn btn-cyan btn-sm advance-btn" data-id="${app.id}" data-next="${nextStage.id}">Advance →</button>`
                    : `<span class="pill pill-emerald">Goal!</span>`
                }
                <button class="btn btn-danger btn-sm del-app-btn" data-id="${app.id}" title="Remove">✕</button>
              </div>
            </div>
          </div>
        `;
      })
      .join("");

    return `
      <div class="kanban-col" data-stage="${stage.id}">
        <div class="kanban-col-head">
          <span style="color:${stage.color};">${stage.label}</span>
          <span class="pill">${colApps.length}</span>
        </div>
        ${cardsHtml || `<div style="color:var(--text-muted); font-size:0.78rem; padding:18px 6px; text-align:center;">Drop cards here</div>`}
      </div>
    `;
  }).join("");

  board.querySelectorAll(".app-card").forEach((card) => {
    card.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", card.dataset.appId);
    });
  });

  board.querySelectorAll(".kanban-col").forEach((col) => {
    col.addEventListener("dragover", (e) => {
      e.preventDefault();
      col.classList.add("drag-over");
    });
    col.addEventListener("dragleave", () => col.classList.remove("drag-over"));
    col.addEventListener("drop", async (e) => {
      e.preventDefault();
      col.classList.remove("drag-over");
      const appId = Number(e.dataTransfer.getData("text/plain"));
      await moveApplicationStage(appId, col.dataset.stage);
    });
  });

  board.querySelectorAll(".advance-btn").forEach((btn) => {
    btn.addEventListener("click", () => moveApplicationStage(Number(btn.dataset.id), btn.dataset.next));
  });

  board.querySelectorAll(".track-btn").forEach((btn) => {
    btn.addEventListener("click", () => openFullTrackModal(Number(btn.dataset.id)));
  });

  board.querySelectorAll(".del-app-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await apiRequest(`/api/applications/${btn.dataset.id}`, { method: "DELETE" });
      showToast("Application removed from pipeline");
      await loadApplications();
      await loadSchedules();
    });
  });

  board.querySelectorAll(".edit-note-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      editingAppId = Number(btn.dataset.id);
      const app = applications.find((a) => a.id === editingAppId);
      document.getElementById("note-modal-title").textContent = `🔐 Encrypted Note — ${app.company}`;
      document.getElementById("edit-note-text").value = app.encrypted_notes
        ? await decryptVaultText(app.encrypted_notes)
        : "";
      document.getElementById("note-modal").classList.add("open");
    });
  });
}

async function openFullTrackModal(appId) {
  activeTrackAppId = appId;
  const res = await apiRequest(`/api/applications/${appId}/track`);
  const app = res.application;
  const timeline = res.timeline || [];
  const schedules = res.schedules || [];

  document.getElementById("track-title").textContent = `${app.role_title} @ ${app.company}`;
  document.getElementById("track-sub").textContent = `${app.location} • ${app.work_mode} • Fit ${app.fit_score}% • +${app.momentum_points} XP earned`;

  const currentIdx = FULL_TRACK_STEPS.indexOf(app.stage);
  document.getElementById("track-stepper").innerHTML = FULL_TRACK_STEPS.map((st, idx) => {
    const cls = idx < currentIdx ? "done" : idx === currentIdx ? "current" : "";
    return `<div class="step-node ${cls}">${st.toUpperCase()}</div>`;
  }).join("");

  const schedBox = document.getElementById("track-schedules");
  if (!schedules.length) {
    schedBox.innerHTML = `<div style="font-size:0.82rem; color:var(--text-muted); padding:10px; border:1px dashed rgba(255,255,255,0.12); border-radius:10px;">No interviews or reminders scheduled yet for this role.</div>`;
  } else {
    schedBox.innerHTML = schedules
      .map(
        (s) => `
        <div style="padding:10px 12px; border-radius:10px; background:rgba(255,43,214,0.07); border:1px solid rgba(255,43,214,0.28); font-size:0.8rem;">
          <div style="display:flex; justify-content:space-between; gap:6px;">
            <strong>${escapeHtml(s.title)}</strong>
            <span class="pill ${s.status === "completed" ? "pill-emerald" : s.status === "cancelled" ? "pill-crimson" : "pill-cyan"}">${escapeHtml(s.status)}</span>
          </div>
          <div style="color:var(--text-secondary); margin:4px 0;">
            ${new Date(s.scheduled_at).toLocaleString()} • ${escapeHtml(s.meeting_mode)}
          </div>
          ${
            s.status === "upcoming"
              ? `<div style="display:flex; gap:6px; margin-top:6px;">
                  <button class="btn btn-emerald btn-sm track-complete-sched" data-id="${s.id}">✓ Complete (+30 XP)</button>
                  <button class="btn btn-danger btn-sm track-cancel-sched" data-id="${s.id}">Cancel</button>
                 </div>`
              : ""
          }
        </div>
      `
      )
      .join("");

    schedBox.querySelectorAll(".track-complete-sched").forEach((b) => {
      b.addEventListener("click", async () => {
        await updateScheduleStatus(Number(b.dataset.id), "completed");
        await openFullTrackModal(appId);
      });
    });
    schedBox.querySelectorAll(".track-cancel-sched").forEach((b) => {
      b.addEventListener("click", async () => {
        await updateScheduleStatus(Number(b.dataset.id), "cancelled");
        await openFullTrackModal(appId);
      });
    });
  }

  const tlBox = document.getElementById("track-timeline");
  tlBox.innerHTML = timeline
    .map(
      (ev) => `
      <div class="timeline-item">
        <div style="display:flex; justify-content:space-between; gap:8px; font-size:0.82rem;">
          <strong>${escapeHtml(ev.title)}</strong>
          <span class="pill" style="font-size:0.68rem;">${escapeHtml(ev.actor_role)}</span>
        </div>
        <div style="font-size:0.76rem; color:var(--text-secondary); margin-top:3px;">${escapeHtml(ev.details)}</div>
        <div style="font-size:0.69rem; color:var(--text-muted); margin-top:4px;">${new Date(ev.created_at).toLocaleString()}</div>
      </div>
    `
    )
    .join("");

  document.getElementById("track-modal").classList.add("open");
}

function renderSchedulesTab() {
  const box = document.getElementById("schedules-list");
  if (!box) return;
  if (!schedulesCache.length) {
    box.innerHTML = `<div style="color:var(--text-muted); padding:24px; text-align:center;">No interviews or reminders scheduled yet. Use the form on the right to schedule one!</div>`;
    return;
  }

  box.innerHTML = schedulesCache
    .map((s) => {
      const when = new Date(s.scheduled_at);
      return `
        <div class="glass-card" style="padding:16px; border-color:${s.status === "upcoming" ? "rgba(0,240,255,0.35)" : "rgba(255,255,255,0.08)"};">
          <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:10px; flex-wrap:wrap;">
            <div>
              <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:6px;">
                <span class="pill pill-magenta">${escapeHtml(s.schedule_type)}</span>
                <span class="pill ${s.status === "completed" ? "pill-emerald" : s.status === "cancelled" ? "pill-crimson" : "pill-cyan"}">
                  ${s.status === "upcoming" ? relativeTimeLabel(s.scheduled_at) : s.status.toUpperCase()}
                </span>
                <span class="pill">${escapeHtml(s.meeting_mode)} • ${s.duration_mins}m</span>
              </div>
              <h4 style="font-size:1.05rem;">${escapeHtml(s.title)}</h4>
              <div style="font-size:0.82rem; color:var(--neon-cyan);">
                ${escapeHtml(s.role_title)} @ ${escapeHtml(s.company)}
              </div>
              <div style="font-size:0.78rem; color:var(--text-secondary); margin-top:4px;">
                🕒 ${when.toLocaleString()} ${s.meeting_link ? `• <a href="${escapeHtml(s.meeting_link)}" target="_blank" rel="noopener" style="color:var(--neon-emerald); text-decoration:underline;">Join Link</a>` : ""}
              </div>
              ${s.notes ? `<div style="font-size:0.78rem; color:var(--text-muted); margin-top:6px;">${escapeHtml(s.notes)}</div>` : ""}
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button class="btn btn-ghost btn-sm sched-open-track" data-app-id="${s.application_id}">📍 Full Track</button>
              ${
                s.status === "upcoming"
                  ? `<button class="btn btn-emerald btn-sm sched-complete" data-id="${s.id}">✓ Done (+30 XP)</button>
                     <button class="btn btn-danger btn-sm sched-cancel" data-id="${s.id}">Cancel</button>`
                  : ""
              }
            </div>
          </div>
        </div>
      `;
    })
    .join("");

  box.querySelectorAll(".sched-open-track").forEach((b) => {
    b.addEventListener("click", () => openFullTrackModal(Number(b.dataset.appId)));
  });
  box.querySelectorAll(".sched-complete").forEach((b) => {
    b.addEventListener("click", () => updateScheduleStatus(Number(b.dataset.id), "completed"));
  });
  box.querySelectorAll(".sched-cancel").forEach((b) => {
    b.addEventListener("click", () => updateScheduleStatus(Number(b.dataset.id), "cancelled"));
  });
}

async function updateScheduleStatus(scheduleId, status) {
  const res = await apiRequest(`/api/schedules/${scheduleId}`, {
    method: "PUT",
    body: JSON.stringify({ status }),
  });
  if (res.xp_awarded > 0) {
    spawnXpBurst(`+${res.xp_awarded} XP • Session Completed!`);
  } else {
    showToast(`Schedule updated (${status})`);
  }
  await loadSchedules();
  await loadApplications();
}

async function moveApplicationStage(appId, stage) {
  const app = applications.find((a) => a.id === appId);
  if (!app || app.stage === stage) return;
  try {
    const res = await apiRequest(`/api/applications/${appId}`, {
      method: "PUT",
      body: JSON.stringify({ stage }),
    });
    if (res.xp_awarded > 0) {
      spawnXpBurst(`+${res.xp_awarded} XP • ${stage.toUpperCase()}!`);
    }
    await loadApplications();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderVelocity() {
  if (!momentum) return;
  const events = [...(momentum.events || [])].reverse();
  const chart = document.getElementById("velocity-chart");
  const maxPts = Math.max(40, ...events.map((e) => e.points));

  chart.innerHTML = (events.length ? events : [{ points: 25, summary: "Start" }])
    .map((ev) => {
      const h = Math.max(16, Math.round((ev.points / maxPts) * 100));
      return `
        <div style="flex:1; display:flex; flex-direction:column; align-items:center; gap:4px;" title="${escapeHtml(ev.summary)}">
          <span style="font-size:0.7rem; color:var(--neon-cyan);">+${ev.points}</span>
          <div style="width:100%; max-width:34px; height:${h}px; border-radius:8px 8px 3px 3px; background:linear-gradient(180deg, var(--neon-cyan), rgba(0,255,157,0.45)); box-shadow:0 0 12px rgba(0,240,255,0.28);"></div>
        </div>
      `;
    })
    .join("");

  const feed = document.getElementById("momentum-feed");
  feed.innerHTML = (momentum.events || [])
    .map(
      (e) => `
      <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.82rem; padding:7px 10px; border-radius:9px; background:rgba(255,255,255,0.03);">
        <span>${escapeHtml(e.summary)}</span>
        <span class="pill pill-emerald">+${e.points} XP</span>
      </div>
    `
    )
    .join("");

  const coach = document.getElementById("coach-tip");
  if (momentum.weekly_progress < momentum.weekly_goal) {
    const left = momentum.weekly_goal - momentum.weekly_progress;
    coach.innerHTML = `<strong>⚡ Next Momentum Play:</strong> Apply to <strong>${left}</strong> more high-fit Pakistani tech role${left > 1 ? "s" : ""} or complete a scheduled interview for +30 XP!`;
  } else {
    coach.innerHTML = `<strong>🏆 Weekly Target Crushed!</strong> Keep your ${momentum.streak_days}-day streak glowing by advancing your scheduled rounds.`;
  }
}

async function loadJobsMarket() {
  const q = document.getElementById("job-search").value;
  const mode = document.getElementById("job-mode-filter").value;
  const minFit = document.getElementById("min-fit-slider").value;
  const res = await apiRequest(`/api/jobs?q=${encodeURIComponent(q)}&work_mode=${encodeURIComponent(mode)}&min_fit=${minFit}`);
  jobsCache = res.jobs || [];
  renderJobsMarket();
}

function renderJobsMarket() {
  const grid = document.getElementById("jobs-grid");
  const trackedJobIds = new Set(applications.map((a) => a.job_id).filter(Boolean));

  if (!jobsCache.length) {
    grid.innerHTML = `<div class="glass-card" style="padding:28px; text-align:center; color:var(--text-secondary);">No jobs match those filters. Try lowering Min Fit % or clearing search.</div>`;
    return;
  }

  grid.innerHTML = jobsCache
    .map((job) => {
      const fit = job.fit || { score: 75, verdict: "Match", matched_skills: [], missing_skills: [] };
      const already = trackedJobIds.has(job.id);
      return `
        <div class="glass-card ${job.featured ? "neon-border-cyan" : ""}" style="padding:20px; display:flex; flex-direction:column; justify-content:space-between; gap:14px;">
          <div>
            <div style="display:flex; justify-content:space-between; gap:12px; align-items:flex-start;">
              <div>
                <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:6px;">
                  <span class="pill pill-cyan">${escapeHtml(fit.verdict)}</span>
                  ${job.featured ? `<span class="pill pill-magenta">★ Featured</span>` : ""}
                  <span class="pill">${escapeHtml(job.work_mode)}</span>
                </div>
                <h3 style="font-size:1.15rem;">${escapeHtml(job.title)}</h3>
                <div style="font-size:0.86rem; color:var(--text-secondary);">
                  ${escapeHtml(job.company)} • ${escapeHtml(job.location)} • <strong style="color:var(--neon-emerald);">${formatSalary(job.salary_min, job.salary_max)}</strong>
                </div>
              </div>
              ${renderFitRing(fit.score, 62)}
            </div>

            <p style="font-size:0.85rem; color:var(--text-secondary); margin:12px 0;">${escapeHtml(job.description)}</p>

            <div class="chip-wrap" style="margin-bottom:10px;">
              ${(fit.matched_skills || []).map((s) => `<span class="chip match">✓ ${escapeHtml(s)}</span>`).join("")}
              ${(fit.missing_skills || []).map((s) => `<span class="chip missing">+ ${escapeHtml(s)}</span>`).join("")}
            </div>

            <div style="font-size:0.78rem; color:var(--text-muted);">
              ${escapeHtml(fit.insight || "")}
            </div>
          </div>

          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; padding-top:10px; border-top:1px solid rgba(255,255,255,0.07);">
            <button class="btn btn-ghost btn-sm msg-recruiter-btn" data-recruiter="${job.recruiter_id}">
              🔐 Chat ${escapeHtml(job.recruiter_name)}
            </button>
            ${
              already
                ? `<span class="pill pill-emerald">✓ In Your Pipeline</span>`
                : `<button class="btn btn-cyan btn-sm quick-apply-btn" data-job-id="${job.id}">⚡ Track &amp; Apply (+35 XP)</button>`
            }
          </div>
        </div>
      `;
    })
    .join("");

  grid.querySelectorAll(".quick-apply-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const job = jobsCache.find((j) => j.id === Number(btn.dataset.jobId));
      if (!job) return;
      try {
        let encNote = "";
        if (hasUnlockedKeys()) {
          encNote = await encryptVaultText(`Applied via PulseHire (${job.fit?.score || 80}% Fit). Recruiter: ${job.recruiter_name}`);
        }
        const res = await apiRequest("/api/applications", {
          method: "POST",
          body: JSON.stringify({
            job_id: job.id,
            company: job.company,
            role_title: job.title,
            location: job.location,
            work_mode: job.work_mode,
            stage: "applied",
            salary_target: Math.round((job.salary_min + job.salary_max) / 2),
            encrypted_notes: encNote,
          }),
        });
        spawnXpBurst(`+${res.xp_awarded} XP • Applied!`);
        showToast(`Added ${job.title} @ ${job.company} to your Full Track pipeline!`, "success");
        await loadApplications();
        renderJobsMarket();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  grid.querySelectorAll(".msg-recruiter-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const recId = Number(btn.dataset.recruiter);
      switchTab("connect");
      await loadDirectory();
      openThread(recId);
    });
  });
}

async function loadDirectory() {
  const res = await apiRequest("/api/messages/directory");
  contactsCache = res.contacts || [];
  const box = document.getElementById("recruiter-list");
  box.innerHTML = contactsCache
    .map(
      (c) => `
      <div class="contact-item ${activePeer && activePeer.id === c.id ? "active" : ""}" data-peer-id="${c.id}">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
          <div>
            <div style="font-weight:700; font-size:0.92rem;">
              ${escapeHtml(c.name)} ${c.is_verified ? `<span style="color:var(--neon-emerald);" title="Admin Verified">✓</span>` : ""}
            </div>
            <div style="font-size:0.78rem; color:var(--neon-magenta);">${escapeHtml(c.company || "Hiring Partner")}</div>
          </div>
          <span class="pill pill-cyan">${c.fit?.best_score || 75}% Fit</span>
        </div>
        <div style="font-size:0.74rem; color:var(--text-secondary); margin-top:6px;">
          Best role: ${escapeHtml(c.fit?.best_job_title || "Talent Network")}
          ${c.unread_count ? `<span class="pill pill-emerald" style="margin-left:6px;">${c.unread_count} new</span>` : ""}
        </div>
      </div>
    `
    )
    .join("");

  box.querySelectorAll(".contact-item").forEach((item) => {
    item.addEventListener("click", () => openThread(Number(item.dataset.peerId)));
  });
}

async function openThread(peerId) {
  const res = await apiRequest(`/api/messages/thread/${peerId}`);
  activePeer = res.peer;
  document.getElementById("chat-peer-name").textContent = `${activePeer.name} (${activePeer.company || "Recruiter"})`;
  document.getElementById("chat-peer-sub").textContent = activePeer.headline || "Verified Hiring Partner";
  const fp = await getPublicKeyFingerprint(activePeer.public_key_jwk);
  document.getElementById("chat-fingerprint").textContent = `KEY ${fp}`;

  document.getElementById("chat-input").disabled = false;
  document.getElementById("chat-send-btn").disabled = false;

  const box = document.getElementById("chat-messages");
  if (!res.messages.length) {
    box.innerHTML = `<div style="margin:auto; text-align:center; color:var(--text-muted);">No messages yet. Say Assalam-o-Alaikum over end-to-end encryption!</div>`;
  } else {
    const rendered = [];
    for (const m of res.messages) {
      const mine = m.sender_id === currentUser.id;
      const text = await decryptDirectMessage(activePeer.public_key_jwk, m.ciphertext_b64, m.iv_b64);
      rendered.push(`
        <div class="msg-bubble ${mine ? "mine" : "theirs"}">
          <div>${escapeHtml(text)}</div>
          <div class="msg-meta">
            <span>🔐 AES-GCM</span>
            <span>•</span>
            <span>${new Date(m.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
          </div>
        </div>
      `);
    }
    box.innerHTML = rendered.join("");
    box.scrollTop = box.scrollHeight;
  }
  await loadDirectory();
}

async function populateProfileAndVault() {
  document.getElementById("prof-headline").value = currentUser.headline || "";
  document.getElementById("prof-location").value = currentUser.location || "";
  document.getElementById("prof-mode").value = currentUser.work_mode || "Remote";
  document.getElementById("prof-sal-min").value = currentUser.salary_min || 400000;
  document.getElementById("prof-sal-max").value = currentUser.salary_max || 650000;
  document.getElementById("prof-exp").value = currentUser.experience_years || 3;
  document.getElementById("prof-skills").value = (currentUser.skills || []).join(", ");
  document.getElementById("prof-goal").value = currentUser.weekly_goal || 8;

  if (currentUser.encrypted_vault_notes) {
    document.getElementById("vault-notes-input").value = await decryptVaultText(currentUser.encrypted_vault_notes);
    document.getElementById("vault-cipher-preview").textContent = `Stored Ciphertext: ${currentUser.encrypted_vault_notes.slice(0, 110)}...`;
  }
}

function switchTab(tabName) {
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
  ["pipeline", "schedule", "market", "connect", "vault"].forEach((t) => {
    document.getElementById(`tab-${t}`).classList.toggle("hidden", t !== tabName);
  });
}

async function init() {
  currentUser = await requireRoleGuard("candidate", "/login/candidate");
  if (!currentUser) return;

  document.getElementById("user-name-pill").textContent = currentUser.name;
  refreshKeyBanner();

  // Default schedule datetime to tomorrow 15:00 local
  const tomorrow = new Date(Date.now() + 86400000);
  tomorrow.setMinutes(0, 0, 0);
  document.getElementById("sched-dt").value = new Date(tomorrow.getTime() - tomorrow.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

  document.getElementById("logout-btn").addEventListener("click", () => logout("/login/candidate"));
  document.getElementById("reunlock-btn").addEventListener("click", async () => {
    try {
      const pw = document.getElementById("reunlock-pass").value;
      await unlockUserKeys(pw, currentUser);
      refreshKeyBanner();
      showToast("E2EE Keys unlocked!", "success");
      await loadApplications();
      await populateProfileAndVault();
      if (activePeer) await openThread(activePeer.id);
    } catch {
      showToast("Incorrect password — could not unwrap E2EE keys", "error");
    }
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      switchTab(btn.dataset.tab);
      if (btn.dataset.tab === "schedule") await loadSchedules();
      if (btn.dataset.tab === "market") await loadJobsMarket();
      if (btn.dataset.tab === "connect") await loadDirectory();
      if (btn.dataset.tab === "vault") await populateProfileAndVault();
    });
  });

  document.getElementById("job-search").addEventListener("input", loadJobsMarket);
  document.getElementById("job-mode-filter").addEventListener("change", loadJobsMarket);
  document.getElementById("min-fit-slider").addEventListener("input", (e) => {
    document.getElementById("min-fit-val").textContent = `${e.target.value}%`;
    loadJobsMarket();
  });

  // Modals
  document.getElementById("open-add-app-btn").addEventListener("click", () => {
    document.getElementById("app-modal").classList.add("open");
  });
  document.getElementById("close-app-modal").addEventListener("click", () => {
    document.getElementById("app-modal").classList.remove("open");
  });
  document.getElementById("close-track-modal").addEventListener("click", () => {
    document.getElementById("track-modal").classList.remove("open");
  });
  document.getElementById("track-quick-sched-btn").addEventListener("click", () => {
    document.getElementById("track-modal").classList.remove("open");
    switchTab("schedule");
    if (activeTrackAppId) {
      document.getElementById("sched-app-id").value = String(activeTrackAppId);
    }
    document.getElementById("sched-title").focus();
  });

  document.getElementById("add-app-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const noteRaw = document.getElementById("new-app-note").value.trim();
      const encryptedNotes = noteRaw && hasUnlockedKeys() ? await encryptVaultText(noteRaw) : "";
      const res = await apiRequest("/api/applications", {
        method: "POST",
        body: JSON.stringify({
          company: document.getElementById("new-app-company").value,
          role_title: document.getElementById("new-app-role").value,
          stage: document.getElementById("new-app-stage").value,
          work_mode: document.getElementById("new-app-mode").value,
          salary_target: Number(document.getElementById("new-app-salary").value || 480000),
          encrypted_notes: encryptedNotes,
        }),
      });
      document.getElementById("app-modal").classList.remove("open");
      e.target.reset();
      spawnXpBurst(`+${res.xp_awarded} XP!`);
      await loadApplications();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Schedule create submit
  document.getElementById("schedule-create-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const appId = Number(document.getElementById("sched-app-id").value);
    if (!appId) {
      showToast("Track an application first before scheduling", "error");
      return;
    }
    try {
      const localDt = document.getElementById("sched-dt").value;
      const isoDt = new Date(localDt).toISOString();
      const res = await apiRequest("/api/schedules", {
        method: "POST",
        body: JSON.stringify({
          application_id: appId,
          title: document.getElementById("sched-title").value,
          schedule_type: document.getElementById("sched-type").value,
          scheduled_at: isoDt,
          duration_mins: Number(document.getElementById("sched-dur").value || 45),
          meeting_mode: document.getElementById("sched-mode").value,
          meeting_link: document.getElementById("sched-link").value,
          notes: document.getElementById("sched-notes").value,
        }),
      });
      document.getElementById("sched-title").value = "";
      document.getElementById("sched-notes").value = "";
      spawnXpBurst(`+${res.xp_awarded} XP • Scheduled!`);
      showToast("Interview / reminder scheduled and logged to Full Track!", "success");
      await loadSchedules();
      await loadApplications();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("close-note-modal").addEventListener("click", () => {
    document.getElementById("note-modal").classList.remove("open");
  });
  document.getElementById("save-note-btn").addEventListener("click", async () => {
    try {
      const txt = document.getElementById("edit-note-text").value;
      const enc = txt ? await encryptVaultText(txt) : "";
      await apiRequest(`/api/applications/${editingAppId}`, {
        method: "PUT",
        body: JSON.stringify({ encrypted_notes: enc }),
      });
      document.getElementById("note-modal").classList.remove("open");
      showToast("Encrypted note saved!", "success");
      await loadApplications();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("chat-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!activePeer) return;
    const input = document.getElementById("chat-input");
    const msg = input.value.trim();
    if (!msg) return;
    try {
      const encrypted = await encryptDirectMessage(activePeer.public_key_jwk, msg);
      await apiRequest("/api/messages/send", {
        method: "POST",
        body: JSON.stringify({
          recipient_id: activePeer.id,
          ...encrypted,
        }),
      });
      input.value = "";
      spawnXpBurst("+15 XP • E2EE Sent");
      await openThread(activePeer.id);
      await loadApplications();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const skills = document.getElementById("prof-skills").value.split(",").map((s) => s.trim()).filter(Boolean);
      const res = await apiRequest("/api/auth/profile", {
        method: "PUT",
        body: JSON.stringify({
          headline: document.getElementById("prof-headline").value,
          location: document.getElementById("prof-location").value,
          work_mode: document.getElementById("prof-mode").value,
          salary_min: Number(document.getElementById("prof-sal-min").value),
          salary_max: Number(document.getElementById("prof-sal-max").value),
          experience_years: Number(document.getElementById("prof-exp").value),
          skills,
          weekly_goal: Number(document.getElementById("prof-goal").value),
        }),
      });
      currentUser = res.user;
      spawnXpBurst("+10 XP • Fits Recalculated");
      showToast("Profile updated! Job Fit Scores updated.", "success");
      await loadApplications();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("save-vault-btn").addEventListener("click", async () => {
    try {
      const plain = document.getElementById("vault-notes-input").value;
      const enc = plain ? await encryptVaultText(plain) : "";
      const res = await apiRequest("/api/auth/profile", {
        method: "PUT",
        body: JSON.stringify({ encrypted_vault_notes: enc }),
      });
      currentUser = res.user;
      document.getElementById("vault-cipher-preview").textContent = enc ? `Stored Ciphertext: ${enc.slice(0, 110)}...` : "";
      showToast("Vault encrypted & synced!", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  await loadApplications();
  await loadSchedules();
  await loadJobsMarket();
  await populateProfileAndVault();
}

init();
