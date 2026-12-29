import { useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { api } from "@/api/client";
import { useAction, useSummaries } from "@/api/queries";
import type { DocRef, Language, Summary, SummaryInput, SummaryKind } from "@/api/types";
import { DocumentPicker } from "@/components/document-picker";
import { JobRow } from "@/components/job";
import { PageBody, useTitle } from "@/components/layout";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/ui/feedback";
import { Field, Input, Segmented, Select } from "@/components/ui/form";
import { COMPARE_KINDS, LANGUAGES, SUMMARY_KINDS, kindLabel } from "@/lib/kinds";

const REFRESH = [["summaries"]];

export const Summaries = () => <Maker group="summary" />;
export const Compare = () => <Maker group="comparison" />;

function Maker({ group }: { group: "summary" | "comparison" }) {
  const comparing = group === "comparison";
  useTitle(comparing ? "Compare" : "Summaries");
  const list = useSummaries(group);
  const base = comparing ? "/compare" : "/summaries";
  return (
    <PageBody>
      <PageHeader title={comparing ? "Compare documents" : "Summaries"}>
        {comparing
          ? "Choose two to eight documents and what you want to find out about them."
          : "Choose a document and the kind of summary you need. Each point links to its page."}
      </PageHeader>
      <div className="grid gap-x-10 gap-y-12 lg:grid-cols-[22rem_1fr]">
        {/* Keyed so that moving between the two pages starts with a fresh form. */}
        <MakerForm key={group} comparing={comparing} base={base} />
        <section aria-labelledby="made">
          <h2 id="made" className="border-b pb-3 text-xl font-semibold">
            {comparing ? "Your comparisons" : "Your summaries"}
          </h2>
          {list.isError ? (
            <ErrorState error={list.error} onRetry={() => void list.refetch()} />
          ) : list.isPending ? (
            <LoadingRows className="mt-3" />
          ) : list.data.items.length === 0 ? (
            <div className="mt-5">
              <EmptyState title={comparing ? "Nothing compared yet" : "No summaries yet"}>
                What you create is kept here, ready to reread or download.
              </EmptyState>
            </div>
          ) : (
            <ul className="divide-y">
              {list.data.items.map((summary) => (
                <JobRow
                  key={summary.id}
                  job={summary}
                  to={`${base}/${summary.id}`}
                  path="/summaries"
                  refresh={REFRESH}
                  detail={
                    <>
                      <span>{kindLabel(summary.kind)}</span>
                      <span>{summary.language}</span>
                    </>
                  }
                />
              ))}
            </ul>
          )}
        </section>
      </div>
    </PageBody>
  );
}

function MakerForm({ comparing, base }: { comparing: boolean; base: string }) {
  const navigate = useNavigate();
  const given = (useLocation().state as { document?: DocRef } | null)?.document;
  const kinds = comparing ? COMPARE_KINDS : SUMMARY_KINDS;
  const [documents, setDocuments] = useState<DocRef[]>(given ? [given] : []);
  const [kind, setKind] = useState<SummaryKind>(kinds[0]!.value);
  const [length, setLength] = useState<NonNullable<SummaryInput["length"]>>("medium");
  const [language, setLanguage] = useState<Language>("English");
  const [focus, setFocus] = useState("");
  const create = useAction((json: SummaryInput) => api<Summary>("/summaries", { json }), {
    refresh: REFRESH,
    onSuccess: (summary) => void navigate(`${base}/${summary.id}`),
  });
  const explaining = kind === "explanation";
  const missing = documents.length < (comparing ? 2 : 1) || (explaining && !focus.trim());
  return (
    <form
      className="space-y-5"
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate({ document_ids: documents.map((d) => d.id), kind, length, language, focus: focus.trim() || null });
      }}
    >
      <DocumentPicker
        label={comparing ? "Documents to compare" : "Document"}
        selected={documents}
        onChange={setDocuments}
        max={comparing || explaining ? 8 : 1}
      />
      <Field label={comparing ? "What to find out" : "Kind of summary"} hint={kinds.find((k) => k.value === kind)?.hint}>
        <Select
          value={kind}
          onChange={(event) => {
            setKind(event.target.value as SummaryKind);
            if (!comparing) setDocuments(documents.slice(0, 1));
          }}
        >
          {kinds.map((k) => (
            <option key={k.value} value={k.value}>
              {k.label}
            </option>
          ))}
        </Select>
      </Field>
      <Field label={explaining ? "Concept to explain" : "Focus on (optional)"}>
        <Input value={focus} maxLength={300} placeholder={explaining ? "For example, back pressure" : "A topic, such as costs"} onChange={(e) => setFocus(e.target.value)} />
      </Field>
      <div>
        <p className="mb-1.5 text-sm font-medium">Length</p>
        <Segmented
          label="Length"
          value={length}
          onChange={setLength}
          options={[
            { value: "short", label: "Short" },
            { value: "medium", label: "Medium" },
            { value: "long", label: "Long" },
          ]}
        />
      </div>
      <Field label="Language">
        <Select value={language} onChange={(event) => setLanguage(event.target.value as Language)}>
          {LANGUAGES.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </Select>
      </Field>
      <Button type="submit" className="w-full" busy={create.isPending} disabled={missing}>
        {comparing ? "Compare" : "Create summary"}
      </Button>
      {comparing && documents.length === 1 && <p className="text-sm text-muted">Choose at least one more document.</p>}
    </form>
  );
}
