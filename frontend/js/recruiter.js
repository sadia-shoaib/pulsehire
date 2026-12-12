import {
  apiRequest,
  escapeHtml,
  formatSalary,
  logout,
  renderFitRing,
  requireRoleGuard,
  showToast,
} from "./api.js";
import {
  decryptDirectMessage,
  encryptDirectMessage,
  getPublicKeyFingerprint,
  hasUnlockedKeys,
  unlockUserKeys,
} from "./crypto.js";

let currentUser = null;
let myJobs = [];
let contactsCache = [];
let activePeer = null;

function refreshKeyBanner() {
  const unlocked = hasUnlockedKeys();
  document.getElementById("e2ee-status-pill").className = unlocked ? "pill pill-emerald" : "pill pill-amber";
  document.getElementById("e2ee-status-pill").textContent = unlocked ? "🔐 E2EE Unlocked" : "🔒 Keys Locked";
  document.getElementById("unlock-banner").classList.toggle("hidden", unlocked);
}

function switchTab(name) {
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  ["jobs", "radar", "schedule", "inbox"].forEach((t) => {
    document.getElementById(`tab-${t}`).classList.toggle("hidden", t !== name);
  });
}

async function loadJobs() {
  const res = await apiRequest("/api/jobs");
  myJobs = res.jobs || [];
  document.getElementById("rec-jobs-count").textContent = myJobs.filter((j) => j.status === "active").length;
  document.getElementById("rec-apps-count").textContent = myJobs.reduce((acc, j) => acc + (j.applicants_count || 0), 0);

  const grid = document.getElementById("recruiter-jobs-grid");
  if (!myJobs.length) {
    grid.innerHTML = `<div class="glass-card" style="padding:26px;">No jobs posted yet. Click <strong>+ Publish New Role</strong> to begin matching.</div>`;
  } else {
    grid.innerHTML = myJobs
      .map(
        (j) => `
        <div class="glass-card neon-border-magenta" style="padding:20px; display:flex; flex-direction:column; justify-content:space-between; gap:12px;">
          <div>
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
              <span class="pill ${j.status === "active" ? "pill-emerald" : "pill-amber"}">${escapeHtml(j.status.toUpperCase())}</span>
              <span class="pill pill-cyan">${j.applicants_count} applicants</span>
            </div>
            <h3 style="font-size:1.15rem;">${escapeHtml(j.title)}</h3>
            <div style="font-size:0.84rem; color:var(--text-secondary); margin:4px 0 10px;">
              ${escapeHtml(j.company)} • ${escapeHtml(j.work_mode)} • ${formatSalary(j.salary_min, j.salary_max)}
            </div>
            <div class="chip-wrap">
              ${(j.required_skills || []).map((s) => `<span class="chip">${escapeHtml(s)}</span>`).join("")}
            </div>
          </div>
          <div style="display:flex; gap:8px; justify-content:space-between; padding-top:10px; border-top:1px solid rgba(255,255,255,0.07);">
            <button class="btn btn-magenta btn-sm view-radar-btn" data-id="${j.id}">🎯 Rank Best-Fit Talent</button>
            <div style="display:flex; gap:6px;">
              <button class="btn btn-ghost btn-sm toggle-status-btn" data-id="${j.id}" data-status="${j.status}">
                ${j.status === "active" ? "Pause" : "Activate"}
              </button>
              <button class="btn btn-danger btn-sm del-job-btn" data-id="${j.id}">✕</button>
            </div>
          </div>
        </div>
      `
      )
      .join("");
  }

  const sel = document.getElementById("radar-job-select");
  sel.innerHTML = myJobs.map((j) => `<option value="${j.id}">${escapeHtml(j.title)} (${escapeHtml(j.company)})</option>`).join("");

  grid.querySelectorAll(".view-radar-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      sel.value = b.dataset.id;
      switchTab("radar");
      await loadRadarCandidates(Number(b.dataset.id));
    });
  });

  grid.querySelectorAll(".toggle-status-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      const next = b.dataset.status === "active" ? "paused" : "active";
      await apiRequest(`/api/jobs/${b.dataset.id}`, {
        method: "PUT",
        body: JSON.stringify({ status: next }),
      });
      await loadJobs();
    });
  });

  grid.querySelectorAll(".del-job-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      await apiRequest(`/api/jobs/${b.dataset.id}`, { method: "DELETE" });
      showToast("Job removed");
      await loadJobs();
    });
  });

  if (myJobs.length) {
    await loadRadarCandidates(Number(sel.value || myJobs[0].id));
  }
}

