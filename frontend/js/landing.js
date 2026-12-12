import { apiRequest, escapeHtml, formatSalary, renderFitRing } from "./api.js";

const SIM_SKILLS = [
  "Python",
  "FastAPI",
  "JavaScript",
  "TypeScript",
  "React",
  "PostgreSQL",
  "Docker",
  "Kubernetes",
  "LLM APIs",
  "Zero Trust",
  "System Design",
  "CSS",
];

let selectedSkills = new Set(["Python", "FastAPI", "JavaScript", "PostgreSQL", "LLM APIs"]);
let marketJobs = [];

function computeQuickSimFit(job) {
  const req = job.required_skills || [];
  const nice = job.nice_skills || [];
  const lowerSel = new Set([...selectedSkills].map((s) => s.toLowerCase()));
  const matched = req.filter((s) => lowerSel.has(s.toLowerCase()));
  const niceMatch = nice.filter((s) => lowerSel.has(s.toLowerCase()));

  const reqRatio = req.length ? matched.length / req.length : 0.8;
  const skillScore = Math.min(1, reqRatio * 0.92 + (niceMatch.length / Math.max(1, nice.length)) * 0.12);

  const mode = document.getElementById("sim-mode").value;
  const modeScore = job.work_mode.toLowerCase() === mode.toLowerCase() ? 1 : job.work_mode === "Remote" ? 0.85 : 0.55;

  const salTarget = Number(document.getElementById("sim-salary").value || 500000);
  const salScore = salTarget <= job.salary_max ? 1 : Math.max(0.4, 1 - (salTarget - job.salary_max) / salTarget);

  const total = Math.round((skillScore * 0.55 + modeScore * 0.25 + salScore * 0.2) * 100);
  return { score: Math.max(18, Math.min(99, total)), matched };
}

function renderSimulator() {
  const chipBox = document.getElementById("sim-skill-chips");
  chipBox.innerHTML = SIM_SKILLS.map((skill) => {
    const active = selectedSkills.has(skill) ? "active" : "";
    return `<button type="button" class="chip selectable ${active}" data-skill="${escapeHtml(skill)}">${escapeHtml(skill)}</button>`;
  }).join("");

  chipBox.querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      const s = btn.dataset.skill;
      if (selectedSkills.has(s)) selectedSkills.delete(s);
      else selectedSkills.add(s);
      renderSimulator();
    });
  });

  if (!marketJobs.length) return;
  let bestJob = marketJobs[0];
  let bestFit = computeQuickSimFit(bestJob);
  for (const job of marketJobs) {
    const f = computeQuickSimFit(job);
    if (f.score > bestFit.score) {
      bestFit = f;
      bestJob = job;
    }
  }

  document.getElementById("sim-ring-slot").innerHTML = renderFitRing(bestFit.score, 64);
  document.getElementById("sim-best-role").innerHTML = `
    <div style="display:flex; justify-content:space-between; gap:10px; align-items:center;">
      <div>
        <div style="font-weight:700; color:var(--neon-cyan);">Best Match: ${escapeHtml(bestJob.title)}</div>
        <div style="color:var(--text-secondary); font-size:0.8rem;">
          ${escapeHtml(bestJob.company)} • ${escapeHtml(bestJob.work_mode)} • ${formatSalary(bestJob.salary_min, bestJob.salary_max)}
        </div>
      </div>
      <a href="/login/candidate" class="btn btn-cyan btn-sm">Apply →</a>
    </div>
  `;
}

async function runLiveE2EEDemo() {
  const input = document.getElementById("e2ee-demo-input");
  const out = document.getElementById("e2ee-demo-output");
  if (!window.crypto || !window.crypto.subtle) {
    out.textContent = "Web Crypto API requires localhost or HTTPS.";
    return;
  }

  const demoKey = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt"]);

  const updateCipher = async () => {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const ct = await crypto.subtle.encrypt(
      { name: "AES-GCM", iv },
      demoKey,
      new TextEncoder().encode(input.value || " ")
    );
    const toB64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)));
    out.innerHTML = `
      <div><strong>algo:</strong> ECDH-P256-SHA256-AES-GCM</div>
      <div><strong>iv:</strong> ${toB64(iv.buffer)}</div>
      <div><strong>ciphertext:</strong> ${toB64(ct)}</div>
    `;
  };

  input.addEventListener("input", updateCipher);
  await updateCipher();
}

async function initLanding() {
  try {
    const pulse = await apiRequest("/api/jobs/public/market-pulse");
    document.getElementById("stat-jobs").textContent = pulse.active_jobs;
    document.getElementById("stat-recruiters").textContent = pulse.verified_recruiters;
    document.getElementById("stat-salary").textContent = `PKR ${Math.round(pulse.avg_salary / 1000)}k/mo`;
    document.getElementById("stat-msgs").textContent = pulse.encrypted_messages;
    marketJobs = pulse.featured_jobs || [];
  } catch (err) {
    console.error(err);
  }

  document.getElementById("sim-mode").addEventListener("change", renderSimulator);
  document.getElementById("sim-salary").addEventListener("input", renderSimulator);
  renderSimulator();
  runLiveE2EEDemo();
}

initLanding();
