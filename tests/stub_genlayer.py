"""Minimal stand-in for the ``genlayer`` package, for offline tests only.

It lets the contract module be imported and exercised without a GenLayer
node. It is NOT a reimplementation of GenVM semantics: nondeterministic
calls simply return the canned values a test configures, and storage is
plain Python state.

Usage (see ``test_quote_verifier.py``)::

    import stub_genlayer
    sys.modules["genlayer"] = stub_genlayer
    # ... then load contracts/quote_verifier.py with importlib ...
"""


class _Public:
    """Decorators for ``@gl.public.write`` / ``@gl.public.view``.

    Offline they are no-ops: they return the function unchanged.
    """

    @staticmethod
    def write(fn):
        return fn

    @staticmethod
    def view(fn):
        return fn


class _Nondet:
    """Canned nondeterministic calls.

    Tests set ``web_search_result`` before calling ``evaluate_quote``.
    ``exec`` simply runs the closure and returns its result.
    """

    web_search_result = "No reliable source found."
    search_calls = 0

    def web_search(self, query):
        type(self).search_calls += 1
        return type(self).web_search_result

    def exec(self, fn):
        return fn()


class _Principle:
    """Canned leader answer for ``prompt_comparative``.

    Tests set ``prompt_result`` to the JSON string the leader should
    return. ``prompt_calls`` counts how many consensus rounds ran.
    """

    prompt_result = '{"verdict": "UNVERIFIED", "confidence": 0.0, "evidence": ""}'
    prompt_calls = 0

    def prompt_comparative(self, evidence, task, consensus_threshold=0.66):
        type(self).prompt_calls += 1
        return type(self).prompt_result


class _Eq:
    def __init__(self):
        self.principle = _Principle()


class _Message:
    sender_account = "0x0000000000000000000000000000000000000001"


class _Block:
    timestamp = 1000


class _Gl:
    Contract = object
    public = _Public()
    nondet = _Nondet()
    eq = _Eq()
    message = _Message()
    block = _Block()


# ``from genlayer import *`` in the contract binds this name.
gl = _Gl()

__all__ = ["gl"]