async function loadRadarCandidates(jobId) {
  if (!jobId) return;
  const res = await apiRequest(`/api/jobs/${jobId}/candidates`);
  const candidates = res.candidates || [];
  if (candidates.length) {
    document.getElementById("rec-top-match").textContent = `${candidates[0].fit.score}%`;
  }

  const grid = document.getElementById("radar-candidates-grid");
  grid.innerHTML = candidates
    .map(
      (c) => `
      <div class="glass-card" style="padding:20px; display:flex; flex-direction:column; justify-content:space-between; gap:12px;">
        <div>
          <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:10px;">
            <div>
              <span class="pill pill-cyan">${escapeHtml(c.fit.verdict)}</span>
              ${c.application_stage ? `<span class="pill pill-emerald" style="margin-left:4px;">Stage: ${escapeHtml(c.application_stage)}</span>` : ""}
              <h3 style="font-size:1.12rem; margin-top:8px;">${escapeHtml(c.name)}</h3>
              <div style="font-size:0.83rem; color:var(--text-secondary);">${escapeHtml(c.headline)}</div>
              <div style="font-size:0.78rem; color:var(--text-muted); margin-top:2px;">
                ${escapeHtml(c.location)} • ${escapeHtml(c.work_mode)} • ${c.experience_years} yrs exp
              </div>
            </div>
            ${renderFitRing(c.fit.score, 60)}
          </div>
          <div class="chip-wrap" style="margin-top:12px;">
            ${(c.fit.matched_skills || []).map((s) => `<span class="chip match">✓ ${escapeHtml(s)}</span>`).join("")}
            ${(c.fit.missing_skills || []).map((s) => `<span class="chip missing">Gap: ${escapeHtml(s)}</span>`).join("")}
          </div>
        </div>

        <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; flex-wrap:wrap; padding-top:10px; border-top:1px solid rgba(255,255,255,0.07);">
          <div style="display:flex; gap:6px;">
            <button class="btn btn-magenta btn-sm msg-cand-btn" data-id="${c.id}">🔐 Chat</button>
            ${
              c.application_id
                ? `<button class="btn btn-ghost btn-sm sched-cand-btn" data-app-id="${c.application_id}" data-name="${escapeHtml(c.name)}">📅 Schedule</button>`
                : ""
            }
          </div>
          ${
            c.application_id
              ? `<select class="stage-advance-sel" data-app-id="${c.application_id}" style="width:130px; padding:6px 10px; font-size:0.8rem;">
                  ${["wishlist", "applied", "screening", "interview", "offer", "accepted"]
                    .map((st) => `<option value="${st}" ${c.application_stage === st ? "selected" : ""}>${st.toUpperCase()}</option>`)
                    .join("")}
                 </select>`
              : `<span style="font-size:0.76rem; color:var(--text-muted);">Passive Talent Match</span>`
          }
        </div>
      </div>
    `
    )
    .join("");

  grid.querySelectorAll(".msg-cand-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      switchTab("inbox");
      await loadDirectory();
      await openThread(Number(b.dataset.id));
    });
  });

  grid.querySelectorAll(".sched-cand-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.getElementById("rec-sched-app-id").value = b.dataset.appId;
      document.getElementById("rec-sched-heading").textContent = `📅 Schedule Interview — ${b.dataset.name}`;
      document.getElementById("rec-sched-modal").classList.add("open");
    });
  });

  grid.querySelectorAll(".stage-advance-sel").forEach((sel) => {
    sel.addEventListener("change", async () => {
      await apiRequest(`/api/applications/${sel.dataset.appId}/recruiter-stage`, {
        method: "PUT",
        body: JSON.stringify({ stage: sel.value }),
      });
      showToast(`Candidate advanced to ${sel.value.toUpperCase()}!`, "success");
    });
  });
}

