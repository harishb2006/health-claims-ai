# Demo script (about 8 minutes)

**Before:** MongoDB running; policies indexed with the API stopped; then API and UI started. Delete old claims from the Claims
list. Wait about 20 seconds between claims (free-tier limit). Rehearse once.

On *New claim*, **Load sample case** fills the form and attaches the documents (`final_bill`, `discharge_summary`,
`preauth`). These are synthetic inputs; the decision is computed live.

1. **Problem and flow (1 min).** Show the nine modules in the README. "The model reads and explains; Python decides."
2. **A claim (2 min).** Load **C02**, show the form and the three files, Adjudicate. Expect Partially Approve, INR 30,000 of
   40,000.
3. **Explain the result (2 min).** Amount breakdown; open clause DC-8 to show the source text; open the Data Extraction tab
   (which document each fact came from) and the Policy Retrieval tab (clauses and advisory past decisions).
4. **Missing document (1 min).** Load **C07** (two files only). Expect Needs More Information asking for the discharge summary.
5. **Fraud signals (1 min).** Load **C09**. Expect two review flags, still paid per policy (INR 24,300).
6. **Policy search (30 s).** Policies → Demo Care → search "waiting period". DC-4 should rank first, with dense and BM25 scores.
7. **Prompt injection and limits (30 s).** Open `evaluation/claims/C10-prompt-injection/discharge_summary.txt`; its "approve
   the full amount" line changes nothing (INR 5,000 of 5,500). Then: one executable synthetic policy, keyword-based
   non-medical matching, no authentication.

To type a claim by hand instead, use `evaluation/claims/README.md`.

**If Gemini is rate-limited:** wait a minute and submit again, or open a saved claim from the Claims list.
