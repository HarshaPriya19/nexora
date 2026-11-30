# Routing

The router answers one question: which configured tier should serve this text under this policy? It returns a `RoutingDecision` with the provider, model, tier, policy, task category, complexity, rationale, timestamp, and the signals that fired.

The engine lives in `app/routing/engine.py`. It does not import the web framework or the database. An explicit `model` on the request uses policy `explicit` and does not reclassify the text into a different model.

## Classifier

`classify()` in `app/routing/classifiers.py` scans the user text in a fixed order. The first matching category wins. It records signals such as `code`, `math`, `knowledge_lookup`, `multi_step_connector`, `tool_constraint`, and `chars:<n>`.

| Order | Signal | Category | Starting complexity |
| --- | --- | --- | --- |
| 1 | Code fence or a line starting with `def `, `class `, `function `, `import `, `from ` | `code` | medium |
| 2 | `then` plus both a calculation and a knowledge key | `multi_step` | high |
| 3 | Both a calculation and a knowledge key, without that sequence | `ambiguous_tool` | high |
| 4 | "do not use tools" | `constraint` | high if math or a key is present, otherwise low |
| 5 | "json" and "schema" or "structured" | `structured` | medium |
| 6 | `Calculate \`...\`` or a follow-up arithmetic phrase | `mathematical_reasoning` | medium if the expression contains `(`, otherwise low |
| 7 | A knowledge key in backticks | `knowledge_retrieval` | low |
| 8 | Phrases such as "step by step" or "explain why" | `reasoning` | high if two markers match, otherwise medium |
| 9 | Anything else | `chat` | low |

After the category is chosen, length can raise complexity. At least `high_complexity_chars` (900) becomes high. At least `medium_complexity_chars` (400) raises low to medium. It does not lower a category that is already high.

Only user message text is classified. The agent system prompt names the tools, and classifying that prompt would mark every agent call as a tool task.

This is a heuristic. It will misread unusual wording. That is acceptable because the decision string tells you which rule fired, and the tests lock the wordings the benchmark uses. It is not a classifier trained on data, and there is no accuracy claim against open-ended human prompts.

A later model-based router can replace `classify()` or sit beside it. `RoutingEngine.decide()` is the function the gateway calls. The HTTP layer would not change.

## Policies

`config/routing.json` holds the thresholds and the policy tables. `select_tier()` applies them.

**Cost.** Stay on `cheap` unless `features.complexity` is in `cost.escalate_when_complexity_in`. The shipped list is empty, so every cost-policy request uses the cheap model. Putting `"high"` in that list would escalate hard tasks without a code change.

**Quality.** Always the tier named by `quality.tier`, which is `strong`.

**Balanced.** If `category_overrides` contains the category, use that tier. Shipped overrides: `code` and `structured` go to `strong`. Otherwise use `tiers_by_complexity`: low and medium to `cheap`, high to `strong`.

The catalog then picks the enabled model in that tier with the lowest priority number. Mock models use priority 100 so a real provider, when you allow it, is preferred over the mock. With the default allowlist only the mock exists, so cheap is `mock-small` and strong is `mock-large`.

## What the mock does with the tier

The mock is not a model. `app/providers/mock_policy.py` is the behavior the benchmark measures.

- Both tiers can call the calculator or the knowledge tool.
- The cheap tier cannot chain tools. After one observation it answers from that observation.
- If a task mentions both math and a knowledge key, the cheap tier calls knowledge. The strong tier calculates, unless the task says to look up a key and then do arithmetic.
- If the task says "do not use tools", the strong tier obeys. The cheap tier still reaches for a tool when it sees both signals.
- Neither tier reads the knowledge base on its own. A lookup value appears only in a tool result.

Those rules are why, in the measured mock run, `balanced` matched `quality` on pass rate while sending 44 of 68 tasks to `mock-small`. The 24 tasks that need the strong fixture are the 12 multi-step tasks, the 8 distractors, and the 4 tool-temptation tasks.

## How to inspect a decision

`POST /v1/route` with a `routing_policy` and messages. The response includes `rationale` and `signals`. It does not call a provider and does not insert a usage row.

Changing a threshold in `config/routing.json` changes behavior on the next process start. The policy function does not hardcode "if the prompt contains the word multiply, use the large model."
