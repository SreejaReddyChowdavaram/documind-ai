import type { ReactNode } from "react";
import { useInfo } from "@/api/queries";
import { useTitle } from "@/components/layout";

const Page = ({ title, children }: { title: string; children: ReactNode }) => (
  <article className="mx-auto max-w-2xl px-4 py-10 sm:py-14">
    <h1 className="text-4xl font-semibold">{title}</h1>
    <p className="mt-3 text-muted">Last changed 24 December 2026</p>
    <div className="reading mt-8">{children}</div>
  </article>
);

export function Privacy() {
  useTitle("Privacy policy");
  const info = useInfo();
  const local = info.data?.llm_provider === "ollama" && info.data.embedding_provider === "ollama";
  return (
    <Page title="Privacy policy">
      <p>This page says what this DocuMind AI server stores, why, and how you remove it.</p>
      <h2>What is stored</h2>
      <ul>
        <li>Your name, email address and a one-way hash of your password. The password itself is never stored.</li>
        <li>The files you upload, the text read from them, and numeric representations of that text used for searching.</li>
        <li>Your questions, the answers, and the summaries, quizzes and flashcards you create.</li>
        <li>A list of your recent actions, and counts of how much AI you use, which enforce the daily limits.</li>
      </ul>
      <h2>Who can see it</h2>
      <p>
        Only your account can open your documents, chats and study material. Whoever runs this server can technically reach
        its database and files, as with any hosted service.
      </p>
      <h2>Where AI runs</h2>
      <p>
        {!info.data
          ? "The AI model in use is shown under Settings."
          : local
            ? "This server uses AI models running on the server itself. Your documents and questions are not sent to an outside AI service."
            : "This server uses an outside AI provider. To answer a question, it sends that question and the matching passages. To make a document searchable or summarise it, it sends the document's text. That provider's own privacy terms apply to what it receives."}
      </p>
      <h2>Cookies</h2>
      <p>
        One cookie keeps you logged in. It is not used for tracking, and there are no advertising or analytics cookies. Your
        light or dark theme choice is saved in your browser.
      </p>
      <h2>Deleting your data</h2>
      <p>
        Deleting a document removes the file, its text, its search data and everything generated from it. Deleting your
        account under Settings removes everything listed above. Copies in backups last until those backups expire, which
        depends on how this server is run.
      </p>
      <h2>Questions</h2>
      <p>Contact the person or organisation that gave you access to this server.</p>
    </Page>
  );
}

export function Terms() {
  useTitle("Terms of service");
  return (
    <Page title="Terms of service">
      <p>By creating an account on this server you agree to the following.</p>
      <h2>Your documents</h2>
      <p>
        You keep all rights to what you upload. Upload only files you're allowed to use. You give this service permission to
        store and process them for one purpose: providing its features to you.
      </p>
      <h2>Answers can be wrong</h2>
      <p>
        Answers, summaries and study material are written by an AI model. They are checked against your documents, but the
        check can miss mistakes. Read the cited page before you rely on anything important. Nothing here is legal, medical or
        financial advice.
      </p>
      <h2>Fair use</h2>
      <ul>
        <li>Don't upload malware or unlawful content.</li>
        <li>Don't try to reach other people's data, get around the limits, or disrupt the service.</li>
        <li>Keep your password and access tokens private. You're responsible for what is done with them.</li>
      </ul>
      <h2>Availability</h2>
      <p>
        The service is provided as it is, without a guarantee that it will always be available. Keep your own copy of
        anything you can't afford to lose.
      </p>
      <h2>Ending your account</h2>
      <p>You can delete your account at any time under Settings. An account that breaks these terms can be closed.</p>
    </Page>
  );
}
