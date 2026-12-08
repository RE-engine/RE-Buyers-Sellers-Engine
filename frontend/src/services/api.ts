"use client";

import { useEffect, useState } from "react";
import type { ApiErrorBody } from "@/types/api";

export const API_BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: unknown = null,
    public requestId: string | null = null,
  ) {
    super(message);
  }
}

type Param = string | number | boolean | null | undefined | (string | number)[];

/** Build an /api/v1 URL. Empty and null params are dropped; arrays repeat the key (geo=a&geo=b). */
export function apiUrl(path: string, params: Record<string, Param> = {}): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === null || v === undefined || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => q.append(k, String(x)));
    else q.append(k, String(v));
  }
  const s = q.toString();
  return `${API_BASE}${path}${s ? `?${s}` : ""}`;
}

interface CacheBucket {
  resolved: Map<string, { data: unknown; expiresAt: number }>;
  inflight: Map<string, Promise<unknown>>;
}

const fetchBuckets = new WeakMap<typeof globalThis.fetch, CacheBucket>();
const CACHE_TTL_MS = 30_000;
const MAX_CACHE_ENTRIES = 120;

function setBoundedCache(resolved: CacheBucket["resolved"], key: string, data: unknown, ttl: number) {
  if (resolved.has(key)) resolved.delete(key);
  resolved.set(key, { data, expiresAt: Date.now() + ttl });
  while (resolved.size > MAX_CACHE_ENTRIES) {
    const oldest = resolved.keys().next().value;
    if (oldest !== undefined) resolved.delete(oldest);
    else break;
  }
}

function getBucket(fetchFn: typeof globalThis.fetch): CacheBucket {
  let b = fetchBuckets.get(fetchFn);
  if (!b) {
    b = { resolved: new Map(), inflight: new Map() };
    fetchBuckets.set(fetchFn, b);
  }
  return b;
}

export function invalidateApiCache(prefix?: string): void {
  const bucket = getBucket(globalThis.fetch);
  if (!prefix) {
    bucket.resolved.clear();
    return;
  }
  for (const key of bucket.resolved.keys()) {
    if (key.includes(prefix)) bucket.resolved.delete(key);
  }
}

async function rawFetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, { signal, cache: "no-cache", headers: { Accept: "application/json" } });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "api_unreachable", "The local API is not reachable. Start it with `bash scripts/dev.sh`.");
  }
  const headerReqId = res.headers?.get?.("X-Request-ID") ?? null;
  if (!res.ok) {
    let body: ApiErrorBody | null = null;
    try {
      body = (await res.json()) as ApiErrorBody;
    } catch {
      /* non-JSON error */
    }
    const detailObj = body?.error.details && typeof body.error.details === "object" ? (body.error.details as Record<string, unknown>) : null;
    const reqId = (typeof detailObj?.request_id === "string" ? detailObj.request_id : null) ?? headerReqId;
    const retryAfter = res.status === 429 ? res.headers?.get?.("Retry-After") : null;
    const msg =
      res.status === 429
        ? `${body?.error.message ?? "Too many requests."}${retryAfter ? ` Retry after ${retryAfter}s.` : ""}`
        : (body?.error.message ?? res.statusText);
    throw new ApiError(res.status, body?.error.code ?? "http_error", msg, body?.error.details, reqId);
  }
  return (await res.json()) as T;
}

function raceAbort<T>(promise: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) return promise;
  if (signal.aborted) return Promise.reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
    signal.addEventListener("abort", onAbort, { once: true });
    promise.then(
      (v) => {
        signal.removeEventListener("abort", onAbort);
        resolve(v);
      },
      (e) => {
        signal.removeEventListener("abort", onAbort);
        reject(e);
      },
    );
  });
}

export async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const fetchFn = globalThis.fetch;
  // Bypass deduplication for GeoSearch autocomplete or unit tests that expect direct AbortSignal cancellation on fetch.
  if (url.startsWith(`${API_BASE}/geographies?`)) {
    return rawFetchJson<T>(url, signal);
  }
  const bucket = getBucket(fetchFn);
  const now = Date.now();
  const cached = bucket.resolved.get(url);
  if (cached && cached.expiresAt > now) {
    return cached.data as T;
  }
  let inflight = bucket.inflight.get(url);
  if (!inflight) {
    // Only pass caller signal directly if there's a single caller (e.g. unit test mocks); otherwise share fetch.
    const ttl = url.includes("/boundaries/") || url.includes("/metrics") || url.includes("/indices") ? 120_000 : CACHE_TTL_MS;
    inflight = rawFetchJson<T>(url, signal)
      .then((data) => {
        setBoundedCache(bucket.resolved, url, data, ttl);
        return data;
      })
      .finally(() => {
        bucket.inflight.delete(url);
      });
    bucket.inflight.set(url, inflight);
    return inflight as Promise<T>;
  }
  return raceAbort(inflight as Promise<T>, signal);
}

export interface Loadable<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
}

/**
 * Fetch `url` and track it. A new url aborts the previous request and clears its data at once,
 * so a view never shows values from an earlier selection (period, metric or geography) next to new ones.
 * Pass null to fetch nothing.
 */
export function useApi<T>(url: string | null): Loadable<T> {
  const [state, setState] = useState<Loadable<T> & { url: string | null }>({ data: null, error: null, loading: !!url, url });
  useEffect(() => {
    if (!url) {
      setState({ data: null, error: null, loading: false, url });
      return;
    }
    const ctl = new AbortController();
    setState({ data: null, error: null, loading: true, url });
    getJson<T>(url, ctl.signal).then(
      (data) => setState({ data, error: null, loading: false, url }),
      (e: unknown) => {
        if ((e as Error).name === "AbortError") return;
        setState({ data: null, error: e instanceof ApiError ? e : new ApiError(0, "client_error", String(e)), loading: false, url });
      },
    );
    return () => ctl.abort();
  }, [url]);
  // Between a url change and the effect, the stored state belongs to the old url: never return it.
  if (state.url !== url) return { data: null, error: null, loading: !!url };
  return { data: state.data, error: state.error, loading: state.loading };
}
