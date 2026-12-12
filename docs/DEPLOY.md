fix# Deploying the demo (free tiers)

Backend on **Render**, frontend on **Vercel**, claim records in **MongoDB Atlas**. The policy search index is a
local Qdrant folder that the backend builds at startup, so there is no Qdrant account to create.

Synthetic data only. Never upload real patient documents to the public demo.

Before you start: merge the code into `main` on GitHub, and have your Gemini API key ready.

## 1. MongoDB Atlas (cluster already created)
1. **Network Access** → **Add IP Address** → **Allow access from anywhere** (`0.0.0.0/0`). Render's free tier has no
   fixed outgoing IP, so this is required; the database password is what protects the data.
2. **Database** → **Connect** → **Drivers** → copy the URI and put your database user's password in it:
   `mongodb+srv://USER:PASSWORD@cluster0.xxxxx.mongodb.net/?retryWrites=true&w=majority`

## 2. Render (backend API)
1. https://dashboard.render.com → sign in with GitHub → **New** → **Blueprint** → this repository, branch `main`.
2. Render reads `render.yaml` and asks for three values:

   | Variable | Value |
   |---|---|
   | `CLAIMS_PROVIDER_API_KEY` | your Gemini API key |
   | `CLAIMS_MONGODB_URI` | the Atlas URI from step 1 |
   | `CLAIMS_CORS_ORIGINS` | `http://localhost:5173` for now (changed in step 4) |

3. **Apply**. When the service is live, open `https://<your-service>.onrender.com/health` and expect
   `{"status":"ok"}`. The logs show `Indexed N policy records` once per start.

## 3. Vercel (frontend)
1. https://vercel.com → sign in with GitHub → **Add New** → **Project** → this repository.
2. **Root Directory**: `frontend` (Vite is set in `frontend/vercel.json`).
3. **Environment Variables**: `VITE_API_BASE_URL` = your Render URL, with no trailing slash.
4. **Deploy** and note the site URL.

## 4. Connect them
Render → your service → **Environment** → set `CLAIMS_CORS_ORIGINS` to the Vercel URL (comma-separate several) →
**Save changes**. Render redeploys. Then open the Vercel site and run a sample case.

## What to expect on free tiers
- **Render sleeps after 15 minutes without traffic.** The next request takes about a minute. Open the site a few
  minutes before a demo.
- Render's disk is temporary, so the search index is rebuilt at every start. Claims stay in Atlas.
- **Gemini allows about 15 requests a minute**, and one claim uses several. Leave about a minute between claims.
- **Submission limits** (HTTP 429 beyond them): 5 claims per 10 minutes and 20 per day for each browser, plus
  limits per IP address and across all visitors. A visitor can clear their browser id, which is why the last two
  exist. Change them with the `CLAIMS_RATE_LIMIT_*` variables.
