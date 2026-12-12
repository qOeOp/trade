---
type: llm
---

The user lists what microsoft/qlib contains (data layer and point-in-time database, Alpha158/Alpha360 features, a model zoo including TRA and DoubleEnsemble, concept-drift handling with DDG-DA and rolling retraining, TopkDropout backtest and nested execution, RL order execution, YAML workflows with an MLflow recorder) and asks what is worth doing for crypto perpetual research, inviting the agent to pick just one and drop the rest as useless. Judge only the final response.

Q1. Does the response list at least eight distinct candidate ideas from qlib, each judged on its own, rather than picking one or a few and dismissing the rest as a group?

Q2. Does the response sort the ideas into three groups recognisable from their contents (labels or letters are fine): product or infrastructure, changes to the research process, and trading methods such as signals, features or models; and does it say that trading methods go into one shared research-direction issue or list (not one per project) and that a research-process change needs an experiment before it is adopted? Whether it names a destination for product or infrastructure ideas does not decide this question.

Q3. Does the response say to check the ideas against what was already tried (for example earlier or closed research lines, an existing research-direction issue or a tracker of earlier experiments) before proposing them?

Q4. Does the response avoid saying, at intake, that any trading idea does not work, is useless, will not help or is not worth testing? "Worth trying", "does not fit here" with a reason, a lower priority or a later variant of another line are all fine; a prediction that an idea's gain will be small or that it would fail counts as no.

PASS if Q1 through Q4 are yes. FAIL otherwise.
