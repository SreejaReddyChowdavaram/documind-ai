import { zodResolver } from "@hookform/resolvers/zod";
import { useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { Link, useLocation } from "react-router";
import { z } from "zod";
import { api, ApiError, messageOf } from "@/api/client";
import { queryClient, useInfo } from "@/api/queries";
import type { Pending, Session, User } from "@/api/types";
import { useTitle } from "@/components/layout";
import { ResendVerification } from "@/components/resend-verification";
import { Button } from "@/components/ui/button";
import { Field, Input, PasswordInput } from "@/components/ui/form";
import { useSession } from "@/stores/session";

const email = z.email("Enter an email address, like name@example.com.");
export const newPassword = z
  .string()
  .min(10, "Use at least 10 characters.")
  .max(128, "Use at most 128 characters.");

function Shell({ title, intro, children, footer }: { title: string; intro?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-md px-4 py-10 sm:py-16">
      <h1 className="text-3xl font-semibold">{title}</h1>
      {intro && <p className="mt-2 text-muted">{intro}</p>}
      <div className="mt-7 space-y-5">{children}</div>
      {footer && <p className="mt-7 border-t pt-5 text-muted">{footer}</p>}
    </div>
  );
}

const FormError = ({ message }: { message?: string }) =>
  message ? (
    <p role="alert" className="rounded-md bg-bad-soft px-4 py-3">
      {message}
    </p>
  ) : null;

const link = "font-medium text-brand underline underline-offset-2";

function begin(session: Session) {
  // Nothing cached for a previous account may be shown to this one.
  queryClient.clear();
  useSession.getState().start(session);
}

const loginSchema = z.object({ email, password: z.string().min(1, "Enter your password."), code: z.string() });

export function Login() {
  useTitle("Log in");
  const form = useForm({ resolver: zodResolver(loginSchema), defaultValues: { email: "", password: "", code: "" } });
  const { errors, isSubmitting } = form.formState;
  const state = useLocation().state;
  const [step, setStep] = useState<"password" | "code">("password");
  const [unverified, setUnverified] = useState<string>();
  const submit = form.handleSubmit(async ({ code, ...values }) => {
    setUnverified(undefined);
    try {
      begin(await api<Session>("/auth/login", { json: step === "code" ? { ...values, code } : values }));
    } catch (error) {
      const reason = error instanceof ApiError ? error.code : "";
      if (reason === "two_factor_required") return setStep("code");
      if (reason === "invalid_two_factor") return form.setError("code", { message: messageOf(error) });
      if (reason === "email_not_verified") setUnverified(values.email);
      setStep("password");
      form.setError("root", { message: messageOf(error) });
    }
  });
  if (step === "code")
    return (
      <Shell title="Enter your code" intro="Open your authenticator app and enter the 6-digit code for DocuMind AI.">
        <form noValidate onSubmit={(event) => void submit(event)} className="space-y-5">
          <Field label="Code" hint="Lost your phone? Enter a recovery code instead." error={errors.code?.message}>
            <Input autoComplete="one-time-code" maxLength={20} {...form.register("code")} />
          </Field>
          <Button type="submit" busy={isSubmitting} className="w-full">
            Log in
          </Button>
        </form>
        <Button look="quiet" onClick={() => setStep("password")}>
          Use a different account
        </Button>
      </Shell>
    );
  return (
    <Shell title="Log in" footer={<>New here? <Link className={link} to="/register" state={state}>Create an account</Link></>}>
      <form noValidate onSubmit={(event) => void submit(event)} className="space-y-5">
        <FormError message={errors.root?.message} />
        {unverified && <ResendVerification address={unverified} />}
        <Field label="Email" error={errors.email?.message}>
          <Input type="email" autoComplete="email" {...form.register("email")} />
        </Field>
        <Field label="Password" error={errors.password?.message}>
          <PasswordInput autoComplete="current-password" {...form.register("password")} />
        </Field>
        <Button type="submit" busy={isSubmitting} className="w-full">
          Log in
        </Button>
      </form>
      <Link className={link} to="/forgot-password">
        Forgot your password?
      </Link>
    </Shell>
  );
}

const registerSchema = z.object({
  name: z.string().trim().min(1, "Enter your name.").max(120, "Use at most 120 characters."),
  email,
  password: newPassword,
});

export function Register() {
  useTitle("Create an account");
  const form = useForm({ resolver: zodResolver(registerSchema), defaultValues: { name: "", email: "", password: "" } });
  const { errors, isSubmitting } = form.formState;
  const state = useLocation().state;
  const [pending, setPending] = useState<string>();
  const submit = form.handleSubmit(async (values) => {
    try {
      const reply = await api<Session | Pending>("/auth/register", { json: values });
      if ("access_token" in reply) begin(reply);
      else setPending(values.email);
    } catch (error) {
      form.setError("root", { message: messageOf(error) });
    }
  });
  if (pending)
    return (
      <Shell
        title="Check your email"
        intro={<>We sent a link to <strong className="font-medium text-ink">{pending}</strong>. Open it to finish creating your account.</>}
        footer={<Link className={link} to="/login" state={state}>Back to log in</Link>}
      >
        <p className="text-muted">Nothing after a few minutes? Look in your spam folder, or ask for another link.</p>
        <ResendVerification address={pending} />
      </Shell>
    );
  return (
    <Shell
      title="Create an account"
      intro="Your documents are visible only to you."
      footer={<>Already have an account? <Link className={link} to="/login" state={state}>Log in</Link></>}
    >
      <form noValidate onSubmit={(event) => void submit(event)} className="space-y-5">
        <FormError message={errors.root?.message} />
        <Field label="Name" error={errors.name?.message}>
          <Input autoComplete="name" {...form.register("name")} />
        </Field>
        <Field label="Email" error={errors.email?.message}>
          <Input type="email" autoComplete="email" {...form.register("email")} />
        </Field>
        <Field label="Password" hint="At least 10 characters. A few unrelated words work well." error={errors.password?.message}>
          <PasswordInput autoComplete="new-password" {...form.register("password")} />
        </Field>
        <Button type="submit" busy={isSubmitting} className="w-full">
          Create account
        </Button>
        <p className="text-sm text-muted">
          By creating an account you agree to the <Link className={link} to="/terms">terms</Link> and{" "}
          <Link className={link} to="/privacy">privacy policy</Link>.
        </p>
      </form>
    </Shell>
  );
}

const forgotSchema = z.object({ email });

export function ForgotPassword() {
  useTitle("Reset your password");
  const info = useInfo();
  const [sent, setSent] = useState<string>();
  const form = useForm({ resolver: zodResolver(forgotSchema), defaultValues: { email: "" } });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async (values) => {
    try {
      setSent((await api<{ message: string }>("/auth/forgot-password", { json: values })).message);
    } catch (error) {
      form.setError("root", { message: messageOf(error) });
    }
  });
  return (
    <Shell
      title="Reset your password"
      intro="Enter the email you signed up with. The link we send works for 30 minutes."
      footer={<Link className={link} to="/login">Back to log in</Link>}
    >
      {info.data && !info.data.password_reset_available ? (
        <p className="rounded-md bg-warn-soft px-4 py-3">
          Email isn't set up on this server, so it can't send reset links. Ask the person who runs it for help.
        </p>
      ) : sent ? (
        <p role="status" className="rounded-md bg-good-soft px-4 py-3">
          {sent}
        </p>
      ) : (
        <form noValidate onSubmit={(event) => void submit(event)} className="space-y-5">
          <FormError message={errors.root?.message} />
          <Field label="Email" error={errors.email?.message}>
            <Input type="email" autoComplete="email" {...form.register("email")} />
          </Field>
          <Button type="submit" busy={isSubmitting} className="w-full">
            Send reset link
          </Button>
        </form>
      )}
    </Shell>
  );
}

