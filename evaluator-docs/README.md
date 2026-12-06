# Harmony Memory Layer — Evaluator Documentation

Self-contained static documentation site for evaluating the `harmony-memory-layer` project. Built with Next.js (`output: "export"`), Tailwind CSS, and shadcn/ui. All scenario walkthroughs use pre-exported recorded fixtures in `src/data/recorded.json`; the site makes no live model calls and requires no database or API keys at runtime.

## Local development

Requirements: Node.js 20+ and npm.

```bash
cd evaluator-docs
npm install
npm run dev
```

Open `http://localhost:3000`.

## Build and checks

```bash
npm run lint
npx tsc --noEmit
npm run build
```

`next build` writes a static HTML/CSS/JS bundle to `out/` (`trailingSlash: true`).

> **Windows note:** If Turbopack hits a symlink/junction permission error (`os error 5`) on Windows, run `npx next build --webpack` instead.

## Regenerating recorded fixtures (optional)

`src/data/recorded.json` is already committed. To regenerate it from the repository's `llm_cache/` replay data (requires the root Python environment via `uv sync`, no GPU or live model needed):

```bash
uv run python evaluator-docs/scripts/export_recorded.py evaluator-docs/scripts/out/recorded-full.json
uv run python evaluator-docs/scripts/select_scenarios.py evaluator-docs/scripts/out/recorded-full.json \
  evaluator-docs/src/data/recorded.json
```

## Deployment

Because `next.config.ts` sets `output: "export"` and `trailingSlash: true`, `evaluator-docs/out/` can be deployed directly to any static host without a Node.js server:

- **Vercel / Netlify / Cloudflare Pages:** Set the root directory to `evaluator-docs`, build command to `npm run build`, and publish/output directory to `out`.
- **GitHub Pages / S3 / Nginx / Caddy:** Upload or serve the contents of `evaluator-docs/out/`.
- **Local preview of the static export:** `npx serve out` (or `python -m http.server -d out 3000`).
