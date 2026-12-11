"""QuoteVerifier — on-chain quote-attribution oracle for GenLayer.

Problem
-------
Fake quotes travel faster than real ones. A striking sentence is
attributed to a famous person, a scientist, or a founder, and within
hours it is screenshotted, reposted, and quoted as fact — even when
the person never said it. Claim-verification alone does not catch
this: the sentence itself may be true, while the *attribution* is
false. QuoteVerifier checks the attribution, not the sentence.
"""
What it does
------------
1. ``submit_quote`` records a (speaker, quote) pair on-chain,
   optionally with context (where it was allegedly said) and a
   source URL (where the quote was found).
2. ``evaluate_quote`` asks GenLayer validators to search the web for
   the exact wording together with the speaker's name, then reach
   consensus on whether the speaker actually said or wrote it.
3. ``get_verdict`` returns the consensus verdict:
   ``ATTRIBUTED`` / ``MISATTRIBUTED`` / ``UNVERIFIED`` / ``PENDING``,
   plus a confidence score and a short evidence summary.

Design notes
------------
* Attribution is a *different question* from truth. The leader prompt
  therefore asks only "did this person say/write this?", never
  "is the quoted sentence true?". A true sentence falsely
  attributed to someone is MISATTRIBUTED.
* The same GenVM rules as any GenLayer contract apply: every
  ``gl.nondet.*`` call lives inside the ``nondet`` closure and no
  storage write happens inside it; the verdict is written only
  after consensus returns.
* Verdicts are normalised defensively: any unexpected leader output
  becomes UNVERIFIED rather than failing the transaction.
