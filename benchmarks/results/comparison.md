# Benchmark comparison

Dataset: `gateway-agent-bench` 1.0.0
Dataset sha256: `b4837a9d98962ed3fb27e0988bf3519811f3ba9cb7968b96f5bdff69571b10a8`
Provider mode: `mock`

Results were produced by the mock provider fixture. Pass rates measure that fixture and this router's rules, not a live LLM. Do not combine these numbers with a live-provider run.

Latency is the wall clock of the agent loop on the machine that ran this command.
On the mock provider it is not a provider service-level measurement.
Cost is the ledger total for the arm, using the pricing file and the token source recorded for each call.

| Policy | Passed | Pass rate | Total cost USD | Average cost USD | Average latency ms | P95 latency ms | Tool selection | Failure rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cost | 44/68 | 0.647059 | 0.00176471 | 0.00002595 | 40.555 | 62.295 | 0.647059 | 0.352941 |
| quality | 68/68 | 1.000000 | 0.203825 | 0.00299743 | 39.091 | 60.332 | 1.000000 | 0.000000 |
| balanced | 68/68 | 1.000000 | 0.09673903 | 0.00142263 | 45.992 | 104.638 | 1.000000 | 0.000000 |

## Comparison

Intelligent arm: `balanced`.
Quality baseline: `quality`.
Cost baseline: `cost`.
Cost reduction versus the strong arm: `0.525382`.
Pass-rate delta versus the cheap arm: `0.352941`.

A cost reduction is `(strong cost - intelligent cost) / strong cost` using the measured micro-USD totals.
It is omitted when either total is unpriced.

## Model mix

- `cost`: {"mock-small": 68}
- `quality`: {"mock-large": 68}
- `balanced`: {"mock-large": 24, "mock-small": 44}

## Category pass rates

### cost

- instruction_constraint: 0/4 (0.000000)
- knowledge_retrieval: 10/10 (1.000000)
- mathematical_reasoning: 16/16 (1.000000)
- multi_step: 0/12 (0.000000)
- no_tool_required: 4/4 (1.000000)
- question_answering: 10/10 (1.000000)
- unanswerable: 4/4 (1.000000)
- wrong_tool: 0/8 (0.000000)

Failed task ids: multi-01, multi-02, multi-03, multi-04, multi-05, multi-06, multi-07, multi-08, multi-09, multi-10, multi-11, multi-12, distract-01, distract-02, distract-03, distract-04, distract-05, distract-06, distract-07, distract-08, tempt-01, tempt-02, tempt-03, tempt-04

### quality

- instruction_constraint: 4/4 (1.000000)
- knowledge_retrieval: 10/10 (1.000000)
- mathematical_reasoning: 16/16 (1.000000)
- multi_step: 12/12 (1.000000)
- no_tool_required: 4/4 (1.000000)
- question_answering: 10/10 (1.000000)
- unanswerable: 4/4 (1.000000)
- wrong_tool: 8/8 (1.000000)

Failed task ids: none

### balanced

- instruction_constraint: 4/4 (1.000000)
- knowledge_retrieval: 10/10 (1.000000)
- mathematical_reasoning: 16/16 (1.000000)
- multi_step: 12/12 (1.000000)
- no_tool_required: 4/4 (1.000000)
- question_answering: 10/10 (1.000000)
- unanswerable: 4/4 (1.000000)
- wrong_tool: 8/8 (1.000000)

Failed task ids: none

