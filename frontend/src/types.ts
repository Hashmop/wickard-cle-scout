export interface RuntimeKeys {
  gemini_api_key?: string;
  openai_api_key?: string;
  serper_api_key?: string;
  hunter_api_key?: string;
}

export interface TopicSignal {
  title: string;
  url: string;
  source_name: string;
  source_type: string;
  published_at: string;
  summary: string;
}

export interface ExtractedWork {
  signal: TopicSignal;
  article_title: string;
  article_url: string;
  full_text: string;
  word_count: number;
  candidate_name: string;
  candidate_role: string;
  law_firm: string;
  firm_domain: string;
  known_bio_url?: string;
  jdsupra_profile_url?: string;
  published_date: string;
  extraction_method: string;
}

export interface EvidenceSource {
  label: string;
  url: string;
  source_type: string;
  status: "verified" | "found" | "needs_review";
  snippet: string;
}

export interface EmailCandidate {
  email: string;
  confidence: "high" | "medium" | "low" | "unverified";
  confidence_score: number;
  method: string;
  mx_hosts: string[];
  mail_gateway: string;
  is_catch_all_risk: boolean;
  sources: EvidenceSource[];
  notes: string;
}

export interface AttorneyVerification {
  candidate_name: string;
  is_us_attorney: boolean;
  identity_status: "verified" | "likely_attorney" | "needs_review";
  title: string;
  law_firm: string;
  firm_domain: string;
  jurisdiction: string;
  bar_number: string;
  firm_bio_url: string;
  email_result: EmailCandidate;
  evidence_sources: EvidenceSource[];
  reviewer_checklist: string[];
}

export interface RetrievedChunk {
  chunk_id: string;
  corpus: "wickard_cle" | "attorney_work";
  title: string;
  source_url: string;
  text: string;
  bm25_score: number;
  vector_score: number;
  rrf_score: number;
}

export interface ClaimAuditItem {
  claim_text: string;
  verdict: "supported" | "partially_supported" | "unsupported";
  supporting_chunk_id: string;
  supporting_quote: string;
  source_url: string;
  reviewer_note: string;
}

export interface OutreachDraft {
  recipient_name: string;
  recipient_email: string;
  subject: string;
  suggested_cle_title: string;
  suggested_takeaways: string[];
  body_text: string;
  word_count: number;
  retrieved_chunks: RetrievedChunk[];
  claim_audits: ClaimAuditItem[];
  support_rate: number;
  generation_mode: string;
}

export interface CandidateResult {
  rank: number;
  relevance_score: number;
  timely_topic: string;
  why_now: string;
  extracted_work: ExtractedWork;
  verification: AttorneyVerification;
  draft: OutreachDraft;
}

export interface ScoutResponse {
  run_id: string;
  generated_at: string;
  query: string;
  practice_area: string;
  candidates: CandidateResult[];
  pipeline_diagnostics: Record<string, string | number>;
  warnings: string[];
}

export interface HealthStatus {
  status: string;
  gemini_configured: boolean;
  openai_configured: boolean;
  serper_configured: boolean;
  hunter_configured: boolean;
  gmail_oauth_configured: boolean;
  gemini_model: string;
}

export interface CorpusDocument {
  doc_id: string;
  title: string;
  source_url: string;
  text: string;
}
