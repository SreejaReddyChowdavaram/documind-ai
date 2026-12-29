import { zodResolver } from "@hookform/resolvers/zod";
import { Copy, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import { api, messageOf } from "@/api/client";
import { queryClient, useAction, useApiTokens, useInfo } from "@/api/queries";
import type { Language, NewApiToken, Session, User } from "@/api/types";
import { PageBody, useTitle } from "@/components/layout";
import { Button, IconButton } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { PageHeader } from "@/components/ui/feedback";
import { Field, Input, PasswordInput, Segmented, Select } from "@/components/ui/form";
import { LANGUAGES } from "@/lib/kinds";
import { formatDate } from "@/lib/utils";
import { useSession } from "@/stores/session";
import { useTheme } from "@/stores/theme";
import { Devices, TwoFactor } from "./account-security";
import { newPassword } from "./auth";

function Section({ title, intro, children }: { title: string; intro?: ReactNode; children: ReactNode }) {
  return (
    <section className="grid gap-x-10 gap-y-4 border-t py-8 md:grid-cols-[15rem_1fr]">
      <div>
        <h2 className="text-lg font-semibold">{title}</h2>
        {intro && <p className="mt-1 text-sm text-muted">{intro}</p>}
      </div>
      <div className="min-w-0 max-w-md">{children}</div>
    </section>
  );
}

export default function SettingsPage() {
  useTitle("Settings");
  const user = useSession((state) => state.user)!;
  const { mode, setMode } = useTheme();
  const info = useInfo();
  const language = useAction((answer_language: Language) => api<User>("/users/me", { method: "PATCH", json: { answer_language } }), {
    done: "Language saved",
    onSuccess: useSession.getState().setUser,
  });
  return (
    <PageBody className="max-w-4xl">
      <PageHeader title="Settings" />
      <Section title="Appearance">
        <Segmented
          label="Theme"
          value={mode}
          onChange={setMode}
          options={[
            { value: "light", label: "Light" },
            { value: "dark", label: "Dark" },
            { value: "system", label: "Match my device" },
          ]}
        />
      </Section>
      <Section title="Answers">
        <Field label="Answer language" hint="Your documents can be in a different language from the answers.">
          <Select value={user.answer_language} disabled={language.isPending} onChange={(event) => language.mutate(event.target.value as Language)}>
            <option value="auto">Same as my question</option>
            {LANGUAGES.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </Select>
        </Field>
      </Section>
      <Section title="Password" intro="Changing it logs you out on your other devices.">
        <ChangePassword />
      </Section>
      <Section title="Two-factor login" intro="Asks for a code from your phone as well as your password.">
        <TwoFactor />
      </Section>
      <Section title="Devices" intro="Where you're logged in. If you don't recognise one, log it out and change your password.">
        <Devices />
      </Section>
      <Section title="Access tokens" intro="For connecting an AI assistant or a script. A token can read your documents and ask questions. It can't change or delete anything.">
        <Tokens />
      </Section>
      {info.data && (
        <Section title="AI model" intro="Chosen by whoever runs this server.">
          <p>
            Answers: {info.data.llm_model}
            <br />
            Search: {info.data.embedding_model}
          </p>
          <p className="mt-2 text-sm text-muted">
            {info.data.llm_provider === "ollama"
              ? "The model runs on this server, so your documents aren't sent to an outside AI service."
              : "Passages from your documents are sent to this provider to answer questions."}
          </p>
        </Section>
      )}
      <Section title="Delete account" intro="Removes your account, documents, chats and study material.">
        <DeleteAccount />
      </Section>
    </PageBody>
  );
}

const passwordSchema = z.object({ current_password: z.string().min(1, "Enter your current password."), new_password: newPassword });

function ChangePassword() {
  const form = useForm({ resolver: zodResolver(passwordSchema), defaultValues: { current_password: "", new_password: "" } });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async (json) => {
    try {
      useSession.getState().start(await api<Session>("/auth/change-password", { json }));
      form.reset();
      toast.success("Password changed");
    } catch (error) {
      form.setError("current_password", { message: messageOf(error) });
    }
  });
  return (
    <form noValidate className="space-y-4" onSubmit={(event) => void submit(event)}>
      <Field label="Current password" error={errors.current_password?.message}>
        <PasswordInput autoComplete="current-password" {...form.register("current_password")} />
      </Field>
      <Field label="New password" hint="At least 10 characters." error={errors.new_password?.message}>
        <PasswordInput autoComplete="new-password" {...form.register("new_password")} />
      </Field>
      <Button type="submit" busy={isSubmitting}>
        Change password
      </Button>
    </form>
  );
}

function Tokens() {
  const tokens = useApiTokens();
  const [name, setName] = useState("");
  const [created, setCreated] = useState<NewApiToken | null>(null);
  const refresh = [["tokens"]];
  const create = useAction(() => api<NewApiToken>("/users/me/tokens", { json: { name: name.trim() } }), {
    refresh,
    onSuccess: (token) => {
      setCreated(token);
      setName("");
    },
  });
  const remove = useAction((id: string) => api(`/users/me/tokens/${id}`, { method: "DELETE" }), { refresh, done: "Token deleted" });
  return (
    <>
      <form
        className="flex items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (name.trim()) create.mutate();
        }}
      >
        <Field label="Token name" className="flex-1">
          <Input value={name} maxLength={80} placeholder="For example, Claude Desktop" onChange={(event) => setName(event.target.value)} />
        </Field>
        <Button type="submit" look="outline" busy={create.isPending} disabled={!name.trim()}>
          Create token
        </Button>
      </form>
      {Boolean(tokens.data?.length) && (
        <ul className="mt-4 divide-y">
          {tokens.data?.map((token) => (
            <li key={token.id} className="flex items-center justify-between gap-3 py-2">
              <div className="min-w-0">
                <p className="truncate font-medium">{token.name}</p>
                <p className="text-sm text-muted">
                  {token.last_used_at ? `Last used ${formatDate(token.last_used_at)}` : `Created ${formatDate(token.created_at)}, never used`}
                </p>
              </div>
              <IconButton label={`Delete token ${token.name}`} onClick={() => remove.mutate(token.id)}>
                <Trash2 />
              </IconButton>
            </li>
          ))}
        </ul>
      )}
      <Dialog open={Boolean(created)} onOpenChange={() => setCreated(null)} title="Copy your token now" description="It won't be shown again. Anyone who has it can read your documents.">
        <div className="flex gap-2">
          <Input readOnly aria-label="Access token" value={created?.token ?? ""} onFocus={(event) => event.target.select()} />
          <Button
            onClick={() =>
              void navigator.clipboard.writeText(created!.token).then(
                () => toast.success("Token copied"),
                () => toast.error("Your browser didn't allow copying. Select the text and copy it."),
              )
            }
          >
            <Copy /> Copy
          </Button>
        </div>
      </Dialog>
    </>
  );
}

function DeleteAccount() {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string>();
  const remove = useAction(() => api("/users/me/delete", { json: { password } }), {
    onError: (reason) => setError(messageOf(reason)),
    onSuccess: () => {
      useSession.getState().end();
      queryClient.clear();
    },
  });
  return (
    <>
      <Button look="outline" className="text-bad" onClick={() => setOpen(true)}>
        Delete my account
      </Button>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          setPassword("");
          setError(undefined);
        }}
        title="Delete your account?"
        description="Every document, chat, summary, quiz and flashcard you have will be deleted. This can't be undone."
      >
        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault();
            remove.mutate();
          }}
        >
          <Field label="Your password" error={error}>
            <PasswordInput autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />
          </Field>
          <Button type="submit" look="danger" busy={remove.isPending} disabled={!password}>
            Delete my account
          </Button>
        </form>
      </Dialog>
    </>
  );
}
