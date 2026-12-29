import { useQueryClient } from "@tanstack/react-query";
import {
  Check, Copy, Ellipsis, Files, History, LoaderCircle, Pencil, Plus, Search, SendHorizontal, Square, Trash2, TriangleAlert,
} from "lucide-react";
import { useCallback, useDeferredValue, useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate, useParams } from "react-router";
import { toast } from "sonner";
import { inReadingOrder } from "@/lib/citations";
import { api, messageOf } from "@/api/client";
import { useAction, useConversation, useConversations } from "@/api/queries";
import { streamAnswer } from "@/api/stream";
import type { Citation, Conversation, ConversationDetail, DocRef, Message } from "@/api/types";
import { DocumentPicker } from "@/components/document-picker";
import { DocumentFlags } from "@/components/flag";
import { useTitle } from "@/components/layout";
import { RichText } from "@/components/markdown";
import { SourceList } from "@/components/source-list";
import { SourcePanel } from "@/components/source-panel";
import { Button, IconButton } from "@/components/ui/button";
import { ConfirmDialog, Dialog, Sheet } from "@/components/ui/dialog";
import { ErrorState, LoadingRows } from "@/components/ui/feedback";
import { Field, Input, Segmented } from "@/components/ui/form";
import { Menu, MenuItem } from "@/components/ui/menu";
import { timeAgo } from "@/lib/utils";

export default function Chat() {
  const { id } = useParams();
  const [listOpen, setListOpen] = useState(false);
  const openList = (
    <Button look="quiet" size="sm" className="xl:hidden" onClick={() => setListOpen(true)}>
      <History /> Past chats
    </Button>
  );
  return (
    <div className="flex h-[calc(100dvh-3.5rem)] lg:h-dvh">
      <aside aria-label="Past chats" className="hidden w-64 shrink-0 border-r xl:block">
        <ConversationList />
      </aside>
      <Sheet open={listOpen} onOpenChange={setListOpen} title="Past chats" side="left">
        <ConversationList onPick={() => setListOpen(false)} />
      </Sheet>
      {id ? <Thread key={id} id={id} openList={openList} /> : <NewChat openList={openList} />}
    </div>
  );
}

