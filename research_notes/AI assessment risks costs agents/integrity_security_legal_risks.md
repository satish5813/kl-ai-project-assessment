# Integrity, security, legal and operational risks of an automated project-ingestion and AI-assessment platform (India, private deemed university, 5,000+ students/semester) — as of 9 December 2026

Reading notes for the report writer:
- Scope: non-model risks only. LLM grading accuracy is excluded.
- "Likelihood / severity / mitigation" ratings sit under **Inferences** in each section. They are my judgments from the cited evidence, not sourced facts.
- Several facts were retrieved through search-result summaries rather than by reading the primary page. Those are marked "(search summary)". Items I could not open in a primary source are marked "verify".
- Two primary PDFs (the PIB DPDP document and the Liang et al. paper) could not be text-extracted in this session. Figures from them come from secondary sources and are flagged.

## 1. AI-written text/code detectors: false positives, bias, vendor and university positions, code detectors

### Takeaway
No detector of AI-written text or code is reliable enough to serve as evidence of misconduct: vendor-claimed false-positive rates (about 1% per document, about 4% per sentence) are self-reported, independent work shows much higher error on non-native English writing (61% average in the best-known study), and detectors applied to code perform near chance or miss most LLM output. Vendors and most institutional policies say a score alone does not prove misconduct.

