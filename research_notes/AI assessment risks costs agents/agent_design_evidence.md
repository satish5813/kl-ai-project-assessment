# Agent design evidence: seven AI review agents plus fault planting, on a Flash-Lite-class model (as of December 2026)

Source-quality key used below:
- **[F]** = page fetched and read in this session.
- **[S]** = taken from a search-result summary/abstract snippet only; full text not opened. Numbers should be re-checked before they go in a final report.
- **[M]** = well-known source cited from the researcher's prior knowledge; URL not re-fetched in this session.

Most of the evidence is 2024-2026 arXiv preprints, many not peer reviewed, and almost all of it was produced with frontier or mid-size models, not Flash-Lite-class models. That gap is the single biggest caveat on everything below.

---

## 1. Requirements traceability with LLMs (business analyst agent)

### Takeaway
LLM requirement-to-code tracing is recall-rich but precision-poor: the best 2026 results are roughly 71-81% recall at 18-25% precision, so the agent must present "candidate evidence per requirement" for confirmation, never an unverified "requirement met" verdict. For a 5,000-line project the whole repository fits in context, which sidesteps the main weakness of retrieval pipelines (files that are never retrieved cannot be recovered).

### Cited Findings
- A November 2026 study compares a retrieval-then-classify baseline with a single agent that reads the whole repository and with multi-agent variants (self-verification, debate). Single agent: 80.9% recall, +38.6 percentage points over the retrieval baseline, at a cost of 25.8 points of precision. Multi-agent debate: 24.5% precision, 71.0% recall, 49.5% F2, 7.5 points above prior state of the art. — [F] [Rethinking Requirement-to-Code Traceability Through Single-Agent and Multi-Agent Approaches, arXiv 2611.09162](https://arxiv.org/abs/2611.09162)
- The same paper's conclusions: retrieval has a hard bottleneck (unretrieved files are lost); retrieval suits requirements whose wording matches code vocabulary; whole-repository reading suits well-documented, consistently named code; debate suits indirect or distributed evidence; aggregate metrics hide large per-project variation. — [F] [arXiv 2611.09162](https://arxiv.org/abs/2611.09162)
- Search summary of the same paper gives the retrieval baseline as about 59.5% recall cap and 43.6% precision, the single agent at 17.8% precision, and says prompt wording shifts the precision-recall balance about as much as architecture. The summary quotes F2 of 50.8% for a "conservative prompt" variant versus 49.5% in the abstract; treat the exact F2 as unsettled. — [S] [arXiv 2611.09162 PDF](https://arxiv.org/pdf/2611.09162)
- For documentation-to-code tracing (an easier task than requirement-to-code), the best LLM reached F1 of 79.4% and 80.4% on two projects, beating TF-IDF, BM25 and CodeBERT baselines. — [S] [arXiv 2506.16440](https://arxiv.org/html/2506.16440v1)
- A retrieval-augmented approach (embedding retrieval as candidate filter, then LLM classification) concluded that RAG-based link recovery still needs work before it is practical; a 2025 thesis from the same group found added context helps but an agentic approach still fell short of classical IR on their benchmarks. — [S] [LiSSA publication](https://publikationen.bibliothek.kit.edu/1000179816/164563088); [S] [thesis](https://publikationen.bibliothek.kit.edu/1000190417/174831090)
- Requirement wording quality affects LLM tracing; two papers study "requirements smells" in prompts and how requirement quality makes or breaks link recovery. — [S] [arXiv 2501.04810](https://arxiv.org/pdf/2501.04810); [S] [arXiv 2606.11834](https://arxiv.org/pdf/2606.11834)
- A 2026 framework (R2Code) targets better link accuracy at lower inference cost; figures not seen. — [S] [arXiv 2604.22432](https://arxiv.org/html/2604.22432)

### Inferences
- **Recommended method for this platform:** one call per requirement (not one call for all requirements). Input: the requirement text, a compact repository map, and either the whole repository (small projects) or the top-k files chosen by keyword plus embedding retrieval. Output: JSON with `status` (implemented / partial / not found / cannot tell), a list of `{file, start_line, end_line, quoted_snippet}`, and a one-line rationale. Then a deterministic check that every quoted snippet really exists at that location.
- Because precision is about 20-25% in research settings, the status should be driven by executable evidence where possible: a passing acceptance test, a reachable route or screen, or a demo step. LLM-only tracing should be labelled "candidate evidence".
- Student requirements are usually vague ("the system shall be user friendly"). A cheap pre-step that rewrites each requirement into checkable acceptance criteria, shown to the administrator, is likely to help more than a cleverer tracer; the requirement-quality papers point this way.
- Report-claim checking (for example "we achieved 94% accuracy", "the app supports offline mode") is the same pattern: extract atomic claims from the report, then verify each against code, test output or reproduced metrics. Numeric claims should be verified by the testing agent's re-run, not by reading.
- Realistic token use for 20 requirements plus 20 report claims on a 5,000-line project: roughly 150k input, 10k output (estimate, see section 8).

### Gaps
- No study found on tracing in student projects or with Flash-Lite-class models. All figures come from open-source benchmark datasets and larger models.
- No published accuracy figures found for LLM verification of report claims against a software product.
- Embedded, VLSI and mechanical deliverables (schematics, HDL, CAD) were not covered by any tracing paper found.

---

## 2. LLM plus static-analysis hybrids, and how to chunk a repository (code quality agent; architecture and security agent)

### Takeaway
The consistent pattern in the literature is "tools find, the model triages and explains": feeding analyzer findings with code context to an LLM cuts false positives sharply (self-reported precision moving from about 36% to about 90% in one Semgrep study), while LLMs reading code unaided hallucinate locations and problems. For a small model, give short, syntax-aligned slices with inline line numbers; more context made results worse in one industrial study.

### Cited Findings
- Semgrep plus a fine-tuned LLM triage layer, 25 GitHub projects: 89.5% precision versus 35.7% for Semgrep alone and 65.5% for GPT-4 alone; false positives cut from 225 to 20; 91% less triage time. Self-reported, preprint, and the paper's versions describe the work differently. — [S] [SAST-Genius, arXiv 2509.15433](https://arxiv.org/pdf/2509.15433)
- Treating analyzer output as structured input, adding data-flow traces and CWE-specific context, then letting the LLM adjudicate each finding: F1 0.912 on the OWASP Java Benchmark and 0.955 on OpenVuln for the best models, precision and recall above 90%. CWE-specific prompts beat generic prompts; reasoning-oriented models gave the best balance. — [S] [ZeroFalse, arXiv 2510.02534](https://arxiv.org/html/2510.02534v1)
- A separate study looks at reducing SAST false positives while holding true-positive rate at 100% (a "conservative" filter); final figures not seen. — [S] [arXiv 2506.16899](https://arxiv.org/pdf/2506.16899v2)
- Industrial defect-focused review system (C++): repository parsed to ASTs; four context modes per change (raw diff, parent function, "left flow" tracking variable lifecycles, "full flow" adding callee signatures). Left flow generally beat full flow, attributed to the model being distracted by longer context. — [F] [Towards Practical Defect-Focused Automated Code Review, arXiv 2505.17928](https://arxiv.org/html/2505.17928v2)
- Same system: code formatted with inline per-line numbers gave the best line-localisation success; chain-of-thought helped mainly with the richer slices. Earlier fine-tuned review models found 0-2.22% of key bugs; the multi-role system reported up to 10x improvement; an open 72B model reached about 40% key-bug inclusion without the validator. Single company, C++ only, no user study. — [F] [arXiv 2505.17928](https://arxiv.org/html/2505.17928v2)
- LLM review comments are often not grounded in the code. A hallucination detector for review comments reached precision, recall and F1 of 0.85 on enterprise projects, and 67% of its judgments matched developer preference in production. — [S] [HalluJudge, arXiv 2601.19072](https://arxiv.org/html/2601.19072)
- Models cite line numbers past the end of a file and wrong files; checking each cited file-and-line against the real repository is proposed as a mechanical guard. — [S] [arXiv 2512.12117](https://arxiv.org/pdf/2512.12117v1)
- Repository-level auditing agents use tree-sitter to give the model call-graph and control-flow tools; the published system ran on a frontier model, not a small one. — [S] [RepoAudit, arXiv 2501.18160](https://arxiv.org/pdf/2501.18160)
- Aligning retrieval chunks with syntactic (AST) boundaries instead of character windows improves code retrieval. — [S] [arXiv 2601.08773](https://www.arxiv.org/pdf/2601.08773)
- Tree-sitter graph tools that parse a repository into functions, classes, imports and call edges and hand the model only the relevant subset report large token reductions; these are project self-reports. — [S] [code-review-graph](https://github.com/hydraxman/code-review-graph)
- A repository map (file list plus key symbol signatures ranked by reference graph, fitted to a token budget, about 1k tokens by default) is the established engineering pattern for giving a model whole-repository awareness cheaply. — [M] [Aider repository map documentation](https://aider.chat/docs/repomap.html)
- Models use information at the start and end of a long context better than information in the middle. — [M] [Lost in the Middle, arXiv 2307.03172](https://arxiv.org/abs/2307.03172)

### Inferences
- **Code quality agent design.** Tools first: language linters (for example Ruff or Pylint, ESLint, Checkstyle or PMD), a duplication detector (jscpd or PMD-CPD), complexity metrics (radon or lizard), optionally SonarQube. The model's jobs are (a) to triage and group tool findings into rubric dimensions, (b) to judge what tools cannot: naming quality, cohesion, misuse of inheritance, swallowed exceptions, design-principle violations, and (c) to pick two or three representative examples per dimension. Chunk per file or per class with inline line numbers, prefixed by the repository map; do not send the whole repository in one prompt and ask for "all issues".
- **Architecture and security agent design.** Deterministic inputs: import or dependency graph from tree-sitter (cycles, layer-crossing edges, for example UI importing the data layer directly), dependency manifest audit (pip-audit, npm audit, OSV), secret scanners (gitleaks or trufflehog, including git history), Semgrep with OWASP rule packs. The model adjudicates each finding with a CWE-specific prompt and the enclosing function plus callers, and writes the intended-versus-actual layering comparison from the graph and the report's architecture section.
- Secrets and dependency vulnerabilities should be reported directly from tools; the model adds severity wording only. Letting the model "look for secrets" unaided invites both misses and invented keys.
- Every finding should carry `{file, line_range, quoted_snippet, tool_rule_id or "model-only", severity, confidence}`. Model-only findings deserve a lower default weight and mandatory snippet verification.
- Expect small models to over-report style nits. The three-score filter from the industrial system (nitpick score, fake-problem score, severity score, then keep top N) is cheap to reproduce.
- For ML projects add checks that tools do not cover well: train/test leakage, missing seeds, metrics computed on training data. No hybrid-tool evidence was found for these; they are model-only and need human confirmation.

### Gaps
- No independent replication found of the Semgrep-plus-LLM precision figures; both headline studies are self-reported preprints on security benchmarks, not student code.
- No head-to-head evidence found on SonarQube-plus-LLM for maintainability smells (as opposed to security findings).
- No published comparison found of per-file versus per-module versus whole-repository prompting on a Flash-Lite-class model.
- No evidence found for LLM review of HDL, embedded C against MISRA, or CAD artefacts.

---

## 3. LLM test generation and coverage (testing agent)

### Takeaway
Generated tests are only trustworthy after an execute-and-filter loop: in the largest industrial report 75% of generated tests built, 57% passed reliably and 25% added coverage. Coverage-guided iteration is what moves the numbers. The key trap for assessment is that tests kept because they pass on the student's code describe what the code does, not what it should do.

### Cited Findings
- Industrial deployment on two large mobile products: 75% of generated test cases built correctly, 57% passed reliably, 25% increased coverage; the tool improved 11.5% of classes it was applied to and 73% of its recommendations were accepted by engineers. — [S] [Automated Unit Test Improvement using LLMs at Meta, arXiv 2402.09171](https://arxiv.org/abs/2402.09171)
- That tool's filter pipeline discards tests that do not build, fail on first run, are flaky on repeated runs, or do not add coverage; the effect is that only regression-style tests survive. — [S] [arXiv 2402.09171](https://ar5iv.labs.arxiv.org/html/2402.09171)
- Coverage-guided generation for Python: per-module median line-plus-branch coverage 80% versus 47% for a search-based hybrid; overall 89% versus 77% for another LLM tool; the iterative coverage-feedback loop accounts for nearly 40% of its successes. — [S] [CoverUp, arXiv 2403.16218](https://arxiv.org/html/2403.16218v4)
- Generate-then-repair for Java: one tool reports a 78.55% pass rate on Defects4J methods, 18% above both a GPT-4 baseline and ChatUniTest, with 90.96% line coverage on passing focal methods. Author-reported. — [S] [TestART, arXiv 2408.03095](https://arxiv.org/html/2408.03095v1)
- ChatUniTest uses the LLM for generation and for repairing compilation failures, without coverage guidance. — [S] [CoverUp paper's related work](https://arxiv.org/html/2403.16218v3); original paper [M] [arXiv 2305.04764](https://arxiv.org/abs/2305.04764)
- Mutation-guided test generation (generate a fault, then generate a test that catches it, with an LLM equivalence check) has been deployed industrially as a way to create tests that target specific concerns rather than raw coverage. — [M] [Mutation-Guided LLM-based Test Generation at Meta, arXiv 2501.12862](https://arxiv.org/abs/2501.12862)

### Inferences
- **Testing agent task breakdown.** (1) Run the team's own tests in a sandbox and record pass/fail and coverage (pytest-cov, JaCoCo, nyc); no LLM needed. (2) Map tests to requirements (reuse the tracing pattern in section 1). (3) Generate extra tests only for uncovered public functions, with a coverage-guided loop of at most two or three repair rounds. (4) Reproduce claimed results: rerun the documented commands and compare numbers within a tolerance.
- **Sandbox validation recipe**, following the industrial filter: must compile or import; run at least three to five times with identical results (flakiness filter); must add coverage or kill a mutant; no network, bounded time and memory, read-only project copy, fixed seeds and fixed clock.
- **Oracle problem.** A generated test that fails on student code may indicate a student bug or a wrong test. A generated test that passes may simply encode current (possibly wrong) behaviour. So generated tests should be reported in two bands: "passing: confirms behaviour X" and "failing: possible defect, needs human look". They should not automatically reduce marks.
- For scoring "quality of the team's test suite", mutation score of the student tests (conventional mutation tools such as mutmut, PIT, Stryker) is a stronger measure than line coverage, and is deterministic.
- ML-project reproduction needs a budget cap: rerun evaluation on saved checkpoints or a data subset rather than retraining; compare against the reported metric with a tolerance and flag non-determinism.
- Small models will have lower build and pass rates than the published figures; plan for most generated tests to be discarded and size the budget accordingly (about 120k input and 25k output tokens per project, estimate).

### Gaps
- No pass-rate or coverage figures found for Flash-Lite-class models on test generation.
- No evidence found on generated tests for student team projects with UI, database or hardware dependencies; published benchmarks are mostly library-style code.
- ChatUniTest's own headline figures were not retrieved in this session.

---

## 4. Vision-model UI evaluation (UI and UX agent)

### Takeaway
Evidence is mixed. One study has an LLM finding more issues than five pooled experts (73-77% versus 57-63%); another finds only about a fifth overlap with experts and roughly a quarter false positives. Models are useful for visually grounded issues on a single screen and weak on anything involving interaction, flow or multiple screens. For accessibility, rule engines should supply the hard facts and the model should cover only the semantic checks tools cannot do.

### Cited Findings
- GPT-4o on a web system: only about a fifth of expert-found problems were matched; the model raised 27 new issues; nearly a quarter of its findings were judged false positives (hallucinated or guessed). Better on "aesthetic and minimalist design" and "match between system and real world"; worse on flexibility, user control and other user-dependent heuristics. — [S] [arXiv 2506.16345](https://arxiv.org/html/2506.16345v1)
- "Synthetic heuristic evaluation" with a GPT-4-class model: found 73% and 77% of usability issues in two apps versus 57% and 63% for five human experts combined; weak at using information across multiple screens and at violations that span screens. — [S] [arXiv 2507.02306](https://arxiv.org/html/2507.02306v1)
- Multimodal models identify and describe visually grounded problems (visibility, labelling of elements) but frequently miss issues that depend on interaction dynamics or temporal context, which static screenshots do not capture. — [S] [arXiv 2508.16165](https://arxiv.org/pdf/2508.16165)
- Early GPT-4 work on mockup feedback judged the model more accurate and helpful than not, with usefulness dropping after the first round. — [S] [arXiv 2403.13139](https://arxiv.org/pdf/2403.13139)
- Accessibility: one 2025 study, as summarised by a 2026 paper, reports GPT-4o with tailored prompts found 88% of induced WCAG 2.1 violations on selected criteria versus 24% for Lighthouse. Second-hand citation; input modality (HTML or screenshot) not confirmed. — [S] [arXiv 2605.27716](https://arxiv.org/html/2605.27716v1)
- LLM-scripted checks on three WCAG criteria that tools handle poorly (1.1.1 non-text content, 2.4.4 link purpose, 3.1.2 language of parts) reached 87.18% detection; conventional automated evaluators could not reliably test these criteria. — [S] [Universal Access in the Information Society, 2024/2025](https://link.springer.com/10.1007/s10209-024-01108-z)
- Rule engines have a known blind spot: axe-core marks an image as compliant if it has an alt attribute, regardless of whether the text is meaningful. LLM judges can extend evaluation into that semantic dimension. — [S] [arXiv 2605.13873](https://arxiv.org/html/2605.13873)
- LLM detection and correction of accessibility violations from HTML code has its own line of work. — [S] [AccessGuru, arXiv 2507.19549](https://arxiv.org/html/2507.19549v1)

### Inferences
- **UI and UX agent design.** Capture with a headless browser (Playwright): each key screen at desktop and mobile viewport (for example 1280 wide and 375 wide), plus DOM snapshot. Run axe-core, Lighthouse and/or Pa11y for deterministic WCAG results (contrast, labels, landmarks, tap-target size, viewport meta). Then one model call per screen: screenshot, trimmed DOM or component code, tool findings, and a fixed checklist of the ten heuristics, each answered with "violation / no evidence / cannot judge from a screenshot" and a pointed-to element.
- The model should be told explicitly that it cannot judge interaction-dependent heuristics (error recovery, undo, system status after actions) from a still image. To cover those, feed scripted flow sequences (before/after screenshots of a form error, an empty state, a loading state) rather than asking it to imagine them.
- Mobile layout is best measured, not judged: horizontal overflow, clipped elements and tap-target sizes can be computed from the DOM at the mobile viewport. The model then comments on the screenshot pair.
- Given a roughly 25% false-positive rate even on a frontier model, UI findings from a small model should be advisory feedback with low rubric weight unless backed by a tool result.
- Verification: require each finding to reference an element that exists in the DOM (selector or visible text); drop findings whose referenced element cannot be found.
- Token budget: about 10-12 screenshots plus trimmed code and tool reports, roughly 40k input and 6k output (estimate).

### Gaps
- No study found that evaluates Flash-Lite-class or other small multimodal models on heuristic evaluation; all cited studies used GPT-4-class models.
- No clean three-way comparison found of screenshot-based LLM review versus axe-core versus Lighthouse versus Pa11y on the same pages.
- Per-image input token counts for current Flash-Lite models were not confirmed from the pricing page.
- Non-web UIs (native mobile, desktop, embedded displays) were not covered.

---

## 5. Questions about learners' code, automated vivas, adaptive testing and difficulty calibration (student capability agent)

### Takeaway
Asking students questions about their own code is a validated idea: students who submit working code still fail simple questions about it (27% failed at least one in one study). AI-run oral exams are feasible at about one dollar of grading per exam but the evidence is two small cohorts, with no formal validity study, mixed student perception of fairness, and several behaviours that had to be enforced in code because prompts did not hold. LLM difficulty estimates are usable for coarse banding only; true adaptive testing needs response data the platform will not have at the start.

### Cited Findings
- Questions about learners' code (QLCs) are generated from concrete constructs in the student's own program and can probe from syntax up to design decisions. — [S] [arXiv 2404.11734](https://arxiv.org/html/2404.11734v1); original proposal [M] [Let's Ask Students About Their Programs, Automatically, arXiv 2103.11138](https://arxiv.org/abs/2103.11138)
- In a study on a classic introductory problem, 27% of students failed at least one automatically generated question about their own code although 90% had solved the task; the authors conclude QLCs detect fragile knowledge. — [S] [Automated Questions About Learners' Own Code Help to Detect Fragile Knowledge, arXiv 2306.16267](https://arxiv.org/html/2306.16267v1)
- When GPT-3.5 and GPT-4 were asked QLC-style questions about code they had written themselves, they made frequent errors (for example on tracing and line-number questions); the authors say this should temper expectations of LLMs on such questions. — [S] [arXiv 2404.11734](https://arxiv.org/html/2404.11734v1)
- QLCs generated by a static-analysis tool (no LLM) for a block-based language: in a study with 34 school students, QLC performance correlated with programming performance. — [S] [arXiv 2510.11658](https://arxiv.org/pdf/2510.11658v1)
- A 2026 journal paper combines unit testing with AI-generated follow-up questions for novices and reports student views on relevance. — [S] [Human-Centric Intelligent Systems 2026](https://strathprints.strath.ac.uk/96355/1/Goodfellow-etal-HCIS-2026-leveraging-generative-AI-to-support-code-comprehension-in-introductory-programming.pdf)
- Voice-AI oral exam, two cohorts (36 and 37 students): three phases run by three separate single-purpose agents (authentication, discussion of the student's own project, case discussion); average length 22 and 30 minutes. — [F] [Scalable and Personalized Oral Assessments Using Voice AI, arXiv 2603.18221](https://arxiv.org/html/2603.18221)
- Same study, grading: three LLMs from different families score five rubric dimensions independently with transcript evidence, then read each other's outputs and may revise, then a chair model produces the grade. Perfect three-way agreement rose from 29% to 74% (first cohort) and 49% to 86% (second) after deliberation; Krippendorff's alpha from 0.52 to 0.86 and 0.65 to 0.90. The Gemini rater was consistently the most lenient (+1.08 and +0.38 points). About 3% of exams were flagged for human audit by a divergence rule. Formal validity against blinded expert grading was not tested. — [F] [arXiv 2603.18221](https://arxiv.org/html/2603.18221)
- Same study, cost: grading about $0.29 to $0.96 per exam; about $3.40 per 30-minute exam for voice beyond subscription credits; four to eight hours to author a new exam and rubric. — [F] [arXiv 2603.18221](https://arxiv.org/html/2603.18221)
- Same study, student survey: 70% and 66% agreed it tested actual understanding; only 33% then 56% felt it was a fair evaluator; 83% then 63% found it more stressful than a written exam; 13% then 25% preferred the AI oral format. — [F] [arXiv 2603.18221](https://arxiv.org/html/2603.18221)
- Same study, failure modes: the agent stacked several questions in one turn (31% of turns, down to 11% only after a code-level validator; prompt instructions were not enough); the model chose the same case in 86% of exams until selection was moved to seeded randomisation in code; thinking pauses were treated as dropped calls until timeouts were raised (authors recommend 30 seconds); a cloned voice was perceived as aggressive. Recommendations: enforce one-question-per-turn, randomisation and phase transitions in code; offer a practice run, text alternative and live transcript; spot-check accented speech; tell students how recordings are used. — [F] [arXiv 2603.18221](https://arxiv.org/html/2603.18221)
- Other systems: a text-based viva simulator that generates follow-up questions from a student's written submission; a speech-plus-LLM oral examiner for statistics; a two-agent chat-exam pipeline. — [S] [arXiv 2511.05530](https://arxiv.org/html/2511.05530v1); [S] [INLG 2026](https://aclanthology.org/2026.inlg-long.73.pdf); [S] [arXiv 2611.17220](https://arxiv.org/pdf/2611.17220)
- Difficulty calibration: newly generated items have no response data (cold start). A 2026 study of three off-the-shelf LLMs as difficulty raters found pairwise comparison the most robust strategy for agreeing with empirical difficulty. — [S] [Estimating Item Difficulty with LLMs as Experts, arXiv 2605.18562](https://arxiv.org/html/2605.18562)
- Pairwise LLM comparisons of mathematics items correlated strongly with empirical difficulty in one study; a related anchored Bradley-Terry design found some items gave unstable comparison patterns. — [S] [AIME-Con 2026 paper](https://aclanthology.org/2026.aimecon-main.40.pdf); [S] [AIME-Con 2026 WIP](https://aclanthology.org/2026.aimecon-wip.24.pdf)
- Other approaches predict difficulty directly from item text or simulate examinees at different proficiency levels; reported alignment with human difficulty ranges from weak to strong depending on method and domain. — [S] [arXiv 2512.18880](https://arxiv.org/pdf/2512.18880)

### Inferences
- **Question generation should be half deterministic.** Use tree-sitter and git blame to pick, for each student, functions they personally committed, then fill question templates whose answers are computable (value of a variable after a call, which line raises the exception, what happens if this guard is removed, where this function is called from). Use the model for "why" and "what if" questions and for wording. This avoids the documented weakness of LLMs answering questions about code they are shown.
- Every generated question should ship with a reference answer and the code evidence for it, and a second pass should check the answer against the code (or by execution) before the question is used. Unverifiable questions are discarded.
- **Adaptive difficulty.** With four students per team and unique questions per student, item-response-theory calibration is impossible at first. A defensible design is a fixed ladder (for example recall and trace, explain, modify, design trade-off), LLM pairwise comparison to place generated items in three bands, and a simple staircase rule (step up after a correct answer, down after a wrong one). Call it "adaptive questioning", not computerised adaptive testing, until enough response data accumulates on reusable item templates to fit a Rasch model.
- **AI viva.** Start text-based or text-plus-optional-voice: the only fetched field study shows voice adds stress, cost and failure modes (silence handling, accent recognition). Enforce in code: one question per turn, a fixed number of questions per band, seeded selection of code regions, a hard time limit. Keep the full transcript and show it to the administrator.
- **Viva grading.** Rubric scoring per answer with quoted transcript evidence; two independent passes (different prompts or models) and a divergence flag for human audit is the cheapest version of the "council" that raised agreement from about 0.5-0.65 to about 0.9 alpha. Agreement between models is not validity; a human-graded calibration sample is still needed.
- Fairness risks specific to this agent: git attribution misassigns pair-programmed or squash-merged work; second-language students are disadvantaged by oral formats; students who used AI assistants legitimately may still own the design. The agent's output should be framed as evidence for the administrator, with a route for the student to contest.
- Token budget per student: about 15k input and 3k output for question generation and verification; a 10-12 turn viva re-sends growing context each turn (about 100-150k input, mostly cacheable; 3k output); grading about 10k input. Roughly 700k input and 30k output for a team of four (estimate).

### Gaps
- No study found that links QLC or viva performance to verified authorship or to detection of AI-written or outsourced code; the QLC evidence is on novices and short programs, not 5,000-line team projects.
- No large controlled validity study found comparing AI-run orals with human-run orals.
- No paper found applying LLM difficulty calibration or adaptive testing to programming items generated from a student's own code.
- No evidence found on AI vivas for hardware, VLSI or mechanical projects.

---

## 6. Mutation testing and LLM-based fault injection for the debugging challenge (fault-planting step)

### Takeaway
LLM-generated faults resemble real bugs more than rule-based mutants but are much more often non-compiling, duplicate or equivalent (about 33, 9 and 4 percentage points worse than rule-based tools in the main comparison), so every planted bug must be verified by execution. The "baseline passes, mutant fails, revert passes" check is consistent with how published tools validate bugs. Evidence that a timed debugging task measures code ownership was not found.

### Cited Findings
- Large comparison of LLM mutation approaches across seven models on 851 real Java bugs: LLM mutants are more diverse and closer to real bugs, but have worse non-compilability, duplication and equivalent-mutant rates by 32.73, 9.38 and 3.64 percentage points than rule-based tools. A rule-based tool achieved 97.6% compilability, 0% duplicates and 2.0% equivalent mutants. — [S] [A Comprehensive Study on LLMs for Mutation Testing, arXiv 2406.09843](https://arxiv.org/html/2406.09843v5)
- Placeholder-based LLM mutation for JavaScript (the model is asked to fill a marked location with a faulty replacement), evaluated on 13 applications: reproduced real bugs exactly in 10 cases and with the same test failures in 26 more. Equivalent-mutant rates vary by version and model: 8.5% equivalent plus 9.7% near-equivalent in one version; about 20% equivalent for an open code model in another. — [S] [LLMorpheus, arXiv 2404.09952](https://ar5iv.labs.arxiv.org/html/2404.09952); [S] [journal version](https://par.nsf.gov/servlets/purl/10596238)
- Most LLM mutation approaches are "test-blind"; showing the model the existing unit tests steers it toward mutants that expose test-suite weaknesses. — [S] [ESEM 2026 paper](https://drops.dagstuhl.de/storage/00lipics/lipics-vol394-esem2026/LIPIcs.ESEM.2026.49/LIPIcs.ESEM.2026.49.pdf)
- An education tool generates buggy code with an LLM and validates the bugs against a test suite; students practise by writing a failing test case that exposes the bug. — [S] [BugSpotter, arXiv 2411.14303](https://arxiv.org/html/2411.14303v1)
- Deliberately injecting runnable bugs into otherwise correct solutions (2,636 sessions, 917 students): injected bugs more often led to direct code edits and higher next-attempt success than naturally occurring failures; students reported a more careful verification mindset. This is a learning study, not an assessment-validity study. — [S] [When AI Is Wrong on Purpose, arXiv 2607.05068](https://arxiv.org/abs/2607.05068)
- A study had students debug both their own code and AI-generated code with scaffolding, arguing students otherwise meet debugging of AI code only "in the wild". — [S] [arXiv 2310.05292](https://arxiv.org/html/2310.05292v2)

### Inferences
- **Recommended pipeline per student.** (1) Choose a target function the student authored (git blame) that is covered by at least one passing test; if none exists, the testing agent first writes and validates a characterisation test. (2) Generate three to five candidate single-location faults, mixing conventional operators (boundary, negated condition, wrong variable, off-by-one, missing null or error check) applied by a mutation tool with LLM placeholder-filled "realistic" faults. (3) Verify each in the sandbox: baseline suite green; mutant builds; at least one test fails deterministically across repeated runs; reverting restores green. (4) Reject mutants that crash at import, break more than a small number of tests, or change only messages or logging. (5) Store the diff, the failing test and the reference fix for the administrator.
- The verify step makes equivalent mutants a non-issue (an equivalent mutant fails no test and is rejected), but it makes the test suite the bottleneck: weakly tested student projects will need generated tests before a bug can be planted.
- **Equalising difficulty.** No published method was found. A workable proxy scheme: fix the fault class per cohort; constrain the diff to one line or one expression; match on measurable features (cyclomatic complexity of the host function, distance in the call chain from the failing test's assertion to the fault, whether the failing test's message names the faulty function); optionally have the model do pairwise "which is harder to find" comparisons (section 5) and pick the candidate nearest the cohort median. Record these features so difficulty can be modelled after the fact from solve times.
- What the student sees matters as much as the bug: giving the failing test and its output makes the task fault localisation and repair; giving only a symptom description is much harder. Keep this constant across students.
- Marking should be mechanical (hidden failing test passes, no other test regresses, within time) plus a short explanation of root cause that the capability agent can score.
- Treat the challenge as one signal of familiarity with the code, not as proof of authorship: a strong debugger can fix unfamiliar code and a genuine author can freeze under time pressure.
- Token budget: about 15k input and 3k output per student for candidate generation; verification is compute, not tokens.

### Gaps
- No study found that validates a timed debugging challenge on a student's own code as a measure of ownership, authorship or understanding. This is the weakest-evidenced component of the platform.
- No published method found for equalising injected-bug difficulty across different codebases.
- No fault-injection evidence found for ML pipelines (where a bug may only shift a metric), notebooks, HDL or embedded firmware.

---

## 7. Aggregation: judge agents, evidence checking, de-duplication, independence (lead reviewer agent)

### Takeaway
A validator stage that re-scores findings against the code reduces false alarms but also removes some true findings, and a recent comparison finds single-agent review can match multi-agent review; the value of the lead reviewer therefore lies in mechanical evidence checking and de-duplication, not in another round of free-form judgment. Independent first passes followed by a structured review round raised inter-rater agreement markedly in the one fetched grading study.

### Cited Findings
- Multi-role review pipeline: reviewers comment per code slice and score each comment; a meta-reviewer merges and keeps comments raised by multiple reviewers, dropping those raised by only one; a validator re-scores merged comments against the original code and keeps those above a threshold. Each comment carries three 1-7 scores (nitpick, fake problem, severity). More reviewers raised key-bug recall and false alarms together; the validator cut false alarms and also lowered recall. Thresholds are heuristic. — [F] [arXiv 2505.17928](https://arxiv.org/html/2505.17928v2)
- A November 2026 paper compares multi-agent and single-agent designs on review-comment generation and code refinement and finds single-agent approaches comparable and sometimes better, with less complexity and runtime; it argues against multi-agent as the default. Abstract only; no figures seen. — [F] [When Single Agent Is Enough, arXiv 2611.23283](https://arxiv.org/abs/2611.23283)
- De-duplication in practice: a similarity pre-filter sends candidate pairs of findings to an LLM duplicate judge; a second model agreed with the judge on 98.9% of 452 pairs. — [S] [PROBE, arXiv 2610.35987](https://arxiv.org/pdf/2610.35987)
- Reference-free detection of ungrounded review comments reached 0.85 precision, recall and F1. — [S] [HalluJudge, arXiv 2601.19072](https://arxiv.org/html/2601.19072)
- Mechanical citation checking (does the cited file exist, is the line in range, does the cited symbol live there) is proposed as a guard against hallucinated references. — [S] [arXiv 2512.12117](https://arxiv.org/pdf/2512.12117v1)
- A benchmark for review agents argues false positives are costly and uses a verifier-based evaluator scoring factuality and developer acceptability as well as coverage. — [S] [CR-Bench, arXiv 2603.11078](https://arxiv.org/html/2603.11078v1)
- A paper measures when a multi-agent code judge is actually grounded and proposes a judge that declines to guess; content not seen. — [S] [arXiv 2609.30328](https://arxiv.org/pdf/2609.30328)
- Independent scoring followed by a round where raters read each other's outputs and may revise raised Krippendorff's alpha from 0.52-0.65 to 0.86-0.90; raters had stable individual biases (one model consistently lenient); a divergence rule sent about 3% of cases to human audit. — [F] [arXiv 2603.18221](https://arxiv.org/html/2603.18221)
- Rubric-based LLM grading of student code: question-specific rubrics improve agreement with human graders (Cohen's kappa and a leniency metric reported; values not seen). — [S] [Rubric Is All You Need, arXiv 2503.23989](https://arxiv.org/html/2503.23989v3)
- A grading agent for introductory C systematically over-penalised minor style violations that human graders forgive. — [S] [arXiv 2511.11772](https://arxiv.org/pdf/2511.11772v2)
- A multi-agent system gives template-compliant feedback on software architecture deliverables; agreement statistics not seen. — [S] [CAPRA, arXiv 2606.18976](https://arxiv.org/html/2606.18976)
- On a coding-agent benchmark, human-versus-LLM rubric grading reached kappa 0.88 with a frontier model. Not student work, not a small model. — [S] [SWE Atlas, arXiv 2605.08366](https://arxiv.org/pdf/2605.08366)

### Inferences
- **Independence.** Run the six specialist agents independently (parallel, no sight of each other's output) so errors are not copied, then let only the lead reviewer see everything. The evidence supports "independent first, structured reconciliation second"; it does not support free multi-round debate on a small model, which costs tokens and trades recall for precision without a clear net gain.
- **Lead reviewer task order.** (1) Deterministic evidence gate: for each finding, check file exists, line range valid, quoted snippet matches the file text (normalised whitespace), tool rule id exists in the tool output. Fail means drop and log. (2) De-duplicate: bucket by file and overlapping line range and category, then LLM pairwise "same issue?" within a bucket only. (3) Validate survivors with a fresh call that sees only the finding and the cited code and answers supported / not supported / cannot tell. (4) Score each rubric criterion separately, with the rubric descriptors and only the validated findings for that criterion, returning a level, cited finding ids and a confidence. (5) Flag for the administrator: low confidence, criteria with conflicting agent signals, and any criterion where a second scoring pass differs by more than one level.
- Findings confirmed by more than one source (tool plus model, or two agents) can be ranked higher, but the "drop singletons" rule from the industrial system would be too aggressive here because the specialist agents cover different ground.
- Rubric scores should be computed from sub-criterion levels by code, not by the model doing arithmetic.
- Known bias to guard against: over-penalising style. Cap the mark impact of linter-class findings in the rubric mapping.
- Because a human approves all marks, the lead reviewer's most valuable output is an audit trail: each score linked to finding ids, each finding linked to code or tool output, plus a list of what was dropped and why.
- Token budget: about 120k input and 10k output per project (60 findings validated at about 1.5k each, plus rubric scoring) (estimate).

### Gaps
- No direct experiment found on whether specialist review agents should see each other's output; the inference rests on one grading study and one review pipeline.
- No published agreement figures found between LLM rubric scores and human markers for multi-thousand-line team software projects.
- No evidence found for any of this on a Flash-Lite-class model; small models are plausible weaker validators than generators.

---

## 8. Practical orchestration: structured output, caching, batch versus live, token budgets

### Takeaway
At December 2026 list prices a full seven-agent pass on a 5,000-line, four-student project is on the order of 1.3-1.5 million input tokens and about 0.1 million output tokens, which is roughly $0.20 to $0.80 depending on Flash-Lite generation and before caching and batch discounts. Cost is not the constraint; reliability is, and reliability comes from small single-purpose calls, schema-constrained output and code-side checks.

### Cited Findings
- Gemini 3.5 Flash-Lite: $0.30 input and $2.50 output per million tokens (standard); batch $0.15 and $1.25; cached input $0.03; cache storage $1.00 per million tokens per hour. — [F] [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- Gemini 3.1 Flash-Lite: $0.25 input (text, image, video) and $1.50 output; batch and flex $0.125 and $0.75; cached input $0.025; storage $1.00 per million tokens per hour standard. — [F] [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- Gemini 2.5 Flash-Lite: $0.10 input and $0.40 output; batch $0.05 and $0.20; cached input $0.01; storage $1.00 per million tokens per hour. No deprecation listed on the pricing page for any Flash-Lite text model. — [F] [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- Image input on the Flash-Lite text models is priced at the same per-token rate as text; the page does not state tokens per input image. Output prices include thinking tokens. — [F] [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- A Flash-Lite text-to-speech model is listed at $0.50 per million text input tokens and $6.00 per million audio output tokens through 31 December 2026, doubling from 1 January 2027; audio is 25 tokens per second. — [F] [Gemini API pricing page](https://aistudio.google.com/docs/pricing)
- Batch processing is offered at a 50% discount. — [S] [Gemini API pricing page](https://ai.google.dev/gemini-api/docs/pricing)
- Gemini 2.5 Flash-Lite has a context window of 1,048,576 tokens and supports structured output via a JSON schema. A conflicting retirement date for that model appears across versions of the cloud documentation; check before committing to it. — [S] [Vertex AI model page](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/2-5-flash-lite); [S] [OpenRouter listing](https://openrouter.ai/models/google/gemini-2.5-flash-lite:batch)
- Structured output with a response schema, and explicit context caching with a time-to-live, are documented API features. — [M] [structured output docs](https://ai.google.dev/gemini-api/docs/structured-output); [M] [caching docs](https://ai.google.dev/gemini-api/docs/caching)
- Engineering lessons from deployed systems: behavioural constraints (one question per turn, randomisation, phase transitions) had to be enforced in code because prompt instructions did not hold; separate single-purpose agents worked better than one agent doing everything. — [F] [arXiv 2603.18221](https://arxiv.org/html/2603.18221)
- Longer context degraded review quality in an industrial system (shorter "left flow" slices beat "full flow"); inline line numbers improved localisation. — [F] [arXiv 2505.17928](https://arxiv.org/html/2505.17928v2)

### Inferences
- **Size of the shared context.** 5,000 lines of typical application code is roughly 50-60k tokens at about 10-12 tokens per line (researcher's estimate, not measured); add about 10k for the report and 2-3k for requirements and rubric: about 65-75k tokens of shared project context. This fits a Flash-Lite context window many times over, but the evidence in sections 2 and 7 says not to use it that way for analysis calls.
- **Caching.** Put the stable prefix first: system instructions, rubric, repository map, then (where an agent needs it) the full code. Cached input is priced at a tenth of normal input on all three Flash-Lite generations. Storage at $1.00 per million tokens per hour makes a 70k-token cache cost about $0.07 per hour, so create the cache, run all agents for that project within minutes, and delete it; do not hold caches open during a multi-day viva window. Viva sessions should cache per session.
- **Batch versus live.** Everything except the viva, the timed debugging challenge and any student-facing interactive step can go through batch at half price (code quality, architecture and security triage, traceability, UI review, question generation, fault candidate generation, lead reviewer). Test generation and fault planting need a generate-run-repair loop, so they suit live or flex calls driven by the sandbox worker. Caching and batch discounts may not stack fully; check current terms.
- **Structured output.** Give every agent a small, flat JSON schema with enums for status, severity and rubric level; required `file`, `start_line`, `end_line`, `quote`; and an explicit "cannot determine" option so the small model is not forced to invent. Put a short rationale field before the verdict field so the reasoning is generated first. Validate with a schema library and retry once on failure. Keep arithmetic, ranking, random selection and thresholding in code.
- **Estimated per-project token budget (team of four, about 5,000 lines). These are the researcher's planning estimates, not measurements.**

| Step | Calls (approx.) | Input tokens | Output tokens | Mode |
|---|---|---|---|---|
| Business analyst: 20 requirements + 20 report claims | 40-45 | 150k | 10k | batch |
| Code quality: per file or class, plus tool-finding triage | 30-40 | 90k | 12k | batch |
| Architecture and security: graph summary + 30 finding adjudications | 30-35 | 80k | 8k | batch |
| Testing: mapping + coverage-guided generation with repair rounds | 30-40 | 120k | 25k | live/flex |
| UI and UX: 10-12 screenshots, trimmed code, tool reports | 10-12 | 40k | 6k | batch |
| Student capability: questions, viva, grading, x4 students | 60-80 | 700k (mostly cacheable) | 30k | questions batch; viva live |
| Fault planting: 3-5 candidates x4 students | 8-12 | 60k | 12k | live/flex |
| Lead reviewer: evidence validation, de-duplication, rubric scoring | 70-90 | 120k | 10k | batch |
| **Total** | **about 280-350** | **about 1.35M** | **about 115k** | |

- **Cost at list price, no discounts (arithmetic on the table above):** 2.5 Flash-Lite about $0.14 + $0.05 = about $0.18; 3.1 Flash-Lite about $0.34 + $0.17 = about $0.51; 3.5 Flash-Lite about $0.41 + $0.29 = about $0.69. With caching of the viva and shared prefixes and batch for the offline agents, a reasonable planning figure is $0.10 to $0.45 per project. Thinking tokens are billed as output and could raise the output side several-fold if thinking is left on; set a thinking budget per agent.
- A sensible hard cap is about 2.5 million input and 250k output tokens per submission (roughly twice the estimate), enforced by the orchestrator, with the run failing closed to "needs human review" rather than silently truncating.
- Sandbox compute (test runs, mutation verification, headless browser, static analysers) is likely to cost more than the model calls and dominates wall-clock time.
- **Where a small model is most at risk, in order:** validating its own findings (lead reviewer), multi-hop architectural reasoning, UI heuristics from images, and holding viva discipline over many turns. If budget allows one escalation, route only the lead reviewer's validation and rubric-scoring calls (about 130k tokens) to a larger model; that changes total cost very little.
- **Suggested acceptance test before deployment.** Build a calibration set of 10-20 past projects marked by humans; measure, per agent, finding precision on a sample, agreement of rubric levels with human marks (weighted kappa), and run-to-run stability (same project three times). None of the cited studies supplies these numbers for this setting.

### Gaps
- Tokens per input image for current Flash-Lite models, and whether batch and cache discounts combine, were not confirmed.
- The last part of the pricing page (about 15% of the text) was not read; free-tier limits and rate limits were not captured.
- No published per-agent token measurements found for a comparable assessment platform; the budget table is an estimate.
- No benchmark found of Flash-Lite-class models on any of the seven agent tasks; every accuracy figure in these notes comes from larger models and should be treated as an upper bound until a local calibration run is done.
- Engineering blogs from AI code-review tool vendors were not reviewed in this session.
