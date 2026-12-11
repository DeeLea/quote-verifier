"""Offline tests for QuoteVerifier (``contracts/quote_verifier.py``).

The contract is loaded with ``importlib`` after the stub in
``stub_genlayer.py`` is injected as the ``genlayer`` module. The stub makes
nondeterministic calls return canned values, so these tests exercise the
contract logic - validation, deduplication, leader-output parsing and
idempotency - without a live GenLayer node.

Run from the repository root::

    python -m pytest tests/ -v
"""

import importlib.util
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import stub_genlayer

sys.modules["genlayer"] = stub_genlayer


def load_contract():
    path = os.path.join(os.path.dirname(__file__), "..", "contracts", "quote_verifier.py")
    spec = importlib.util.spec_from_file_location("quote_verifier_under_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["quote_verifier_under_test"] = module
    spec.loader.exec_module(module)
    return module.QuoteVerifier


QuoteVerifier = load_contract()

SPEAKER = "Albert Einstein"
QUOTE = "The definition of insanity is doing the same thing over and over again and expecting different results."


@pytest.fixture
def contract():
    stub_genlayer._Principle.prompt_calls = 0
    stub_genlayer._Nondet.search_calls = 0
    stub_genlayer._Principle.prompt_result = '{"verdict": "UNVERIFIED", "confidence": 0.0, "evidence": ""}'
    stub_genlayer._Nondet.web_search_result = "No reliable source found."
    stub_genlayer.gl.message.sender_account = "0x0000000000000000000000000000000000000001"
    stub_genlayer.gl.block.timestamp = 1000
    return QuoteVerifier()


def submit(contract, speaker=SPEAKER, quote=QUOTE, context="", source_url=""):
    return contract.submit_quote(speaker, quote, context, source_url)


def set_leader(verdict, confidence=0.9, evidence="Quoted in the speaker's collected works."):
    stub_genlayer._Principle.prompt_result = json.dumps(
        {"verdict": verdict, "confidence": confidence, "evidence": evidence}
    )


def test_submit_assigns_id_and_pending_defaults(contract):
    quote_id = submit(contract)
    assert quote_id == 1
    record = contract.get_quote(quote_id)
    assert record["speaker"] == SPEAKER
    assert record["quote"] == QUOTE
    assert record["verdict"] == "PENDING"
    assert record["confidence"] == 0.0
    assert record["evidence"] == ""
    assert record["submitted_at"] == 1000


def test_submit_trims_whitespace_and_counts_ids(contract):
    first = submit(contract, speaker="  Albert Einstein  ", quote="  To be, or not to be.  ")
    second = submit(contract, speaker="Marie Curie", quote="Nothing in life is to be feared.")
    assert first == 1
    assert second == 2
    assert contract.get_quote(first)["speaker"] == "Albert Einstein"
    assert contract.get_quote(first)["quote"] == "To be, or not to be."


def test_submit_rejects_empty_speaker_or_quote(contract):
    with pytest.raises(ValueError):
        submit(contract, speaker="   ")
    with pytest.raises(ValueError):
        submit(contract, quote="")


def test_submit_rejects_oversized_inputs(contract):
    with pytest.raises(ValueError):
        submit(contract, speaker="x" * 201)
    with pytest.raises(ValueError):
        submit(contract, quote="x" * 2001)
    with pytest.raises(ValueError):
        submit(contract, context="x" * 1001)
    with pytest.raises(ValueError):
        submit(contract, source_url="x" * 501)


def test_duplicate_submission_returns_existing_id(contract):
    first = submit(contract)
    again = submit(contract, speaker="albert einstein", quote=QUOTE.lower())
    assert again == first
    assert len(contract.list_quotes()) == 1


def test_different_speaker_is_a_new_quote(contract):
    first = submit(contract)
    second = submit(contract, speaker="Mark Twain")
    assert second != first
    assert second == 2


def test_get_verdict_unknown_id_raises(contract):
    with pytest.raises(ValueError):
        contract.get_verdict(99)
    with pytest.raises(ValueError):
        contract.get_quote(99)
    with pytest.raises(ValueError):
        contract.evaluate_quote(99)


def test_evaluate_attributed(contract):
    set_leader("ATTRIBUTED", 0.95, "The quote appears in the 1929 interview transcript.")
    quote_id = submit(contract)
    verdict = contract.evaluate_quote(quote_id)
    assert verdict["verdict"] == "ATTRIBUTED"
    assert verdict["confidence"] == 0.95
    assert "1929" in verdict["evidence"]
    assert verdict["resolved_at"] == 1000
    assert verdict["resolved_by"] == "0x0000000000000000000000000000000000000001"


def test_evaluate_misattributed(contract):
    set_leader("MISATTRIBUTED", 0.92, "No reliable source links this line to Einstein.")
    quote_id = submit(contract)
    verdict = contract.evaluate_quote(quote_id)
    assert verdict["verdict"] == "MISATTRIBUTED"
    assert verdict["confidence"] == 0.92


def test_evaluate_garbage_leader_output_becomes_unverified(contract):
    stub_genlayer._Principle.prompt_result = "I think maybe the quote is real, not sure."
    quote_id = submit(contract)
    verdict = contract.evaluate_quote(quote_id)
    assert verdict["verdict"] == "UNVERIFIED"
    assert verdict["confidence"] == 0.0


def test_evaluate_unknown_verdict_becomes_unverified(contract):
    set_leader("MAYBE", 0.5, "Unclear.")
    quote_id = submit(contract)
    verdict = contract.evaluate_quote(quote_id)
    assert verdict["verdict"] == "UNVERIFIED"


def test_evaluate_confidence_is_clamped(contract):
    set_leader("ATTRIBUTED", 1.7, "Strong evidence.")
    quote_id = submit(contract)
    verdict = contract.evaluate_quote(quote_id)
    assert verdict["confidence"] == 1.0


def test_evaluate_is_idempotent(contract):
    set_leader("ATTRIBUTED", 0.9, "Confirmed.")
    quote_id = submit(contract)
    first = contract.evaluate_quote(quote_id)
    assert stub_genlayer._Principle.prompt_calls == 1
    set_leader("MISATTRIBUTED", 0.1, "Changed my mind.")
    second = contract.evaluate_quote(quote_id)
    assert second == first
    assert stub_genlayer._Principle.prompt_calls == 1


def test_list_quotes_newest_first(contract):
    submit(contract, speaker="Speaker A", quote="Quote A.")
    submit(contract, speaker="Speaker B", quote="Quote B.")
    submit(contract, speaker="Speaker C", quote="Quote C.")
    quotes = contract.list_quotes()
    assert [q["quote_id"] for q in quotes] == [3, 2, 1]
    assert quotes[0]["speaker"] == "Speaker C"
