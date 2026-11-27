import { X } from "lucide-react";
import type { RuntimeKeys } from "../types";

interface Props {
  keys: RuntimeKeys;
  appsScriptWebhookUrl: string;
  onSave: (keys: RuntimeKeys, webhookUrl: string) => void;
  onClose: () => void;
}

export function SettingsModal({ keys, appsScriptWebhookUrl, onSave, onClose }: Props) {
  function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    onSave(
      {
        gemini_api_key: String(fd.get("gemini_api_key") || "").trim(),
        openai_api_key: String(fd.get("openai_api_key") || "").trim(),
        serper_api_key: String(fd.get("serper_api_key") || "").trim(),
        hunter_api_key: String(fd.get("hunter_api_key") || "").trim(),
      },
      String(fd.get("webhook_url") || "").trim()
    );
    onClose();
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <form
        role="dialog"
        aria-modal="true"
        aria-label="Session API keys and Gmail bridge"
        onSubmit={handleSubmit}
        className="w-full max-w-lg rounded-lg border border-[#D8D3C8] bg-[#FAF9F6] p-6 shadow-xl"
      >
        <div className="flex items-center justify-between border-b border-[#E4E0D8] pb-3">
          <h2 className="font-serif text-xl font-semibold text-[#111827]">Session API keys and Gmail bridge</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close settings"
            className="rounded p-1.5 text-[#4B5563] transition-colors hover:bg-[#F3F1EC] hover:text-[#111827]"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <p className="mt-3 text-sm text-[#4B5563]">
          Optional browser-session overrides (kept in sessionStorage only). Leave blank to use server defaults or free fallbacks.
        </p>

        <div className="mt-4 space-y-3 text-sm">
          <label className="block">
            <span className="font-medium text-[#111827]">Gemini API key (embeddings + grounded drafting)</span>
            <input
              name="gemini_api_key"
              type="password"
              defaultValue={keys.gemini_api_key || ""}
              placeholder="AIza..."
              className="mt-1 w-full rounded-md border border-[#D8D3C8] bg-white px-3 py-2 focus:border-[#16325B] focus:outline-none"
            />
          </label>
          <label className="block">
            <span className="font-medium text-[#111827]">OpenAI API key (optional fallback LLM)</span>
            <input
              name="openai_api_key"
              type="password"
              defaultValue={keys.openai_api_key || ""}
              placeholder="sk-..."
              className="mt-1 w-full rounded-md border border-[#D8D3C8] bg-white px-3 py-2 focus:border-[#16325B] focus:outline-none"
            />
          </label>
          <label className="block">
            <span className="font-medium text-[#111827]">Serper.dev API key (firm bio and peer email discovery)</span>
            <input
              name="serper_api_key"
              type="password"
              defaultValue={keys.serper_api_key || ""}
              placeholder="Optional (2,500 free queries)"
              className="mt-1 w-full rounded-md border border-[#D8D3C8] bg-white px-3 py-2 focus:border-[#16325B] focus:outline-none"
            />
          </label>
          <label className="block">
            <span className="font-medium text-[#111827]">Hunter.io API key (optional email finder)</span>
            <input
              name="hunter_api_key"
              type="password"
              defaultValue={keys.hunter_api_key || ""}
              placeholder="Optional (50 free/mo)"
              className="mt-1 w-full rounded-md border border-[#D8D3C8] bg-white px-3 py-2 focus:border-[#16325B] focus:outline-none"
            />
          </label>
          <label className="block">
            <span className="font-medium text-[#111827]">Google Apps Script Web App URL (zero-OAuth Gmail bridge)</span>
            <input
              name="webhook_url"
              type="url"
              defaultValue={appsScriptWebhookUrl}
              placeholder="https://script.google.com/macros/s/.../exec"
              className="mt-1 w-full rounded-md border border-[#D8D3C8] bg-white px-3 py-2 focus:border-[#16325B] focus:outline-none"
            />
          </label>
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-[#D8D3C8] bg-white px-4 py-2 text-sm font-medium text-[#374151] transition-colors hover:bg-[#F3F1EC]"
          >
            Cancel
          </button>
          <button
            type="submit"
            className="rounded-md bg-[#16325B] px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-[#1E4278]"
          >
            Save session settings
          </button>
        </div>
      </form>
    </div>
  );
}
