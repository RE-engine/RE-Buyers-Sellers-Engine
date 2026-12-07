import type { NextConfig } from "next";

// Production builds are a static export that FastAPI serves from frontend/out on the same origin as /api/v1.
// In development, `next dev` proxies /api/v1 to the local API so the browser still sees one origin (no CORS).
const api = process.env.RE_API_URL ?? "http://127.0.0.1:8000";
const isDev = process.env.NODE_ENV === "development";

const config: NextConfig = {
  output: isDev ? undefined : "export",
  trailingSlash: true,
  images: { unoptimized: true },
  poweredByHeader: false,
  // trailingSlash would otherwise redirect /api/v1/x to /api/v1/x/ before the proxy sees it.
  ...(isDev && { skipTrailingSlashRedirect: true }),
  ...(isDev && { rewrites: async () => [{ source: "/api/v1/:path*", destination: `${api}/api/v1/:path*` }] }),
};

export default config;