function ConversationList({ onPick }: { onPick?: () => void }) {
  const [search, setSearch] = useState("");
  const conversations = useConversations(useDeferredValue(search));
  const [renaming, setRenaming] = useState<Conversation | null>(null);
  const [deleting, setDeleting] = useState<Conversation | null>(null);
  const navigate = useNavigate();
  const { id } = useParams();
  const rename = useAction(
    (title: string) => api(`/conversations/${renaming!.id}`, { method: "PATCH", json: { title } }),
    { refresh: [["conversations"]], onSuccess: () => setRenaming(null) },
  );
  const remove = useAction((conversation: Conversation) => api(`/conversations/${conversation.id}`, { method: "DELETE" }), {
    refresh: [["conversations", { search, limit: 50 }]],
    done: "Chat deleted",
    onSuccess: () => {
      if (deleting?.id === id) void navigate("/chat");
      setDeleting(null);
    },
  });
  return (
    <div className="flex h-full flex-col">
      <div className="space-y-2 p-3">
        <Button asChild look="outline" className="w-full">
          <Link to="/chat" onClick={onPick}>
            <Plus /> New chat
          </Link>
        </Button>
        <div className="relative">
          <Search className="absolute top-3 left-3 size-4 text-muted" aria-hidden />
          <Input type="search" aria-label="Search chats" placeholder="Search chats" className="pl-9" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
      </div>
      <nav aria-label="Past chats" className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {conversations.isError ? (
          <ErrorState error={conversations.error} onRetry={() => void conversations.refetch()} />
        ) : conversations.isPending ? (
          <LoadingRows rows={5} className="h-11" />
        ) : conversations.data.items.length === 0 ? (
          <p className="px-3 py-4 text-muted">{search ? "No chat has this in its title." : "Your chats will be listed here."}</p>
        ) : (
          <ul>
            {conversations.data.items.map((conversation) => (
              <li key={conversation.id} className="group flex items-center rounded-md has-[[aria-current=page]]:bg-sunken hover:bg-sunken">
                <NavLink to={`/chat/${conversation.id}`} onClick={onPick} className="min-w-0 flex-1 rounded-md px-3 py-2">
                  <span className="block truncate">{conversation.title}</span>
                  <span className="block text-sm text-muted">{timeAgo(conversation.updated_at)}</span>
                </NavLink>
                <Menu
                  trigger={
                    <IconButton label={`Actions for ${conversation.title}`} size="iconSm" className="mr-1">
                      <Ellipsis />
                    </IconButton>
                  }
                >
                  <MenuItem onSelect={() => setRenaming(conversation)}>
                    <Pencil /> Rename
                  </MenuItem>
                  <MenuItem danger onSelect={() => setDeleting(conversation)}>
                    <Trash2 /> Delete
                  </MenuItem>
                </Menu>
              </li>
            ))}
          </ul>
        )}
      </nav>
      {renaming && (
        <Dialog open onOpenChange={() => setRenaming(null)} title="Rename chat">
          <form
            className="space-y-5"
            onSubmit={(event) => {
              event.preventDefault();
              const title = String(new FormData(event.currentTarget).get("title")).trim();
              if (title) rename.mutate(title);
            }}
          >
            <Field label="Title">
              <Input name="title" defaultValue={renaming.title} maxLength={200} required />
            </Field>
            <Button type="submit" busy={rename.isPending}>
              Save
            </Button>
          </form>
        </Dialog>
      )}
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={() => setDeleting(null)}
        title="Delete this chat?"
        action="Delete chat"
        busy={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting)}
      >
        “{deleting?.title}” and its answers will be deleted. This can't be undone.
      </ConfirmDialog>
    </div>
  );
}

function Scope({ documents, onChange }: { documents: DocRef[] | null; onChange: (documents: DocRef[] | null) => void }) {
  return (
    <div className="space-y-4">
      <Segmented
        label="Where to look for answers"
        value={documents ? "some" : "all"}
        onChange={(value) => onChange(value === "all" ? null : [])}
        options={[
          { value: "all", label: "My whole library" },
          { value: "some", label: "Documents I choose" },
        ]}
      />
      {documents && <DocumentPicker selected={documents} onChange={onChange} max={50} />}
    </div>
  );
}

function NewChat({ openList }: { openList: ReactNode }) {
  useTitle("Chat");
  const [documents, setDocuments] = useState<DocRef[] | null>(null);
  const navigate = useNavigate();
  const create = useAction(
    (_question: string) => api<Conversation>("/conversations", { json: { document_ids: documents?.map((d) => d.id) ?? [] } }),
    {
      refresh: [["conversations"]],
      onSuccess: (conversation, question) => void navigate(`/chat/${conversation.id}`, { state: { ask: question } }),
    },
  );
  const needsChoice = documents?.length === 0;
  return (
    <div className="flex min-w-0 flex-1 flex-col">
      <div className="px-3 pt-3">{openList}</div>
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-2xl px-4 pt-[8vh] pb-8">
          <h1 className="text-3xl font-semibold">What do you want to know?</h1>
          <p className="mt-2 mb-7 text-muted">
            Answers come only from the documents you choose here, with a flag to the page behind each claim.
          </p>
          <Scope documents={documents} onChange={setDocuments} />
        </div>
      </div>
      <Composer
        busy={create.isPending}
        disabled={needsChoice}
        placeholder={needsChoice ? "Choose at least one document first" : "Ask a question"}
        onSend={(question) => create.mutate(question)}
      />
    </div>
  );
}

