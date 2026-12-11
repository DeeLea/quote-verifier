# QuoteVerifier

**QuoteVerifier** is a GenLayer intelligent contract that answers a different
question from 'is this claim true?': **did this speaker actually say or write
these words?** It is an on-chain quote-attribution oracle. A sentence can be
perfectly true and still be a lie when it is pinned on the wrong person -
QuoteVerifier checks the *attribution*, not the truth of the sentence.

Submitted to the GenLayer Builders program as an **Intelligent Contract**
contribution.

## Why it exists

Misattributed quotes are one of the oldest tricks on the internet: a real
quote with a fake author, a paraphrase presented as a verbatim line, or a
sentence that was never said at all. Fact-checkers verify *claims*;
QuoteVerifier verifies *provenance*. It complements claim-checking contracts
such as [ClaimVerifier](https://github.com/DeeLea/factcheck-oracle) instead of
duplicating them.

## How it works

1. **Submit** - anyone calls `submit_quote(speaker, quote, context, source_url)`.
   The contract normalises whitespace, validates the inputs, and stores the
   quote as `PENDING`. Submitting the same speaker + quote pair twice returns
   the existing id (deduplication).
2. **Evaluate** - anyone calls `evaluate_quote(quote_id)`. Validators search
   the web for the exact wording together with the speaker's name, then reach
   consensus with `gl.eq.principle.prompt_comparative` (threshold 0.66).
   The leader must return only a JSON object with `verdict`, `confidence`
   (0-1) and `evidence`.
3. **Read** - `get_verdict(quote_id)` / `get_quote(quote_id)` return the
   result on-chain. A quote that is already resolved is never re-evaluated
   (idempotent).

### Verdicts

| Verdict | Meaning |
| --- | --- |
| `ATTRIBUTED` | Reliable sources confirm the speaker said or wrote these words. |
| `MISATTRIBUTED` | The evidence shows the words belong to someone else, or were invented. |
| `UNVERIFIED` | No reliable source confirms or denies the attribution. |
| `PENDING` | Submitted, not yet evaluated. |

A leader reply that is not valid JSON, or that names an unknown verdict, is
treated as `UNVERIFIED` instead of failing the transaction - attribution
must never fail loudly just because a model rambled.

## Contract API

Contract: `contracts/quote_verifier.py` (GenLayer, Python).

| Method | Type | Description |
| --- | --- | --- |
| `submit_quote(speaker, quote, context, source_url)` | write | Submit a quote; returns its id. |
| `evaluate_quote(quote_id)` | write | Resolve a quote through validator consensus. |
| `get_quote(quote_id)` | view | Full record (speaker, quote, context, source, submitter, timestamps, verdict, confidence, evidence). |
| `get_verdict(quote_id)` | view | quote_id, verdict, confidence, evidence, resolved_at, resolved_by. |
| `list_quotes()` | view | All submitted quotes, newest first. |

Input limits: speaker max 200 chars, quote max 2000 chars, context max 1000
chars, source_url max 500 chars. Empty speaker or quote is rejected.

## Example

```python
# 1. Submit a famous line and its alleged author.
quote_id = contract.submit_quote(
    speaker='Albert Einstein',
    quote='The definition of insanity is doing the same thing over and over again and expecting different results.',
    context='Widely shared on social media as an Einstein quote.',
    source_url='https://example.com/post-with-the-quote',
)

# 2. Let the validators check the attribution.
verdict = contract.evaluate_quote(quote_id)
# -> {'quote_id': 1, 'verdict': 'MISATTRIBUTED', 'confidence': 0.92, 'evidence': '...'}
```

(The line above is a classic misattribution: there is no reliable evidence
Einstein ever said it. That is exactly the case QuoteVerifier is built for.)

## Repository layout

```
quote-verifier/
  contracts/quote_verifier.py       # The intelligent contract
  tests/stub_genlayer.py            # Minimal stand-in for the genlayer package
  tests/test_quote_verifier.py      # Offline tests (pytest)
  requirements.txt
  .gitignore
  README.md
```

## Tests

The contract is tested offline with `pytest` against a small stub of the
`genlayer` package (see `tests/stub_genlayer.py`). The stub makes
nondeterministic calls return canned values, so the tests exercise the
contract logic - validation, deduplication, parsing and idempotency - without
a live node.

```bash
pip install -r requirements.txt
python -m pytest tests/ -v
```

Covered: id assignment and `PENDING` defaults, rejection of empty or
over-long inputs, duplicate submission returning the same id, `ATTRIBUTED` /
`MISATTRIBUTED` / `UNVERIFIED` outcomes from the leader, graceful handling
of non-JSON leader output, idempotent re-evaluation, and errors for unknown
ids.

Note: these tests live in this repository only. They were not executed as
part of an automated CI run; run them locally with the command above.

## Deployment

Deploy from [GenLayer Studio](https://studio.genlayer.com): create a new
contract, paste `contracts/quote_verifier.py`, pick a network (GenLayer
Studio local simnet, or Bradbury / Clarke testnet), click **Run**, then deploy
and call `submit_quote` -> `evaluate_quote` -> `get_verdict` from the Run and
Debug panel.

**Deployment status (2026-12-12):** deployment is in progress. The contract
is written and ready, but the first deploy attempt was blocked by the Studio
backend: the anonymous API rate limit (500 requests/hour) was exhausted and
the local simnet reported zero validators, so the contract schema could not
be loaded at that time. The on-chain address and deployment transaction will
be added here once the deploy lands.

## Design decisions

- **Attribution, not truth.** The evaluation prompt explicitly says to verify
  the attribution, not whether the sentence is true. A true sentence with a
  fake author is `MISATTRIBUTED`.
- **Exact-phrase search.** The web search query wraps the quote in quotes and
  adds the speaker's name, so results match the wording, not just the topic.
- **Defensive parsing.** `_parse_result` extracts the first JSON object from
  the leader reply, clamps confidence to [0, 1], truncates evidence to 500
  chars, and falls back to `UNVERIFIED` on any parsing failure.
- **Deduplication by (speaker, quote).** The same claim about the same speaker
  is one entry, whoever submits it.
- **Idempotency.** Once a quote is resolved, `evaluate_quote` returns the
  stored verdict without spending another consensus round.

## Related work

- [ClaimVerifier](https://github.com/DeeLea/factcheck-oracle) - the sibling
  contract that checks whether a claim is *true*; QuoteVerifier checks
  whether a quote is *really theirs*.

## License

MIT.