"""

import json
import re

from genlayer import *


VERDICTS = ("ATTRIBUTED", "MISATTRIBUTED", "UNVERIFIED", "PENDING")

# Input-size guards (bytes) — keep storage bounded and prompts focused.
MAX_SPEAKER_LEN = 200
MAX_QUOTE_LEN = 2000
MAX_CONTEXT_LEN = 1000
MAX_SOURCE_URL_LEN = 500


def _clean(text: str) -> str:
    """Collapse whitespace and strip the value."""
    return re.sub(r"\s+", " ", (text or "").strip())

class QuoteVerifier(gl.Contract):
    def __init__(self):
        # quote_id -> dict(speaker, quote, context, source_url,
        #                  submitter, submitted_at, verdict, confidence,
        #                  evidence, resolved_at, resolved_by)
        self.quotes = {}
        # Normalised (speaker, quote) pair -> quote_id, for duplicates.
        self._quote_index = {}
        self._next_id = 1

    @gl.public.write
    def submit_quote(
        self,
        speaker: str,
        quote: str,
        context: str = "",
        source_url: str = "",
    ) -> int:
        speaker = _clean(speaker)
        quote = _clean(quote)
        context = _clean(context)
        source_url = _clean(source_url)
        if not speaker or not quote:
            raise ValueError("speaker and quote are required")
        if len(speaker) > MAX_SPEAKER_LEN:
            raise ValueError("speaker is too long")
        if len(quote) > MAX_QUOTE_LEN:
            raise ValueError("quote is too long")
        if len(context) > MAX_CONTEXT_LEN:
            raise ValueError("context is too long")
        if len(source_url) > MAX_SOURCE_URL_LEN:
            raise ValueError("source_url is too long")

        key = speaker.lower() + "\u0000" + quote.lower()
        if key in self._quote_index:
            return self._quote_index[key]

        quote_id = self._next_id
        self._next_id += 1
        self.quotes[quote_id] = {
            "speaker": speaker,
            "quote": quote,
            "context": context,
            "source_url": source_url,
            "submitter": gl.message.sender_account,
            "submitted_at": gl.block.timestamp,
            "verdict": "PENDING",
            "confidence": 0.0,
            "evidence": "",
            "resolved_at": 0,
            "resolved_by": "",
        }
        self._quote_index[key] = quote_id
        return quote_id
    @gl.public.write
    def evaluate_quote(self, quote_id: int) -> dict:
        """Resolve a submitted quote through validator consensus.

        Validators search the web for the exact wording together
        with the speaker's name, then the leader model judges the
        attribution from the returned evidence. The verdict written
        on-chain is the consensus result, never one validator's
        private guess.
        """
        if quote_id not in self.quotes:
            raise ValueError("unknown quote id")
        record = self.quotes[quote_id]
        if record["verdict"] != "PENDING":
            # Idempotent: a resolved quote keeps its verdict.
            return self.get_verdict(quote_id)

        speaker = record["speaker"]
        quote = record["quote"]
        context = record["context"]
        source_url = record["source_url"]

        def nondet():
            search_query = '"' + quote + '" ' + speaker + " quote"
            evidence = gl.nondet.web_search(search_query)
            task = (
                "You are verifying the ATTRIBUTION of a quote, not "
                "whether the quoted sentence is true. "
                "Speaker: " + speaker + ". "
                "Quote: \"" + quote + "\". "
                + ("Alleged context: " + context + ". " if context else "")
                + (
                    "It was found at: " + source_url + ". "
                    if source_url
                    else ""
                )
                + "Using the web-search evidence, decide whether "
                "this speaker actually said or wrote these words. "
                "Return ONLY a JSON object with exactly these keys: "
                '"verdict": one of ATTRIBUTED, MISATTRIBUTED, '
                "UNVERIFIED; "
                '"confidence": a number between 0 and 1; "
                '"evidence": a one- or two-sentence summary naming '
                "the strongest source found (or stating that no "
                "reliable source was found). "
                "Use MISATTRIBUTED only when the evidence shows "
                "the words belong to someone else or were invented. "
                "Use UNVERIFIED when no reliable source confirms "
                "or denies the attribution."
            )
            result = gl.eq.principle.prompt_comparative(
                [evidence], task, consensus_threshold=0.66
            )
            return json.dumps({"result": result})

        result = json.loads(gl.nondet.exec(nondet))
        verdict, confidence, evidence = self._parse_result(result["result"])
        record["verdict"] = verdict
        record["confidence"] = confidence
        record["evidence"] = evidence
        record["resolved_at"] = gl.block.timestamp
        record["resolved_by"] = gl.message.sender_account
        return self.get_verdict(quote_id)
    @gl.public.view
    def get_quote(self, quote_id: int) -> dict:
        if quote_id not in self.quotes:
            raise ValueError("unknown quote id")
        record = self.quotes[quote_id]
        return {
            "quote_id": quote_id,
            "speaker": record["speaker"],
            "quote": record["quote"],
            "context": record["context"],
            "source_url": record["source_url"],
            "submitter": record["submitter"],
            "submitted_at": record["submitted_at"],
            "verdict": record["verdict"],
            "confidence": record["confidence"],
            "evidence": record["evidence"],
            "resolved_at": record["resolved_at"],
            "resolved_by": record["resolved_by"],
        }

    @gl.public.view
    def get_verdict(self, quote_id: int) -> dict:
        if quote_id not in self.quotes:
            raise ValueError("unknown quote id")
        record = self.quotes[quote_id]
        return {
            "quote_id": quote_id,
            "verdict": record["verdict"],
            "confidence": record["confidence"],
            "evidence": record["evidence"],
            "resolved_at": record["resolved_at"],
            "resolved_by": record["resolved_by"],
        }

    @gl.public.view
    def list_quotes(self) -> list:
        """All submitted quotes, newest first."""
        records = [
            self.get_quote(quote_id)
            for quote_id in sorted(self.quotes, reverse=True)
        ]
        return records

    @staticmethod
    def _parse_result(raw: str) -> tuple:
        """Parse the leader's JSON; fall back to UNVERIFIED."""
        try:
            data = json.loads(QuoteVerifier._extract_json(raw))
            verdict = str(data.get("verdict", "")).strip().upper()
            if verdict not in VERDICTS or verdict == "PENDING":
                verdict = "UNVERIFIED"
            confidence = float(data.get("confidence", 0.0))
            confidence = max(0.0, min(1.0, confidence))
            evidence = str(data.get("evidence", ""))[:500]
            return verdict, confidence, evidence
        except Exception:
            return "UNVERIFIED", 0.0, ""

    @staticmethod
    def _extract_json(raw: str) -> str:
        """Pull the first JSON object out of a possibly chatty reply."""
        start = raw.find("{")
        end = raw.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return "{}"
        return raw[start : end + 1]
