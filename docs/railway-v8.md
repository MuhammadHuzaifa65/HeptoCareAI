## Railway deployment with V8

The private CLI deployment uses the repository root, Dockerfile and a persistent Railway
volume mounted at `/data`. Set `DATA_DIR=/data`, use a stable private `SECRET_KEY` and
set the frontend and backend URLs to the public service origin. The server uses SQLite.
The volume must contain the five original V8 files under `/data/hepatocare_v8`.
Keep the export and the database out of Git.

To refresh the private deployment from this checkout, run the following from the repository
root with the Railway CLI signed in. Check the target service before uploading.

```powershell
python backend/scripts/stage_railway.py
railway up dist/railway-release --path-as-root --no-gitignore --project 35c2ca36-f611-45b5-9f46-d6d5989f6b6f --environment 673c8bbe-f60e-4a2c-9017-8157115dd79a --service 54ab0ada-3547-4db1-9882-d1924e1dc084
```

The staging script builds an allowlist of source files and a checksum manifest from the
local V8 export. Only use `--no-gitignore` with this generated directory. A normal GitHub
deployment does not include the V8 runtime and can replace the CLI deployment.
After deployment, check `/health` and run `python verify_release.py` inside the service
to test the clinical models and V8 using synthetic data. A successful smoke test does
not guarantee that full CT or MRI scans will fit in memory.

## Second public service

`HeptoCareAI` serves the React UI and proxies `/health` and `/api/*` to
`magnificent-embrace` over HTTPS. Both origins share one backend and one database.
Browser sessions are stored separately per origin. Keep both Railway domains active.

To redeploy the UI from the repository root, use the frontend directory as the build
context. Keep the default ignore rules so local secrets and node_modules stay out.

```powershell
railway up frontend --path-as-root --project 35c2ca36-f611-45b5-9f46-d6d5989f6b6f --environment 673c8bbe-f60e-4a2c-9017-8157115dd79a --service 44cb991e-3938-48c3-a626-c781ac8e294b
```

The CLI upload does not change the GitHub source settings. Before relying on GitHub
auto-deploys, include the frontend Dockerfile and Caddyfile in the repository and
set the UI service root to `/frontend`. A root-level build deploys a separate backend.
