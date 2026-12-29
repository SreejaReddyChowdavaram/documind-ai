import { useSession } from "@/stores/session";
import type { Session } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly details?: Record<string, unknown> | null,
  ) {
    super(message);
  }
}

type Params = Record<string, string | number | boolean | string[] | null | undefined>;

interface Options {
  method?: string;
  json?: unknown;
  form?: FormData;
  params?: Params;
  signal?: AbortSignal;
}

const OFFLINE = "Can't reach DocuMind. Check your connection and try again.";

function address(path: string, params?: Params) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) {
    if (Array.isArray(value)) value.forEach((item) => query.append(key, item));
    else if (value !== null && value !== undefined && value !== "") query.set(key, String(value));
  }
  const text = query.toString();
  return `/api${path}${text ? `?${text}` : ""}`;
}

export async function toError(response: Response): Promise<ApiError> {
  try {
    const { error } = await response.json();
    return new ApiError(error.message, response.status, error.code, error.details);
  } catch {
    // A proxy answered instead of the API, so there is no JSON to read.
    const message =
      response.status === 413 ? "This file is too large to upload." : "The server had a problem. Try again shortly.";
    return new ApiError(message, response.status, "unexpected_response");
  }
}

let refreshing: Promise<boolean> | null = null;

/** Trade the refresh cookie for a new access token. Simultaneous callers share one request. */
export function refreshSession(): Promise<boolean> {
  refreshing ??= (async () => {
    let response: Response;
    try {
      response = await fetch("/api/auth/refresh", { method: "POST" });
    } catch {
      throw new ApiError(OFFLINE, 0, "offline");
    }
    if (response.ok) {
      useSession.getState().start((await response.json()) as Session);
      return true;
    }
    if (response.status !== 401) throw await toError(response);
    useSession.getState().end();
    return false;
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

/** Fetch with the access token, renewing it once if it has expired. Throws ApiError on any failure. */
export async function send(path: string, { method, json, form, params, signal }: Options = {}): Promise<Response> {
  const attempt = async () => {
    const headers = new Headers();
    const { token } = useSession.getState();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (json !== undefined) headers.set("Content-Type", "application/json");
    try {
      return await fetch(address(path, params), {
        method: method ?? (json !== undefined || form ? "POST" : "GET"),
        headers,
        body: form ?? (json !== undefined ? JSON.stringify(json) : undefined),
        signal,
      });
    } catch (error) {
      if (signal?.aborted) throw error;
      throw new ApiError(OFFLINE, 0, "offline");
    }
  };
  let response = await attempt();
  if (response.status === 401 && useSession.getState().token && (await refreshSession())) response = await attempt();
  if (!response.ok) throw await toError(response);
  return response;
}

export async function api<T = void>(path: string, options?: Options): Promise<T> {
  const response = await send(path, options);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

/** Upload with progress, which fetch cannot report. */
export async function upload<T>(path: string, file: File, onProgress: (percent: number) => void): Promise<T> {
  const attempt = () =>
    new Promise<XMLHttpRequest>((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open("POST", `/api${path}`);
      request.setRequestHeader("Authorization", `Bearer ${useSession.getState().token}`);
      request.upload.onprogress = (event) => {
        if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
      };
      request.onload = () => resolve(request);
      request.onerror = () => reject(new ApiError(OFFLINE, 0, "offline"));
      const form = new FormData();
      form.append("file", file);
      request.send(form);
    });
  let request = await attempt();
  if (request.status === 401 && (await refreshSession())) request = await attempt();
  if (request.status >= 200 && request.status < 300) return JSON.parse(request.responseText) as T;
  throw await toError(new Response(request.responseText || "{}", { status: request.status }));
}

export function messageOf(error: unknown) {
  return error instanceof ApiError ? error.message : "Something went wrong. Try again.";
}