async function loadRecruiterSchedules() {
  const res = await apiRequest("/api/schedules");
  const list = res.schedules || [];
  const upcoming = list.filter((s) => s.status === "upcoming").length;
  document.getElementById("rec-sched-sub").textContent = `${upcoming} upcoming interviews`;

  const box = document.getElementById("rec-schedules-list");
  if (!list.length) {
    box.innerHTML = `<div style="color:var(--text-muted); padding:20px;">No interviews scheduled yet. Open <strong>Best-Fit Candidate Radar</strong> and click <strong>📅 Schedule</strong> on an applicant.</div>`;
    return;
  }
  box.innerHTML = list
    .map(
      (s) => `
      <div class="glass-card" style="padding:15px; display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap;">
        <div>
          <div style="display:flex; gap:6px; margin-bottom:5px;">
            <span class="pill pill-magenta">${escapeHtml(s.schedule_type)}</span>
            <span class="pill ${s.status === "completed" ? "pill-emerald" : s.status === "cancelled" ? "pill-crimson" : "pill-cyan"}">${escapeHtml(s.status.toUpperCase())}</span>
            <span class="pill">${escapeHtml(s.meeting_mode)} • ${s.duration_mins}m</span>
          </div>
          <div style="font-weight:700;">${escapeHtml(s.title)}</div>
          <div style="font-size:0.8rem; color:var(--text-secondary);">
            ${escapeHtml(s.role_title)} @ ${escapeHtml(s.company)} • ${new Date(s.scheduled_at).toLocaleString()}
          </div>
        </div>
        ${
          s.status === "upcoming"
            ? `<div style="display:flex; gap:6px;">
                <button class="btn btn-emerald btn-sm rec-done-sched" data-id="${s.id}">✓ Mark Done</button>
                <button class="btn btn-danger btn-sm rec-cancel-sched" data-id="${s.id}">Cancel</button>
               </div>`
            : ""
        }
      </div>
    `
    )
    .join("");

  box.querySelectorAll(".rec-done-sched").forEach((b) => {
    b.addEventListener("click", async () => {
      await apiRequest(`/api/schedules/${b.dataset.id}`, {
        method: "PUT",
        body: JSON.stringify({ status: "completed" }),
      });
      showToast("Interview marked completed!", "success");
      await loadRecruiterSchedules();
    });
  });
  box.querySelectorAll(".rec-cancel-sched").forEach((b) => {
    b.addEventListener("click", async () => {
      await apiRequest(`/api/schedules/${b.dataset.id}`, {
        method: "PUT",
        body: JSON.stringify({ status: "cancelled" }),
      });
      await loadRecruiterSchedules();
    });
  });
}

async function loadDirectory() {
  const res = await apiRequest("/api/messages/directory");
  contactsCache = res.contacts || [];
  const totalUnread = contactsCache.reduce((a, c) => a + (c.unread_count || 0), 0);
  document.getElementById("rec-unread-count").textContent = totalUnread;

  const box = document.getElementById("candidate-contacts");
  box.innerHTML = contactsCache
    .map(
      (c) => `
      <div class="contact-item ${activePeer && activePeer.id === c.id ? "active" : ""}" data-id="${c.id}">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <div style="font-weight:700; font-size:0.9rem;">${escapeHtml(c.name)}</div>
          <span class="pill pill-magenta">${c.fit?.best_score || 70}% Fit</span>
        </div>
        <div style="font-size:0.76rem; color:var(--text-secondary); margin-top:4px;">
          ${escapeHtml(c.headline)}
          ${c.unread_count ? `<span class="pill pill-emerald" style="margin-left:4px;">${c.unread_count} new</span>` : ""}
        </div>
      </div>
    `
    )
    .join("");

  box.querySelectorAll(".contact-item").forEach((el) => {
    el.addEventListener("click", () => openThread(Number(el.dataset.id)));
  });
}

async function openThread(peerId) {
  const res = await apiRequest(`/api/messages/thread/${peerId}`);
  activePeer = res.peer;
  document.getElementById("chat-peer-name").textContent = activePeer.name;
  document.getElementById("chat-peer-sub").textContent = activePeer.headline || "Candidate";
  const fp = await getPublicKeyFingerprint(activePeer.public_key_jwk);
  document.getElementById("chat-fingerprint").textContent = `KEY ${fp}`;
  document.getElementById("chat-input").disabled = false;
  document.getElementById("chat-send-btn").disabled = false;

  const box = document.getElementById("chat-messages");
  if (!res.messages.length) {
    box.innerHTML = `<div style="margin:auto; color:var(--text-muted);">No encrypted messages yet. Start the conversation!</div>`;
  } else {
    const out = [];
    for (const m of res.messages) {
      const mine = m.sender_id === currentUser.id;
      const text = await decryptDirectMessage(activePeer.public_key_jwk, m.ciphertext_b64, m.iv_b64);
      out.push(`
        <div class="msg-bubble ${mine ? "mine" : "theirs"}">
          <div>${escapeHtml(text)}</div>
          <div class="msg-meta">🔐 AES-GCM • ${new Date(m.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</div>
        </div>
      `);
    }
    box.innerHTML = out.join("");
    box.scrollTop = box.scrollHeight;
  }
  await loadDirectory();
}

