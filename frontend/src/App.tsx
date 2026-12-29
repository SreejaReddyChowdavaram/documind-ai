import { QueryClientProvider } from "@tanstack/react-query";
import { Component, lazy, Suspense, useCallback, useEffect, useState, type ReactNode } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router";
import { Toaster } from "sonner";
import { messageOf, refreshSession } from "./api/client";
import { queryClient } from "./api/queries";
import { AppLayout, PublicLayout } from "./components/layout";
import { Button } from "./components/ui/button";
import { LoadingRows } from "./components/ui/feedback";
import { Landing } from "./pages/landing";
import { useSession } from "./stores/session";
import { useTheme } from "./stores/theme";

const Login = lazy(() => import("./pages/auth").then((m) => ({ default: m.Login })));
const Register = lazy(() => import("./pages/auth").then((m) => ({ default: m.Register })));
const ForgotPassword = lazy(() => import("./pages/auth").then((m) => ({ default: m.ForgotPassword })));
const ResetPassword = lazy(() => import("./pages/auth").then((m) => ({ default: m.ResetPassword })));
const VerifyEmail = lazy(() => import("./pages/auth").then((m) => ({ default: m.VerifyEmail })));
const Privacy = lazy(() => import("./pages/legal").then((m) => ({ default: m.Privacy })));
const Terms = lazy(() => import("./pages/legal").then((m) => ({ default: m.Terms })));
const Help = lazy(() => import("./pages/help"));
const Dashboard = lazy(() => import("./pages/dashboard"));
const Library = lazy(() => import("./pages/library"));
const Collections = lazy(() => import("./pages/collections"));
const Viewer = lazy(() => import("./pages/viewer"));
const Chat = lazy(() => import("./pages/chat"));
const Summaries = lazy(() => import("./pages/summaries").then((m) => ({ default: m.Summaries })));
const Compare = lazy(() => import("./pages/summaries").then((m) => ({ default: m.Compare })));
const SummaryPage = lazy(() => import("./pages/summary"));
const Study = lazy(() => import("./pages/study"));
const QuizPage = lazy(() => import("./pages/quiz"));
const DeckPage = lazy(() => import("./pages/flashcards"));
const PackPage = lazy(() => import("./pages/pack"));
const Analytics = lazy(() => import("./pages/analytics"));
const Profile = lazy(() => import("./pages/profile"));
const SettingsPage = lazy(() => import("./pages/settings"));
const NotFound = lazy(() => import("./pages/not-found"));

class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: unknown) {
    console.error(error);
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="mx-auto max-w-lg px-6 py-24 text-center">
        <h1 className="text-2xl font-semibold">This page stopped working</h1>
        <p className="mt-2 text-muted">Your documents are safe. Reload to continue.</p>
        <Button className="mt-6" onClick={() => window.location.reload()}>
          Reload
        </Button>
      </div>
    );
  }
}

const Loading = () => (
  <div className="mx-auto max-w-6xl px-4 py-9 sm:px-8">
    <LoadingRows />
  </div>
);

/** Signed-in pages. The API enforces access; this only decides which screen to show. */
function Private() {
  const status = useSession((state) => state.status);
  const location = useLocation();
  if (status === "loading") return <Loading />;
  if (status === "guest") return <Navigate to="/login" replace state={{ from: location }} />;
  return <Outlet />;
}

function GuestOnly() {
  const status = useSession((state) => state.status);
  const from = (useLocation().state as { from?: { pathname: string; search: string } } | null)?.from;
  if (status === "loading") return <Loading />;
  if (status === "ready") return <Navigate to={from ? from.pathname + from.search : "/dashboard"} replace />;
  return <Outlet />;
}

function useRestoredSession() {
  const [error, setError] = useState<string>();
  const restore = useCallback(() => {
    refreshSession().then(
      () => setError(undefined),
      (reason: unknown) => {
        // Being offline is not being logged out, so say what happened and offer to retry.
        useSession.setState({ status: "guest" });
        setError(messageOf(reason));
      },
    );
  }, []);
  useEffect(restore, [restore]);
  return { error, retry: restore };
}

export function AppRoutes() {
  return (
    <ErrorBoundary>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route element={<PublicLayout />}>
            <Route index element={<Landing />} />
            <Route path="privacy" element={<Privacy />} />
            <Route path="terms" element={<Terms />} />
            <Route path="guide" element={<Help />} />
            <Route path="reset-password" element={<ResetPassword />} />
            <Route path="verify-email" element={<VerifyEmail />} />
            <Route element={<GuestOnly />}>
              <Route path="login" element={<Login />} />
              <Route path="register" element={<Register />} />
              <Route path="forgot-password" element={<ForgotPassword />} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Route>
          <Route element={<Private />}>
            <Route element={<AppLayout />}>
              <Route path="dashboard" element={<Dashboard />} />
              <Route path="library" element={<Library />} />
              <Route path="library/:id" element={<Viewer />} />
              <Route path="collections" element={<Collections />} />
              <Route path="chat" element={<Chat />} />
              <Route path="chat/:id" element={<Chat />} />
              <Route path="summaries" element={<Summaries />} />
              <Route path="summaries/:id" element={<SummaryPage />} />
              <Route path="compare" element={<Compare />} />
              <Route path="compare/:id" element={<SummaryPage />} />
              <Route path="study" element={<Study />} />
              <Route path="study/quizzes/:id" element={<QuizPage />} />
              <Route path="study/flashcards/:id" element={<DeckPage />} />
              <Route path="study/packs/:id" element={<PackPage />} />
              <Route path="analytics" element={<Analytics />} />
              <Route path="profile" element={<Profile />} />
              <Route path="settings" element={<SettingsPage />} />
              <Route path="help" element={<Help />} />
            </Route>
          </Route>
        </Routes>
      </Suspense>
    </ErrorBoundary>
  );
}

export function App() {
  const { error, retry } = useRestoredSession();
  const mode = useTheme((state) => state.mode);
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        {error && (
          <div role="alert" className="flex flex-wrap items-center justify-center gap-3 bg-bad-soft px-4 py-2">
            {error}
            <Button look="outline" size="sm" onClick={retry}>
              Try again
            </Button>
          </div>
        )}
        <AppRoutes />
      </BrowserRouter>
      <Toaster theme={mode} position="bottom-right" richColors closeButton />
    </QueryClientProvider>
  );
}
