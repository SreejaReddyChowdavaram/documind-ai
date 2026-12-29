import {
  QueryClient,
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
  type UseMutationOptions,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError, api, messageOf } from "./client";
import type {
  Analytics, ApiToken, AppInfo, Collection, Conversation, ConversationDetail, Dashboard, Deck, DeckDetail, Doc,
  Device, DocStatus, JobStatus, Pack, PageText, Paged, Quiz, QuizDetail, StudyProgress, Summary, SummaryDetail,
  TwoFactorState, Usage,
} from "./types";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      // A missing or forbidden item will not appear by asking again.
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
});

const POLL = 1500;
const running = (status?: JobStatus | DocStatus) =>
  status === "queued" || status === "processing" || status === "uploaded";
const pollList = <T extends { status: JobStatus | DocStatus }>(data?: Paged<T>) =>
  data?.items.some((item) => running(item.status)) ? POLL : false;

export interface DocumentFilters {
  search?: string;
  status?: DocStatus;
  file_type?: string;
  tag?: string;
  collection_id?: string;
  sort?: string;
  limit?: number;
  offset?: number;
}

export const useInfo = () =>
  useQuery({ queryKey: ["info"], queryFn: () => api<AppInfo>("/info"), staleTime: Infinity });

export const useDocuments = (filters: DocumentFilters = {}) =>
  useQuery({
    queryKey: ["documents", filters],
    queryFn: () => api<Paged<Doc>>("/documents", { params: { ...filters } }),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => pollList(query.state.data),
  });

export const useDocument = (id: string) =>
  useQuery({
    queryKey: ["documents", id],
    queryFn: () => api<Doc>(`/documents/${id}`),
    refetchInterval: (query) => (running(query.state.data?.status) ? POLL : false),
  });

export const usePage = (documentId: string, position: number, enabled = true) =>
  useQuery({
    queryKey: ["pages", documentId, position],
    queryFn: async () => {
      const page = await api<Paged<PageText>>(`/documents/${documentId}/pages`, {
        params: { limit: 1, offset: position - 1 },
      });
      return page.items[0] ?? null;
    },
    enabled,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });

export const useSections = (documentId?: string) =>
  useQuery({
    queryKey: ["sections", documentId],
    queryFn: () => api<string[]>(`/documents/${documentId}/sections`),
    enabled: Boolean(documentId),
  });

export const useTags = () => useQuery({ queryKey: ["tags"], queryFn: () => api<string[]>("/documents/tags") });
export const useCollections = () =>
  useQuery({ queryKey: ["collections"], queryFn: () => api<Collection[]>("/collections") });

export const useConversations = (search = "", limit = 50) =>
  useQuery({
    queryKey: ["conversations", { search, limit }],
    queryFn: () => api<Paged<Conversation>>("/conversations", { params: { search, limit } }),
    placeholderData: keepPreviousData,
  });
export const useConversation = (id?: string) =>
  useQuery({
    queryKey: ["conversations", id],
    queryFn: () => api<ConversationDetail>(`/conversations/${id}`),
    enabled: Boolean(id),
  });

export const useSummaries = (group: "summary" | "comparison") =>
  useQuery({
    queryKey: ["summaries", group],
    queryFn: () => api<Paged<Summary>>("/summaries", { params: { group, limit: 50 } }),
    refetchInterval: (query) => pollList(query.state.data),
  });
export const useSummary = (id: string) =>
  useQuery({
    queryKey: ["summaries", id],
    queryFn: () => api<SummaryDetail>(`/summaries/${id}`),
    refetchInterval: (query) => (running(query.state.data?.status) ? POLL : false),
  });

export const useQuizzes = () =>
  useQuery({
    queryKey: ["quizzes", "list"],
    queryFn: () => api<Paged<Quiz>>("/quizzes", { params: { limit: 50 } }),
    refetchInterval: (query) => pollList(query.state.data),
  });
export const useQuiz = (id: string) =>
  useQuery({
    queryKey: ["quizzes", id],
    queryFn: () => api<QuizDetail>(`/quizzes/${id}`),
    refetchInterval: (query) => (running(query.state.data?.status) ? POLL : false),
  });
export const useDecks = () =>
  useQuery({
    queryKey: ["decks", "list"],
    queryFn: () => api<Paged<Deck>>("/flashcards", { params: { limit: 50 } }),
    refetchInterval: (query) => pollList(query.state.data),
  });
export const useDeck = (id: string) =>
  useQuery({
    queryKey: ["decks", id],
    queryFn: () => api<DeckDetail>(`/flashcards/${id}`),
    refetchInterval: (query) => (running(query.state.data?.status) ? POLL : false),
  });

const packRunning = (pack?: Pack) =>
  Boolean(pack && [...pack.summaries, ...pack.quizzes, ...pack.decks].some((part) => running(part.status)));
export const usePacks = () =>
  useQuery({
    queryKey: ["packs", "list"],
    queryFn: () => api<Pack[]>("/study/packs"),
    refetchInterval: (query) => (query.state.data?.some(packRunning) ? POLL : false),
  });
export const usePack = (id: string) =>
  useQuery({
    queryKey: ["packs", id],
    queryFn: () => api<Pack>(`/study/packs/${id}`),
    refetchInterval: (query) => (packRunning(query.state.data) ? POLL : false),
  });
export const useStudyProgress = () =>
  useQuery({ queryKey: ["study-progress"], queryFn: () => api<StudyProgress>("/study/progress") });

export const useDashboard = () =>
  useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api<Dashboard>("/analytics/dashboard"),
    refetchInterval: (query) => (query.state.data?.documents_processing ? POLL : false),
  });
export const useAnalytics = (days: number) =>
  useQuery({
    queryKey: ["analytics", days],
    queryFn: () => api<Analytics>("/analytics", { params: { days } }),
    placeholderData: keepPreviousData,
  });
export const useUsage = (days: number) =>
  useQuery({
    queryKey: ["usage", days],
    queryFn: () => api<Usage>("/usage", { params: { days } }),
    placeholderData: keepPreviousData,
  });
export const useApiTokens = () =>
  useQuery({ queryKey: ["tokens"], queryFn: () => api<ApiToken[]>("/users/me/tokens") });

export const useDevices = () =>
  useQuery({ queryKey: ["devices"], queryFn: () => api<Device[]>("/users/me/sessions") });
export const useTwoFactor = () =>
  useQuery({ queryKey: ["two-factor"], queryFn: () => api<TwoFactorState>("/users/me/two-factor") });

/** A mutation that refreshes the lists it affects and reports failure in a toast. */
export function useAction<Input = void, Output = unknown>(
  run: (input: Input) => Promise<Output>,
  { refresh = [], done, ...options }: { refresh?: QueryKey[]; done?: string } & UseMutationOptions<Output, Error, Input> = {},
) {
  const client = useQueryClient();
  return useMutation<Output, Error, Input>({
    mutationFn: run,
    onError: (error) => toast.error(messageOf(error)),
    ...options,
    onSuccess: async (...args) => {
      if (done) toast.success(done);
      await options.onSuccess?.(...args);
      void Promise.all([...refresh, ["dashboard"]].map((queryKey) => client.invalidateQueries({ queryKey })));
    },
  });
}

/** Deleting a document also deletes what was made from it. */
export const AFTER_DOCUMENT_CHANGE: QueryKey[] = [
  ["documents"], ["tags"], ["collections"], ["conversations"], ["summaries"], ["quizzes"], ["decks"], ["packs"],
];
