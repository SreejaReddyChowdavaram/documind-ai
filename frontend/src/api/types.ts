import type { components } from "./schema";

type S = components["schemas"];

export type User = S["UserOut"];
export type Session = S["SessionOut"];
export type AppInfo = S["AppInfoOut"];
export type ApiToken = S["ApiTokenOut"];
export type Device = S["DeviceOut"];
export type TwoFactorState = S["TwoFactorOut"];
export type TwoFactorSetup = S["TwoFactorSetupOut"];
export type Pending = S["PendingOut"];
export type NewApiToken = S["ApiTokenCreated"];
export type Doc = S["DocumentOut"];
export type DocStatus = S["DocumentStatus"];
export type DocRef = S["DocumentRef"];
export type PageText = S["PageOut"];
export type SearchHit = S["SearchHit"];
export type Collection = S["CollectionOut"];
export type Conversation = S["ConversationOut"];
export type ConversationDetail = S["ConversationDetail"];
export type Message = S["MessageOut"];
export type Citation = S["CitationOut"];
export type SummaryKind = NonNullable<S["SummaryIn"]["kind"]>;
export type SummaryInput = S["SummaryIn"];
export type Summary = S["SummaryOut"];
export type SummaryDetail = S["SummaryDetail"];
export type Quiz = S["QuizOut"];
export type QuizInput = S["QuizIn"];
export type QuizDetail = S["QuizDetail"];
export type Question = S["QuestionOut"] | S["QuestionWithAnswer"];
export type AnsweredQuestion = S["QuestionWithAnswer"];
export type AttemptResult = S["AttemptResult"];
export type Deck = S["DeckOut"];
export type DeckInput = S["StudyIn"];
export type DeckDetail = S["DeckDetail"];
export type Card = S["CardOut"];
export type Pack = S["PackOut"];
export type PackInput = S["PackIn"];
export type StudyProgress = S["StudyProgress"];
export type Dashboard = S["DashboardOut"];
export type Analytics = S["AnalyticsOut"];
export type Usage = S["UsageOut"];
export type JobStatus = S["JobStatus"];
export type Difficulty = S["Difficulty"];
export type Language = NonNullable<S["UserUpdateIn"]["answer_language"]>;

export interface Paged<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