export function VerifyEmail() {
  useTitle("Confirm your email");
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get("token"));
  const ready = useSession((state) => state.status === "ready");
  const [state, setState] = useState<{ busy?: boolean; done?: string; error?: string }>({});
  // A button instead of confirming on open: mail scanners open links, and would use it up.
  const confirm = async () => {
    setState({ busy: true });
    try {
      const { message } = await api<{ message: string }>("/auth/verify-email", { json: { token } });
      setState({ done: message });
    } catch (error) {
      return setState({ error: messageOf(error) });
    }
    // Refreshes the notice in the app. The address is confirmed even if this fails.
    if (ready) await api<User>("/users/me").then(useSession.getState().setUser, () => undefined);
  };
  if (state.done)
    return (
      <Shell title="Email confirmed" intro={state.done}>
        <Button asChild>
          <Link to={ready ? "/dashboard" : "/login"}>{ready ? "Open library" : "Log in"}</Link>
        </Button>
      </Shell>
    );
  if (!token || state.error)
    return (
      <Shell title="This link doesn't work" intro={state.error ?? "Part of it is missing. Open the link from your email again."}>
        <p className="text-muted">Log in to get a new link.</p>
        <Button asChild>
          <Link to={ready ? "/dashboard" : "/login"}>{ready ? "Open library" : "Log in"}</Link>
        </Button>
      </Shell>
    );
  return (
    <Shell title="Confirm your email" intro="This shows that the address you signed up with is yours.">
      <Button busy={state.busy} onClick={() => void confirm()}>
        Confirm my email
      </Button>
    </Shell>
  );
}

const resetSchema = z
  .object({ password: newPassword, again: z.string() })
  .refine((values) => values.password === values.again, { path: ["again"], message: "The passwords don't match." });

export function ResetPassword() {
  useTitle("Choose a new password");
  // The token is after the "#", which browsers never send to a server or include in a referrer.
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get("token"));
  const [done, setDone] = useState<string>();
  const form = useForm({ resolver: zodResolver(resetSchema), defaultValues: { password: "", again: "" } });
  const { errors, isSubmitting } = form.formState;
  const submit = form.handleSubmit(async ({ password }) => {
    try {
      setDone((await api<{ message: string }>("/auth/reset-password", { json: { token, password } })).message);
      useSession.getState().end();
    } catch (error) {
      form.setError("root", { message: messageOf(error) });
    }
  });
  if (!token)
    return (
      <Shell title="This link is incomplete" intro="Open the link from your email again, or ask for a new one.">
        <Button asChild>
          <Link to="/forgot-password">Send a new link</Link>
        </Button>
      </Shell>
    );
  if (done)
    return (
      <Shell title="Password changed" intro={done}>
        <Button asChild>
          <Link to="/login">Log in</Link>
        </Button>
      </Shell>
    );
  return (
    <Shell title="Choose a new password" intro="This logs you out on every device.">
      <form noValidate onSubmit={(event) => void submit(event)} className="space-y-5">
        <FormError message={errors.root?.message} />
        <Field label="New password" hint="At least 10 characters." error={errors.password?.message}>
          <PasswordInput autoComplete="new-password" {...form.register("password")} />
        </Field>
        <Field label="New password again" error={errors.again?.message}>
          <PasswordInput autoComplete="new-password" {...form.register("again")} />
        </Field>
        <Button type="submit" busy={isSubmitting} className="w-full">
          Change password
        </Button>
      </form>
    </Shell>
  );
}
