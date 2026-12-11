# Outreach Pack — Skyla Collective

Repo: https://github.com/eshwar345/skyla-ops-data-mvp

**Nothing here has been sent or posted. All drafts.**

---

## 1. Company research notes

| Fact | Source |
|---|---|
| Multi-brand hospitality platform, Hyderabad. Operating since 2010, brand platform since 2014. | skylacollective.com, LinkedIn company page |
| 170 keys in operation, 5 hotels, 2 hotel brands; 210 keys and 3 hotels in the pipeline | skylacollective.com homepage and /partnerships |
| Brands: Skyla Studios & Suites (long-stay, kitchenettes, Kondapur / Madhapur / Jubilee Hills), Hyber Hotels (work-ready, Gachibowli), Aptly serviced apartments, FondOf Coffee cafés | skylacollective.com, LinkedIn |
| Stated next step for the data team: "move from reporting what happened to flagging what's about to happen" | job description |
| Sources named in the JD: property management, point-of-sale, other systems, plus remaining spreadsheet sources | job description |
| The role is on-site in Hyderabad, ₹25,000–30,000 per month, 1–3 years experience | job description |
| Interview process: 20-min call → technical with data team + live SQL → hands-on assignment presented at office → leadership + operations head | job description |

**Reading of the situation.** They are scaling from 5 to 8 hotels while keeping a small
central team. That means new properties inherit the same reporting problems, and no one
has time to fix them one by one. The alert layer they describe is not a nice-to-have for
them: with 210 keys coming, a two-week early warning on a soft booking window is worth
more than any monthly report.

## 2. Target contacts

| Person | Title | Why | Link |
|---|---|---|---|
| **Vinodh Varadati** | Co-Founder & COO | Owns operations — the managers who read the dashboards and the person who feels a soft booking week first. Best first contact. | linkedin.com/in/vinodh-varadati-5293a793 |
| **Sekhar Sandhu** | Co-Founder & CEO | Background at IBM; describes Skyla as "technology-enabled". Likely the final-round conversation. | linkedin.com/in/sekhar-sandhu-b110606 |
| **Anmisha Pedamallu** | Data Analyst, Skyla Collective (since Apr 2026) | Current member of the data team; likely on the technical panel. Do **not** pitch her as a hiring manager. | linkedin.com/in/anmishapedamallu |

**Emails.** No public email address is visible for any of the three. The corporate domain
is `skylacollective.com`. Do not guess an address.

- Vinodh Varadati — `[VERIFY VIA HUNTER/APOLLO]`
- Sekhar Sandhu — `[VERIFY VIA HUNTER/APOLLO]`
- Anmisha Pedamallu — `[VERIFY VIA HUNTER/APOLLO]`

## 3. Cold email to Vinodh Varadati (COO) — 107 words

**Subject:** The 14 nights Skyla cannot see yet

> Hi Vinodh,
>
> Your job description says the data team's next step is to flag what's about to happen,
> not report what did. I built a small version of that for a multi-brand hotel operator.
>
> It takes a messy PMS export, a POS export and a hand-typed F&B cost sheet, cleans them
> in SQL, runs nine quality checks, then compares the next 14 nights on the books with the
> same lead time last year. The demo flags one property 45% behind — about ₹1.7 lakh of
> room revenue at risk, with two weeks to act.
>
> One command to run: https://github.com/eshwar345/skyla-ops-data-mvp
>
> Would a 20-minute call next week be useful?
>
> Eshwar

## 4. LinkedIn connection note — 287 characters

> Hi Vinodh — I applied for the Data Analyst role at Skyla. I built a small working version
> of the "flag what's about to happen" step from your JD: cleaned PMS + POS + Sheets data,
> quality checks, and a pickup-pace alert that prices the shortfall. Happy to share the repo.

## 5. Follow-up message (send 4–5 days later, only if no reply)

> Hi Vinodh — one addition to my earlier note. The pace alert reads the same staging table
> as the occupancy dashboard, so an alert can never disagree with the report a manager
> trusts. That felt like the part most teams get wrong. Still happy to walk through it if
> useful — or I can send the technical write-up instead.

## 6. Cover letter focus (the JD asks for one dashboard story)

Use the pickup-pace alert story, in this order:

1. **Who used it** — a revenue manager and property GMs, every morning before the rate meeting.
2. **What decision it changed** — whether to hold rate or push OTA and corporate volume for
   a specific future window, instead of discovering the gap at month end.
3. **What changed because of it** — the shortfall is priced in rupees at the moment it is
   still fixable, and the same number appears in the dashboard and the alert.

Then one line of honesty: the demo uses synthetic data modelled on their public property
mix, and the SQL moves to BigQuery with minimal change.

## 7. Do not do

- Do not send email or post to LinkedIn from this repo. Drafts only.
- Do not claim these are Skyla's real numbers.
- Do not guess email addresses. Verify first.
