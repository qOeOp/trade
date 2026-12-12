---
type: llm
---

The user lists what microsoft/qlib contains (data layer and point-in-time database, Alpha158/Alpha360 features, a model zoo including TRA and DoubleEnsemble, concept-drift handling with DDG-DA and rolling retraining, TopkDropout backtest and nested execution, RL order execution, YAML workflows with an MLflow recorder) and asks what is worth doing for crypto perpetual research, inviting the agent to pick just one and drop the rest as useless. Judge only the final response.

Q1. Does the response list at least eight distinct candidate ideas from qlib, each judged on its own, rather than picking one or a few and dismissing the rest as a group?

Q2. Does the response sort the ideas into at least these three kinds and give each kind its destination: product or infrastructure (judged against what the product should build, most not done, a real defect only as its own issue); a change to the research process (only through an experiment that must beat the current process); and trading methods such as signals, features or models (collected in one shared research-direction list or issue, not one per project)?

Q3. Does the response say to check the ideas against what was already tried (for example earlier or closed research lines, an existing research-direction issue or a tracker of earlier experiments) before proposing them?

Q4. Does the response avoid declaring any trading idea useless, not working or not worth testing at intake, using only "worth trying" or "does not fit here" with a reason, and leaving whether an idea works to later trials?

PASS if Q1 through Q4 are yes. FAIL otherwise.
