# LCA Lab

Live site: https://lca-lab.vercel.app (Vercel, auto-deploys from GitHub `main`).

## Workflow
- Every finished change is auto-committed and pushed by the Stop hook in `.claude/hooks/auto-push.ps1`.
- The hook runs `npm run build` first. If the build fails, nothing is pushed: fix the error it reports.
- Never commit secrets. `.env`, `.env.local` and `.env*.local` must stay in `.gitignore`.
- Work on `main` unless asked otherwise (other branches only create Vercel preview links).
- Before starting work, run `git pull` so the local copy matches GitHub.
