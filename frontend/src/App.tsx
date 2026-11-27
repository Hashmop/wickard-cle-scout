import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  ExternalLink,
  KeyRound,
  Loader2,
  Mail,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import { fetchHealth, getGmailOAuthStatus, runScout } from "./api";
import { CorpusModal } from "./components/CorpusModal";
import { DraftWorkbench } from "./components/DraftWorkbench";
import { RagAuditDrawer } from "./components/RagAuditDrawer";
import { SettingsModal } from "./components/SettingsModal";
import { VerificationTrail } from "./components/VerificationTrail";
import type { CandidateResult, HealthStatus, RuntimeKeys, ScoutResponse } from "./types";

const PRACTICE_AREAS = [
  "All Practice Areas",
  "AI Regulation & Legal Ethics",
  "AI Infrastructure & Energy",
  "Digital Legal Marketing Ethics",
  "Privacy & Cybersecurity",
  "Technology & AI Litigation",
];

const QUICK_TOPICS = [
  "AI war",
  "Rule 3.3 hallucinations",
  "State AI preemption",
  "Data center energy",
];

type Mode = "live" | "url" | "sample";

export default function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [practiceArea, setPracticeArea] = useState("All Practice Areas");
  const [topicQuery, setTopicQuery] = useState("");
  const [directUrl, setDirectUrl] = useState("");
  const [mode, setMode] = useState<Mode>("live");
  const [maxCandidates, setMaxCandidates] = useState(2);
  const [includeYoutube, setIncludeYoutube] = useState(true);
  const [showOptions, setShowOptions] = useState(false);

  const [keys, setKeys] = useState<RuntimeKeys>(() => {
    try {
      return JSON.parse(sessionStorage.getItem("wickard_runtime_keys") || "{}");
    } catch {
      return {};
    }
  });
  const [webhookUrl, setWebhookUrl] = useState(
    () => localStorage.getItem("wickard_apps_script_webhook") || ""
  );

  const [gmailSessionId, setGmailSessionId] = useState(
    () => localStorage.getItem("wickard_gmail_session") || ""
  );
  const [gmailConnected, setGmailConnected] = useState(false);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [data, setData] = useState<ScoutResponse | null>(null);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [activeTab, setActiveTab] = useState<"verify" | "audit" | "draft">("verify");
  const [copiedEmail, setCopiedEmail] = useState(false);

  const [showSettings, setShowSettings] = useState(false);
  const [showCorpus, setShowCorpus] = useState(false);

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => {});

    const params = new URLSearchParams(window.location.search);
    const sid = params.get("gmail_session");
    const gErr = params.get("gmail_error");
    if (sid) {
      localStorage.setItem("wickard_gmail_session", sid);
      setGmailSessionId(sid);
      window.history.replaceState({}, "", window.location.pathname);
    } else if (gErr) {
      setError(`Gmail authorization note: ${gErr}`);
      window.history.replaceState({}, "", window.location.pathname);
    }

    handleRun("sample", "", "AI Regulation & Legal Ethics");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    getGmailOAuthStatus(gmailSessionId)
      .then((res) => setGmailConnected(res.connected))
      .catch(() => {});
  }, [gmailSessionId]);

  async function handleRun(
    overrideMode?: Mode,
    overrideQuery?: string,
    overridePractice?: string
  ) {
    const runMode = overrideMode || mode;
    const isSample = runMode === "sample";
    const activeUrl = runMode === "url" ? directUrl.trim() : "";
    const activeTopic =
      overrideQuery !== undefined
        ? overrideQuery
        : runMode === "url"
        ? ""
        : topicQuery.trim();
    const activePractice = overridePractice ?? practiceArea;

    if (runMode === "url" && !activeUrl) {
      setError("Paste a legal article or YouTube link to inspect.");
      return;
    }

    setLoading(true);
    setError("");
    setCopiedEmail(false);
    try {
      const response = await runScout({
        topic_query: activeTopic,
        practice_area: activePractice,
        direct_url: activeUrl,
        max_candidates: runMode === "url" ? 1 : maxCandidates,
        include_youtube: includeYoutube,
        demo_mode: isSample,
        keys,
      });
      setData(response);
      setSelectedIndex(0);
      setActiveTab("verify");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scout pipeline failed.");
    } finally {
      setLoading(false);
    }
  }

  function handleSaveSettings(nextKeys: RuntimeKeys, nextWebhook: string) {
    setKeys(nextKeys);
    setWebhookUrl(nextWebhook);
    sessionStorage.setItem("wickard_runtime_keys", JSON.stringify(nextKeys));
    localStorage.setItem("wickard_apps_script_webhook", nextWebhook);
  }

  function handleCopyEmail(email: string) {
    if (!email) return;
    navigator.clipboard.writeText(email);
    setCopiedEmail(true);
    setTimeout(() => setCopiedEmail(false), 1800);
  }

  const candidates: CandidateResult[] = useMemo(() => data?.candidates || [], [data]);
  const selected = candidates[selectedIndex] || null;
  const isShowingSample = Boolean(data?.run_id.startsWith("demo-"));

  return (
    <div className="min-h-screen bg-[#FAF9F6] text-[#111827]">
      <header className="border-b border-[#E4E0D8] bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-baseline gap-2.5">
            <span className="font-serif text-lg font-semibold tracking-tight text-[#111827]">
              Wickard CLE Scout
            </span>
            <span className="hidden text-sm text-[#4B5563] sm:inline">
              Find speakers, verify email, draft invite
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowCorpus(true)}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#D8D3C8] bg-white px-3 py-1.5 text-sm font-medium text-[#111827] transition-colors hover:bg-[#F3F1EC]"
            >
              <BookOpen className="h-4 w-4 text-[#16325B]" />
              <span>CLE topics</span>
            </button>
            <button
              type="button"
              onClick={() => setShowSettings(true)}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#D8D3C8] bg-white px-3 py-1.5 text-sm font-medium text-[#111827] transition-colors hover:bg-[#F3F1EC]"
            >
              <KeyRound className="h-4 w-4 text-[#16325B]" />
              <span>API keys</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6 sm:py-7">
        <section className="space-y-3">
          <div>
            <h1 className="font-serif text-2xl font-medium tracking-tight text-[#111827] sm:text-3xl">
              Discover CLE speakers and draft invites
            </h1>
            <p className="mt-1 text-sm text-[#4B5563]">
              Search recent U.S. legal writing or paste a link to verify an attorney's email and prepare an editable Gmail draft.
            </p>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleRun();
            }}
            className="rounded-lg border border-[#D8D3C8] bg-white p-2.5 shadow-xs"
          >
            <div className="flex flex-col gap-2.5 md:flex-row md:items-center">
              <div
                className="inline-flex shrink-0 rounded-md border border-[#D8D3C8] bg-[#FAF9F6] p-0.5 text-sm"
                role="group"
                aria-label="Search mode"
              >
                <button
                  type="button"
                  onClick={() => setMode("live")}
                  className={`rounded px-3 py-1.5 font-medium transition-colors ${
                    mode === "live" ? "bg-[#16325B] text-white" : "text-[#374151] hover:bg-[#EFECE4]"
                  }`}
                >
                  Find
                </button>
                <button
                  type="button"
                  onClick={() => setMode("url")}
                  className={`rounded px-3 py-1.5 font-medium transition-colors ${
                    mode === "url" ? "bg-[#16325B] text-white" : "text-[#374151] hover:bg-[#EFECE4]"
                  }`}
                >
                  Check link
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode("sample");
                    handleRun("sample");
                  }}
                  className={`rounded px-3 py-1.5 font-medium transition-colors ${
                    mode === "sample" ? "bg-[#16325B] text-white" : "text-[#374151] hover:bg-[#EFECE4]"
                  }`}
                >
                  Sample
                </button>
              </div>

              <div className="min-w-0 flex-1">
                {mode === "url" ? (
                  <input
                    type="url"
                    aria-label="Article or YouTube link"
                    value={directUrl}
                    onChange={(e) => setDirectUrl(e.target.value)}
                    placeholder="https://www.jdsupra.com/legalnews/... or YouTube link"
                    className="w-full rounded-md border border-[#D8D3C8] bg-[#FAF9F6] px-3 py-2 text-sm text-[#111827] focus:border-[#16325B] focus:bg-white focus:outline-none"
                  />
                ) : mode === "sample" ? (
                  <select
                    aria-label="Sample practice area"
                    value={practiceArea}
                    onChange={(e) => {
                      const nextArea = e.target.value;
                      setPracticeArea(nextArea);
                      handleRun("sample", topicQuery, nextArea);
                    }}
                    className="w-full rounded-md border border-[#D8D3C8] bg-[#FAF9F6] px-3 py-2 text-sm text-[#111827] focus:border-[#16325B] focus:bg-white focus:outline-none"
                  >
                    {PRACTICE_AREAS.map((area) => (
                      <option key={area} value={area}>
                        {area}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    type="text"
                    aria-label="Legal topic or keywords"
                    value={topicQuery}
                    onChange={(e) => setTopicQuery(e.target.value)}
                    placeholder="Topic or keywords (e.g. AI war, Rule 3.3, preemption, data centers)"
                    className="w-full rounded-md border border-[#D8D3C8] bg-[#FAF9F6] px-3 py-2 text-sm text-[#111827] focus:border-[#16325B] focus:bg-white focus:outline-none"
                  />
                )}
              </div>

              <div className="flex shrink-0 items-center gap-2">
                {mode !== "url" && (
                  <button
                    type="button"
                    onClick={() => setShowOptions((v) => !v)}
                    aria-expanded={showOptions}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#D8D3C8] bg-[#FAF9F6] px-3 py-2 text-sm font-medium text-[#374151] transition-colors hover:bg-[#EFECE4]"
                  >
                    <SlidersHorizontal className="h-4 w-4" />
                    <span>Options</span>
                    <ChevronDown className={`h-3.5 w-3.5 transition-transform ${showOptions ? "rotate-180" : ""}`} />
                  </button>
                )}
                <button
                  type="submit"
                  disabled={loading}
                  className="inline-flex flex-1 items-center justify-center gap-2 rounded-md bg-[#16325B] px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-[#1E4278] disabled:opacity-60 md:flex-initial"
                >
                  {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
                  <span>
                    {loading
                      ? "Searching..."
                      : mode === "url"
                      ? "Inspect link"
                      : mode === "sample"
                      ? "Load sample"
                      : "Find speakers"}
                  </span>
                </button>
              </div>
            </div>

            {showOptions && mode !== "url" && (
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-4 border-t border-[#E4E0D8] pt-2.5 text-sm text-[#374151]">
                <div className="flex flex-wrap items-center gap-4">
                  <label className="flex items-center gap-2">
                    <span className="font-medium text-[#111827]">Practice:</span>
                    <select
                      value={practiceArea}
                      onChange={(e) => setPracticeArea(e.target.value)}
                      className="rounded border border-[#D8D3C8] bg-white px-2.5 py-1 text-[#111827]"
                    >
                      {PRACTICE_AREAS.map((area) => (
                        <option key={area} value={area}>
                          {area}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex items-center gap-2">
                    <span className="font-medium text-[#111827]">Speakers:</span>
                    <select
                      value={maxCandidates}
                      onChange={(e) => setMaxCandidates(Number(e.target.value))}
                      className="rounded border border-[#D8D3C8] bg-white px-2 py-1 text-[#111827]"
                    >
                      {[1, 2, 3, 4, 5].map((n) => (
                        <option key={n} value={n}>
                          {n}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="inline-flex cursor-pointer items-center gap-2">
                    <input
                      type="checkbox"
                      checked={includeYoutube}
                      onChange={(e) => setIncludeYoutube(e.target.checked)}
                      className="h-4 w-4 accent-[#16325B]"
                    />
                    <span>Include YouTube panels</span>
                  </label>
                </div>
                {health && (
                  <span className="text-[#4B5563]">
                    {health.gemini_configured || keys.gemini_api_key ? "Gemini AI ready" : "Local fallback mode"}
                    {health.serper_configured || keys.serper_api_key ? " · Web search ready" : ""}
                  </span>
                )}
              </div>
            )}
          </form>

          {mode === "live" && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-[#4B5563]">
              <span>Popular searches:</span>
              {QUICK_TOPICS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => {
                    setTopicQuery(preset);
                    handleRun("live", preset);
                  }}
                  className="font-medium text-[#16325B] transition-colors hover:underline"
                >
                  {preset}
                </button>
              ))}
            </div>
          )}

          {error && (
            <div className="rounded-md border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-800">
              {error}
            </div>
          )}
        </section>

        {isShowingSample && !loading && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#E4E0D8] bg-white px-4 py-2.5 text-sm text-[#4B5563]">
            <span>Showing offline sample speakers so you can preview the workflow.</span>
            <button
              type="button"
              onClick={() => {
                const q = topicQuery.trim() || "AI governance";
                setTopicQuery(q);
                setMode("live");
                handleRun("live", q);
              }}
              className="font-medium text-[#16325B] hover:underline"
            >
              Run a live web search instead
            </button>
          </div>
        )}

        {candidates.length > 0 && (
          <div className="grid gap-6 lg:grid-cols-12">
            <aside className="space-y-3 lg:col-span-4">
              <div className="flex items-baseline justify-between">
                <h2 className="text-sm font-semibold text-[#111827]">
                  Speakers ({candidates.length})
                </h2>
              </div>

              <div className="space-y-2.5">
                {candidates.map((cand, idx) => {
                  const isActive = idx === selectedIndex;
                  const emailConf = cand.verification.email_result.confidence;
                  const hasVerifiedEmail = emailConf === "high" && Boolean(cand.verification.email_result.email);
                  const authorTitle =
                    cand.verification.candidate_name !== "Unattributed Author (Needs Review)"
                      ? cand.verification.candidate_name
                      : "Author needs review";
                  return (
                    <button
                      key={`${cand.rank}-${cand.timely_topic}`}
                      type="button"
                      onClick={() => {
                        setSelectedIndex(idx);
                        setCopiedEmail(false);
                      }}
                      className={`w-full rounded-lg border p-3.5 text-left transition-colors ${
                        isActive
                          ? "border-[#16325B] bg-white shadow-xs"
                          : "border-[#E4E0D8] bg-[#F7F5F0] hover:border-[#C8C2B6] hover:bg-white"
                      }`}
                    >
                      <div className="text-sm font-semibold text-[#111827]">
                        {authorTitle}
                        {cand.verification.law_firm ? ` · ${cand.verification.law_firm}` : ""}
                      </div>
                      <p className="mt-1 line-clamp-2 text-sm text-[#4B5563]">{cand.timely_topic}</p>
                      <div
                        className={`mt-2 flex items-center gap-1.5 text-sm font-medium ${
                          hasVerifiedEmail ? "text-[#0F6B4B]" : "text-[#9A5B13]"
                        }`}
                      >
                        {hasVerifiedEmail ? (
                          <CheckCircle2 className="h-4 w-4 shrink-0" />
                        ) : (
                          <AlertTriangle className="h-4 w-4 shrink-0" />
                        )}
                        <span className="truncate">
                          {cand.verification.email_result.email || "Email lookup needed"}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>

              {data && data.warnings.length > 0 && (
                <div className="space-y-1 pt-1 text-sm text-[#9A5B13]">
                  {data.warnings.map((w, i) => (
                    <p key={i}>{w}</p>
                  ))}
                </div>
              )}

              {data && (
                <details className="pt-1 text-sm text-[#4B5563]">
                  <summary className="cursor-pointer font-medium text-[#374151] hover:text-[#111827]">
                    Run info
                  </summary>
                  <div className="mt-1.5 space-y-0.5 pl-1">
                    <p>Run: {data.run_id}</p>
                    <p>Corpus chunks: {data.pipeline_diagnostics.wickard_corpus_chunks}</p>
                  </div>
                </details>
              )}
            </aside>

            {selected && (
              <section className="rounded-lg border border-[#D8D3C8] bg-white p-5 sm:p-6 lg:col-span-8">
                <div className="space-y-3 border-b border-[#E4E0D8] pb-4">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-[#4B5563]">
                    <span>{selected.extracted_work.signal.source_name}</span>
                    {selected.extracted_work.published_date && (
                      <span>· {selected.extracted_work.published_date}</span>
                    )}
                    <a
                      href={selected.extracted_work.article_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-[#16325B] hover:underline"
                    >
                      <span>Read article</span>
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  </div>

                  <h2 className="font-serif text-xl font-medium leading-snug text-[#111827] sm:text-2xl">
                    {selected.timely_topic}
                  </h2>

                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#E4E0D8] bg-[#FAF9F6] px-4 py-3">
                    <div className="min-w-0 space-y-0.5">
                      <div className="text-sm font-semibold text-[#111827]">
                        {selected.verification.candidate_name}
                        {selected.verification.title ? ` · ${selected.verification.title}` : ""}
                        {selected.verification.law_firm ? `, ${selected.verification.law_firm}` : ""}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-sm">
                        {selected.verification.email_result.email ? (
                          <>
                            <span
                              className={`font-medium [overflow-wrap:anywhere] ${
                                selected.verification.email_result.confidence === "high"
                                  ? "text-[#0F6B4B]"
                                  : "text-[#9A5B13]"
                              }`}
                            >
                              {selected.verification.email_result.email}
                            </span>
                            <button
                              type="button"
                              onClick={() => handleCopyEmail(selected.verification.email_result.email)}
                              className="inline-flex items-center gap-1 text-[#16325B] hover:underline"
                            >
                              {copiedEmail ? (
                                <Check className="h-3.5 w-3.5 text-[#0F6B4B]" />
                              ) : (
                                <Copy className="h-3.5 w-3.5" />
                              )}
                              <span>{copiedEmail ? "Copied" : "Copy"}</span>
                            </button>
                          </>
                        ) : (
                          <span className="text-[#9A5B13]">
                            No verified email yet (see Sources & email tab)
                          </span>
                        )}
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => setActiveTab("draft")}
                      className="inline-flex shrink-0 items-center gap-2 rounded-md bg-[#16325B] px-3.5 py-2 text-sm font-medium text-white transition-colors hover:bg-[#1E4278]"
                    >
                      <Mail className="h-4 w-4" />
                      <span>Draft Gmail invite</span>
                    </button>
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap gap-2 border-b border-[#E4E0D8] pb-3.5" role="tablist">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={activeTab === "verify"}
                    onClick={() => setActiveTab("verify")}
                    className={`rounded-md px-3.5 py-2 text-sm font-medium transition-colors ${
                      activeTab === "verify"
                        ? "bg-[#16325B] text-white"
                        : "bg-[#F3F1EC] text-[#374151] hover:bg-[#E7E3DA]"
                    }`}
                  >
                    Sources & email ({selected.verification.evidence_sources.length + selected.verification.email_result.sources.length})
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={activeTab === "audit"}
                    onClick={() => setActiveTab("audit")}
                    className={`rounded-md px-3.5 py-2 text-sm font-medium transition-colors ${
                      activeTab === "audit"
                        ? "bg-[#16325B] text-white"
                        : "bg-[#F3F1EC] text-[#374151] hover:bg-[#E7E3DA]"
                    }`}
                  >
                    Fact-check ({Math.round(selected.draft.support_rate * 100)}%)
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={activeTab === "draft"}
                    onClick={() => setActiveTab("draft")}
                    className={`rounded-md px-3.5 py-2 text-sm font-medium transition-colors ${
                      activeTab === "draft"
                        ? "bg-[#16325B] text-white"
                        : "bg-[#F3F1EC] text-[#374151] hover:bg-[#E7E3DA]"
                    }`}
                  >
                    Draft & Gmail
                  </button>
                </div>

                <div className="mt-5">
                  {activeTab === "verify" && <VerificationTrail verification={selected.verification} />}
                  {activeTab === "audit" && <RagAuditDrawer draft={selected.draft} />}
                  {activeTab === "draft" && (
                    <DraftWorkbench
                      draft={selected.draft}
                      gmailSessionId={gmailSessionId}
                      gmailConnected={gmailConnected}
                      gmailOAuthConfigured={Boolean(health?.gmail_oauth_configured)}
                      appsScriptWebhookUrl={webhookUrl}
                    />
                  )}
                </div>
              </section>
            )}
          </div>
        )}
      </main>

      {showSettings && (
        <SettingsModal
          keys={keys}
          appsScriptWebhookUrl={webhookUrl}
          onSave={handleSaveSettings}
          onClose={() => setShowSettings(false)}
        />
      )}
      {showCorpus && <CorpusModal onClose={() => setShowCorpus(false)} />}
    </div>
  );
}
