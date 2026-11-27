import { useEffect, useState } from "react";
import { Check, ChevronDown, Copy, Download, ExternalLink, Mail, Send } from "lucide-react";
import {
  downloadEmlDraft,
  fetchDraftBridges,
  saveDraftToGmail,
  sendViaAppsScriptWebhook,
  startGmailOAuth,
} from "../api";
import type { OutreachDraft } from "../types";

interface Props {
  draft: OutreachDraft;
  gmailSessionId: string;
  gmailConnected: boolean;
  gmailOAuthConfigured: boolean;
  appsScriptWebhookUrl: string;
}

export function DraftWorkbench({
  draft,
  gmailSessionId,
  gmailConnected,
  gmailOAuthConfigured,
  appsScriptWebhookUrl,
}: Props) {
  const [toEmail, setToEmail] = useState(draft.recipient_email);
  const [subject, setSubject] = useState(draft.subject);
  const [bodyText, setBodyText] = useState(draft.body_text);
  const [deliveryMode, setDeliveryMode] = useState<"oauth" | "quick" | "apps_script">(
    gmailOAuthConfigured ? "oauth" : "quick"
  );
  const [showScriptCode, setShowScriptCode] = useState(false);
  const [busy, setBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const [gmailDraftsUrl, setGmailDraftsUrl] = useState("");
  const [bridges, setBridges] = useState<{
    gmail_compose_url: string;
    apps_script_one_off: string;
    apps_script_webhook_template: string;
  } | null>(null);
  const [copiedBody, setCopiedBody] = useState(false);
  const [copiedScript, setCopiedScript] = useState(false);

  useEffect(() => {
    setToEmail(draft.recipient_email);
    setSubject(draft.subject);
    setBodyText(draft.body_text);
    setStatusMessage("");
    setErrorMessage("");
    setGmailDraftsUrl("");
  }, [draft]);

  useEffect(() => {
    if (gmailOAuthConfigured) {
      setDeliveryMode((prev) => (prev === "quick" ? "oauth" : prev));
    }
  }, [gmailOAuthConfigured]);

  useEffect(() => {
    fetchDraftBridges({ to_email: toEmail, subject, body_text: bodyText })
      .then(setBridges)
      .catch(() => {});
  }, [toEmail, subject, bodyText]);

  async function handleSaveOAuthDraft() {
    setBusy(true);
    setErrorMessage("");
    setStatusMessage("");
    try {
      if (!gmailConnected) {
        const res = await startGmailOAuth(gmailSessionId);
        localStorage.setItem("wickard_gmail_session", res.session_id);
        window.location.href = res.auth_url;
        return;
      }
      const saved = await saveDraftToGmail({
        session_id: gmailSessionId,
        to_email: toEmail,
        subject,
        body_text: bodyText,
      });
      setStatusMessage(`Draft saved to Gmail (Draft ID: ${saved.draft_id}).`);
      setGmailDraftsUrl(saved.gmail_drafts_url);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to save Gmail draft");
    } finally {
      setBusy(false);
    }
  }

  async function handleAppsScriptWebhook() {
    if (!appsScriptWebhookUrl) {
      setErrorMessage("Add your Apps Script Web App URL under API keys first, or copy the 1-click script.");
      return;
    }
    setBusy(true);
    setErrorMessage("");
    setStatusMessage("");
    try {
      await sendViaAppsScriptWebhook(appsScriptWebhookUrl, {
        to_email: toEmail,
        subject,
        body_text: bodyText,
      });
      setStatusMessage("Draft sent to your Apps Script Web App and saved in Gmail Drafts.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Webhook delivery failed");
    } finally {
      setBusy(false);
    }
  }

  function handleCopyBody() {
    navigator.clipboard.writeText(`Subject: ${subject}\n\n${bodyText}`);
    setCopiedBody(true);
    setTimeout(() => setCopiedBody(false), 1800);
  }

  function handleCopyScript(text: string) {
    navigator.clipboard.writeText(text);
    setCopiedScript(true);
    setTimeout(() => setCopiedScript(false), 1800);
  }

  const wordCount = bodyText.trim().split(/\s+/).filter(Boolean).length;

  return (
    <div className="space-y-6 text-sm text-[#374151]">
      <div className="grid gap-6 border-b border-[#E4E0D8] pb-5 lg:grid-cols-5">
        <div className="space-y-4 lg:col-span-3">
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block">
              <span className="font-medium text-[#111827]">To</span>
              <input
                type="email"
                value={toEmail}
                onChange={(e) => setToEmail(e.target.value)}
                placeholder="attorney@firm.com"
                className="mt-1 w-full rounded-md border border-[#D8D3C8] bg-white px-3 py-2 text-[#111827] focus:border-[#16325B] focus:outline-none"
              />
            </label>
            <label className="block">
              <span className="font-medium text-[#111827]">Subject</span>
              <input
                type="text"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                className="mt-1 w-full rounded-md border border-[#D8D3C8] bg-white px-3 py-2 text-[#111827] focus:border-[#16325B] focus:outline-none"
              />
            </label>
          </div>

          <label className="block">
            <div className="flex items-baseline justify-between gap-2">
              <span className="font-medium text-[#111827]">Email body ({wordCount} words)</span>
              <button
                type="button"
                onClick={handleCopyBody}
                className="inline-flex items-center gap-1 font-medium text-[#16325B] hover:underline"
              >
                {copiedBody ? <Check className="h-3.5 w-3.5 text-[#0F6B4B]" /> : <Copy className="h-3.5 w-3.5" />}
                <span>{copiedBody ? "Copied email" : "Copy subject & body"}</span>
              </button>
            </div>
            <textarea
              rows={9}
              value={bodyText}
              onChange={(e) => setBodyText(e.target.value)}
              className="mt-1 w-full rounded-md border border-[#D8D3C8] bg-white px-3.5 py-2.5 text-base leading-relaxed text-[#111827] focus:border-[#16325B] focus:outline-none"
            />
          </label>
        </div>

        <div className="space-y-3 border-t border-[#E4E0D8] pt-4 lg:col-span-2 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6">
          <h3 className="font-semibold text-[#111827]">Proposed CLE session</h3>
          <p className="font-medium text-[#16325B]">{draft.suggested_cle_title}</p>
          <ul className="list-disc space-y-2 pl-5 text-[#4B5563]">
            {draft.suggested_takeaways.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </div>
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="font-semibold text-[#111827]">Send or save to Gmail Drafts</h3>
          <div className="inline-flex rounded-md border border-[#D8D3C8] bg-[#FAF9F6] p-0.5" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={deliveryMode === "quick"}
              onClick={() => setDeliveryMode("quick")}
              className={`rounded px-3 py-1.5 font-medium transition-colors ${
                deliveryMode === "quick" ? "bg-[#16325B] text-white" : "text-[#374151] hover:bg-[#EFECE4]"
              }`}
            >
              Gmail Web & .eml
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={deliveryMode === "oauth"}
              onClick={() => setDeliveryMode("oauth")}
              className={`rounded px-3 py-1.5 font-medium transition-colors ${
                deliveryMode === "oauth" ? "bg-[#16325B] text-white" : "text-[#374151] hover:bg-[#EFECE4]"
              }`}
            >
              Gmail OAuth
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={deliveryMode === "apps_script"}
              onClick={() => setDeliveryMode("apps_script")}
              className={`rounded px-3 py-1.5 font-medium transition-colors ${
                deliveryMode === "apps_script" ? "bg-[#16325B] text-white" : "text-[#374151] hover:bg-[#EFECE4]"
              }`}
            >
              Apps Script
            </button>
          </div>
        </div>

        {deliveryMode === "quick" && (
          <div className="flex flex-wrap items-center gap-3 rounded-md bg-[#F3F1EC] p-4">
            {bridges && (
              <a
                href={bridges.gmail_compose_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-2 rounded-md bg-[#16325B] px-4 py-2 font-medium text-white transition-colors hover:bg-[#1E4278]"
              >
                <Mail className="h-4 w-4" />
                <span>Open in Gmail Compose</span>
                <ExternalLink className="h-4 w-4" />
              </a>
            )}
            <button
              type="button"
              onClick={() => downloadEmlDraft({ to_email: toEmail, subject, body_text: bodyText })}
              className="inline-flex items-center gap-2 rounded-md border border-[#D8D3C8] bg-white px-4 py-2 font-medium text-[#111827] transition-colors hover:bg-[#FAF9F6]"
            >
              <Download className="h-4 w-4" />
              <span>Download .eml draft</span>
            </button>
          </div>
        )}

        {deliveryMode === "oauth" && (
          <div className="space-y-3 rounded-md bg-[#F3F1EC] p-4">
            <p className="text-[#374151]">
              {gmailOAuthConfigured
                ? gmailConnected
                  ? "Gmail is connected. Save this message directly into your Gmail Drafts folder without sending."
                  : "Authorize Gmail once to save editable drafts directly to your Gmail Drafts folder."
                : "Google OAuth client keys are not set on the server. Use Gmail Web & .eml or Apps Script instead."}
            </p>
            {gmailOAuthConfigured && (
              <button
                type="button"
                disabled={busy}
                onClick={handleSaveOAuthDraft}
                className="inline-flex items-center gap-2 rounded-md bg-[#16325B] px-4 py-2 font-medium text-white transition-colors hover:bg-[#1E4278] disabled:opacity-60"
              >
                <Mail className="h-4 w-4" />
                <span>{gmailConnected ? "Save draft to Gmail" : "Connect Gmail and save draft"}</span>
              </button>
            )}
          </div>
        )}

        {deliveryMode === "apps_script" && (
          <div className="space-y-3 rounded-md bg-[#F3F1EC] p-4">
            <p className="text-[#374151]">
              Creates a Gmail draft inside your own Google account without OAuth app verification.
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                disabled={busy}
                onClick={handleAppsScriptWebhook}
                className="inline-flex items-center gap-2 rounded-md bg-[#16325B] px-4 py-2 font-medium text-white transition-colors hover:bg-[#1E4278] disabled:opacity-60"
              >
                <Send className="h-4 w-4" />
                <span>Send via Apps Script webhook</span>
              </button>
              {bridges && (
                <button
                  type="button"
                  onClick={() => handleCopyScript(bridges.apps_script_one_off)}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#D8D3C8] bg-white px-3.5 py-2 font-medium text-[#111827] transition-colors hover:bg-[#FAF9F6]"
                >
                  {copiedScript ? <Check className="h-4 w-4 text-[#0F6B4B]" /> : <Copy className="h-4 w-4" />}
                  <span>{copiedScript ? "Copied script" : "Copy 1-click script"}</span>
                </button>
              )}
              {bridges && (
                <button
                  type="button"
                  onClick={() => setShowScriptCode((v) => !v)}
                  className="inline-flex items-center gap-1 font-medium text-[#16325B] hover:underline"
                >
                  <ChevronDown className={`h-4 w-4 transition-transform ${showScriptCode ? "rotate-180" : ""}`} />
                  <span>{showScriptCode ? "Hide code" : "View script"}</span>
                </button>
              )}
            </div>
            {showScriptCode && bridges && (
              <pre className="overflow-x-auto rounded border border-[#E4E0D8] bg-white p-3.5 text-[#111827]">
                {bridges.apps_script_one_off}
              </pre>
            )}
          </div>
        )}

        {statusMessage && (
          <div className="rounded-md border border-[#0F6B4B]/30 bg-emerald-50/80 px-4 py-3 text-[#0F6B4B]">
            <span>{statusMessage}</span>
            {gmailDraftsUrl && (
              <a
                href={gmailDraftsUrl}
                target="_blank"
                rel="noreferrer"
                className="ml-2 inline-flex items-center gap-1 font-semibold underline"
              >
                Open Gmail Drafts
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
          </div>
        )}

        {errorMessage && (
          <div className="rounded-md border border-[#9A5B13]/40 bg-amber-50/90 px-4 py-3 text-[#9A5B13]">
            {errorMessage}
          </div>
        )}
      </div>
    </div>
  );
}