function Composer({
  busy,
  disabled,
  placeholder = "Ask a follow-up",
  onSend,
  onStop,
}: {
  busy: boolean;
  disabled?: boolean;
  placeholder?: string;
  onSend: (question: string) => void;
  onStop?: () => void;
}) {
  const [text, setText] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);
  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const question = text.trim();
    if (!question || busy || disabled) return;
    setText("");
    onSend(question);
  };
  useEffect(() => {
    const element = area.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 200)}px`;
  }, [text]);
  const onKeyDown = (event: KeyboardEvent) => {
    // During composition Enter picks a character, which matters for Indian-language keyboards.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };
  return (
    <form onSubmit={submit} className="mx-auto w-full max-w-3xl px-4 pb-4">
      <div className="flex items-end gap-2 rounded-xl border border-edge/70 bg-paper p-2 has-[textarea:focus-visible]:outline-2 has-[textarea:focus-visible]:outline-brand">
        <textarea
          ref={area}
          rows={1}
          value={text}
          maxLength={4000}
          disabled={disabled}
          aria-label="Your question"
          placeholder={placeholder}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          className="max-h-52 min-h-10 flex-1 resize-none bg-transparent px-2 py-2 outline-none placeholder:text-muted"
        />
        {busy && onStop ? (
          <Button look="outline" onClick={onStop}>
            <Square /> Stop
          </Button>
        ) : (
          <Button type="submit" busy={busy} disabled={!text.trim() || disabled} aria-label="Send question" size="icon">
            {!busy && <SendHorizontal />}
          </Button>
        )}
      </div>
    </form>
  );
}

interface Live {
  question: string;
  asked: boolean;
  text: string;
  status: string;
}

const STARTERS = ["What is this about?", "What are the main points?", "Which figures and dates matter most?"];

function Thread({ id, openList }: { id: string; openList: ReactNode }) {
  const query = useConversation(id);
  const client = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [live, setLive] = useState<Live | null>(null);
  const [failed, setFailed] = useState<{ question: string; message: string } | null>(null);
  const [source, setSource] = useState<{ citation: Citation; messageId: string } | null>(null);
  const [choosing, setChoosing] = useState(false);
  const stream = useRef<AbortController | null>(null);
  const conversation = query.data;
  useTitle(conversation?.title ?? "Chat");

  const append = useCallback(
    (message: Message) =>
      client.setQueryData<ConversationDetail>(["conversations", id], (current) =>
        current && !current.messages.some((m) => m.id === message.id)
          ? { ...current, messages: [...current.messages, message] }
          : current,
      ),
    [client, id],
  );

  const ask = useCallback(
    async (question: string) => {
      if (stream.current) return;
      const controller = new AbortController();
      stream.current = controller;
      let written = false;
      setFailed(null);
      setLive({ question, asked: false, text: "", status: "Sending your question" });
      const update = (change: (current: Live) => Partial<Live>) =>
        setLive((current) => current && { ...current, ...change(current) });
      try {
        await streamAnswer(
          id,
          question,
          (event) => {
            if (event.type === "question") {
              append(event.message);
              update(() => ({ asked: true }));
            } else if (event.type === "status") update(() => ({ status: event.text }));
            else if (event.type === "token") {
              written = true;
              update((current) => ({ text: current.text + event.text }));
            }
            else if (event.type === "done") {
              append(event.message);
              setLive(null);
            }
            else setFailed({ question, message: event.message });
          },
          controller.signal,
        );
      } catch (error) {
        if (!controller.signal.aborted) setFailed({ question, message: messageOf(error) });
        else if (written) {
          // The server saves what was written once it notices, which can take seconds on a slow model.
          // Keep the text on screen until then.
          update(() => ({ status: "Saving what was written" }));
          for (let attempt = 0; attempt < 20; attempt += 1) {
            await new Promise((resolve) => setTimeout(resolve, 500));
            await client.refetchQueries({ queryKey: ["conversations", id], exact: true });
            const saved = client.getQueryData<ConversationDetail>(["conversations", id]);
            if (saved?.messages.at(-1)?.role === "assistant") break;
          }
          setLive(null);
        }
      } finally {
        stream.current = null;
        await client.invalidateQueries({ queryKey: ["conversations"] });
        void client.invalidateQueries({ queryKey: ["dashboard"] });
        setLive(null);
      }
    },
    [append, client, id],
  );

  // A question typed on the "new chat" page arrives here with the navigation.
  const first = (location.state as { ask?: string } | null)?.ask;
  const loaded = Boolean(conversation);
  useEffect(() => {
    if (!first || !loaded) return;
    void navigate(`/chat/${id}`, { replace: true, state: null });
    // Not cancelled on cleanup: replacing the navigation state above runs this effect again.
    setTimeout(() => void ask(first));
  }, [ask, first, id, loaded, navigate]);
  useEffect(() => () => stream.current?.abort(), []);

  const change = useAction(
    (documents: DocRef[] | null) =>
      api(`/conversations/${id}`, { method: "PATCH", json: { document_ids: documents?.map((d) => d.id) ?? [] } }),
    { refresh: [["conversations"]], onSuccess: () => setChoosing(false) },
  );

  if (query.isError)
    return (
      <div className="flex-1 p-6">
        <ErrorState error={query.error} />
        <Button asChild look="outline" className="mt-4">
          <Link to="/chat">Start a new chat</Link>
        </Button>
      </div>
    );

  const messages = conversation?.messages ?? [];
  const library = conversation?.scope === "library";
  return (
    <>
      <section aria-label="Chat" className="flex min-w-0 flex-1 flex-col">
        <header className="flex min-h-14 flex-wrap items-center gap-x-3 gap-y-1 border-b px-3 py-2">
          {openList}
          <h1 className="min-w-0 flex-1 truncate font-semibold">{conversation?.title}</h1>
          <Button look="quiet" size="sm" disabled={!conversation || Boolean(live)} onClick={() => setChoosing(true)}>
            <Files />
            {library ? "Whole library" : conversation?.documents.length === 1 ? conversation.documents[0]!.title.slice(0, 32) : `${conversation?.documents.length ?? 0} documents`}
          </Button>
        </header>
        <Scroller watch={`${messages.length}${live?.text.length ?? ""}${live?.status ?? ""}`}>
          {query.isPending ? (
            <LoadingRows rows={3} />
          ) : (
            <>
              {messages.length === 0 && !live && (
                <div className="pt-[8vh]">
                  <h2 className="text-2xl font-semibold">Ask your first question</h2>
                  <div className="mt-3">{library ? <p className="text-muted">Looking in your whole library.</p> : <DocumentFlags documents={conversation!.documents} />}</div>
                  <ul className="mt-6 flex flex-wrap gap-2">
                    {(library ? [] : STARTERS).map((starter) => (
                      <li key={starter}>
                        <Button look="outline" className="rounded-full" onClick={() => void ask(starter)}>
                          {starter}
                        </Button>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {messages.map((message) =>
                message.role === "user" ? (
                  <QuestionBubble key={message.id} text={message.content} />
                ) : (
                  <Answer
                    key={message.id}
                    message={message}
                    active={source?.messageId === message.id ? source.citation.marker : undefined}
                    onOpen={(citation) => setSource({ citation, messageId: message.id })}
                  />
                ),
              )}
              {live && !live.asked && <QuestionBubble text={live.question} />}
              {live && (
                <div>
                  {live.text && <RichText citations={[]}>{inReadingOrder({ content: live.text, citations: [] }).content}</RichText>}
                  <p role="status" className="mt-3 flex items-center gap-2 text-muted">
                    <LoaderCircle className="size-4 animate-spin" aria-hidden /> {live.text && !/^(Checking|Saving)/.test(live.status) ? "Writing" : live.status}
                  </p>
                </div>
              )}
              {failed && !live && (
                <div role="alert" className="rounded-xl bg-bad-soft px-5 py-4">
                  <p>{failed.message}</p>
                  <Button look="outline" size="sm" className="mt-3" onClick={() => void ask(failed.question)}>
                    Ask again
                  </Button>
                </div>
              )}
            </>
          )}
        </Scroller>
        <Composer busy={Boolean(live)} disabled={!conversation} placeholder={messages.length ? "Ask a follow-up" : "Ask a question"} onSend={(q) => void ask(q)} onStop={() => stream.current?.abort()} />
      </section>
      <SourcePanel citation={source?.citation ?? null} onClose={() => setSource(null)} />
      {choosing && conversation && (
        <ScopeDialog conversation={conversation} busy={change.isPending} onClose={() => setChoosing(false)} onSave={(d) => change.mutate(d)} />
      )}
    </>
  );
}

function ScopeDialog({
  conversation,
  busy,
  onClose,
  onSave,
}: {
  conversation: ConversationDetail;
  busy: boolean;
  onClose: () => void;
  onSave: (documents: DocRef[] | null) => void;
}) {
  const [documents, setDocuments] = useState<DocRef[] | null>(conversation.scope === "library" ? null : conversation.documents);
  return (
    <Dialog open onOpenChange={onClose} title="Where to look for answers" description="Applies to your next questions in this chat.">
      <Scope documents={documents} onChange={setDocuments} />
      <Button className="mt-5" busy={busy} disabled={documents?.length === 0} onClick={() => onSave(documents)}>
        Use these
      </Button>
    </Dialog>
  );
}

/** Follows new text while the reader is at the bottom, and stays put once they scroll up. */
function Scroller({ watch, children }: { watch: string; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  useEffect(() => {
    if (atEnd.current && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [watch]);
  return (
    <div
      ref={box}
      onScroll={({ currentTarget: e }) => {
        atEnd.current = e.scrollHeight - e.scrollTop - e.clientHeight < 80;
      }}
      className="min-h-0 flex-1 overflow-y-auto"
    >
      <div className="mx-auto max-w-3xl space-y-8 px-4 py-8">{children}</div>
    </div>
  );
}

const QuestionBubble = ({ text }: { text: string }) => (
  <p className="ml-auto w-fit max-w-[85%] rounded-xl rounded-br-sm bg-brand-soft px-4 py-2.5 whitespace-pre-wrap wrap-anywhere">{text}</p>
);

function Answer({ message: received, active, onOpen }: { message: Message; active?: number; onOpen: (citation: Citation) => void }) {
  const message = useMemo(() => inReadingOrder(received), [received]);
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    const sources = message.citations.map((c) => `[${c.marker}] ${c.document_title}, ${c.label}`).join("\n");
    try {
      await navigator.clipboard.writeText(sources ? `${message.content}\n\n${sources}` : message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      toast.error("Your browser didn't allow copying.");
    }
  };
  return (
    <article aria-label="Answer">
      <RichText citations={message.citations} activeMarker={active} onOpen={onOpen}>
        {message.content}
      </RichText>
      {message.stopped ? (
        <p className="mt-3 text-sm text-muted">You stopped this answer, so its sources weren't checked.</p>
      ) : (
        message.outcome === "unverified" && (
          <p className="mt-3 flex gap-2 rounded-md bg-warn-soft px-3 py-2 text-sm">
            <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
            No passage was found that clearly supports this. Check it before relying on it.
          </p>
        )
      )}
      <SourceList citations={message.citations} active={active} onOpen={onOpen} />
      <div className="mt-2 flex items-center gap-2 text-sm text-muted">
        <IconButton label="Copy answer with sources" size="iconSm" onClick={() => void copy()}>
          {copied ? <Check /> : <Copy />}
        </IconButton>
        {message.latency_ms ? <span>Answered in {(message.latency_ms / 1000).toFixed(1)} s</span> : null}
      </div>
    </article>
  );
}
