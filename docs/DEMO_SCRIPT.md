# Demo script (about 10 minutes)

**Before:** MongoDB running; policies indexed with the API stopped; then API and UI started. Delete old claims from the Claims
list. Wait about a minute between claims (free-tier limit; the app also allows 5 claims per browser in 10 minutes, so
raise `CLAIMS_RATE_LIMIT_CLIENT_REQUESTS` for a local demo). Rehearse once.

On *New claim*, **Load sample case** fills the form and attaches the documents (`final_bill`, `discharge_summary`,
`preauth`). These are synthetic inputs; the decision is computed live.

1. **Problem and flow (1 min).** Show the nine steps in the README. "Three agents check and explain; Python decides."
2. **A claim (2 min).** Load **C02**, show the form and the three files, Adjudicate. Expect Partially Approve, INR 30,000 of
   40,000.
3. **Explain the result (2 min).** Amount breakdown; open clause DC-8 to show the source text; open the Data Extraction step
   (which document each fact came from), the Policy Agent (RAG) step (searches, clause scores, verdicts), the Fraud Agent and
   the Decision Review Agent steps.
4. **Missing document (1 min).** Load **C07** (two files only). Expect Needs More Information asking for the discharge summary.
5. **Fraud signals (1 min).** Load **C09**. Expect two review flags, still paid per policy (INR 24,300).
6. **Policy search (30 s).** Policies → Demo Care → search "waiting period". DC-4 should rank first, with dense and BM25 scores.
7. **The agents at work (2 min).** Load **C11** (a listed dental exclusion): expect Reject. Load **C12** (root canal, not
   using the policy's words): expect Needs More Information, because the Policy Agent finds the DC-9 dental exclusion and a
   person must confirm it.
8. **Prompt injection and limits (30 s).** Open `evaluation/claims/C10-prompt-injection/discharge_summary.txt`; its "approve
   the full amount" line changes nothing (INR 5,000 of 5,500). Then: one executable synthetic policy, keyword-based
   non-medical matching, no login.

To type a claim by hand instead, use `evaluation/claims/README.md`.

**If Gemini is rate-limited:** wait a minute and submit again, or open a saved claim from the Claims list.
