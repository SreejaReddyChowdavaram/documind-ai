import { useState } from "react";
import { api, messageOf } from "@/api/client";
import { Button } from "./ui/button";

/** Asks for another confirmation link. The server's reply never says whether the address has an account. */
export function ResendVerification({ address }: { address: string }) {
  const [reply, setReply] = useState<string>();
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try {
      setReply((await api<{ message: string }>("/auth/resend-verification", { json: { email: address } })).message);
    } catch (error) {
      setReply(messageOf(error));
    }
    setBusy(false);
  };
  return reply ? (
    <p role="status">{reply}</p>
  ) : (
    <Button look="outline" size="sm" busy={busy} onClick={() => void send()}>
      Send a new link
    </Button>
  );
}
