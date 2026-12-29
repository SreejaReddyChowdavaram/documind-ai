import type { AppInfo, Citation, ConversationDetail, Dashboard, Doc, Message, Session } from "@/api/types";

const NOW = "2026-12-24T10:00:00Z";

export const session: Session = {
  access_token: "test-access",
  user: { id: "u1", name: "Asha Rao", email: "asha@example.com", answer_language: "auto", email_verified: true, two_factor_enabled: false, created_at: NOW },
};

export const info: AppInfo = {
  llm_provider: "ollama",
  llm_model: "test-model",
  embedding_provider: "ollama",
  embedding_model: "test-embeddings",
  is_mock: false,
  ocr_available: true,
  max_upload_mb: 50,
  password_reset_available: true,
  email_verification_required: false,
};

export const doc = (values: Partial<Doc> = {}): Doc => ({
  id: "d1",
  title: "Leave Policy",
  original_filename: "Leave Policy.docx",
  file_type: "docx",
  size_bytes: 4200,
  status: "completed",
  stage: null,
  progress: 100,
  error_message: null,
  page_count: 2,
  word_count: 140,
  used_ocr: false,
  tags: [],
  collections: [],
  created_at: NOW,
  processed_at: NOW,
  ...values,
});

export const dashboard = (values: Partial<Dashboard> = {}): Dashboard => ({
  documents_total: 1,
  documents_ready: 1,
  documents_processing: 0,
  documents_failed: 0,
  conversations_total: 3,
  questions_total: 17,
  summaries_total: 2,
  storage_bytes: 4200,
  storage_limit_bytes: 1024 ** 3,
  recent_documents: [doc()],
  recent_activity: [{ id: "a1", action: "asked", subject: "How much leave?", link: "/chat/c1", created_at: NOW }],
  ...values,
});

export const citation = (values: Partial<Citation> = {}): Citation => ({
  marker: 1,
  document_id: "d1",
  document_title: "Leave Policy",
  position: 2,
  page_number: null,
  label: "Section 2",
  quote: "Employees receive 25 days of annual leave.",
  supported: true,
  support_score: 0.9,
  ...values,
});

export const message = (values: Partial<Message> = {}): Message => ({
  id: "m2",
  role: "assistant",
  content: "You get 25 days [3].",
  outcome: "answered",
  stopped: false,
  model: "test-model",
  latency_ms: 1200,
  created_at: NOW,
  citations: [citation({ marker: 3 })],
  ...values,
});

export const question = message({ id: "m1", role: "user", content: "How much leave do I get?", outcome: null, citations: [], latency_ms: null });

export const conversation = (messages: Message[] = []): ConversationDetail => ({
  id: "c1",
  title: "How much leave do I get?",
  scope: "library",
  documents: [],
  created_at: NOW,
  updated_at: NOW,
  messages,
});

export const paged = <T>(items: T[]) => ({ items, total: items.length, limit: 20, offset: 0 });