### Cited Findings
- Turnitin states a document-level false-positive rate under 1% only for documents with 20% or more AI writing, and a sentence-level false-positive rate of about 4%; 54% of wrongly flagged sentences sat next to genuinely AI-written sentences (search summary) — [Turnitin blog](https://turnitin.com/blog/understanding-false-positives-within-our-ai-writing-detection-capabilities.html); [Turnitin](https://www.turnitin.com/integrity-matters/integrity-matters-detail_14852)
- Liang et al. (Stanford, 2023): across seven GPT detectors the average false-positive rate on TOEFL essays by non-native English writers was 61.22%; the study did not test Turnitin (search summary; the paper PDF could not be text-extracted here) — [Liang et al., arXiv 2304.02819](https://arxiv.org/abs/2304.02819); [HEPI, Aug 2026](https://www.hepi.ac.uk/2026/08/27/ai-detectors-and-the-fairness-gap-read-the-evidence-before-you-trust-the-score/)
- The Liang et al. abstract states that detectors "consistently misclassify non-native English writing samples as AI-generated, whereas native writing samples are accurately identified", and that simple prompting both mitigates the bias and bypasses the detectors — [arXiv 2304.02819](https://arxiv.org/abs/2304.02819)
- Turnitin's rebuttal: its own study found the false-positive difference between L2 and L1 English writers small and not statistically significant for documents of at least 300 words (vendor claim, underlying data not verified) — [Turnitin](https://www.turnitin.ca/blog/new-research-turnitin-s-ai-detector-shows-no-statistically-significant-bias-against-english-language-learners)
- HEPI (August 2026) concludes there is no universal accuracy figure; the false-positive rate swings widely with tool, sample and settings — [HEPI](https://www.hepi.ac.uk/2026/08/27/ai-detectors-and-the-fairness-gap-read-the-evidence-before-you-trust-the-score/)
- Turnitin advises against using its detector to accuse students; The Register reported universities opting out of the feature in 2023 — [The Register](https://www.theregister.com/2023/09/23/turnitin_ai_detection/)
- Vanderbilt is cited by Bloomberg as one of several major universities that turned off Turnitin's AI detection over accuracy concerns — [Bloomberg reprint](https://www.cs.utexas.edu/~pstone/Courses/309fall24/preclass/readings/week13__Do_AI_Detectors_Work__Students_Face_False_Cheating_Accusations___Bloomberg.pdf)
- OpenAI withdrew its own AI-text classifier six months after release because of poor accuracy — [The Register](https://www.theregister.com/2023/09/23/turnitin_ai_detection/)
- Times Higher Education reports that most institutional guidelines say a detector score alone does not prove misconduct — [THE](https://www.timeshighereducation.com/news/inconsistent-ai-detection-should-prompt-assessment-rethink)
- RAID benchmark (as reported by a secondary source): when the false-positive rate is constrained below 1%, most detectors become ineffective at catching AI text — [secondary summary](https://dev.to/jamilxt/ai-detectors-are-failing-students-heres-what-universities-actually-know-dg3)
- Code: six text detectors applied as-is to code reached only AUC 0.40–0.50; fine-tuned variants reported 0.77–0.98 but with unclear train/test separation (search summary) — [arXiv 2405.15512](https://arxiv.org/pdf/2405.15512)
- Code: Suh et al. found existing AIGC text detectors perform poorly on AI-generated source code; their best trained model reached F1 82.55, and the GPTSniffer baseline did not generalise across languages, tasks or LLMs — [arXiv 2411.04299](https://arxiv.org/html/2411.04299v1)
- Code: Pan et al. found five AIGC detectors perform poorly at separating human from AI-written code — [arXiv 2401.03676](https://arxiv.org/html/2401.03676v1)
- Code: GPTZero's recall on LLM-generated code ranged from 15% to 64%; GPT-3.5 code was highly detectable (AUC-ROC 0.96) but newer models scored about 0.68–0.80 — [arXiv 2409.01382](https://arxiv.org/abs/2409.01382v2)
- A 2026 preprint titled "Code Detectors Have a Half-Life" argues LLM-code detectors become obsolete as models change (title only retrieved) — [arXiv 2610.01664](https://arxiv.org/pdf/2610.01664)
- Codility (assessment vendor) calls detecting AI authorship "the wrong place to start" and recommends layered controls — [Codility](https://www.codility.com/blog/detecting-ai-cheating-technical-assessment-integrity/)

### Inferences
- Risk R1, false accusation from an AI-text/code detector. Likelihood: high if any detector score feeds marks or misconduct cases. At a 1% document-level false-positive rate, 5,000 reports per semester would produce about 50 wrongly flagged students; at independent-study rates the number is far higher. Severity: high (wrongful penalty, litigation, reputational harm).
- Bias exposure is acute in this setting: nearly all students are non-native English writers, the population on which the 61% figure was measured.
- Standard mitigation: do not use detector scores as evidence or as a marks input. Use them at most as a private triage signal that triggers a human conversation. Rely instead on process evidence the platform already holds (commit history, proctored lab challenge, viva) to establish authorship.
- There is no reliable detector of AI-generated code as of late 2026; published detectors degrade with each new model generation.

### Gaps
- Exact Liang et al. sub-figures (number of TOEFL essays, share unanimously flagged, effect of vocabulary-enhancement prompt) were not retrievable; the PDF did not extract.
- The Binoculars paper's own false-positive claim and independent replications were not found in this session.
- No study was found measuring detector false positives specifically on Indian-English student writing.
- GPTZero's current published accuracy claims were not checked.

## 2. Source-code plagiarism tools (JPlag, Dolos, MOSS): detection, evasion, false positives, scaling, licences

### Takeaway
JPlag is the best fit for multi-file projects at this scale (GPL-3.0, base-code exclusion, comparison against prior batches), but token-based tools are materially weakened by LLM-based obfuscation and cannot flag AI-generated code as plagiarism. Dolos (MIT) is limited to single-file submissions per the JPlag authors' evaluations, and MOSS is non-commercial, externally hosted and capped at 100 submissions per user per day.

### Cited Findings
- JPlag is licensed GPL-3.0; languages listed include Java, C, C++, C#, Python, JavaScript (beta), TypeScript (beta), Go, Kotlin, R, Rust, Swift, Scala; Verilog, VHDL and MATLAB are not listed — [JPlag GitHub](https://github.com/jplag/JPlag)
- JPlag options: `--base-code` ("common framework used in all submissions"), `--old` ("root-directories with prior submissions to compare against"), `--min-tokens` ("a smaller value increases the sensitivity but might lead to more false-positives"), clustering (spectral default), `--match-merging` to counter obfuscation — [JPlag GitHub](https://github.com/jplag/JPlag)
- Sağlam et al. (2025) evaluated JPlag over about 4.1 million pairwise comparisons on six datasets (largest 626 programs) — [arXiv 2505.20158](https://arxiv.org/html/2505.20158v1)
- Baseline JPlag under attack: insertion-based obfuscation cut median plagiarism-pair similarity to 5.29%–19.59%; refactoring-based to 13.90%–35.02%; GPT-4 obfuscation (15 prompts) left medians of 19.74%–66.67%, and the authors call LLM obfuscation less reliable than algorithmic methods — [arXiv 2505.20158](https://arxiv.org/html/2505.20158v1)
- Defences: token sequence normalisation raised the median separation to as much as 99.65 points against insertion attacks but had no meaningful effect on refactoring or GPT-4 obfuscation; subsequence match merging gave 10.32–77.84 points against GPT-4 obfuscation; on two homework datasets the combined defences showed small or non-significant effect (p = 0.11 on one) — [arXiv 2505.20158](https://arxiv.org/html/2505.20158v1)
- The defences did not produce a practically significant change in false-positive rates on original pairs — [arXiv 2505.20158](https://arxiv.org/html/2505.20158v1)
- Fully AI-generated programs resemble each other: median similarity among GPT-4-generated pairs was 20.10%–33.13% versus 0.00%–6.06% among human pairs — [arXiv 2505.20158](https://arxiv.org/html/2505.20158v1)
- Threshold-targeted automated obfuscation (MOSSad, 25% target) took a median 24–48 minutes per program at baseline and 110–190 minutes with both defences, and inflated program size by 87%–331% (max 1193%) — [arXiv 2505.20158](https://arxiv.org/html/2505.20158v1)
- A follow-up (Nocte, 2025) reports strong resilience against refactoring-based obfuscation but "no significant impact" against AI-based obfuscation (search summary) — [arXiv 2510.25057](https://arxiv.org/pdf/2510.25057)
- Mainstream plagiarism detectors cannot identify AI-generated code as plagiarism, because they look for matches with known sources (search summary) — [arXiv 2505.08244](https://arxiv.org/pdf/2505.08244)
- Dolos is MIT-licensed; its documentation recommends the local CLI rather than the web app for collections over 1,000 files or for automated pipelines (search summary) — [Dolos GitHub](https://github.com/dodona-edu/dolos); [Dolos paper, arXiv 2402.10853](https://arxiv.org/html/2402.10853v2)
- The 2025 JPlag evaluation excluded Dolos because it lacks support for multi-file programs (search summary) — [arXiv 2505.20158](https://arxiv.org/pdf/2505.20158)
- MOSS is for non-commercial use, and a limit of 100 submissions per user per day is enforced (search summary) — [Stanford MOSS](https://theory.stanford.edu/~aiken/moss)
- The Mossad paper demonstrated automated defeat of MOSS-style detection — [arXiv 2010.01700](https://arxiv.org/pdf/2010.01700)

### Inferences
- Scaling arithmetic: 2,500 projects give 2,500 × 2,499 / 2 = 3,123,750 pairs, below the 4.1 million pairs the JPlag authors ran in a research study, so a single-batch run is feasible on one large server. Adding 7,500 archived projects as new-versus-old adds 18.75 million pairs; this should be partitioned by problem statement or course, because cross-topic comparisons are mostly noise.
- Risk R2, undetected collusion via LLM paraphrase. Likelihood: high; a single prompt can drop similarity below common thresholds. Severity: medium, since the viva and lab challenge test authorship independently. Mitigation: enable match merging, review clusters rather than a fixed threshold, and treat similarity as a lead for a viva question, not a verdict.
- Risk R3, false positives from shared scaffolding (framework boilerplate, generated files, starter templates, vendored libraries, common AI-assistant output). Likelihood: high in framework-heavy web/ML projects. Mitigation: supply base code, exclude lock files, build output, `node_modules`, migrations and notebooks' output cells; require human review of every flagged pair.
- AI-generated solutions to the same brief will look mutually similar (20–33% median), so similarity between two students who both used an assistant is not proof of collusion.
- Coverage gap: JPlag lists no Verilog/VHDL or MATLAB module, so ECE/VLSI and much mechanical/civil work needs a different approach (text mode or a language-agnostic tool), with weaker detection.
- Licence: GPL-3.0 is unproblematic for running JPlag internally as a separate process; obligations arise if a modified JPlag is distributed. MOSS is unsuitable as a core dependency (external service, non-commercial terms, daily cap, student code leaves campus).

### Gaps
- No published runtime or memory benchmark was found for JPlag or Dolos at 2,500+ multi-file projects; a load test is needed.
- Whether JPlag's `--old` mode skips old-versus-old comparisons was not confirmed from documentation.
- Dolos's current multi-file capability was not verified against its own latest documentation; the limitation is reported by the JPlag authors.
- Default `--min-tokens` values per language were not retrieved.

## 3. Running untrusted student code: gVisor, microVMs, and other required controls

### Takeaway
gVisor meaningfully reduces host-kernel attack surface but is not a complete boundary: it does not address hardware side channels or resource exhaustion, has had its own vulnerabilities, costs performance on I/O- and syscall-heavy workloads, and supports GPUs only for CUDA through a driver proxy that does not mitigate all NVIDIA driver bugs. Network denial, cgroup limits and a curated dependency mirror are required alongside any sandbox.

### Cited Findings
- gVisor's Sentry intercepts application system calls so applications do not interact directly with the host system API; no system call is passed through to the host — [gVisor security model](https://gvisor.dev/docs/architecture_guide/security/)
- "gVisor does not provide protection against hardware side channels"; defence against resource exhaustion and denial of service relies on host cgroups; network policy must be applied at the container level; "a sandbox is not a substitute for a secure architecture" — [gVisor security model](https://gvisor.dev/docs/architecture_guide/security/)
- The Sentry cannot open host files or create host sockets unless host networking or directfs is enabled; filesystem access goes through a separate Gofer process — [gVisor security model](https://gvisor.dev/docs/architecture_guide/security/)
- gVisor's stated policy: a Sentry exploit is a notable bug but by design insufficient alone to escape to the host (search summary) — [gVisor security page](https://gvisor.dev/security/)
- Known gVisor flaws: CVE-2025-2713, local privilege escalation in runsc from incorrect file-permission handling; a 2018 Project Zero bug allowed overwriting files on the host filesystem (search summary) — [Tenable CVE-2025-2713](https://tenable.com/cve/CVE-2025-2713); [The Register](https://www.theregister.com/2018/10/31/google_project_zeroes_in_on_google_project/)
- A 2026 entry, CVE-2026-95702, is described by one database as a use-after-free in gVisor's VFS layer allowing code execution in the host Sentry process, fixed in release 20260831.0, but another database labels the same CVE as a Podman issue; unresolved conflict, verify before citing — [SentinelOne](https://www.sentinelone.com/vulnerability-database/cve-2026-95702/); contradicted by [Wiz](https://www.wiz.io/vulnerability-database/cve/cve-2026-95702)
- GPU: gVisor's nvproxy supports selected GPU models and must track each supported driver version's ABI; unimplemented ioctls can break workloads; on the KVM platform `cudaMallocManaged()` is flaky — [gVisor GPU guide](https://gvisor.dev/docs/user_guide/gpu)
- GKE Sandbox: gVisor does not mitigate all NVIDIA driver vulnerabilities; only CUDA workloads are supported; GPU time-sharing between sandboxed pods is advised against because the GPU is not fully isolated — [GKE Sandbox docs](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/sandbox-pods)
- GKE reports a fixed per-pod overhead of 250 mCPU and 130 MiB and notes gVisor is less suited to workloads making many small system calls (search summary) — [GKE Sandbox docs](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/sandbox-pods)
- Vendor comparison: gVisor can be 10–30% slower on I/O-heavy workloads while Kata and Firecracker are near native for CPU and I/O; the figure is not traced to a benchmark — [Northflank](https://northflank.com/blog/kata-containers-vs-firecracker-vs-gvisor)
- Academic comparison: neither gVisor nor Firecracker is best for all workloads; Firecracker has high network latency, gVisor is slower for memory management and network streaming — [MIT course reading](https://css.csail.mit.edu/6.566/2023/readings/containers-vm.pdf); [VEE 2020](https://pages.cs.wisc.edu:443/~swift/papers/vee20-isolation.pdf)
- Modal (a gVisor maintainer and large user) says I/O performance has long been a gVisor weak point — [Modal](https://modal.com/blog/modal-gvisor-maintainer)
- Supply chain: a 2026 preprint found frontier LLMs hallucinate package names at 4.62%–6.10%, with 53 such names (41 PyPI, 12 npm) still unregistered in April 2026 — [arXiv 2605.17062](https://arxiv.org/pdf/2605.17062); [Socket](https://socket.dev/blog/slopsquatting-targets-across-frontier-llms)
- The 2025 USENIX Security study found 19.7% of LLM-suggested packages did not exist across 576,000 samples; 43% of hallucinated names recurred in all 10 repeated queries (search summary) — [InfoWorld](https://www.infoworld.com/article/4200884)
- An empty placeholder package registered under a hallucinated name drew over 30,000 downloads in three months (search summary) — [Trend Micro](https://www.trendmicro.com/vinfo/ru/security/news/cybercrime-and-digital-threats/slopsquatting-when-ai-agents-hallucinate-malicious-packages)

### Inferences
- Risk R4, sandbox escape or host compromise. Likelihood: low per semester, but 5,000 students include capable and motivated attackers and the code is run by design. Severity: critical (marks database, other students' code, credentials). Mitigation: defence in depth — gVisor or microVM, non-root, read-only root filesystem, seccomp, no host mounts, dedicated runner hosts in a separate network segment with no path to the marks database, single-use sandboxes, prompt patching of runsc.
- Risk R5, resource abuse (fork bombs, crypto-mining, disk fill, infinite loops). Likelihood: high, mostly accidental. Severity: medium (queue stall at deadline). Mitigation: cgroup CPU/memory/PID/disk quotas and wall-clock timeouts, since gVisor explicitly delegates this to the host.
- Risk R6, data exfiltration or attack traffic from student code. Mitigation: default-deny egress at run time; dependencies fetched in a separate build phase through an internal mirror.
- Risk R7, malicious or hallucinated dependencies. Likelihood: medium-high, since students install whatever an assistant suggests and install scripts execute at build time. Mitigation: pull-through proxy with allow-list or quarantine for new packages, lock-file requirement, run the build phase inside the sandbox too, and never expose platform secrets to the build.
- Compatibility: GPU projects (AI&DS) are the weak point for gVisor — CUDA only, pinned drivers, no safe GPU sharing. A separate pool of dedicated-GPU microVMs or whole-node isolation is the usual answer. GUI simulators and hardware tools (ECE/VLSI, mechanical, civil) often need proprietary licensed software and unusual syscalls and are poor candidates for automated execution.
- microVMs (Firecracker, Kata) give a hardware-virtualisation boundary and near-native CPU/I/O, but need KVM-capable (bare-metal or nested-virtualisation) hosts and more operational effort.

### Gaps
- No rigorous, recent head-to-head benchmark of gVisor versus Firecracker versus Kata was found; overhead figures are vendor claims.
- The CVE-2026-95702 attribution is unresolved between two vulnerability databases.
- No published incident of a student escaping a university autograder sandbox was searched for or found.
- Firecracker and Kata primary documentation (GPU passthrough support, jailer model) was not read in this session.

## 4. DPDP Act 2023 and DPDP Rules 2025: status, obligations, cross-border transfer, children, breach, penalties; UGC/AICTE

### Takeaway
The DPDP Rules were notified on 13 November 2025 with phased commencement; as of the latest sources (October–November 2026) the substantive duties (notice, consent, security, breach, children, rights, transfers) begin about 13 May 2027, and a January 2026 MeitY proposal to shorten this to 12 months had not been notified. The university is a data fiduciary, must treat under-18 students as children, and may send data to a foreign model provider unless the Government restricts the destination; neither UGC nor AICTE has issued binding AI-in-assessment rules.

### Cited Findings
- The Rules were notified on 13 November 2025 (one source says 14 November); Rules 1, 2 and 17–21 (Board machinery) applied on publication; Rule 4 (consent managers) applies from 13 November 2026; Rules 3, 5–16, 22 and 23 apply eighteen months after publication, about 13 May 2027 — [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/); [Hogan Lovells](https://www.hoganlovells.com/en/publications/indias-digital-personal-data-protection-act-2023-brought-into-force-); [MirvoLegal, as at Sept 2026](https://www.mirvolegal.com/insights/dpdp-rules-2025-compliance-timeline/)
- In January 2026 MeitY proposed cutting the 18-month window to 12 months (mainly for Significant Data Fiduciaries), bringing Rules 15 and 23 into effect immediately and Rule 8(3) within three months; feedback closed 4 February 2026; no amending notification had been found by late October 2026 (search summary) — [Business Standard](https://www.business-standard.com/technology/tech-news/meity-may-cut-compliance-timeline-for-key-dpdp-rules-to-12-months-126012201293_1.html); [Legal500 / S.S. Rana](https://www.legal500.com/intelligence/india/privacy/meity-plans-to-cut-short-dpdp-compliance-timeline-and-notify-cross-border-restrictions-for-sdfs); [dpdprules.org](https://dpdprules.org/blog/dpdp-18-months-to-12-months-proposal)
- Sources conflict on whether the Act's penalty provisions became operative on 13 November 2026 (search summary) — [protectcomply](https://protectcomply.com/blog/dpdp-rules-2025-timeline/); contradicted by [auditdpdp](https://www.auditdpdp.com/blog/dpdp-rules-2025-timeline/)
- Rule 3 notice: clear, standalone, plain language; must describe the personal data, the purpose, and how to withdraw consent, raise a grievance and exercise rights — [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/)
- Rule 6 security safeguards: encryption, tokenisation, access controls, logging and audits, backup and recovery; the duty extends to data processors — [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/)
- Rule 7 breach: affected data principals must be told without delay (nature, timing, impact, mitigation, contact); the Board must be told without delay with a detailed report described by one source as due within 72 hours (the 72-hour figure is from one secondary source; verify in the Gazette) — [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/); [iPleaders, verified May 2026](https://blog.ipleaders.in/dpdp-rules-2025-operational-compliance-guide/)
- Rule 8 retention: erase when the purpose is served unless law requires retention; notify the individual at least 48 hours before erasure; processing logs kept at least one year — [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/)
- Rule 10 children: verifiable consent of a parent or guardian, with the parent's identity and age verified, including via DigiLocker-type tokens — [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/)
- Rule 12 / Fourth Schedule Part A: educational institutions get limited relief from the verifiable-consent and anti-tracking provisions (Act s.9(1), 9(3)), restricted to tracking and behavioural monitoring for educational activities or the safety of enrolled children (secondary commentary; exact conditions not retrieved) — [DSCI](https://www.dsci.in/article/content/indias-framework-processing-childrens-data-and-disability-related-information); [S.S. Rana](https://ssrana.in/articles/schools-coaching-centres-platforms-processing-childrens-data-are-you-compliant/); [Fourth Schedule text](https://www.dpdpa.com/schedule/schedule4.html)
- Rule 13 Significant Data Fiduciaries: annual data protection impact assessment, independent audit, verification that algorithmic software does not pose risk to data principals' rights, and possible bar on transferring specified data and logs outside India — [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/)
- Rule 14: fiduciaries must publish how to exercise access, correction, erasure and grievance rights; grievances resolved within a "reasonable period" per this source — [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/)
- Rule 15 cross-border: transfer is permitted subject to conditions the Central Government may specify, which can vary by country, entity or public authority; the Government may separately restrict specific jurisdictions — [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/); [Mondaq](https://www.mondaq.com/india/data-protection/1708164/digital-personal-data-protection-rules-2025-notified)
- Penalties: up to Rs 250 crore for failing to maintain reasonable security safeguards; up to Rs 200 crore for failing to notify a breach (search summary) — [EY India](https://www.ey.com/en_in/insights/cybersecurity/transforming-data-privacy-digital-personal-data-protection-rules-2025)
- Rule 16 provides an exemption for research, archiving and statistical purposes (search summary) — [Legal500](https://www.legal500.com/intelligence/india/privacy/a-closer-look-at-the-dpdp-rules-2025)
- UGC/AICTE: a June 2026 scoping review found no evidence that UGC or AICTE had issued AI-specific classroom guidance; a November 2026 explainer found no UGC regulation, AICTE circular or Ministry notification governing student use of generative AI (search summary) — [Research Square scoping review](https://www.researchsquare.com/article/rs-10639862/v1); [explainer](https://proofai.in/blog/ai-rules-indian-universities)
- A commercial blog claims AICTE guidelines require AI-detection tools and classify unacknowledged AI content as plagiarism; this is not corroborated by the two sources above and should be treated as unverified — [Avloryn](https://avloryn.com/blog/how-indian-universities-handle-ai); contradicted by [Research Square](https://www.researchsquare.com/article/rs-10639862/v1)
- UGC is reported to be finalising guidelines on generative AI in research; no official notification was found — [news summary](https://superkalam.com/current-affairs/articles/draft-rules-on-generative-ai-in-research-curbing-academic-fraud-in-higher)

### Inferences
- Risk R8, non-compliance with DPDP when substantive duties commence. Likelihood: high without a programme, because the platform processes names, roll numbers, code, video and voice. Severity: high (penalty ceiling Rs 250 crore, plus Board proceedings). Build to full compliance now; the remaining window is about five months and could shorten.
- The university is the data fiduciary; the external model provider, Git host and cloud are data processors. The fiduciary remains answerable for processors, so contracts need security, deletion, sub-processor and breach-reporting clauses, and a no-training/limited-retention commitment from the model provider.
- Cross-border: no blanket localisation applies to an ordinary fiduciary today, but the Government can restrict destinations, and SDF-specific localisation was under active consideration in 2026. Mitigation: pseudonymise before any model call (strip names, roll numbers, emails, Git identities, faces), prefer an India region where offered, and keep the provider swappable.
- Children: first-year students are commonly 17. Recorded video vivas and proctoring are monitoring of a child; the educational-institution relief is narrow and purpose-bound, so collect verifiable parental consent at admission for under-18s or exclude them from recorded and biometric components until they turn 18.
- Consent as the basis for assessment is fragile because a student cannot freely refuse; counsel should confirm the basis for each purpose and the notice must itemise AI processing, recording and the foreign provider.
- Retention: define periods per artefact (code, logs, video, AI outputs), keep processing logs at least one year, and erase recordings once the appeal window closes unless regulation requires longer.
- The DPDP Act has no general right against solely automated decisions comparable to GDPR Article 22; the human-approval requirement therefore rests on academic governance, not on DPDP. This is my reading and was not confirmed in a retrieved source.
- Whether a university of this size would be notified as a Significant Data Fiduciary is unknown; if so, DPIA, annual audit and algorithmic due diligence apply directly to the grading system.

### Gaps
- The official Gazette text could not be read (PDF not extractable): the 72-hour breach figure, the grievance-response ceiling (often cited as 90 days), the Fourth Schedule's exact wording, and the full penalty schedule (other tiers) need verification at source.
- Whether the January 2026 shortening proposal was notified between late October and 9 December 2026 is unconfirmed; check the e-Gazette.
- No Data Protection Board orders or enforcement actions against educational institutions were found.
- No official UGC or AICTE notification on AI in assessment or automated grading was located; absence is based on secondary surveys, not a check of the regulators' own sites.
- Act sections on legitimate uses (s.7), cross-border transfer (s.16) and exemptions (s.17) were not retrieved in primary text.
- UGC deemed-university regulations on examination records and grievance redressal were not researched.

## 5. Proctored lab challenge and recorded AI viva: privacy, fairness, cheating routes, accessibility and language bias

### Takeaway
Automated proctoring has measured skin-tone bias and cannot stop the dominant 2026 cheating route (invisible AI overlay assistants) from inside a browser, so a campus lab with controlled machines and human invigilation is the effective control. AI-led oral vivas raise stress and carry speech-recognition accent risk for Indian-English and code-mixed speech.

### Cited Findings
- Yoder-Himes et al. (2022), about 357 students on a widely used automated proctoring product: students with darker skin tones and Black students were significantly more likely to be flagged for instructor review; women with darker skin tones were flagged most — [Frontiers in Education](https://doi.org/10.3389/feduc.2022.881449)
- Undetected faces are typically reported to instructors as suspicious events needing manual review — [Frontiers in Education](https://doi.org/10.3389/feduc.2022.881449)
- Burgess et al. evaluated the face classifier in a leading exam-proctoring suite for skin-tone effects (preprint, results not verified here) — [arXiv 2205.03009](https://arxiv.org/abs/2205.03009)
- TestDome's 2026 guide says the most common cheating method is an invisible overlay assistant that reads the screen and is hidden from screen sharing; detection from inside the browser "does not work"; only a hard lockdown that prevents the app launching addresses it (vendor source) — [TestDome](https://www.testdome.com/guide/ai-cheating-coding-assessment)
- CodeSignal lists five fraud categories: unauthorised AI use, stealth overlay apps, impersonation, answer sharing, and outsourcing to a third party — [CodeSignal](https://codesignal.com/cheating-and-fraud/)
- CodeSignal reports cheating and fraud attempt rates on proctored assessments rose from 16% in 2024 to 35% in 2025, and unproctored assessments showed score increases more than four times larger (vendor self-report, hiring context) — [CodeSignal press release](https://codesignal.com/newsroom/press-releases/codesignal-detection-systems-identify-and-stop-record-high-cheating-attempts-as-assessment-fraud-more-than-doubled-in-2025/)
- Codility: copy-paste events or tab switches are concerning but in isolation do not give the full picture — [Codility](https://www.codility.com/blog/detecting-ai-cheating-technical-assessment-integrity/)
- Voice-AI oral exam study (2025): 70% of students agreed it tested genuine understanding, 83% found it more stressful than a written exam — [arXiv 2603.18221](https://arxiv.org/pdf/2603.18221)
- Brunel's AIvaluate conversational viva agent reported reduced student anxiety and improved perceived fairness (single-institution study) — [Brunel repository](https://bura.brunel.ac.uk/handle/2438/32953?mode=full)
- Speech recognition: a study of thousands of NPTEL lecture videos found word-error-rate disparities by speaker gender, native region, age and speech rate for YouTube captions and Whisper — [ICWSM 2024](https://ojs.aaai.org/index.php/ICWSM/article/view/31390)
- The Edinburgh accents corpus found performance drops on Indian, Jamaican and Nigerian English across all models tested — [EdAcc, arXiv 2303.18110](https://arxiv.org/pdf/2303.18110)
- A December 2025 audit found some systems competitive on Indian English but failing on code-mixed or vernacular speech — [arXiv 2512.10967](https://arxiv.org/html/2512.10967v1)

### Inferences
- Risk R9, proctoring false flags and bias. Likelihood: medium-high with face-detection-based flagging in variable lab lighting. Severity: medium-high if flags affect marks. Mitigation: flags are review prompts only; no automated penalty; track flag rates by group.
- Risk R10, cheating in the browser workspace. Routes named by vendors: overlay assistants, a second device, impersonation, answer sharing, outsourcing. Remote, bring-your-own-device proctoring cannot close these. Mitigation: run the challenge on locked-down campus machines with restricted egress, human invigilators, ID check, randomised task variants and short time windows.
- Risk R11, viva unfairness. A voice viva scored from a transcript inherits recognition errors that vary by region, gender, speech rate and code-mixing. Mitigation: offer a text viva as an equal alternative, show students the transcript to correct, keep the recording for appeal, give a human-viva option, and provide accommodations for speech, hearing and anxiety-related disabilities.
- Recorded video and voice are the most sensitive personal data in the system; they drive the children's-data, retention and breach exposure in section 4. Collect the minimum (audio or text may suffice), restrict access, and set a short retention period.

### Gaps
- No study was found measuring AI-viva scoring disparity for Indian-English speakers specifically; the risk is inferred from speech-recognition literature.
- Prevalence figures for cheating are from hiring-assessment vendors, not university labs.
- Indian disability-law obligations (Rights of Persons with Disabilities Act accommodations in examinations) were not researched.
- Specific bypass techniques for lockdown browsers were deliberately not researched in detail.

## 6. Operational risks at deadline peaks: Git host limits, queues, uplink, single model provider, cost

### Takeaway
Snapshotting 1,250 repositories at one cutoff fits within documented Git-host limits if done with an authenticated app, bounded concurrency and backoff, but secondary limits and provider outages are real: one 90-day review in 2026 recorded 3 major and 23 partial outages for one leading model API. The mitigations are staggered and idempotent ingestion, a durable queue, and a second model provider.

### Cited Findings
- GitHub REST: 60 requests/hour unauthenticated; 5,000/hour for a user token or GitHub App installation (scaling to a 12,500 cap); 15,000/hour for installations on Enterprise Cloud organisations — [GitHub Docs](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
- GitHub secondary limits: at most 100 concurrent requests (shared across REST and GraphQL), 900 points per minute for REST (GET = 1 point, writes = 5), 2,000 points per minute for GraphQL; these can change without notice and return 403 or 429 — [GitHub Docs](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
- GitHub support has stated that Git operations (clone, fetch) do not consume REST API quota (forum-quoted support statement, not published policy) — [GitHub community discussion](https://github.com/orgs/community/discussions/44515)
- GitHub tightened limits for unauthenticated requests, including HTTPS clones, in May 2025 — [GitHub changelog](https://github.blog/changelog/2025-05-08-updated-rate-limits-for-unauthenticated-requests/)
- GitLab: Git operations are limited by default to 600 per minute per user, project and Git command, and 6,000 per minute across all repositories; clone, pull and upload-pack share a limit; excess returns 429 with Retry-After (search summary; figures vary across doc versions) — [GitLab Git rate limits](https://docs.gitlab.com/rate_limits/git/); [GitLab.com rate limits](https://docs.gitlab.com/user/gitlab_com/rate_limits/)
- A 90-day review (14 July–11 October 2026) found the Claude API marked major outage 3 times and partial outage 23 times, including a 2.5-hour major outage on 29 July; status-page uptime was 99.54% for the Claude API and 99.95% for OpenAI's API group; Gemini listed 2 API incidents (third-party tracker; incident counts reflect posting policy as well as reliability) — [Notebookcheck](https://www.notebookcheck.net/ChatGPT-and-Claude-downtime-8-and-13-hours-in-the-past-90-days.1388355.0.html); [DevToolLab](https://devtoollab.com/blog/llm-api-outages)
- OpenAI suffered a combined ChatGPT, Codex and API outage in July 2026 — [The Next Web](https://thenextweb.com/news/openai-outage-chatgpt-codex-api-july-2026)
- Model deprecation: OpenAI announced on 11 June 2026 that older GPT-5 and o3 snapshots would be removed from the API on 11 December 2026, about six months' notice; other platforms give as little as 14–90 days — [OpenAI deprecations](https://developers.openai.com/api/docs/deprecations.md); [Databricks](https://docs.databricks.com/aws/en/machine-learning/retired-models-policy); [DigitalOcean](https://docs.digitalocean.com/products/inference/details/model-support-policy/)

### Inferences
- Snapshot arithmetic: 1,250 repositories × roughly 3 REST calls each (metadata, head commit, archive or tree) is about 3,750 requests, inside one hour's 5,000 primary quota but above the 900-points-per-minute secondary limit if fired at once. A worker pool of 10–20 with backoff completes in minutes. Risk R12 likelihood: medium if naive; low with throttling. Severity: high at a hard deadline.
- Stronger design: do not depend on the host at the cutoff. Record the commit SHA at cutoff via webhook or have students register a signed tag, then fetch lazily; the SHA proves timing even if the clone happens later. Mirror repositories continuously during the semester.
- Risk R13, queue or worker failure. Mitigation: durable queue, idempotent jobs keyed on (repository, commit SHA), retries with dead-letter queue, per-stage checkpoints, and a published results date with buffer rather than instant marks.
- Risk R14, campus uplink saturation or outage at deadline. No measured data was found; mitigation is to host ingestion and workers in the cloud so only student pushes cross the campus link, and to state a documented extension policy for verified campus-wide outages.
- Risk R15, single model provider. At 99.5% uptime the expected downtime is about 3.6 hours a month, and outages cluster. Assessment is batch work, so the mitigation is retry within the published window, a provider-abstraction layer with a second qualified provider, batch-tier pricing, and per-run token budgets with hard caps.
- Risk R16, model deprecation or silent behaviour change mid-semester. A six-month notice is shorter than an academic year. Mitigation: pin dated model snapshots, record model and prompt versions with every mark, and re-run a fixed calibration set before any model change; never change model within a single assessment cycle.
- Risk R17, cost overrun. Drivers: large repositories sent whole, retries, re-grades after appeals, long viva transcripts. Mitigation: per-project token ceilings, file filtering, caching, and budget alerts. Cost figures are being researched separately.

### Gaps
- GitHub publishes no numeric limit for authenticated Git clone throughput; the claim that clones are outside REST quota rests on a forum-quoted support statement.
- Whether the client uses GitHub, GitLab.com, or a self-hosted instance is unknown; self-hosted GitLab limits are administrator-set.
- Anthropic's and Google's first-party model deprecation notice periods and current rate-limit tiers were not retrieved.
- No data on Indian campus uplink reliability or on university autograder deadline failures was found.
- Model-provider data-retention terms and India data-residency options were not retrieved.

## 7. Academic-governance risks: automation bias, appeals, audit

### Takeaway
Experimental evidence shows human reviewers defer to algorithmic suggestions, including in grading: in a 1,300-teacher experiment, teachers left overly harsh AI-labelled grades largely uncorrected. A nominal "faculty approves every mark" step therefore does not by itself make marks human-determined; it needs measured override rates, blind sampling and a real appeal route.

### Cited Findings
- PNAS Nexus experiment with over 1,300 Greek teachers reviewing a deliberately wrong score labelled as AI or human: teachers tended to accept the stricter AI-labelled grade and leave it largely uncorrected; overly lenient errors were corrected about equally under both labels; deference was linked to perceived technical competence of the algorithm (a critique notes inconsistencies between prose and table figures; check the original) — [PsyPost summary](https://www.psypost.org/teachers-say-they-distrust-ai-but-still-accept-its-harsh-grading-mistakes-study-finds/); [The Educator](https://www.theeducatoronline.com/k12/news/aigenerated-grades-less-likely-to-be-challenged-by-teachers/289130)
- CoGrader study of instructors grading project reports with LLM support: with reference metrics available, instructors adjusted or overrode an average of 64.09% of AI-generated scores and comments (small study, one system) — [arXiv 2507.20655](https://arxiv.org/pdf/2507.20655)
- "Bias in the Loop" (2025): reviewers sceptical of AI detected errors more reliably; those favourable to automation showed dangerous over-reliance; requiring corrections for flagged AI errors reduced engagement; financial incentives had no consistent effect — [arXiv 2509.08514](https://arxiv.org/abs/2509.08514v1)
- A 2025 review in AI & Society reports that increased verification effort reduces complacency toward AI mis-recommendations, and that over-reliance may be more common among inexperienced or less confident people; a cited 2021 study found explanations raised acceptance of AI recommendations whether right or wrong — [AI & Society](https://link.springer.com/article/10.1007/s00146-025-02422-7)
- A Monash study reported people were more likely to trust AI than humans even when it was wrong (title-level finding) — [Monash](https://www.monash.edu/news/articles/study-finds-people-more-likely-to-trust-ai-than-humans,-even-when-its-wrong)

### Inferences
- Risk R18, rubber-stamping. Likelihood: high under workload (about 1,250 teams per cycle reviewed by a limited faculty pool near results deadlines). Severity: high for legitimacy, since marks would be AI-determined in practice while described as faculty-determined. The direction of the measured bias (harsh errors survive) harms students.
- Standard mitigations: record time-on-review and override rate per approver and flag near-zero values; have a sample graded blind by faculty before the AI suggestion is revealed and track agreement; seed known-wrong suggestions as attention checks; require a written reason for approval on borderline and fail-boundary cases; mandatory full human grading for fails, distinctions and misconduct flags; rotate reviewers.
- The spread between studies (large deference in the teacher experiment, 64% edits in CoGrader) suggests interface design and reviewer expertise decide the outcome; the platform should measure its own rate rather than assume one.
- Risk R19, weak appeal and audit trail. Mitigation: every mark stores the commit SHA, rubric version, model and prompt version, AI rationale, approver identity, edits and timestamps; students see criterion-level feedback and can appeal to a human who did not approve the original mark; appeal outcomes are tracked by group for bias monitoring; the examination committee or academic council formally adopts the policy.
- No Indian regulator currently mandates or prohibits AI-assisted grading (section 4), so the institution's own ordinances and published policy are the governing instrument, and the place where a challenge would be tested.

### Gaps
- No study was found measuring approval behaviour of university faculty on AI-suggested marks for engineering projects specifically.
- The PNAS Nexus paper's exact effect sizes were not retrieved from the primary source, and a critique reports internal inconsistencies.
- No Indian court decision or regulator finding on AI-assisted grading or automated academic decisions was found.
- UGC grievance-redressal and examination-record retention requirements applicable to deemed universities were not researched.
