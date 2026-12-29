import {
  ChartColumn, CircleHelp, Files, FolderClosed, GitCompareArrows, GraduationCap, House, LogOut, Menu as MenuIcon,
  MessageSquareText, Monitor, Moon, ScrollText, Settings, Sun, UserRound,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { api } from "@/api/client";
import { queryClient, useInfo } from "@/api/queries";
import { cn } from "@/lib/utils";
import { useSession } from "@/stores/session";
import { useTheme, type ThemeMode } from "@/stores/theme";
import { ResendVerification } from "./resend-verification";
import { Button, IconButton } from "./ui/button";
import { Sheet } from "./ui/dialog";
import { Menu, MenuDivider, MenuItem } from "./ui/menu";

export const Logo = ({ to }: { to: string }) => (
  <Link to={to} className="inline-flex items-center gap-2.5 rounded text-lg font-semibold">
    <img src="/favicon.svg" alt="" className="size-7" />
    DocuMind AI
  </Link>
);

const NAV = [
  { to: "/dashboard", label: "Home", icon: House },
  { to: "/library", label: "Library", icon: Files },
  { to: "/collections", label: "Collections", icon: FolderClosed },
  { to: "/chat", label: "Chat", icon: MessageSquareText },
  { to: "/summaries", label: "Summaries", icon: ScrollText },
  { to: "/compare", label: "Compare", icon: GitCompareArrows },
  { to: "/study", label: "Study", icon: GraduationCap },
  { to: "/analytics", label: "Analytics", icon: ChartColumn },
];
const NAV_END = [
  { to: "/help", label: "Help", icon: CircleHelp },
  { to: "/settings", label: "Settings", icon: Settings },
];

const modes: { value: ThemeMode; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "Match my device", icon: Monitor },
];

export function ThemeMenu() {
  const { mode, setMode } = useTheme();
  const Current = modes.find((m) => m.value === mode)!.icon;
  return (
    <Menu
      trigger={
        <IconButton label="Change theme">
          <Current />
        </IconButton>
      }
    >
      {modes.map(({ value, label, icon: Icon }) => (
        <MenuItem key={value} onSelect={() => setMode(value)} className={cn(mode === value && "font-semibold")}>
          <Icon /> {label}
        </MenuItem>
      ))}
    </Menu>
  );
}

export async function logOut() {
  // The local session ends even if the server cannot be reached.
  await api("/auth/logout", { method: "POST" }).catch(() => undefined);
  useSession.getState().end();
  queryClient.clear();
}

