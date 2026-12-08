import { uuidv4 } from "./uuid";

/** Fout van de Hub-API in het contractformaat `{code, message (NL), details, trace_id}` (contract §5). */
export class HubApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  readonly traceId: string | undefined;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}, traceId?: string) {
    super(message);
    this.name = "HubApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.traceId = traceId;
  }
}

export type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface ApiOptions {
  method?: Method;
  body?: unknown;
  /** Ruwe bytes (audio voor een spraakbeurt, S-P5-59); gaat zonder JSON-omzetting mee, met `contentType`. */
  rawBody?: Blob;
  contentType?: string;
  /** Hergebruik dezelfde key bij een herhaalde poging van dezelfde handeling (geen dubbele uitvoering). */
  idempotencyKey?: string;
  ifMatch?: string | null;
  /** Eenmalige invoer voor het aanmaken of wijzigen van een bestaande-appkoppeling. */
  adapterCredential?: string;
  /** Extra kopregels, alleen voor de eerste-startcode van het herstel (`X-Hub-Setupcode`). */
  headers?: Record<string, string>;
  signal?: AbortSignal;
  fetchImpl?: typeof fetch;
  cookieString?: string;
  /** Een 401 is hier een veldfout (bv. foute setupcode), geen verlopen sessie: geen afmeldgebeurtenis. */
  skipUnauthorizedEvent?: boolean;
}

export interface ApiResult<T> {
  data: T;
  status: number;
  etag: string | null;
}

export const CSRF_COOKIE = "hub_csrf";
export const UNAUTHORIZED_EVENT = "hub:niet-aangemeld";
const AUTH_PATHS = ["/api/v1/auth/login", "/api/v1/auth/me", "/api/v1/setup/"];

export function readCookie(name: string, cookieString?: string): string | null {
  const source = cookieString ?? (typeof document !== "undefined" ? document.cookie : "");
  for (const part of source.split(";")) {
    const [k, ...rest] = part.trim().split("=");
    if (k === name) return decodeURIComponent(rest.join("="));
  }
  return null;
}

function isErrorBody(v: unknown): v is { code: string; message: string; details?: Record<string, unknown>; trace_id?: string } {
  return typeof v === "object" && v !== null && typeof (v as { code?: unknown }).code === "string" &&
    typeof (v as { message?: unknown }).message === "string";
}

export async function apiRequest<T>(path: string, opts: ApiOptions = {}): Promise<ApiResult<T>> {
  const method = opts.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (opts.adapterCredential !== undefined) {
    const aanmaken = method === "POST" && path === "/api/v1/adapterkoppelingen";
    const wijzigen = method === "PATCH" && /^\/api\/v1\/adapterkoppelingen\/[a-f0-9-]{36}$/.test(path);
    const msoActie = method === "PUT" && /^\/api\/v1\/adapterkoppelingen\/[a-f0-9-]{36}\/mso-actiesleutel$/.test(path);
    if (!aanmaken && !wijzigen && !msoActie) throw new Error("Ongeldige bestemming voor de koppeling.");
    headers["X-Adapter-Credential"] = opts.adapterCredential;
  }
  if (opts.headers) Object.assign(headers, opts.headers);
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.rawBody !== undefined) headers["Content-Type"] = opts.contentType ?? "application/octet-stream";
  if (method !== "GET") {
    const csrf = readCookie(CSRF_COOKIE, opts.cookieString);
    if (csrf) headers["X-CSRF-Token"] = csrf;
    headers["Idempotency-Key"] = opts.idempotencyKey ?? uuidv4();
  }
  if (opts.ifMatch) headers["If-Match"] = opts.ifMatch;
  const doFetch = opts.fetchImpl ?? fetch;
  let res: Response;
  try {
    res = await doFetch(path, {
      method,
      headers,
      body: opts.rawBody !== undefined ? opts.rawBody : opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      credentials: "same-origin",
      ...(opts.adapterCredential !== undefined ? { mode: "same-origin", redirect: "error" } : {}),
      cache: "no-store",
      signal: opts.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new HubApiError(0, "network_error", "De Hub is niet bereikbaar. Controleer je verbinding en probeer het opnieuw.");
  }
  const text = await res.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = undefined;
    }
  }
  if (!res.ok) {
    // Alleen een verlopen/ontbrekende sessie (code "unauthorized") meldt de gebruiker af; een 401 met een inhoudelijke
    // code (bv. invalid_totp bij het bevestigen van het noodaccount) is een veldfout, geen afmelding.
    const sessionGone = isErrorBody(parsed) ? parsed.code === "unauthorized" : true;
    if (res.status === 401 && sessionGone && !opts.skipUnauthorizedEvent && typeof window !== "undefined" && !AUTH_PATHS.some((p) => path.startsWith(p))) {
      window.dispatchEvent(new CustomEvent(UNAUTHORIZED_EVENT));
    }
    if (isErrorBody(parsed)) {
      throw new HubApiError(res.status, parsed.code, parsed.message, parsed.details ?? {}, parsed.trace_id);
    }
    throw new HubApiError(res.status, "unexpected_response", `Onverwacht antwoord van de Hub (HTTP ${res.status}).`);
  }
  if (parsed === undefined) {
    throw new HubApiError(res.status, "unexpected_response", "Onverwacht antwoord van de Hub (geen JSON).");
  }
  return { data: parsed as T, status: res.status, etag: res.headers.get("ETag") };
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  return (await apiRequest<T>(path, { signal })).data;
}

export function errorMessage(err: unknown): string {
  if (err instanceof HubApiError) return err.message;
  if (err instanceof Error) return `Onverwachte fout: ${err.message}`;
  return "Onverwachte fout.";
}

/** POST die audio teruggeeft (uitspraak, S-P5-59): een `audio/…`-antwoord wordt een Blob, een JSON-antwoord (bijv. "onbekend") blijft JSON. */
export async function apiAudio(path: string, opts: Pick<ApiOptions, "idempotencyKey" | "fetchImpl" | "cookieString" | "signal"> = {}): Promise<Blob | unknown> {
  const csrf = readCookie(CSRF_COOKIE, opts.cookieString);
  const res = await (opts.fetchImpl ?? fetch)(path, {
    method: "POST",
    headers: { ...(csrf ? { "X-CSRF-Token": csrf } : {}), "Idempotency-Key": opts.idempotencyKey ?? uuidv4() },
    credentials: "same-origin",
    cache: "no-store",
    signal: opts.signal,
  });
  if ((res.headers.get("Content-Type") ?? "").startsWith("audio/") && res.ok) return res.blob();
  const text = await res.text();
  let parsed: unknown;
  try { parsed = text ? JSON.parse(text) : undefined; } catch { parsed = undefined; }
  if (!res.ok) {
    if (isErrorBody(parsed)) throw new HubApiError(res.status, parsed.code, parsed.message, parsed.details ?? {}, parsed.trace_id);
    throw new HubApiError(res.status, "unexpected_response", `Onverwacht antwoord van de Hub (HTTP ${res.status}).`);
  }
  return parsed;
}
