# Deploying the demo (free tiers)

Backend on **Render** (Docker), frontend on **Vercel**, claim records in **MongoDB Atlas**. The policy search index
runs inside the backend container and is rebuilt automatically at startup, so no Qdrant account is needed.

Synthetic data only. Never upload real patient documents to the public demo.

You need: the GitHub repository pushed, a Gemini API key, and free accounts on MongoDB Atlas, Render and Vercel.

## 1. MongoDB Atlas (claim storage)
1. Sign in at https://cloud.mongodb.com and choose **Create** → **M0 Free** cluster (any nearby region, e.g. Mumbai).
2. **Database Access** → **Add New Database User** → password authentication. Save the username and password.
3. **Network Access** → **Add IP Address** → **Allow access from anywhere** (`0.0.0.0/0`). Render's free tier has
   no fixed outgoing IP, so this is required; the password protects the database.
4. **Database** → **Connect** → **Drivers** → copy the URI, e.g.
   `mongodb+srv://USER:PASSWORD@cluster0.xxxxx.mongodb.net/?retryWrites=true&w=majority`.
   Put your real password in it. This is `CLAIMS_MONGODB_URI`.

## 2. Render (backend API)
1. Sign in at https://dashboard.render.com with GitHub.
2. **New** → **Blueprint** → pick this repository and the branch to deploy. Render reads `render.yaml` at the repo root.
3. Render asks for the three secret values:
   - `CLAIMS_PROVIDER_API_KEY`: your Gemini API key.
   - `CLAIMS_MONGODB_URI`: the Atlas URI from step 1.
   - `CLAIMS_CORS_ORIGINS`: leave as `http://localhost:5173` for now; you set the Vercel URL in step 4.
4. **Apply**. The first build takes a few minutes. When it's live, open
   `https://claims-ai-api.onrender.com/health` (your service URL) and expect `{"status":"ok"}`.
5. In **Logs** you should see `Indexed N policy records into claims_m03_v1` once after each start.

## 3. Vercel (frontend)
1. Sign in at https://vercel.com with GitHub → **Add New** → **Project** → import this repository.
2. **Root Directory**: `frontend`. The framework is Vite (also set in `frontend/vercel.json`).
3. **Environment Variables**: `VITE_API_BASE_URL` = your Render URL, e.g. `https://claims-ai-api.onrender.com`
   (no trailing slash).
4. **Deploy**. Note the site URL, e.g. `https://claims-ai.vercel.app`.

## 4. Connect them
In Render → your service → **Environment**, set `CLAIMS_CORS_ORIGINS` to the Vercel URL (comma-separate several, e.g.
`https://claims-ai.vercel.app,http://localhost:5173`) → **Save changes** (Render redeploys). Then open the Vercel
site and run a sample case.

## Free-tier behaviour to expect
- **Render sleeps after 15 minutes without traffic**; the next request takes about a minute while it wakes and rebuilds
  the search index. Open the site a few minutes before a demo.
- Render's free disk is temporary: the search index is rebuilt on every start (a few seconds of embedding calls).
  Claims are safe in Atlas.
- 512 MB RAM and 0.1 CPU: one claim at a time is fine; scanned documents are the slowest.
- **Gemini free tier: 15 requests per minute.** One claim uses several requests, so leave ~30 seconds between claims.
- The API limits each visitor to 10 claim submissions per minute (20 across all visitors) (`CLAIMS_RATE_LIMIT_*`), returning HTTP 429 beyond that.

## Run the same image locally
```bash
docker build -f backend/Dockerfile -t claims-ai-api .
docker run --rm -p 8000:8000 --env-file backend/.env -e CLAIMS_QDRANT_PATH=/srv/data/qdrant claims-ai-api
```
The local MongoDB on your machine is not reachable from the container as `127.0.0.1`; use an Atlas URI or
`--network host` on Linux.

## Sources (checked 2026-12-12)
- Render Blueprint spec: https://render.com/docs/blueprint-spec
- Render free instances: https://render.com/docs/free
- Vercel `vercel.json`: https://vercel.com/docs/project-configuration/vercel-json
- Vercel root directory and framework presets: https://vercel.com/docs/builds/configure-a-build
