# Gemini 3.5 Flash-Lite: official pricing, limits, availability and data terms (as of 9 December 2026)

Research notes. All pages were fetched on 2026-12-09. Naming changes to be aware of:
- `ai.google.dev/gemini-api/docs/*` now 301-redirects to `aistudio.google.com/docs/*` (Gemini Developer API docs).
- `cloud.google.com/vertex-ai/...` docs now redirect to `docs.cloud.google.com/vertex-ai/...`; the product is referred to in Google's pages as the "Gemini platform" / "Gemini Enterprise Agent Platform" (formerly Vertex AI). The pricing URL seen in search results is `cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing`.
- "Gemini 3.5 Flash" (the model the brief names as the next tier up) is no longer a separately served model on the Developer API: `gemini-3.5-flash` auto-routes to `gemini-3.6-flash`. The realistic "next tier up" comparison models are therefore `gemini-3.6-flash` and `gemini-3.8-flash`.

All prices are USD per 1 million tokens unless stated.

## 1. Model ID, release status, context window, max output, supported features

### Takeaway
`gemini-3.5-flash-lite` is a Stable (GA) model released 21 July 2026 with a 1,048,576-token input window and 65,536-token output limit; it supports structured outputs, function calling, thinking, context caching, Batch, Flex and Priority inference on both the Developer API and the Cloud (Vertex) platform.

