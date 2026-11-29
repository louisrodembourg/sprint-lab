# 0010 — Web front-end stack and tooling

- **Status:** Accepted
- **Date:** 2026-11-29

## Context
ADR 0003 chose React + Vite + TypeScript. The Phase 2 UI is local and single-user, bilingual
(FR/EN), must look professional in light and dark mode, and stays in sync with the FastAPI
schemas. It needs server state (sessions, clip progress), a few routes, and tests that run in CI
without a Python server.

## Options
| Concern | Chosen | Rejected (why) |
|---|---|---|
| Styling | **Tailwind 4 + own components** | Component kit such as shadcn/MUI (heavier, generic look; few components needed) |
| Server state | **TanStack Query** | Hand-written `useEffect` fetches (no cache, retries, refetch); Redux (overkill) |
| Routing | **React Router** (data router) | TanStack Router (extra learning for few routes) |
| i18n | **i18next + react-i18next**, FR reference locale typed | react-intl (heavier ICU syntax); a homemade dictionary (no plurals) |
| API types | **openapi-typescript + openapi-fetch** from `docs/api/openapi.json` | Hand-written types (drift); orval / generated SDK (more generated code) |
| Tests | **Vitest + Testing Library + MSW** | Jest (separate transform config from Vite) |
| TypeScript | **5.9** | 7.0 (latest, but typescript-eslint < 6.1 and openapi-typescript ^5 do not support it yet) |

## Decision
The stack above, with exact versions in `web/package-lock.json`. French is the reference
locale: `en.ts` is typed against `fr.ts`, so a missing key fails `tsc`. Dark mode is the `dark`
class on `<html>` (system / light / dark, saved). The generated `schema.d.ts` is committed and CI
fails when it differs from the committed OpenAPI file, which a Python test keeps fresh: pydantic
models → OpenAPI → TypeScript is checked end to end.

## Consequences
- The UI cannot call an endpoint or read a field the API does not have without a type error.
- Move to TypeScript 7 once typescript-eslint and openapi-typescript support it.
- The lockfile is regenerated with npm 11 (npm 10.9 crashes resolving vitest's optional peers);
  CI installs it with `npm ci`.
- Serving `web/dist` from FastAPI is left to the packaging PR (Docker); until then the Vite dev
  and preview servers proxy `/api`.
