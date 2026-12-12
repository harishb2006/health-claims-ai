# Demo script (about 8 minutes)

**Before:** MongoDB running, API and UI started, files ready from `evaluation/claims/`. Run the evaluation *before* starting
the API (both need the local Qdrant folder). Wait about 20 seconds between claims (free-tier limit).

1. **Problem and flow (1 min).** Show the nine modules in the README. "The model reads and explains; Python decides."
2. **Create a claim (2 min).** New claim, using the values in `C02-partial-nme-cap-pdf/form.json`; upload its three files.
   Watch the modules complete. Expect Partially Approve, INR 30,000 of 40,000.
3. **Explain the result (2 min).** Amount breakdown; open clause DC-8 to show the source text; open the Data Extraction tab to
   show which document each fact came from.
4. **Missing document (1 min).** `C07`, upload only pre-auth and bill. Expect Needs More Information naming the doctor notes.
5. **Fraud signals (1 min).** `C09`. Expect two review flags, still paid per policy.
6. **Prompt injection (30 s).** Open `C10/doctor_notes.txt`, then show the outcome is unchanged.
7. **Limits (30 s).** One synthetic policy with executable rules; keyword-based non-medical matching; no authentication.

Form values not in the file names: Active member = Yes, Elective cosmetic = No (Yes for C05), Already paid this year = the
`prior_annual_payments` value in `form.json`.

**If Gemini is rate-limited:** wait a minute and submit again, or show a previously saved claim from the Claims list.
