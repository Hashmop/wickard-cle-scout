import { useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronDown, ExternalLink, ShieldCheck } from "lucide-react";
import type { AttorneyVerification } from "../types";

interface Props {
  verification: AttorneyVerification;
}

export function VerificationTrail({ verification }: Props) {
  const { email_result } = verification;
  const needsAttention = verification.identity_status === "needs_review" || !email_result.email;
  const [showDetails, setShowDetails] = useState(needsAttention);

  const statusTone =
    verification.identity_status === "verified"
      ? "text-[#0F6B4B]"
      : verification.identity_status === "likely_attorney"
      ? "text-[#111827]"
      : "text-[#9A5B13]";

  const emailTone =
    email_result.confidence === "high"
      ? "text-[#0F6B4B]"
      : email_result.confidence === "medium"
      ? "text-[#111827]"
      : "text-[#9A5B13]";

  const roleFirm = [verification.title, verification.law_firm].filter(Boolean).join(", ");
  const allSources = [...verification.evidence_sources, ...email_result.sources];

  return (
    <div className="space-y-5 text-sm leading-relaxed text-[#374151]">
      <div className="grid gap-5 border-b border-[#E4E0D8] pb-4 md:grid-cols-2">
        <div>
          <h3 className="font-semibold text-[#111827]">Attorney identity</h3>
          <p className={`mt-1 flex items-center gap-1.5 font-medium ${statusTone}`}>
            {verification.identity_status === "verified" ? (
              <ShieldCheck className="h-4 w-4 shrink-0" />
            ) : (
              <AlertTriangle className="h-4 w-4 shrink-0" />
            )}
            <span>
              {verification.identity_status === "verified"
                ? "Verified U.S. attorney"
                : verification.identity_status === "likely_attorney"
                ? "Likely U.S. attorney"
                : "Needs manual identity check"}
            </span>
          </p>
          <p className="mt-1 text-[#4B5563]">
            {roleFirm || "Role and firm unresolved"}
            {verification.jurisdiction ? ` · ${verification.jurisdiction}` : ""}
            {verification.bar_number ? ` · Bar #${verification.bar_number}` : ""}
          </p>
        </div>

        <div>
          <h3 className="font-semibold text-[#111827]">Email confidence</h3>
          <p className={`mt-1 flex items-center gap-1.5 font-medium [overflow-wrap:anywhere] ${emailTone}`}>
            {email_result.confidence === "high" ? (
              <CheckCircle2 className="h-4 w-4 shrink-0" />
            ) : (
              <AlertTriangle className="h-4 w-4 shrink-0" />
            )}
            <span>
              {email_result.email
                ? `${email_result.email} (${Math.round(email_result.confidence_score * 100)}% ${email_result.confidence})`
                : "No verified email found"}
            </span>
          </p>
          <p className="mt-1 text-[#4B5563]">
            {email_result.email
              ? email_result.is_catch_all_risk
                ? "Catch-all mail server detected; spot-check spelling on firm bio."
                : `Checked via ${email_result.method.replace(/_/g, " ")}.`
              : email_result.notes || "Check firm directory or bar link below."}
          </p>
        </div>
      </div>

      <div>
        <h3 className="font-semibold text-[#111827]">Sources ({allSources.length})</h3>
        <div className="mt-2 divide-y divide-[#E4E0D8] border-t border-b border-[#E4E0D8]">
          {allSources.map((src, i) => (
            <div
              key={`${src.url}-${i}`}
              className="flex flex-col gap-1 py-2.5 sm:flex-row sm:items-baseline sm:justify-between sm:gap-4"
            >
              <div className="min-w-0">
                <a
                  href={src.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 font-medium text-[#16325B] [overflow-wrap:anywhere] hover:underline"
                >
                  <span>{src.label}</span>
                  <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                </a>
                {showDetails && src.snippet && (
                  <p className="mt-0.5 text-[#4B5563] [overflow-wrap:anywhere]">{src.snippet}</p>
                )}
              </div>
              <span
                className={`shrink-0 font-medium ${
                  src.status === "verified"
                    ? "text-[#0F6B4B]"
                    : src.status === "found"
                    ? "text-[#4B5563]"
                    : "text-[#9A5B13]"
                }`}
              >
                {src.status === "verified" ? "Verified" : src.status === "found" ? "Link" : "Review"}
              </span>
            </div>
          ))}
        </div>
      </div>

      <div>
        <button
          type="button"
          onClick={() => setShowDetails((v) => !v)}
          aria-expanded={showDetails}
          className="inline-flex items-center gap-1 font-medium text-[#16325B] transition-colors hover:underline"
        >
          <ChevronDown className={`h-4 w-4 transition-transform ${showDetails ? "rotate-180" : ""}`} />
          <span>{showDetails ? "Hide verification details" : "Show verification details & checklist"}</span>
        </button>

        {showDetails && (
          <div className="mt-3 space-y-2 rounded-md border border-[#E4E0D8] bg-[#FAF9F6] p-3.5 text-[#4B5563]">
            <div>
              <span className="font-medium text-[#111827]">Mail server: </span>
              <span className="[overflow-wrap:anywhere]">{email_result.mail_gateway || "Not checked"}</span>
            </div>
            {email_result.notes && (
              <div>
                <span className="font-medium text-[#111827]">Notes: </span>
                <span className="[overflow-wrap:anywhere]">{email_result.notes}</span>
              </div>
            )}
            {verification.reviewer_checklist.length > 0 && (
              <ul className="list-disc space-y-1 pl-5">
                {verification.reviewer_checklist.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
