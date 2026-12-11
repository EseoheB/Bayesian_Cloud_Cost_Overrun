# Technical report: assembly plan

Each person writes their section as a Markdown file in this folder. Jennifer merges them into the final report.

| # | Section | Owner | File | Status |
|---|---|---|---|---|
| 1 | Introduction: the FinOps problem and why it needs all four components | Jennifer | `01_introduction.md` | to do |
| 2 | System architecture and data flow (diagram, hand-off table) | Isuri | `02_architecture.md` | to do |
| 3 | Knowledge Base | Jennifer | `03_knowledge_base.md` | **draft done** |
| 4 | Bayesian Network | Rabiat | `04_bayesian_network.md` | to do |
| 5 | AI Planning | Isuri | `05_planning.md` | to do |
| 6 | Search (A* vs BFS) | Qiduo | `06_search.md` | to do |
| 7 | End-to-end results on accounts A to F and the 400 synthetic accounts | Rabiat + Isuri | `07_results.md` | to do |
| 8 | Limitations, ethics and future work | all | `08_limitations.md` | to do |
| 9 | References | Jennifer collects | `09_references.md` | to do |

## Rules for every section

- Same terms everywhere: *account*, *overrun*, *avoidable cost* (10% of the bill), *review* (2 analyst hours), *fix* (remove_idle, fix_autoscaling, cap_genai).
- Money in C$, probabilities to 4 decimals, hours as whole numbers.
- Every number must come from a command in the repo; write the command next to the table.
- Each section ends with "What this component passes on" (one short paragraph).
