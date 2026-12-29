import { create } from "zustand";
import type { Session, User } from "@/api/types";

interface SessionState {
  /** "loading" until the refresh cookie has been tried once. */
  status: "loading" | "guest" | "ready";
  user: User | null;
  /** Kept in memory only. A script injected into the page cannot read it from storage. */
  token: string | null;
  start: (session: Session) => void;
  setUser: (user: User) => void;
  end: () => void;
}

export const useSession = create<SessionState>((set) => ({
  status: "loading",
  user: null,
  token: null,
  start: ({ access_token, user }) => set({ status: "ready", token: access_token, user }),
  setUser: (user) => set({ user }),
  end: () => set({ status: "guest", user: null, token: null }),
}));
