import { apiRequest, escapeHtml, formatSalary, logout, requireRoleGuard, showToast } from "./api.js";

let overviewData = null;

function switchTab(name) {
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  ["telemetry", "users", "jobs", "engine"].forEach((t) => {
    document.getElementById(`tab-${t}`).classList.toggle("hidden", t !== name);
  });
}

async function loadOverview() {
  overviewData = await apiRequest("/api/admin/overview");
  const k = overviewData.kpis;
  document.getElementById("adm-users").textContent = k.total_users;
  document.getElementById("adm-roles-sub").textContent = `${k.candidates} candidates • ${k.recruiters} recruiters`;
  document.getElementById("adm-pending").textContent = k.pending_verifications;
  document.getElementById("adm-jobs").textContent = k.active_jobs;
  document.getElementById("adm-apps-sub").textContent = `${k.total_applications} applications tracked`;
  document.getElementById("adm-e2ee").textContent = k.encrypted_messages;
  document.getElementById("adm-fit-sub").textContent = `Avg pipeline fit ${k.avg_fit_score}%`;

  renderFunnel();
  renderAudits();
  renderUsersTable();
  renderJobsTable();
  renderEngineAndCipher();
}

function renderFunnel() {
  const stages = [
    ["wishlist", "Wishlist", "#9aa7c7"],
    ["applied", "Applied", "#00f0ff"],
    ["screening", "Screening", "#9d5cff"],
    ["interview", "Interview", "#ff2bd6"],
    ["offer", "Offer / Accepted", "#00ff9d"],
  ];
  const counts = overviewData.stage_funnel || {};
  const maxVal = Math.max(1, ...Object.values(counts));

  document.getElementById("funnel-bars").innerHTML = stages
    .map(([key, label, color]) => {
      const val = key === "offer" ? (counts.offer || 0) + (counts.accepted || 0) : counts[key] || 0;
      const pct = Math.max(8, Math.round((val / maxVal) * 100));
      return `
        <div>
          <div style="display:flex; justify-content:space-between; font-size:0.84rem; margin-bottom:4px;">
            <span>${label}</span>
            <strong style="color:${color};">${val}</strong>
          </div>
          <div style="height:10px; border-radius:999px; background:rgba(255,255,255,0.06); overflow:hidden;">
            <div style="width:${pct}%; height:100%; background:${color}; box-shadow:0 0 10px ${color};"></div>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderAudits() {
  const feed = document.getElementById("audit-feed");
  feed.innerHTML = (overviewData.audit_logs || [])
    .map(
      (l) => `
      <div style="padding:9px 12px; border-radius:10px; background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.06); font-size:0.8rem;">
        <div style="display:flex; justify-content:space-between;">
          <strong style="color:var(--neon-amber);">${escapeHtml(l.action)}</strong>
          <span class="mono" style="color:var(--text-muted); font-size:0.72rem;">${escapeHtml(l.actor_role)}</span>
        </div>
        <div style="color:var(--text-secondary); margin-top:2px;">
          ${escapeHtml(l.target)} ${l.details ? `— ${escapeHtml(l.details)}` : ""}
        </div>
      </div>
    `
    )
    .join("");
}

function renderUsersTable() {
  const filter = document.getElementById("user-role-filter").value;
  const users = (overviewData.users || []).filter((u) => !filter || u.role === filter);

  document.getElementById("users-tbody").innerHTML = users
    .map(
      (u) => `
      <tr>
        <td>
          <div style="font-weight:700;">${escapeHtml(u.name)}</div>
          <div class="mono" style="font-size:0.75rem; color:var(--text-secondary);">${escapeHtml(u.email)}</div>
        </td>
        <td><span class="pill ${u.role === "admin" ? "pill-amber" : u.role === "recruiter" ? "pill-magenta" : "pill-cyan"}">${escapeHtml(u.role.toUpperCase())}</span></td>
        <td>${escapeHtml(u.company || u.location || "—")}</td>
        <td>${u.has_e2ee_keys ? `<span class="pill pill-emerald">🔐 ECDH P-256</span>` : `<span class="pill">None</span>`}</td>
        <td>
          ${u.is_active ? `<span class="pill pill-emerald">Active</span>` : `<span class="pill pill-crimson">Suspended</span>`}
          ${u.role === "recruiter" ? (u.is_verified ? `<span class="pill pill-cyan">Verified</span>` : `<span class="pill pill-amber">Pending</span>`) : ""}
        </td>
        <td>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            ${
              u.role === "recruiter"
                ? `<button class="btn btn-sm ${u.is_verified ? "btn-ghost" : "btn-emerald"} verify-user-btn" data-id="${u.id}" data-val="${!u.is_verified}">
                    ${u.is_verified ? "Revoke Verify" : "✓ Verify Recruiter"}
                   </button>`
                : ""
            }
            ${
              u.role !== "admin"
                ? `<button class="btn btn-sm ${u.is_active ? "btn-danger" : "btn-cyan"} active-user-btn" data-id="${u.id}" data-val="${!u.is_active}">
                    ${u.is_active ? "Suspend" : "Reactivate"}
                   </button>`
                : `<span style="font-size:0.75rem; color:var(--text-muted);">Protected</span>`
            }
          </div>
        </td>
      </tr>
    `
    )
    .join("");

  document.querySelectorAll(".verify-user-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      await apiRequest(`/api/admin/users/${b.dataset.id}`, {
        method: "PUT",
        body: JSON.stringify({ is_verified: b.dataset.val === "true" }),
      });
      showToast("Recruiter verification updated", "success");
      await loadOverview();
    });
  });

  document.querySelectorAll(".active-user-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      await apiRequest(`/api/admin/users/${b.dataset.id}`, {
        method: "PUT",
        body: JSON.stringify({ is_active: b.dataset.val === "true" }),
      });
      showToast("Account status updated", "success");
      await loadOverview();
    });
  });
}

function renderJobsTable() {
  document.getElementById("jobs-tbody").innerHTML = (overviewData.jobs || [])
    .map(
      (j) => `
      <tr>
        <td>
          <div style="font-weight:700;">${escapeHtml(j.title)} ${j.featured ? `<span class="pill pill-magenta">★ Featured</span>` : ""}</div>
          <div style="font-size:0.78rem; color:var(--text-secondary);">${escapeHtml(j.company)} • ${escapeHtml(j.work_mode)}</div>
        </td>
        <td>${escapeHtml(j.recruiter_name)}</td>
        <td>${formatSalary(j.salary_min, j.salary_max)}</td>
        <td>${j.applicants_count}</td>
        <td><span class="pill ${j.status === "active" ? "pill-emerald" : j.status === "flagged" ? "pill-crimson" : "pill-amber"}">${escapeHtml(j.status.toUpperCase())}</span></td>
        <td>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button class="btn btn-sm ${j.featured ? "btn-ghost" : "btn-amber"} feat-job-btn" data-id="${j.id}" data-val="${!j.featured}">
              ${j.featured ? "Unfeature" : "★ Feature"}
            </button>
            <button class="btn btn-sm btn-ghost status-job-btn" data-id="${j.id}" data-val="${j.status === "active" ? "flagged" : "active"}">
              ${j.status === "active" ? "Flag" : "Approve"}
            </button>
            <button class="btn btn-sm btn-danger rm-job-btn" data-id="${j.id}">Delete</button>
          </div>
        </td>
      </tr>
    `
    )
    .join("");

  document.querySelectorAll(".feat-job-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      await apiRequest(`/api/admin/jobs/${b.dataset.id}`, {
        method: "PUT",
        body: JSON.stringify({ featured: b.dataset.val === "true" }),
      });
      await loadOverview();
    });
  });

  document.querySelectorAll(".status-job-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      await apiRequest(`/api/admin/jobs/${b.dataset.id}`, {
        method: "PUT",
        body: JSON.stringify({ status: b.dataset.val }),
      });
      await loadOverview();
    });
  });

  document.querySelectorAll(".rm-job-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      await apiRequest(`/api/admin/jobs/${b.dataset.id}`, { method: "DELETE" });
      showToast("Listing deleted");
      await loadOverview();
    });
  });
}

function renderEngineAndCipher() {
  const w = overviewData.fit_weights || { skills: 45, salary: 20, work_mode: 20, experience: 15 };
  document.getElementById("w-skills").value = w.skills;
  document.getElementById("w-skills-val").textContent = w.skills;
  document.getElementById("w-salary").value = w.salary;
  document.getElementById("w-salary-val").textContent = w.salary;
  document.getElementById("w-mode").value = w.work_mode;
  document.getElementById("w-mode-val").textContent = w.work_mode;
  document.getElementById("w-exp").value = w.experience;
  document.getElementById("w-exp-val").textContent = w.experience;

  document.getElementById("cipher-audit-tbody").innerHTML = (overviewData.e2ee_ciphertext_audit || [])
    .map(
      (m) => `
      <tr>
        <td style="font-size:0.78rem;">
          <div>${escapeHtml(m.sender_email)}</div>
          <div style="color:var(--text-muted);">→ ${escapeHtml(m.recipient_email)}</div>
        </td>
        <td class="mono" style="font-size:0.72rem; color:var(--neon-emerald);">
          <div>${escapeHtml(m.key_algo)}</div>
          <div style="color:var(--text-muted);">IV: ${escapeHtml(m.iv_b64.slice(0, 12))}...</div>
        </td>
        <td class="mono" style="font-size:0.72rem; color:var(--neon-cyan); word-break:break-all;">
          ${escapeHtml(m.ciphertext_preview)}
        </td>
      </tr>
    `
    )
    .join("");
}

async function init() {
  const admin = await requireRoleGuard("admin", "/login/admin");
  if (!admin) return;
  document.getElementById("admin-name-pill").textContent = admin.name;
  document.getElementById("logout-btn").addEventListener("click", () => logout("/login/admin"));

  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.addEventListener("click", () => switchTab(b.dataset.tab));
  });

  document.getElementById("user-role-filter").addEventListener("change", renderUsersTable);

  ["skills", "salary", "mode", "exp"].forEach((k) => {
    const inp = document.getElementById(`w-${k}`);
    inp.addEventListener("input", () => {
      document.getElementById(`w-${k}-val`).textContent = inp.value;
    });
  });

  document.getElementById("save-weights-btn").addEventListener("click", async () => {
    try {
      await apiRequest("/api/admin/fit-weights", {
        method: "PUT",
        body: JSON.stringify({
          skills: Number(document.getElementById("w-skills").value),
          salary: Number(document.getElementById("w-salary").value),
          work_mode: Number(document.getElementById("w-mode").value),
          experience: Number(document.getElementById("w-exp").value),
        }),
      });
      showToast("Fit-Score algorithm weights updated live!", "success");
      await loadOverview();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  await loadOverview();
}

init();
