import type { CorpusDocument, HealthStatus, RuntimeKeys, ScoutResponse } from "./types";

const BASE = "";

export async function fetchHealth(): Promise<HealthStatus> {
  const res = await fetch(`${BASE}/api/health`);
  if (!res.ok) throw new Error("Failed to check backend health");
  return res.json();
}

export async function fetchCorpus(): Promise<CorpusDocument[]> {
  const res = await fetch(`${BASE}/api/corpus`);
  if (!res.ok) throw new Error("Failed to load Wickard CLE corpus");
  const data = await res.json();
  return data.documents || [];
}

export async function runScout(params: {
  topic_query: string;
  practice_area: string;
  direct_url?: string;
  max_candidates: number;
  include_youtube: boolean;
  demo_mode: boolean;
  keys?: RuntimeKeys;
}): Promise<ScoutResponse> {
  const res = await fetch(`${BASE}/api/scout`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.text();
    throw new Error(err || "Scout request failed");
  }
  return res.json();
}

export async function getGmailOAuthStatus(sessionId: string): Promise<{ oauth_configured: boolean; connected: boolean }> {
  const res = await fetch(`${BASE}/api/gmail/oauth/status?session_id=${encodeURIComponent(sessionId)}`, {
    credentials: "include",
  });
  return res.json();
}

export async function startGmailOAuth(sessionId: string): Promise<{ auth_url: string; session_id: string }> {
  const res = await fetch(`${BASE}/api/gmail/oauth/start?session_id=${encodeURIComponent(sessionId)}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || "Unable to initiate Google OAuth");
  }
  return res.json();
}

export async function saveDraftToGmail(payload: {
  session_id: string;
  to_email: string;
  subject: string;
  body_text: string;
}): Promise<{ status: string; draft_id: string; gmail_drafts_url: string }> {
  const res = await fetch(`${BASE}/api/gmail/save-draft`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || "Failed to create Gmail draft");
  }
  return res.json();
}

export async function sendViaAppsScriptWebhook(
  webhookUrl: string,
  payload: { to_email: string; subject: string; body_text: string }
): Promise<{ status_code: number; response: string }> {
  const res = await fetch(`${BASE}/api/gmail/apps-script-webhook?webhook_url=${encodeURIComponent(webhookUrl)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.detail || "Apps Script webhook failed");
  }
  return res.json();
}

export async function fetchDraftBridges(payload: {
  to_email: string;
  subject: string;
  body_text: string;
}): Promise<{
  gmail_compose_url: string;
  apps_script_one_off: string;
  apps_script_webhook_template: string;
}> {
  const res = await fetch(`${BASE}/api/export/bridges`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error("Failed to build export bridges");
  return res.json();
}

export async function downloadEmlDraft(payload: {
  to_email: string;
  subject: string;
  body_text: string;
}): Promise<void> {
  const res = await fetch(`${BASE}/api/export/eml`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error("Failed to generate .eml file");
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "wickard_cle_invitation.eml";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
