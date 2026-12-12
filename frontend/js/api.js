import { clearE2EEKeys } from "./crypto.js";

const TOKEN_KEY = "pulsehire_jwt";
const USER_KEY = "pulsehire_user";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function getSavedUser() {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveSession(token, user) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function logout(redirectUrl = "/") {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
  clearE2EEKeys();
  window.location.href = redirectUrl;
}

export async function apiRequest(path, options = {}) {
  const token = getToken();
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(path, {
    ...options,
    headers,
  });

  let data = {};
  try {
    data = await res.json();
  } catch {
    data = {};
  }

  if (!res.ok) {
    const msg = data.detail || `Request failed (${res.status})`;
    if (res.status === 401 && !path.includes("/auth/")) {
      logout("/");
    }
    throw new Error(msg);
  }
  return data;
}

export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function formatSalary(minVal, maxVal) {
  const fmt = (n) => `PKR ${Math.round((n || 0) / 1000)}k`;
  if (!maxVal || maxVal === minVal) return `${fmt(minVal)}/mo`;
  return `${fmt(minVal)} – ${Math.round(maxVal / 1000)}k/mo`;
}

export function showToast(message, type = "info") {
  let stack = document.getElementById("toast-stack");
  if (!stack) {
    stack = document.createElement("div");
    stack.id = "toast-stack";
    stack.className = "toast-stack";
    document.body.appendChild(stack);
  }
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  stack.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transform = "translateY(8px)";
    setTimeout(() => el.remove(), 250);
  }, 3600);
}

export function spawnXpBurst(text) {
  const burst = document.createElement("div");
  burst.className = "xp-burst";
  burst.textContent = text;
  document.body.appendChild(burst);
  setTimeout(() => burst.remove(), 1850);
}

export function renderFitRing(score, size = 58) {
  const radius = (size - 8) / 2;
  const circ = 2 * Math.PI * radius;
  const offset = circ - (Math.max(0, Math.min(100, score)) / 100) * circ;
  const color = score >= 85 ? "#00ff9d" : score >= 70 ? "#00f0ff" : "#ffaa00";

  return `
    <div class="fit-ring" style="width:${size}px;height:${size}px;">
      <svg width="${size}" height="${size}">
        <circle cx="${size / 2}" cy="${size / 2}" r="${radius}" stroke="rgba(255,255,255,0.1)" stroke-width="4.5" fill="none"/>
        <circle cx="${size / 2}" cy="${size / 2}" r="${radius}" stroke="${color}" stroke-width="4.5" fill="none"
          stroke-linecap="round" stroke-dasharray="${circ}" stroke-dashoffset="${offset}"
          style="filter: drop-shadow(0 0 6px ${color}); transition: stroke-dashoffset 0.6s ease;" />
      </svg>
      <span class="fit-ring-num" style="color:${color};">${score}%</span>
    </div>
  `;
}

export async function requireRoleGuard(expectedRole, loginPath) {
  const token = getToken();
  if (!token) {
    window.location.href = loginPath;
    return null;
  }
  try {
    const res = await apiRequest("/api/auth/me");
    if (res.user.role !== expectedRole) {
      logout(loginPath);
      return null;
    }
    localStorage.setItem(USER_KEY, JSON.stringify(res.user));
    return res.user;
  } catch {
    logout(loginPath);
    return null;
  }
}
