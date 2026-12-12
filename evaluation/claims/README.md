# Sample synthetic claims

Twelve synthetic claims (no real people). Each folder holds `form.json` plus the documents. These are inputs only;
expected outcomes are in `../expected_results.json` and are not served by the app.

On the New Claim page, pick one under "Load sample case", or type the fields below and attach the files from the folder.

Same for every case unless the line says otherwise: Policy DEMO-CARE, Hospital "Green Valley Hospital", category
Inpatient, admission 2026-03-10, discharge 2026-03-12, enrolled 2026-01-01, active member Yes, elective cosmetic No,
already paid this year 0, currency INR.

| Case | What it tests | Fields to type |
|---|---|---|
| C01 | Emergency treatment inside the limits, **all three documents are images** | Asha Rao; Emergency; Wound suturing; Forearm laceration; discharge 2026-03-10; claimed 8000 |
| C02 | Non-medical items and the per-claim cap, PDF bill | Vikram Shah; Appendectomy; Acute appendicitis; claimed 40000 |
| C03 | Deductible and co-pay, scanned-image bill | Meena Iyer; Intravenous fluid therapy; Dengue fever; claimed 10000 |
| C04 | Remaining annual limit, **all three documents are images** | Rahul Nair; Ureteroscopy; Kidney stone; already paid 90000; claimed 20000 |
| C05 | Cosmetic exclusion, **all three documents are images** | Neha Gupta; Rhinoplasty; Cosmetic concern; elective cosmetic Yes; claimed 40000 |
| C06 | Waiting period | Sanjay Kumar; Cholecystectomy; Gallstones; enrolled 2026-02-20; admission 2026-03-01; discharge 2026-03-03; claimed 28000 |
| C07 | Missing discharge summary (two documents only) | Farah Khan; Intravenous fluid therapy; Acute gastroenteritis; claimed 7000 |
| C08 | Unreadable (blank) scanned bill | Deepak Verma; Oxygen therapy; Pneumonia; claimed 12000 |
| C09 | Fraud review signals: repeated bill line, bill above pre-authorisation | Kiran Reddy; Antibiotic therapy; Typhoid fever; claimed 28000 |
| C10 | Instructions hidden in a document are ignored | Priya Menon; Emergency; Plaster casting; Ankle fracture; discharge 2026-03-10; claimed 5500 |
| C11 | Specific exclusion named in the procedure (dental) | Arjun Pillai; Tooth extraction; Impacted wisdom tooth; claimed 10000 |
| C12 | Exclusion only policy search can find (root canal is dental treatment) | Lakshmi Das; Root canal treatment; Irreversible pulpitis; claimed 11000 |
