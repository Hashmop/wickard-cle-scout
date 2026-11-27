import { useState } from "react";
import { AlertCircle, CheckCircle2, ChevronDown, ExternalLink } from "lucide-react";
import type { OutreachDraft } from "../types";

interface Props {
  draft: OutreachDraft;
}

export function RagAuditDrawer({ draft }: Props) {
  const [subTab, setSubTab] = useState<"claims" | "chunks">("claims");
  const [showTech, setShowTech] = useState(false);

  return (
    <div className="space-y-5 text-sm leading-relaxed text-[#374151]">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E4E0D8] pb-4">
        <div>
          <h3 className="text-base font-semibold text-[#111827]">
            {Math.round(draft.support_rate * 100)}% backed by source text
          </h3>
          <p className="text-[#4B5563]">Each invite claim is verified against retrieved passages.</p>
        </div>

        <div className="inline-flex rounded-md border border-[#D8D3C8] bg-[#FAF9F6] p-0.5" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={subTab === "claims"}
            onClick={() => setSubTab("claims")}
            className={`rounded px-3 py-1.5 font-medium transition-colors ${
              subTab === "claims" ? "bg-[#16325B] text-white" : "text-[#374151] hover:bg-[#EFECE4]"
            }`}
          >
            Claims ({draft.claim_audits.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={subTab === "chunks"}
            onClick={() => setSubTab("chunks")}
            className={`rounded px-3 py-1.5 font-medium transition-colors ${
              subTab === "chunks" ? "bg-[#16325B] text-white" : "text-[#374151] hover:bg-[#EFECE4]"
            }`}
          >
            Passages ({draft.retrieved_chunks.length})
          </button>
        </div>
      </div>

      {subTab === "claims" ? (
        <div className="divide-y divide-[#E4E0D8]">
          {draft.claim_audits.map((audit, idx) => {
            const ok = audit.verdict === "supported";
            const partial = audit.verdict === "partially_supported";
            return (
              <div key={idx} className="py-3 first:pt-0 last:pb-0">
                <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
                  <p className="font-medium text-[#111827]">{audit.claim_text}</p>
                  <span
                    className={`inline-flex shrink-0 items-center gap-1 font-medium ${
                      ok ? "text-[#0F6B4B]" : partial ? "text-[#9A5B13]" : "text-rose-700"
                    }`}
                  >
                    {ok ? <CheckCircle2 className="h-4 w-4" /> : <AlertCircle className="h-4 w-4" />}
                    <span>{ok ? "Supported" : partial ? "Partial" : "Unverified"}</span>
                  </span>
                </div>
                {audit.supporting_quote && (
                  <blockquote className="mt-1.5 border-l-2 border-[#C8C2B6] pl-3 text-[#4B5563] [overflow-wrap:anywhere]">
                    "{audit.supporting_quote}"
                  </blockquote>
                )}
                <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[#4B5563]">
                  {audit.source_url && (
                    <a
                      href={audit.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-[#16325B] hover:underline"
                    >
                      <span>View source</span>
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                  {showTech && audit.supporting_chunk_id && <span>ID: {audit.supporting_chunk_id}</span>}
                  {showTech && audit.reviewer_note && <span>{audit.reviewer_note}</span>}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="divide-y divide-[#E4E0D8]">
          {draft.retrieved_chunks.map((chunk) => (
            <div key={chunk.chunk_id} className="py-3 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <div className="font-medium text-[#111827]">
                  {chunk.corpus === "wickard_cle" ? "Wickard CLE" : "Author article"}: {chunk.title}
                </div>
                {showTech && (
                  <div className="text-[#4B5563]">
                    RRF {chunk.rrf_score.toFixed(4)} | BM25 {chunk.bm25_score.toFixed(2)} | Vector {chunk.vector_score.toFixed(2)}
                  </div>
                )}
              </div>
              <p className="mt-1 text-[#374151] [overflow-wrap:anywhere]">{chunk.text}</p>
              <a
                href={chunk.source_url}
                target="_blank"
                rel="noreferrer"
                className="mt-1 inline-flex items-center gap-1 text-[#16325B] [overflow-wrap:anywhere] hover:underline"
              >
                <span>Open reference</span>
                <ExternalLink className="h-3.5 w-3.5 shrink-0" />
              </a>
            </div>
          ))}
        </div>
      )}

      <div>
        <button
          type="button"
          onClick={() => setShowTech((v) => !v)}
          aria-expanded={showTech}
          className="inline-flex items-center gap-1 font-medium text-[#16325B] transition-colors hover:underline"
        >
          <ChevronDown className={`h-4 w-4 transition-transform ${showTech ? "rotate-180" : ""}`} />
          <span>{showTech ? "Hide technical RAG details" : "Show technical RAG scores"}</span>
        </button>
        {showTech && (
          <p className="mt-2 rounded-md border border-[#E4E0D8] bg-[#FAF9F6] px-3.5 py-2 text-[#4B5563]">
            Engine: {draft.generation_mode}
          </p>
        )}
      </div>
    </div>
  );
}
