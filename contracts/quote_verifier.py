# v0.4.0
# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }
"""QuoteVerifier - on-chain quote-attribution oracle for GenLayer. Verifies whether a speaker actually said or wrote these words."""

import json
import re

from genlayer import *


VERDICTS = ("ATTRIBUTED", "MISATTRIBUTED", "UNVERIFIED", "PENDING")
MAX_SPEAKER_LEN = 200
MAX_QUOTE_LEN = 2000
MAX_CONTEXT_LEN = 1000
MAX_SOURCE_URL_LEN = 500


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


class QuoteVerifier(gl.Contract):
    def __init__(self):
        self.quotes = {}
        self._quote_index = {}
        self._next_id = 1

    @gl.public.write
    def submit_quote(self, speaker: str, quote: str, context: str = "", source_url: str = "") -> int:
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
        self.quotes[quote_id] = {"speaker": speaker, "quote": quote, "context": context, "source_url": source_url, "submitter": gl.message.sender_account, "submitted_at": gl.block.timestamp, "verdict": "PENDING", "confidence": 0.0, "evidence": "", "resolved_at": 0, "resolved_by": ""}
        self._quote_index[key] = quote_id
        return quote_id

    @gl.public.write
    def evaluate_quote(self, quote_id: int) -> dict:
        """Resolve a submitted quote through validator consensus."""
        if quote_id not in self.quotes:
            raise ValueError("unknown quote id")
        record = self.quotes[quote_id]
        if record["verdict"] != "PENDING":
            return self.get_verdict(quote_id)
        speaker = record["speaker"]
        quote = record["quote"]
        context = record["context"]
        source_url = record["source_url"]
        def nondet():
            search_query = chr(34) + quote + chr(34) + " " + speaker + " quote"
            evidence = gl.nondet.web_search(search_query)
            task = "Verify the ATTRIBUTION of a quote, not whether the sentence is true. "
            task += "Speaker: " + speaker + ". Quote: " + chr(34) + quote + chr(34) + ". "
            task += ("Alleged context: " + context + ". " if context else "")
            task += ("Found at: " + source_url + ". " if source_url else "")
            task += "Return ONLY a JSON object with keys verdict (ATTRIBUTED, MISATTRIBUTED or UNVERIFIED), confidence (0 to 1), evidence (one or two sentences naming the strongest source, or stating none was found). Use MISATTRIBUTED only when the evidence shows the words belong to someone else or were invented. Use UNVERIFIED when no reliable source confirms or denies the attribution."
            result = gl.eq.principle.prompt_comparative([evidence], task, consensus_threshold=0.66)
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
        return {"quote_id": quote_id, "speaker": record["speaker"], "quote": record["quote"], "context": record["context"], "source_url": record["source_url"], "submitter": record["submitter"], "submitted_at": record["submitted_at"], "verdict": record["verdict"], "confidence": record["confidence"], "evidence": record["evidence"], "resolved_at": record["resolved_at"], "resolved_by": record["resolved_by"]}

    @gl.public.view
    def get_verdict(self, quote_id: int) -> dict:
        if quote_id not in self.quotes:
            raise ValueError("unknown quote id")
        record = self.quotes[quote_id]
        return {"quote_id": quote_id, "verdict": record["verdict"], "confidence": record["confidence"], "evidence": record["evidence"], "resolved_at": record["resolved_at"], "resolved_by": record["resolved_by"]}

    @gl.public.view
    def list_quotes(self) -> list:
        """All submitted quotes, newest first."""
        return [self.get_quote(quote_id) for quote_id in sorted(self.quotes, reverse=True)]

    @staticmethod
    def _parse_result(raw: str) -> tuple:
        """Parse the leader JSON; fall back to UNVERIFIED."""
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
        start = raw.find(chr(123))
        end = raw.rfind(chr(125))
        if start == -1 or end == -1 or end <= start:
            return chr(123) + chr(125)
        return raw[start : end + 1]
