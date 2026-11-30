# Cost calculation

Every chat and every agent model call can produce one usage row. The row stores provider, model, token counts, `token_source`, prices, a cost kind, latency, cache status, retry count, whether fallback was used, the routing policy, and the rationale. It does not store the prompt.

## Token counts

If the provider JSON includes `prompt_tokens` and `completion_tokens`, `token_source` is `actual`.

If the provider omits usage, the adapter fills:

- input tokens = `ceil(len(rendered_messages) / 4)`
- output tokens = `ceil(len(response_text) / 4)`

Empty text is 0. Otherwise the estimate is `(length + 3) // 4` on the Python string, which counts code points, not a vendor tokenizer. `token_source` is `estimated`. The mock provider always uses this path, including the benchmark in `benchmarks/results/`.

Analytics and the chat payload both return `token_source`. An estimate is never rewritten as actual.

## Money

Amounts are integers of micro-USD. 1 USD = 100,000,000 micro-USD. Floating-point binary fractions are not used for the sum.

```text
micro = round_half_up(tokens * price_per_million / 1_000_000 * 100_000_000)
```

`price_per_million` comes from `config/pricing.json` for that model id. Input and output prices are separate. The total is their sum.

Worked examples against the shipped synthetic mock-small rates (0.05 USD input and 0.08 USD output per million tokens):

| Tokens | Side | Exact USD | micro-USD |
| --- | --- | --- | ---: |
| 100 | input | 0.000005 | 500 |
| 1 | input | 0.00000005 | 5 |
| 1,000,000 | output | 0.08 | 8,000,000 |

Half-up matters below one micro-USD. A price of 0.004 USD per million tokens yields 0.4 micro-USD for one token and rounds to 0. A price of 0.005 yields 0.5 and rounds to 1. The unit tests lock both cases. A displayed USD string is `micro / 100_000_000` with no binary float.

## Cost kinds

| Kind | When | Billed in analytics totals |
| --- | --- | --- |
| `computed_from_estimated_tokens` | A price exists and tokens are estimated | yes, if the call succeeded and was not a cache hit |
| `computed_from_provider_tokens` | A price exists and tokens are actual | yes, on the same condition |
| `cache_hit` | The response was served from cache | no, the row stores 0 |
| `not_charged` | The provider call failed | no, the row stores 0 |
| `unpriced` | The model has a null price or is missing from the file | no, the amount is null, not zero |

`billable` is true only for a successful, non-hit row whose kind starts with `computed_`. Analytics sum only billable rows. A missing Groq or Gemini price therefore cannot make spend look like zero.

The shipped file sets mock prices as `synthetic` and `llama3.2` as `local_zero` (0). Groq and Gemini entries are `unset` and null. Write a rate you have checked before you enable those providers and want a dollar figure. Electricity for a local Ollama process is not priced.

Agent runs add the micro-USD of each model call. If any call in the run was estimated, the run's cost kind stays estimated.

## Analytics

`GET /v1/analytics/summary` returns request count, token sums, billable cost, average latency, cache hit rate, failure rate, and fallback rate.

- Failure rate and fallback rate use all rows as the denominator.
- Cache hit rate is hits / (hits + misses). Bypasses are excluded from that rate and reported separately.
- Cost ignores null and non-billable rows.
- `GET /v1/analytics/models` and `GET /v1/analytics/costs` group the same ledger by model and by provider.

Rates are `Decimal` strings with six places, half-up, so the JSON does not contain a binary float artifact.

## Benchmark cost

The comparison report sums `total_cost_micro_usd` on each task score for that policy. The USD column is that sum converted with the same function as the API. The measured mock run's totals are in the README and in `benchmarks/results/comparison.md`. Those dollars are synthetic. They show the routing trade-off the price file was written to expose: `mock-large` is priced much higher than `mock-small` so a policy that avoids the strong tier on easy tasks has a visible numerator. They are not an invoice from a vendor.