### Cited Findings
- Model ID is `gemini-3.5-flash-lite`; only the stable version is listed (no dated version suffix/alias shown); status "Stable"; latest update July 2026 — [Gemini API model page](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)
- Input token limit 1,048,576; output token limit 65,536; inputs text, image, video, audio, PDF; output text only — [Gemini API model page](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)
- Supported capabilities: code execution, computer use, context caching, file search, function calling, grounding with Google Maps, grounding with Google Search, structured outputs, thinking, URL context. Not supported: audio generation, image generation, Live API — [Gemini API model page](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)
- Consumption options supported: Batch API, Flex inference, Priority inference — [Gemini API model page](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)
- Release date 21 July 2026 on the Developer API — [Gemini API deprecations page](https://aistudio.google.com/docs/deprecations)
- Models overview lists `gemini-3.5-flash-lite` as Stable, described as the fastest, most cost-effective 3.5 model, and as the replacement for deprecated `gemini-2.5-flash` — [Gemini API models page](https://aistudio.google.com/docs/models)
- Cloud (Vertex) model page: same ID `gemini-3.5-flash-lite`, context window 1,048,576, max output 65,536; supports thinking, system instructions, structured output, explicit context caching, implicit in-memory context caching, function calling, code execution, URL context, supervised fine-tuning, batch inference, Provisioned Throughput, Flex PayGo, Priority PayGo, "Deferred tier"; Live API not supported — [Cloud model page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/3-5-flash-lite)
- Cloud input size limit: GenerateContent API 500 MiB compressed — [Cloud model page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/3-5-flash-lite)
- Batch API supports structured output (`response_mime_type` + `response_schema` per request) and context caching (`cached_content` in request config) — [Gemini Batch API docs](https://aistudio.google.com/docs/batch-api)
- Comparison models: `gemini-3.6-flash` is Stable (released 21 Jul 2026); `gemini-3.8-flash` is Stable (released 2 Sep 2026, positioned for software engineering, agents, complex enterprise workflows); `gemini-3.5-flash` (released 19 May 2026) now auto-routes to `gemini-3.6-flash`; `gemini-3.7-flash` auto-routes to `gemini-3.8-flash` — [Gemini API deprecations page](https://aistudio.google.com/docs/deprecations), [Gemini API models page](https://aistudio.google.com/docs/models)
- A Gemini 4 family now exists (`gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen`, released Nov 2026; 1M context) — [Gemini API models page](https://aistudio.google.com/docs/models)

### Inferences
- Because the model ID has no dated suffix and Google auto-routed `gemini-3.5-flash` to `gemini-3.6-flash` under the same endpoint, "pinning" the string `gemini-3.5-flash-lite` does not by itself guarantee the underlying weights never change; the precedent shows Google can re-point a model ID. A per-semester regression test set is advisable.
- A 65,536 output cap and 1M input window are far above what a single project-assessment call needs; context is not a constraint.

### Gaps
- Knowledge cutoff, and thinking levels/budget options (and whether thinking can be fully disabled) are not stated on the model page fetched. The DeepMind model card (deepmind.google/models/model-cards/gemini-3-5-flash-lite/) was not fetched.
- Launch stage is not explicitly labelled on the Cloud model page (the Cloud lifecycle page places it in the "12-month GA" table, see section 7).

## 2. Official prices (standard, batch, flex, priority, cache), thinking-token billing, Developer API vs Vertex

### Takeaway
On the Gemini Developer API, 3.5 Flash-Lite costs $0.30 input / $2.50 output per 1M tokens standard, and exactly half ($0.15 / $1.25) on Batch or Flex; thinking tokens are billed inside the output price. Cloud (Vertex) platform prices could NOT be verified from Google's pricing page (it did not render), and search snippets of that page conflict.

### Cited Findings
Gemini 3.5 Flash-Lite, Developer API paid tier — [Gemini API model page](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite); same figures on [Gemini API pricing page](https://aistudio.google.com/docs/pricing):

| Tier | Input | Output (incl. thinking) | Cached input (read) | Cache storage |
|---|---|---|---|---|
| Standard | $0.30 | $2.50 | $0.03 | $1.00 per 1M tokens per hour |
| Batch | $0.15 | $1.25 | $0.015 | $1.00 per 1M tokens per hour |
| Flex | $0.15 | $1.25 | $0.02 | $1.00 per 1M tokens per hour |
| Priority | $0.54 | $4.50 | $0.05 | $1.00 per 1M tokens per hour |

- Input price is the same for text/image/video/audio for this model — [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- The output row is labelled "Output price (including thinking tokens)", i.e. thinking tokens are billed at the output rate — [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- Free tier: input and output free of charge; caching and grounding not available; Batch and Flex not available on free tier — [Gemini API model page](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)
- Batch jobs are priced at 50% of the standard cost; cache hits within batch are billed at standard context-caching rates — [Gemini Batch API docs](https://aistudio.google.com/docs/batch-api)
- Google Search grounding: 5,000 free requests/month shared across Gemini 3+ models, then $14 per 1,000 requests — [Gemini API model page](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)
- Pricing changes take effect 30 days after posting unless stated otherwise — [Gemini API terms](https://aistudio.google.com/docs/terms)

Comparison: Gemini 3.6 Flash (`gemini-3.6-flash`) and Gemini 3.8 Flash (`gemini-3.8-flash`) have identical price rows, with a scheduled doubling on 1 January 2027 — [Gemini API pricing page](https://aistudio.google.com/docs/pricing):

| Tier | Input (to 31 Dec 2026 → from 1 Jan 2027) | Output | Cached input |
|---|---|---|---|
| Standard | $0.75 → $1.50 | $3.75 → $7.50 | $0.075 → $0.15 |
| Batch / Flex | $0.375 → $0.75 | $1.875 → $3.75 | $0.0375 → $0.075 |
| Priority | $1.35 → $2.70 | $6.75 → $13.50 | $0.135 → $0.27 |

- Cache storage for 3.6/3.8 Flash: $0.50 → $1.00 per 1M tokens per hour — [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- Other reference points on the same page: `gemini-3.1-flash-lite` standard $0.25 in / $1.50 out (batch $0.125 / $0.75); `gemini-2.5-flash-lite` standard $0.10 in / $0.40 out (batch $0.05 / $0.20; access requires prior 2.5 usage); `gemini-4-hydrogen` standard $1.50 in / $7.50 out (batch $0.75 / $3.75) — [Gemini API pricing page](https://aistudio.google.com/docs/pricing), [Gemini API deprecations page](https://aistudio.google.com/docs/deprecations)
- No "Gemini 3.5 Pro" or "3.8 Pro" pricing rows appear on the pricing page — [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- The Developer API pricing page gives no Cloud/Enterprise rates; it says Enterprise offers volume discounts and provisioned throughput via sales — [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- THIRD-PARTY / UNVERIFIED: a web search over Google's Cloud pricing page returned conflicting snippets for Flash-Lite (values such as $0.54 input for "Global endpoint", $0.825 input, $6.00 output) and indicated Google separates "Global" from "Non-global" endpoint prices, with non-global about 10% higher for another model ($2.97 vs $2.70). These snippets could not be matched to a model/tier and are not reliable — [Cloud pricing page (did not render)](https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing)

### Inferences
- Cost of one deadline (350M input + 65M output tokens, no caching), computed from the Developer API prices above:
  - 3.5 Flash-Lite standard: 350 x $0.30 + 65 x $2.50 = $105.00 + $162.50 = **$267.50**
  - 3.5 Flash-Lite batch or flex: **$133.75**
  - 3.5 Flash-Lite priority: 350 x $0.54 + 65 x $4.50 = **$481.50**
  - 3.6/3.8 Flash standard, until 31 Dec 2026: 350 x $0.75 + 65 x $3.75 = **$506.25**; from 1 Jan 2027: **$1,012.50**
  - 3.6/3.8 Flash batch/flex: **$253.13** until 31 Dec 2026; **$506.25** from 1 Jan 2027
  - So from January 2027 the next tier up is about 3.8x the cost of Flash-Lite for the same token volume (5x on input, 3x on output).
- Output dominates Flash-Lite cost (about 61% of the standard bill at this mix), and thinking tokens are billed as output; the 65M output estimate must include thinking tokens or costs will be understated. Limiting thinking is the main cost lever.
- Cached input is 10% of the standard input price, so a shared rubric/system prompt reused across submissions cuts input cost by up to 90% on the cached portion; storage at $1.00 per 1M tokens per hour is small for a rubric-sized cache (e.g. a 20k-token cache held 24 h is about $0.48).
- Add 18% GST for India billing (section 6) and USD to INR conversion for budget figures.

### Gaps
- Cloud (Vertex / Gemini Enterprise Agent Platform) prices for 3.5 Flash-Lite, including any regional (non-global, e.g. asia-south1) uplift and Provisioned Throughput pricing, could not be verified: the official pricing page returned only its title to the fetch tool. Must be read manually in a browser before budgeting for a Mumbai-region deployment.
- Whether implicit caching (automatic cache discounts without an explicit cache) applies to 3.5 Flash-Lite on the Developer API was not confirmed (the Cloud page lists "implicit in-memory context caching" as supported).

## 3. Rate limits by tier, Batch API limits, raising tier/quota, and fit for a 350M-in / 65M-out deadline

### Takeaway
Google no longer publishes per-tier RPM/TPM/RPD numbers for 3.5 Flash-Lite in the docs (they are shown only in the AI Studio rate-limit console), but Batch limits are published: 10M enqueued tokens at Tier 1, 500M at Tier 2, 1B at Tier 3, with a 24-hour target turnaround. Tier 2 or higher is needed for a 350M-token deadline, and batch cannot serve a 6-hour deadline with any guarantee.

### Cited Findings
- Usage tiers and qualification — [Gemini API rate limits page](https://aistudio.google.com/docs/rate-limits):

| Tier | Qualification (prepay) | Qualification (postpay) | Billing tier cap |
|---|---|---|---|
| Free | Active project / free trial | same | n/a |
| Tier 1 | Billing set up, at least $5 prepay balance | Active linked billing account | $250 |
| Tier 2 | $100 total added (no wait) | $100 total paid + 3 days since first payment | $2,000 |
| Tier 3 | $1,000 total added (no wait) | $1,000 total paid + 30 days since first payment | $20,000 to $100,000+ |

- Spend-based rate limit on a rolling 10-minute window: Tier 1 $10; Tier 2 $200; Tier 3 $200. Exceeding it returns `429 RESOURCE_EXHAUSTED`. Cached tokens count at the discounted rate toward this spend limit but 1:1 toward TPM — [Gemini API rate limits page](https://aistudio.google.com/docs/rate-limits)
- Limits are per project (not per API key); measured in RPM, TPM (input) and RPD; RPD resets at midnight Pacific time; "specified limits are not guaranteed" — [Gemini API rate limits page](https://aistudio.google.com/docs/rate-limits)
- The page does not list RPM/TPM/RPD for 3.5 Flash-Lite, 3.6 Flash or 3.8 Flash; it directs users to the AI Studio rate-limit page (aistudio.google.com/rate-limit) for per-model active limits — [Gemini API rate limits page](https://aistudio.google.com/docs/rate-limits)
- Priority inference default limit is 0.3x the standard rate limit for each model and tier — [Gemini API rate limits page](https://aistudio.google.com/docs/rate-limits)
- Batch API limits: 100 concurrent batch requests; input file size limit 2 GB; file storage limit 20 GB — [Gemini API rate limits page](https://aistudio.google.com/docs/rate-limits)
- Batch enqueued tokens (max tokens across all active batch jobs for a model) — [Gemini API rate limits page](https://aistudio.google.com/docs/rate-limits):

| Model | Tier 1 | Tier 2 | Tier 3 |
|---|---|---|---|
| Gemini 3.5 Flash-Lite | 10,000,000 | 500,000,000 | 1,000,000,000 |
| Gemini 3.6 Flash | 3,000,000 | 400,000,000 | 1,000,000,000 |
| Gemini 3.8 Flash | 3,000,000 | 400,000,000 | 1,000,000,000 |

- Batch target turnaround (SLO) is 24 hours, "many jobs finish much sooner"; a job expires if pending or running more than 48 hours and expired jobs have no retrievable results; inline batch requests must total under 20 MB; input file up to 2 GB; job states PENDING, RUNNING, SUCCEEDED, FAILED, CANCELLED, EXPIRED — [Gemini Batch API docs](https://aistudio.google.com/docs/batch-api)
- Tier upgrade is automatic once criteria are met: Free to Tier 1 usually instant, later upgrades usually within about 10 minutes; card payments clear immediately, bank transfers can take days; upgrades can be denied in rare cases — [Gemini API rate limits page](https://aistudio.google.com/docs/rate-limits)
- Beyond Tier 3 (unlimited billing cap or custom limits): submit Google's paid-tier rate limit increase form; approval not guaranteed — [Gemini API rate limits page](https://aistudio.google.com/docs/rate-limits)
- Cloud (Vertex) platform: fixed quota is not supported for 3.5 Flash-Lite; consumption is Standard PayGo "with Usage Tiers", Flex PayGo, Priority PayGo, Provisioned Throughput, batch inference and a "Deferred tier" — [Cloud model page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/3-5-flash-lite)

### Inferences
- Required average throughput for 350M input tokens: about 243k input TPM over 24 h, about 486k TPM over 12 h, about 972k TPM over 6 h (plus 65M output: about 45k to 181k output TPM). Real peaks near a deadline will be several times the average.
- Tier 1 is not viable: the 10M batch enqueued-token limit is 35x too small, the $250 billing tier cap is below the $267.50 standard cost of one deadline, and the $10 per 10-minute spend limit allows at most $60/hour (a 6-hour standard run averages about $44.60/hour, leaving almost no headroom for peaks).
- Tier 2 (reachable with $100 prepaid, no waiting period) fits one deadline by batch: 350M enqueued tokens is under the 500M limit, and the $2,000 cap and $200 per 10-minute spend limit are ample. Two overlapping deadlines (700M) would exceed 500M enqueued and need staggering or Tier 3 (1B; $1,000 prepaid).
- Batch only promises a 24-hour target, so it suits a 24-hour grading window but not a hard 6-hour one; for 6 to 12 hours, use standard (synchronous) or Flex calls with a queue, retry/backoff on 429, and keep batch for non-urgent re-runs. A hybrid (synchronous for near-deadline results, batch overnight for the bulk) is the lowest-risk design.
- Whether one model can sustain about 1M input TPM synchronously depends on the Tier 2/3 TPM for 3.5 Flash-Lite, which must be read from the AI Studio rate-limit console for the actual project.
- A fallback model on a separate quota (e.g. `gemini-3.1-flash-lite`, which has its own per-model limits) would add resilience at similar price.

### Gaps
- Exact RPM / TPM / RPD for 3.5 Flash-Lite at each tier are not in the public docs page; only visible in the AI Studio console for a logged-in project. Not verified.
- Whether output tokens count toward the batch "enqueued tokens" limit, max requests per batch job, and batch result retention period are not stated on the pages fetched.
- Whether the "billing tier cap" is per month (the linked tier spend-cap section was not retrieved).
- Flex inference rate limits and latency expectations are not stated on the rate limits page.
- Cloud (Vertex) usage-tier throughput numbers and batch limits for this model were not retrieved.

## 4. Availability in India regions and data residency

### Takeaway
On Google Cloud, 3.5 Flash-Lite lists `asia-south1` (Mumbai) for ML processing, but only via Provisioned Throughput: standard pay-as-you-go is offered only on `global`, `us` and `eu` endpoints, and Google states regional processing outside US/EU requires Single Zone Provisioned Throughput. `asia-south2` (Delhi) is not listed. The Gemini Developer API (AI Studio) offers no region selection or residency guarantee.

### Cited Findings
- Cloud model page for `gemini-3.5-flash-lite`: ML processing locations `us`, `eu`, `asia-south1`; Provisioned Throughput on `global`, `us`, `eu`, `asia-south1`; Standard PayGo on `global`, `us`, `eu` only. `asia-south2` not listed — [Cloud model page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/3-5-flash-lite)
- Data residency page lists "India (asia-south1)" with ML-processing commitments for Gemini 3.5 Flash-Lite and Gemini 3.5 Flash (among others); asia-south2 is not mentioned — [Cloud data residency page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/data-residency)
- "Regional online ML processing outside the US and EU requires Single Zone Provisioned Throughput" for Gemini generative models — [Cloud data residency page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/data-residency)
- Data at rest stays in the customer-selected location "independent of the Gemini platform endpoint"; global endpoint requests may be processed in any Google Cloud location and "don't provide any data residency guarantees" — [Cloud data residency page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/data-residency)
- Locations page: "Endpoints don't guarantee data residency or in-region ML processing"; advises against the global endpoint if you have ML processing requirements; no India multi-region exists (only `us` and `eu` multi-regions) — [Cloud locations page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/locations)
- The Cloud model page lists data residency, CMEK, VPC-SC and Access Transparency as supported security controls for both batch inference and context caching — [Cloud model page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/3-5-flash-lite)
- Durable context cache stays in the selected location and follows data-residency requirements when a regional or multi-regional endpoint is used; via the global endpoint, cached data can be served from any region; in-memory cache is processed in the region serving the request — [Cloud data governance page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/data-governance)
- Batch predictions read from and write to the customer's own Cloud Storage or BigQuery, so inputs/outputs at rest follow the customer's bucket location and retention policy — [Cloud data governance page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/data-governance)
- Gemini Developer API paid terms: logged data "may be stored transiently or cached in any country in which Google or its agents maintain facilities" — [Gemini API terms](https://aistudio.google.com/docs/terms)

### Inferences
- A small pay-as-you-go deployment cannot get an in-India processing guarantee for this model: the only route to asia-south1 processing is Provisioned Throughput (a committed-capacity purchase), which is unlikely to be economical for a university workload of a few hundred dollars per deadline.
- Practical options: (a) Developer API or Cloud global endpoint with no residency guarantee (cheapest); (b) Cloud with data at rest (submissions, batch input/output buckets, caches) kept in asia-south1 while ML processing happens outside India; (c) Provisioned Throughput in asia-south1 for a true in-region guarantee.
- Whether batch inference itself can be run with asia-south1 processing without Provisioned Throughput is not established by the pages retrieved; "data residency" being listed as a supported control for batch suggests at-rest residency at minimum.

### Gaps
- The region availability matrix on the locations page did not render its per-model markers, so availability was taken from the model page and data residency page instead.
- No explicit statement found on whether batch inference ML processing can be pinned to asia-south1 for this model, or the price/minimum commitment of Single Zone Provisioned Throughput in asia-south1.
- No check was made against Indian legal requirements (e.g. DPDP Act rules on cross-border transfer); out of scope for this note.

## 5. Data-use terms: training, logging/retention, zero data retention

### Takeaway
Paid-tier data (Developer API with billing enabled, and Google Cloud) is not used to train or improve Google's models; free-tier data is used for product improvement and may be read by human reviewers. Paid Developer API prompts are still logged "for a limited period" for abuse detection (period not stated in the current terms); Cloud offers a documented zero-data-retention configuration.

### Cited Findings
- Unpaid services: Google uses submitted content and generated responses to improve its products and ML technologies; human reviewers may read, annotate and process inputs/outputs (disconnected from account, API key and project first); terms say "Do not submit sensitive, confidential, or personal information to the Unpaid Services" — [Gemini API terms](https://aistudio.google.com/docs/terms)
- Paid services: Google does not use prompts or responses to improve its products; processing is under the Data Processing Addendum for products where Google is a data processor — [Gemini API terms](https://aistudio.google.com/docs/terms)
- Paid services: prompts and responses are logged "for a limited period of time" solely to detect/prevent Prohibited Use Policy violations and meet legal/regulatory requirements; the current terms page does not state a number of days — [Gemini API terms](https://aistudio.google.com/docs/terms)
- "Paid" status applies when the API is used through a Cloud project with an active Cloud Billing account — [Gemini API terms](https://aistudio.google.com/docs/terms)
- Pricing page confirms per model: "used to improve our products" = Yes on free tier, No on paid tier, for 3.5 Flash-Lite, 3.6 Flash and 3.8 Flash — [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- Grounding with Google Search/Maps on the Developer API stores prompts, context and output for 30 days — [Gemini API terms](https://aistudio.google.com/docs/terms)
- Age terms: users must be 18 or older, and the services may not be used in an API client directed at, or likely to be accessed by, anyone under 18 — [Gemini API terms](https://aistudio.google.com/docs/terms)
- Google Cloud: Google will not use customer data to train or fine-tune any AI/ML models without prior permission or instruction (GA and pre-GA managed models) — [Cloud data governance page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/data-governance)
- Google Cloud: Google may log prompts for abuse detection for customers governed by the Google Cloud Terms of Service; no retention period is stated for Google models — [Cloud data governance page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/data-governance)
- Google Cloud caching: in-memory cache is on by default, project-scoped, never at rest, deleted within 24 hours; a durable cache (at rest, Google default encryption, no CMEK) is also on by default for supported models and deleted within 24 hours — [Cloud data governance page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/data-governance)
- Google Cloud zero data retention for Google models: disable caching at project level (`disableCache: true`, needs `roles/aiplatform.admin`), do not enable request-response logging or Live API session resumption, set `store = false` on the Interactions API, avoid Grounding with Google Search (logs kept up to 3 days) and Google Maps (30 days), avoid the Sandbox API; batch prediction should be avoided if zero storage of prompts/outputs is required, since data sits in the customer's own Cloud Storage/BigQuery — [Cloud data governance page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/data-governance)

### Inferences
- A student-facing platform must use the paid tier: free-tier terms permit training use and human review of submissions and explicitly warn against submitting personal information.
- The 18+ clause matters for a university: first-year students can be 17. Routing calls server-side does not obviously remove the "API client likely to be accessed by anyone under 18" restriction on the Developer API; the Google Cloud terms route may be the safer contractual basis and should be checked.
- Disabling caching for zero data retention forfeits cached-input discounts, so ZDR and lowest cost trade off against each other.

### Gaps
- The exact abuse-monitoring retention period for the paid Developer API (historically cited as 55 days) is not on the current terms page; the separate zero-data-retention/logging policy page for the Developer API was not fetched. Unverified.
- Whether a ZDR/abuse-logging opt-out exists for the Developer API (as opposed to Cloud) was not verified.
- Whether Google Cloud's abuse-monitoring logging for Google models can be waived (previously by an approved exception request) was not confirmed in the page text retrieved.

## 6. GST and INR billing in India

### Takeaway
Yes: Google Cloud services sold by Google Cloud India Private Limited to customers with an Indian billing address carry 18% GST regardless of GSTIN status, and Indian billing accounts are billed in INR. Gemini API paid usage is billed through Cloud Billing, so the same treatment applies.

### Cited Findings
- "Google Cloud services that are sold by Google Cloud India Private Limited" to customers with a billing address in India are subject to 18% India GST regardless of the customer's GSTIN status — [Cloud Billing: Taxes in your country](https://docs.cloud.google.com/billing/docs/resources/vat-overview)
- Customers contracted with Google Asia Pacific pay 0% India GST only with a valid GSTIN (required from 1 February 2025), otherwise 18% — [Cloud Billing: Taxes in your country](https://docs.cloud.google.com/billing/docs/resources/vat-overview)
- GSTIN is added via the Google payments profile tax settings (self-serve) or a form (invoiced customers); the page links separately to India TDS guidance without details — [Cloud Billing: Taxes in your country](https://docs.cloud.google.com/billing/docs/resources/vat-overview)
- Customers with a billing account address in India are billed in Indian rupees (INR) regardless of the cloud region used (search-result summary of Google's FAQ; page not fetched in full) — [India Account Migration FAQ](https://support.google.com/cloud/answer/7523059?hl=en)
- INR is the listed billing currency for India; RBI regulations may cause banks to decline automatic recurring card charges (search-result summary; page not fetched in full) — [Cloud Billing currencies](https://docs.cloud.google.com/billing/docs/resources/currency)
- Gemini API paid services are billed through Cloud Billing; payments, invoicing, taxes and currency conversion are governed by the Google Cloud Terms of Service — [Gemini API terms](https://aistudio.google.com/docs/terms)

### Inferences
- Budget = USD list price x USD/INR rate applied by Google x 1.18. Example: one Flash-Lite deadline at standard rates, $267.50 + 18% GST = $315.65 equivalent; at batch rates $133.75 + 18% = $157.83 equivalent.
- An institution registered for GST and making taxable supplies may claim input tax credit with a GSTIN on the invoice; an institution providing exempt educational services generally cannot, so the 18% is likely a real cost. This is a tax-advice point to confirm with the finance office.
- Because RBI rules can cause recurring card auto-debits to fail, prepaying credits (which also triggers tier upgrades with no waiting period, section 3) or invoiced billing is safer before a deadline.

### Gaps
- No official source found for any GST exemption or concession for educational institutions on Google Cloud; not mentioned on Google's tax page.
- The exchange rate Google uses for INR conversion of USD list prices was not found.
- Whether AI Studio prepay balances for Indian accounts are charged in INR with GST at top-up was not explicitly confirmed.

## 7. Deprecation schedule and model lifecycle policy

### Takeaway
No shutdown date is announced for `gemini-3.5-flash-lite` on the Developer API; Google Cloud lists its retirement as "21 July 2027 or later" (12 months after release, never earlier than listed). It is therefore safe to fix for the January to June 2027 semester, but the following semester needs a planned re-validation or migration.

### Cited Findings
- Developer API: `gemini-3.5-flash-lite` released 21 Jul 2026, shutdown "None announced"; it is the named replacement for `gemini-3.1-flash-lite` (shutdown 7 May 2027) and `gemini-2.5-flash` (shut down 1 Dec 2026, auto-routes to 3.5 Flash-Lite) — [Gemini API deprecations page](https://aistudio.google.com/docs/deprecations)
- Developer API policy: deprecations are announced in the release notes; listed dates are the earliest possible shutdown dates; exact dates are communicated with advance notice (no minimum notice period stated); after shutdown the endpoint is turned off, except that some models keep their endpoint and route to a replacement — [Gemini API deprecations page](https://aistudio.google.com/docs/deprecations)
- Auto-routing precedent: `gemini-3.5-flash` (released 19 May 2026) now routes to `gemini-3.6-flash`; `gemini-3.7-flash` (released 13 Aug 2026) routes to `gemini-3.8-flash`; `gemini-4-argon` (released 13 Oct 2026) routes to `gemini-4-carbon` on 15 Dec 2026, about two months after release — [Gemini API deprecations page](https://aistudio.google.com/docs/deprecations)
- Google Cloud lifecycle: models in the main GA tables are available for at least 12 months after release; "While retirement timelines may be extended, they won't be moved to an earlier date than what is listed"; shorter-term models stay active until a replacement ships, with at least 45 days to migrate once retirement is scheduled — [Cloud model versions page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/model-versions)
- Google Cloud dates: `gemini-3.5-flash-lite` released 21 Jul 2026, retirement 21 Jul 2027 or later; `gemini-3.8-flash` released 2 Sep 2026, retirement 2 Sep 2027 or later; `gemini-3.1-flash-lite` 7 May 2027 or later; `gemini-3.6-flash` is in the shorter-term table with retirement 28 Jan 2027 and replacement `gemini-4-hydrogen` — [Cloud model versions page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/model-versions)
- Conflict between sources: the Developer API deprecations page shows `gemini-3.6-flash` shutdown as "None announced", whereas the Cloud lifecycle page lists retirement on 28 Jan 2027 — [Gemini API deprecations page](https://aistudio.google.com/docs/deprecations); contradicted by [Cloud model versions page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/model-versions)

### Inferences
- 3.5 Flash-Lite is the more stable choice for per-semester pinning than the mid-tier Flash line: Flash versions 3.5, 3.6, 3.7 have each been superseded or re-routed within 2 to 6 months, while the Flash-Lite line carries a 12-month floor on Cloud.
- If a next-tier model is used for escalation, prefer `gemini-3.8-flash` (12-month GA table, to Sep 2027 or later) over `gemini-3.6-flash` (retiring 28 Jan 2027 on Cloud, mid-semester).
- The Google Cloud platform gives a firmer written lifecycle commitment (12 months, never earlier than listed) than the Developer API (earliest-possible dates, unspecified notice). For an assessment system that must behave consistently within a semester, this favours Cloud, or at least storing the model ID and a regression test set with each assessment run.
- Under auto-routing a model ID keeps working but may silently become a different model, which matters for grading consistency more than for uptime.

### Gaps
- No stated minimum notice period on the Developer API; no explicit statement on whether `gemini-3.5-flash-lite` on the Developer API is covered by a 12-month guarantee.
- The Cloud lifecycle page fetched did not address auto-updated aliases versus pinned version IDs, and no dated/pinned version string for 3.5 Flash-Lite was found on either platform.
