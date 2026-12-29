import { Copy, Monitor, Smartphone } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useState, type FormEvent, type ReactNode } from "react";
import { toast } from "sonner";
import { api, messageOf } from "@/api/client";
import { queryClient, useAction, useDevices, useTwoFactor } from "@/api/queries";
import type { TwoFactorSetup, User } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Badge, ErrorState, LoadingRows } from "@/components/ui/feedback";
import { Field, Input, PasswordInput } from "@/components/ui/form";
import { downloadText, plural, timeAgo } from "@/lib/utils";
import { useSession } from "@/stores/session";

/** "Chrome on Windows" says enough to recognise a device. Anything unusual is shown as it is. */
export function deviceName(agent: string | null) {
  if (!agent) return "Unknown device";
  const browser = [/Edg\//, /OPR\//, /Firefox\//, /Chrome\//, /Safari\//].findIndex((pattern) => pattern.test(agent));
  const system = [/Android/, /iPhone|iPad/, /Windows/, /Mac OS X/, /Linux/].findIndex((pattern) => pattern.test(agent));
  if (browser < 0 || system < 0) return agent.slice(0, 60);
  return `${["Edge", "Opera", "Firefox", "Chrome", "Safari"][browser]} on ${["Android", "iPhone or iPad", "Windows", "Mac", "Linux"][system]}`;
}

export function Devices() {
  const devices = useDevices();
  const end = useAction((id: string) => api(`/users/me/sessions/${id}`, { method: "DELETE" }), {
    refresh: [["devices"]],
    done: "Device logged out",
  });
  const endAll = useAction(() => api("/auth/logout-all", { method: "POST" }), {
    onSuccess: () => {
      useSession.getState().end();
      queryClient.clear();
    },
  });
  if (devices.isError) return <ErrorState error={devices.error} onRetry={() => void devices.refetch()} />;
  if (devices.isPending) return <LoadingRows rows={2} className="h-12" />;
  return (
    <>
      <ul className="divide-y">
        {devices.data.map((device) => {
          const name = deviceName(device.user_agent);
          const Icon = /Android|iPhone/.test(name) ? Smartphone : Monitor;
          return (
            <li key={device.id} className="flex items-center gap-3 py-2.5 first:pt-0">
              <Icon className="size-5 shrink-0 text-muted" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{name}</p>
                <p className="text-sm text-muted">Active {timeAgo(device.last_used_at)}</p>
              </div>
              {device.current ? (
                <Badge>This device</Badge>
              ) : (
                <Button look="outline" size="sm" aria-label={`Log out ${name}`} disabled={end.isPending} onClick={() => end.mutate(device.id)}>
                  Log out
                </Button>
              )}
            </li>
          );
        })}
      </ul>
      <Button look="outline" className="mt-4" busy={endAll.isPending} onClick={() => endAll.mutate()}>
        Log out everywhere
      </Button>
    </>
  );
}

const onSubmit = (run: () => void) => (event: FormEvent) => {
  event.preventDefault();
  run();
};

const CodeField = ({ value, onChange, error, hint }: { value: string; onChange: (value: string) => void; error?: string; hint?: ReactNode }) => (
  <Field label="Code" hint={hint} error={error}>
    <Input autoComplete="one-time-code" maxLength={20} value={value} onChange={(event) => onChange(event.target.value)} />
  </Field>
);

type Step = "enable" | "disable" | "codes";

export function TwoFactor() {
  const state = useTwoFactor();
  const [step, setStep] = useState<Step | null>(null);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string>();
  const [setup, setSetup] = useState<TwoFactorSetup | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);

  const close = () => {
    setStep(null);
    setPassword("");
    setCode("");
    setError(undefined);
    setSetup(null);
    setCodes(null);
  };
  const onError = (reason: Error) => setError(messageOf(reason));
  const updated = async () => {
    setError(undefined);
    setCode("");
    useSession.getState().setUser(await api<User>("/users/me"));
  };
  const refresh = [["two-factor"], ["devices"]];
  const begin = useAction(() => api<TwoFactorSetup>("/users/me/two-factor/setup", { json: { password } }), {
    onError,
    onSuccess: (result) => {
      setError(undefined);
      setSetup(result);
    },
  });
  const enable = useAction(() => api<{ codes: string[] }>("/users/me/two-factor/enable", { json: { code } }), {
    refresh,
    onError,
    onSuccess: async (result) => {
      setCodes(result.codes);
      await updated();
    },
  });
  const disable = useAction(() => api("/users/me/two-factor/disable", { json: { password, code } }), {
    refresh,
    onError,
    done: "Two-factor login is off",
    onSuccess: async () => {
      await updated();
      close();
    },
  });
  const replace = useAction(() => api<{ codes: string[] }>("/users/me/two-factor/recovery-codes", { json: { password, code } }), {
    refresh,
    onError,
    onSuccess: (result) => {
      setError(undefined);
      setCodes(result.codes);
    },
  });

  if (state.isError) return <ErrorState error={state.error} onRetry={() => void state.refetch()} />;
  if (state.isPending) return <LoadingRows rows={1} />;
  const { enabled, recovery_codes_left: left } = state.data;
  const wrongPassword = error?.startsWith("Your password");
  const confirm = step === "disable" ? disable : replace;
  return (
    <>
      {enabled ? (
        <>
          <p>
            <Badge tone="good">On</Badge> You have {plural(left, "unused recovery code")}.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button look="outline" onClick={() => setStep("codes")}>
              Get new recovery codes
            </Button>
            <Button look="outline" className="text-bad" onClick={() => setStep("disable")}>
              Turn off
            </Button>
          </div>
        </>
      ) : (
        <Button look="outline" onClick={() => setStep("enable")}>
          Set up two-factor login
        </Button>
      )}

      <Dialog
        open={step !== null}
        onOpenChange={(next) => !next && close()}
        title={codes ? "Save your recovery codes" : step === "disable" ? "Turn off two-factor login?" : step === "codes" ? "Get new recovery codes" : "Set up two-factor login"}
        description={
          codes
            ? "If you lose your phone, each code logs you in once. They won't be shown again."
            : step === "disable"
              ? "After this, your password alone is enough to log in."
              : step === "codes"
                ? "The codes you have now will stop working."
                : setup
                  ? "Scan this with your authenticator app, then enter the 6-digit code it shows."
                  : "You need an authenticator app on your phone, such as Google Authenticator, Microsoft Authenticator or 2FAS."
        }
      >
        {codes ? (
          <>
            <ul className="grid grid-cols-2 gap-x-6 gap-y-1.5 rounded-md bg-sunken p-4 font-mono">
              {codes.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
            <div className="mt-5 flex flex-wrap gap-2">
              <Button onClick={close}>I've saved them</Button>
              <Button look="outline" onClick={() => downloadText("documind-recovery-codes.txt", codes.join("\n") + "\n")}>
                Download
              </Button>
              <Button
                look="outline"
                onClick={() =>
                  void navigator.clipboard.writeText(codes.join("\n")).then(
                    () => toast.success("Codes copied"),
                    () => toast.error("Your browser didn't allow copying. Select the text and copy it."),
                  )
                }
              >
                <Copy /> Copy
              </Button>
            </div>
          </>
        ) : step === "enable" && setup ? (
          <form className="space-y-5" onSubmit={onSubmit(enable.mutate)}>
            {/* White in both themes: many scanners can't read a dark background. */}
            <div className="w-fit rounded-md bg-white p-4">
              <QRCodeSVG value={setup.uri} size={176} title="QR code for your authenticator app" />
            </div>
            <p className="text-sm text-muted">
              Can't scan it? Enter this key in the app: <span className="font-mono break-all text-ink">{setup.secret}</span>
            </p>
            <CodeField value={code} onChange={setCode} error={error} />
            <Button type="submit" busy={enable.isPending} disabled={!code.trim()}>
              Turn on
            </Button>
          </form>
        ) : (
          <form className="space-y-5" onSubmit={onSubmit(step === "enable" ? begin.mutate : confirm.mutate)}>
            <Field label="Your password" error={step === "enable" || wrongPassword ? error : undefined}>
              <PasswordInput autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />
            </Field>
            {step !== "enable" && (
              <CodeField value={code} onChange={setCode} error={wrongPassword ? undefined : error} hint="From your authenticator app, or a recovery code." />
            )}
            <Button
              type="submit"
              look={step === "disable" ? "danger" : undefined}
              busy={begin.isPending || confirm.isPending}
              disabled={!password || (step !== "enable" && !code.trim())}
            >
              {step === "enable" ? "Continue" : step === "disable" ? "Turn off" : "Get new codes"}
            </Button>
          </form>
        )}
      </Dialog>
    </>
  );
}
