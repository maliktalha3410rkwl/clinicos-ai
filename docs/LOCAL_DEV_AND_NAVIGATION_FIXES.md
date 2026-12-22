# Local connection and navigation fixes

- The frontend API default now targets `http://127.0.0.1:8000/api/v1`, matching the documented Uvicorn bind address.
- The repository-root `.env` remains the single shared local environment file. Vite reads it because `frontend/vite.config.ts` uses `envDir: '..'`.
- Backend configuration accepts both comma-separated and JSON-array `ALLOWED_ORIGINS` values, and accepts `APP_ENV` as a fallback alias for `ENVIRONMENT`.
- Shared input padding preserves left/right space for Lucide icons so typed text no longer renders underneath them.
- The desktop sidebar can collapse to an icon rail and expand from the header. Mobile navigation remains full-width.
- Admin resource selection opens a full-width content workspace with a slide-in transition. **Browse resources** returns to the categorized resource picker; record details open in a right-side drawer.
- Page-level horizontal overflow is clipped. Wide tables contain their own overflow instead of widening the entire app viewport.

Do not include the real `.env`, database, virtual environment, or `node_modules` in source control or when sharing the project.