async function init() {
  currentUser = await requireRoleGuard("recruiter", "/login/recruiter");
  if (!currentUser) return;

  document.getElementById("user-name-pill").textContent = `${currentUser.name} (${currentUser.company || "Hiring"})`;
  document.getElementById("job-company").value = currentUser.company || "";
  const vBadge = document.getElementById("verify-badge");
  vBadge.className = currentUser.is_verified ? "pill pill-emerald" : "pill pill-amber";
  vBadge.textContent = currentUser.is_verified ? "✓ Admin Verified" : "⏳ Pending Verification";

  const tomorrow = new Date(Date.now() + 86400000);
  tomorrow.setMinutes(0, 0, 0);
  document.getElementById("rec-sched-dt").value = new Date(tomorrow.getTime() - tomorrow.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

  refreshKeyBanner();
  document.getElementById("logout-btn").addEventListener("click", () => logout("/login/recruiter"));

  document.getElementById("reunlock-btn").addEventListener("click", async () => {
    try {
      await unlockUserKeys(document.getElementById("reunlock-pass").value, currentUser);
      refreshKeyBanner();
      showToast("Keys unlocked!", "success");
      if (activePeer) await openThread(activePeer.id);
    } catch {
      showToast("Incorrect password", "error");
    }
  });

  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      switchTab(b.dataset.tab);
      if (b.dataset.tab === "schedule") await loadRecruiterSchedules();
      if (b.dataset.tab === "inbox") await loadDirectory();
    });
  });

  document.getElementById("radar-job-select").addEventListener("change", (e) => {
    loadRadarCandidates(Number(e.target.value));
  });

  document.getElementById("open-job-modal").addEventListener("click", () => {
    document.getElementById("job-modal").classList.add("open");
  });
  document.getElementById("close-job-modal").addEventListener("click", () => {
    document.getElementById("job-modal").classList.remove("open");
  });
  document.getElementById("close-rec-sched-modal").addEventListener("click", () => {
    document.getElementById("rec-sched-modal").classList.remove("open");
  });

  document.getElementById("rec-sched-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/api/schedules", {
        method: "POST",
        body: JSON.stringify({
          application_id: Number(document.getElementById("rec-sched-app-id").value),
          title: document.getElementById("rec-sched-title").value,
          schedule_type: document.getElementById("rec-sched-type").value,
          scheduled_at: new Date(document.getElementById("rec-sched-dt").value).toISOString(),
          duration_mins: Number(document.getElementById("rec-sched-dur").value || 45),
          meeting_mode: document.getElementById("rec-sched-mode").value,
          meeting_link: document.getElementById("rec-sched-link").value,
          notes: document.getElementById("rec-sched-notes").value,
        }),
      });
      document.getElementById("rec-sched-modal").classList.remove("open");
      showToast("Interview scheduled & added to candidate's Full Track!", "success");
      await loadRecruiterSchedules();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("create-job-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const skills = document.getElementById("job-req-skills").value.split(",").map((s) => s.trim()).filter(Boolean);
      await apiRequest("/api/jobs", {
        method: "POST",
        body: JSON.stringify({
          title: document.getElementById("job-title").value,
          company: document.getElementById("job-company").value,
          work_mode: document.getElementById("job-mode").value,
          salary_min: Number(document.getElementById("job-sal-min").value),
          salary_max: Number(document.getElementById("job-sal-max").value),
          location: document.getElementById("job-location").value,
          experience_min: Number(document.getElementById("job-exp").value),
          required_skills: skills,
          description: document.getElementById("job-desc").value,
        }),
      });
      document.getElementById("job-modal").classList.remove("open");
      showToast("Role published to PulseHire!", "success");
      await loadJobs();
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
        body: JSON.stringify({ recipient_id: activePeer.id, ...encrypted }),
      });
      input.value = "";
      await openThread(activePeer.id);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  await loadJobs();
  await loadRecruiterSchedules();
  await loadDirectory();
}

init();
