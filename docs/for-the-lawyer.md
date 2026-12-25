# For the lawyer

What to review: the privacy page, the terms and the page about AI, in English and Azerbaijani. They are in
`web/src/legal/` and on the site under `/privacy`, `/terms` and `/ai`. Until a review date is set, they say "draft" and
the site doesn't start for the public.

## What the site does

People from any country, 18 or older, create a free account and add their CV. The site shows tech jobs from companies'
public job boards, scores how well each fits, and writes a CV, a letter and answers for a job. People check and send
everything themselves. Employers get nothing from us: no profiles, no scores. There are no ads and no visitor statistics.

## Companies that handle personal data for us

| Company | What it gets | Where | How long |
|---|---|---|---|
| Microsoft Azure | everything in the database: account, facts from the CV and their English versions, searches, scores, applications | EU (West Europe) | until deleted; backups 14 more days |
| Cloudflare R2 | the uploaded CV file, under a random name | EU, set for the whole bucket | until deleted; no backups |
| Simaizeer (ShahAgent) | the whole CV when it is read; later facts without name, email and phone | servers in the EU, **database in the United Arab Emirates** | texts about 2 hours; its backups 7 more days |
| OpenAI, through Simaizeer | the same texts as Simaizeer | USA | up to 30 days to check for abuse; not used for training |
| Twilio SendGrid | the email address and the email, such as a sign-in code | USA | most data up to 37 days; some delivery records without names up to a year |
| Google | only for people who choose Google sign-in | worldwide | Google's own rules |

OpenAI's times come from its [data page](https://developers.openai.com/api/docs/guides/your-data), SendGrid's from its
support pages as found on 2026-12-25. Please check them again when signing.

## Contracts needed

- A data processing agreement between the operator and Simaizeer, naming OpenAI and Microsoft as its helpers. It must
  cover the database in the United Arab Emirates and the times above.
- The standard agreements of Microsoft, Cloudflare and Twilio, accepted by the operator.
- Simaizeer's own agreement with OpenAI.

The privacy page says that the contracts include the EU's standard contractual clauses. That must be true before it is
published.

## Questions

1. Does showing match scores only to the job seeker stay outside the EU AI Act's high-risk group (Annex III, 4(a))?
   The Commission's draft guidelines of May 2026 suggest so. Sharing scores with employers or agencies would change that.
2. What does Article 50 (telling people about AI, marking AI-made text) require for the CVs and letters?
3. Which law and which data protection authority apply to the operator? Is an EU representative (GDPR Article 27) needed?
4. Is a data protection impact assessment needed?
5. May CVs pass through the United Arab Emirates and the USA on standard contractual clauses, and is a transfer
   assessment needed? Moving Simaizeer's database for this workspace into the EU would take away the first of the two.
6. CVs can contain health, religion or union membership. Is asking people to leave it out enough?
7. Are two years for unused accounts and 14 days for backups acceptable?
8. Do the terms work for consumers in the countries we aim at?
9. OpenAI doesn't allow use from some countries. Are the terms enough, or must we also block visitors by country?
