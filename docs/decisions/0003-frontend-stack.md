# 0003 Frontend stack and serving (Task 7)

Date 2026-12-05. **Proposed technical choice; reversible.** The session request named Next.js, TypeScript, Tailwind CSS and MapLibre GL JS "if compatible with the existing architecture", as a proposal and not an approved business decision. The plan's earlier proposal was React with Vite. Owner approval of the UI stack is still open (decision 0001).

## Choice

- **Next.js 16 (App Router), React 19 and TypeScript, built as a static export** (`output: "export"`). The UI is plain client-side pages that call `/api/v1`. There is no Node server at runtime.
- **FastAPI serves the built UI** from `frontend/out` on the same origin as the API, when that directory exists. One local process and one loopback port: no CORS, no second server, and it works offline.
- **In development**, `next dev` (port 3000) proxies `/api/v1` to the API (port 8000), so the browser still sees one origin.
- **Tailwind CSS 4** with tokens from the data-viz reference palette. Charts are hand-written SVG; there is no chart library.
- **MapLibre GL JS 6** with a style that contains only a background and our own GeoJSON layers. No basemap tiles, glyphs, sprites or fonts are fetched; boundaries come from `/api/v1/boundaries/{type}`. The worker file is copied into `public/maplibre/` at build time because bundlers do not copy it.
- **Node 22.22.2 (LTS)**, pinned in `frontend/.nvmrc`; dependencies are pinned exactly in `package.json` and locked in `package-lock.json`.
- **Tests:** Vitest and Testing Library for components; Playwright for the journey, run against the real API and snapshot with the installed Chrome (`PW_CHANNEL=chromium` after `npx playwright install chromium` elsewhere).

## Consequences

- **Shared selection lives in the URL** (`geo`, `as_of`, `snapshot`, plus per-page parameters), so the profile, map, charts, comparisons, exports and shared links all use the same selection. Updates use `history.replaceState`, which Next.js syncs into `useSearchParams`. Two quick updates cannot overwrite each other.
- **Stale values are impossible by construction.** `useApi` clears its data the moment the request URL changes and aborts the old request.
- **Security headers for UI responses:**
  - The CSP allows only `'self'` for connections, images, fonts and workers, plus `blob:` for MapLibre workers.
  - Scripts need `'unsafe-inline'`, because the static export inlines Next.js bootstrap scripts.
  - `frame-ancestors 'none'` and `X-Frame-Options: DENY` block framing.
  - Hashed `/_next/static/` assets are cached as immutable; pages use `no-cache`; API responses keep `no-store`.
- **Unknown `/api/*` paths** still return JSON errors, never the UI's 404 page.
- **No ESLint.** TypeScript strict mode (`tsc --noEmit`) is the static check. Add a linter if the team wants one.

## API additions for the UI

- **`GET /metrics`** now returns `name`, from `display_names` in `configs/metrics.yaml`. A test requires a name for every metric.
- **`GET /geographies/{type}/{id}/series`** returns a time series in segments that are safe to draw as one line: one product and one geography vintage each.
  - Single-period releases are chained by period.
  - For multi-period releases (PEP vintages, FHFA revisions) only the latest release is used. This never splices across vintages, a splice that remains an owner decision.
- **`GET /map/{state|county|metro}`** returns every value of one metric from one release and period, with quintile breaks, CV reliability and missing reasons.
- **`GET /geographies/{type}/{id}`** lists the current geography vintage first.
