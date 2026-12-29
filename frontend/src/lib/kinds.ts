import type { Difficulty, Language, SummaryKind } from "@/api/types";

interface Kind {
  value: SummaryKind;
  label: string;
  hint: string;
}

export const SUMMARY_KINDS: Kind[] = [
  { value: "short", label: "Short summary", hint: "What it's about and what matters most." },
  { value: "detailed", label: "Detailed summary", hint: "Every main topic, in order." },
  { value: "chapters", label: "Chapter by chapter", hint: "One part for each chapter or section." },
  { value: "bullets", label: "Bullet points", hint: "One idea per line, grouped by topic." },
  { value: "concepts", label: "Important concepts", hint: "Each concept with a short explanation." },
  { value: "definitions", label: "Key definitions", hint: "Terms the document defines." },
  { value: "executive", label: "Executive summary", hint: "Purpose, findings, implications and actions." },
  { value: "academic", label: "Research summary", hint: "Objective, method, results, limits and conclusion." },
  { value: "revision", label: "Revision notes", hint: "Facts worth memorising, with a quick recap." },
  { value: "explanation", label: "Explain a concept", hint: "One idea in simple words. Name it below." },
];

export const COMPARE_KINDS: Kind[] = [
  { value: "compare", label: "Side-by-side table", hint: "One column for each document." },
  { value: "differences", label: "Differences", hint: "Where scope, facts or conclusions differ." },
  { value: "common", label: "Common ground", hint: "What appears in more than one document." },
  { value: "conflicts", label: "Contradictions", hint: "Figures, dates or claims that disagree." },
  { value: "combined", label: "Combined summary", hint: "All of them as one text, by theme." },
];

export const kindLabel = (kind: string) =>
  [...SUMMARY_KINDS, ...COMPARE_KINDS].find((k) => k.value === kind)?.label ?? kind;

export const LANGUAGES: Exclude<Language, "auto">[] = [
  "English", "Hindi", "Telugu", "Tamil", "Kannada", "Malayalam", "Bengali", "Marathi", "Gujarati",
];

export const DIFFICULTIES: { value: Difficulty; label: string }[] = [
  { value: "beginner", label: "Beginner" },
  { value: "intermediate", label: "Intermediate" },
  { value: "advanced", label: "Advanced" },
];
