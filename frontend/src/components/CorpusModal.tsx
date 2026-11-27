import { useEffect, useState } from "react";
import { ExternalLink, X } from "lucide-react";
import { fetchCorpus } from "../api";
import type { CorpusDocument } from "../types";

interface Props {
  onClose: () => void;
}

export function CorpusModal({ onClose }: Props) {
  const [docs, setDocs] = useState<CorpusDocument[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchCorpus()
      .then(setDocs)
      .catch(() => setDocs([]))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Indexed Wickard CLE corpus"
        className="flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-lg border border-[#D8D3C8] bg-[#FAF9F6] shadow-xl"
      >
        <div className="flex items-center justify-between border-b border-[#E4E0D8] bg-white px-6 py-4">
          <div>
            <h2 className="font-serif text-xl font-semibold text-[#111827]">Wickard CLE reference library</h2>
            <p className="mt-0.5 text-sm text-[#4B5563]">
              How the AI knows Wickard's programs: when drafting an invite, our RAG system pulls matching passages here alongside the attorney's article.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close corpus viewer"
            className="rounded p-1.5 text-[#4B5563] transition-colors hover:bg-[#F3F1EC] hover:text-[#111827]"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 divide-y divide-[#E4E0D8] overflow-y-auto px-6 py-2 text-sm">
          {loading ? (
            <p className="py-6 text-[#4B5563]">Loading indexed documents...</p>
          ) : (
            docs.map((doc) => (
              <div key={doc.doc_id} className="py-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="text-base font-semibold text-[#111827]">{doc.title}</h3>
                  <a
                    href={doc.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-[#16325B] hover:underline"
                  >
                    <span>{doc.doc_id}</span>
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>
                <p className="mt-1.5 leading-relaxed text-[#374151]">{doc.text}</p>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