function NavItems({ items }: { items: typeof NAV }) {
  return (
    <ul className="space-y-0.5">
      {items.map(({ to, label, icon: Icon }) => (
        <li key={to}>
          <NavLink
            to={to}
            className={({ isActive }) =>
              cn(
                "flex h-10 items-center gap-3 rounded-l-md px-3 text-muted hover:text-ink",
                // The current page is the tab that sticks out of the binder.
                isActive && "flag font-semibold text-ink [--flag:var(--brand)]",
              )
            }
          >
            <Icon className="size-[1.15rem]" aria-hidden /> {label}
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

function Sidebar() {
  const user = useSession((state) => state.user);
  const navigate = useNavigate();
  return (
    <div className="flex h-full flex-col gap-6 overflow-y-auto py-5 pl-4">
      <div className="px-1">
        <Logo to="/dashboard" />
      </div>
      <nav aria-label="Main" className="flex flex-1 flex-col justify-between gap-6">
        <NavItems items={NAV} />
        <NavItems items={NAV_END} />
      </nav>
      <div className="flex items-center gap-1 border-t pt-3 pr-3">
        <Menu
          align="start"
          trigger={
            <button type="button" className="flex min-w-0 flex-1 items-center gap-2.5 rounded-md px-2 py-1.5 text-left hover:bg-sunken">
              <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full bg-brand font-semibold text-on-brand">
                {user?.name[0]?.toUpperCase()}
              </span>
              <span className="truncate font-medium">{user?.name}</span>
            </button>
          }
        >
          <MenuItem onSelect={() => void navigate("/profile")}>
            <UserRound /> Profile
          </MenuItem>
          <MenuItem onSelect={() => void navigate("/settings")}>
            <Settings /> Settings
          </MenuItem>
          <MenuDivider />
          <MenuItem onSelect={() => void logOut()}>
            <LogOut /> Log out
          </MenuItem>
        </Menu>
        <ThemeMenu />
      </div>
    </div>
  );
}

const SkipLink = () => (
  <a href="#main" className="sr-only z-50 rounded bg-paper px-4 py-2 focus:not-sr-only focus:fixed focus:top-3 focus:left-3">
    Skip to content
  </a>
);

/** Keeps a new page from opening halfway down. */
function useScrollToTop(pathname: string) {
  useEffect(() => {
    // Braces matter: newer browsers return a promise here, which React would take for a clean-up function.
    void window.scrollTo(0, 0);
  }, [pathname]);
}

/** Names the page in the browser tab. */
export function useTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} | DocuMind AI` : "DocuMind AI";
  }, [title]);
}

export function AppLayout() {
  const { pathname } = useLocation();
  // The menu belongs to the page it was opened on, so following a link closes it.
  const [openOn, setOpenOn] = useState<string | null>(null);
  const info = useInfo();
  const user = useSession((state) => state.user);
  useScrollToTop(pathname);
  return (
    <div className="lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <SkipLink />
      <aside className="no-print sticky top-0 hidden h-dvh border-r lg:block">
        <Sidebar />
      </aside>
      <div className="no-print sticky top-0 z-30 flex h-14 items-center justify-between border-b bg-desk px-3 lg:hidden">
        <IconButton label="Open menu" onClick={() => setOpenOn(pathname)}>
          <MenuIcon />
        </IconButton>
        <Logo to="/dashboard" />
        <ThemeMenu />
      </div>
      <Sheet open={openOn === pathname} onOpenChange={() => setOpenOn(null)} title="Menu" side="left">
        <Sidebar />
      </Sheet>
      <main id="main" tabIndex={-1} className="min-w-0 outline-none">
        {info.data?.is_mock && (
          <p className="bg-mark px-4 py-2 text-center text-mark-ink">
            Test mode: answers come from a stand-in, not a real AI model.
          </p>
        )}
        {user && !user.email_verified && info.data?.password_reset_available && <VerifyNotice address={user.email} />}
        <Outlet />
      </main>
    </div>
  );
}

function VerifyNotice({ address }: { address: string }) {
  return (
    <div className="no-print flex flex-wrap items-center justify-center gap-x-4 gap-y-2 bg-warn-soft px-4 py-2">
      <p>Confirm your email with the link we sent to {address}.</p>
      <ResendVerification address={address} />
    </div>
  );
}

export const PageBody = ({ children, className }: { children: ReactNode; className?: string }) => (
  <div className={cn("mx-auto max-w-6xl px-4 py-7 sm:px-8 sm:py-9", className)}>{children}</div>
);

export function PublicLayout() {
  const ready = useSession((state) => state.status === "ready");
  const { pathname } = useLocation();
  useScrollToTop(pathname);
  return (
    <div className="flex min-h-dvh flex-col">
      <SkipLink />
      <header className="mx-auto flex w-full max-w-6xl items-center justify-between gap-3 px-4 py-4 sm:px-8">
        <Logo to="/" />
        <div className="flex items-center gap-1 sm:gap-2">
          <ThemeMenu />
          {ready ? (
            <Button asChild>
              <Link to="/dashboard">Open library</Link>
            </Button>
          ) : (
            <>
              <Button asChild look="quiet" className="max-sm:px-2">
                <Link to="/login">Log in</Link>
              </Button>
              <Button asChild className="max-sm:hidden">
                <Link to="/register">Create account</Link>
              </Button>
            </>
          )}
        </div>
      </header>
      <main id="main" tabIndex={-1} className="flex-1 outline-none">
        <Outlet />
      </main>
      <footer className="border-t">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-8 gap-y-3 px-4 py-6 text-muted sm:px-8">
          <p>DocuMind AI answers only from the documents you give it.</p>
          <nav aria-label="Footer" className="flex flex-wrap gap-x-6 gap-y-2">
            <Link className="hover:text-ink hover:underline" to="/guide">Help</Link>
            <Link className="hover:text-ink hover:underline" to="/privacy">Privacy</Link>
            <Link className="hover:text-ink hover:underline" to="/terms">Terms</Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
