import os

import pytest
from jsonschema import Draft202012Validator

from backoffice import BackOffice
from tools import Toolbox


os.environ["NORTHSTAR_TRACER"] = "none"          # tests never write to the project's traces/ folder


def approve_as(staff_id, yes=True):
    """A named person deciding on the approval card."""
    def decide(card):
        decide.cards.append(card)
        return {"approved": yes, "approver_staff_id": staff_id}
    decide.cards = []
    return decide


class Harness:
    """Toolbox + back office; every envelope is checked against the tool's published outputSchema.
    Audits go to a per-test temporary folder, never to the project's traces/."""

    def __init__(self, signed_in_as="STF-103", approver=None, audit_dir=None, **kwargs):
        self.bo = BackOffice(signed_in_as=signed_in_as)
        self.tb = Toolbox(self.bo, approve=approver, audit_dir=audit_dir, **kwargs)
        self._out = {n: Draft202012Validator(d["outputSchema"]) for n, d in self.tb.definitions.items()}

    def run(self, name, args):
        env = self.tb.run(name, args)
        if name in self._out:
            errors = [e.message for e in self._out[name].iter_errors(env)]
            assert not errors, f"{name} envelope breaks its outputSchema: {errors}"
        return env

    def failed(self, env):
        return [r["rule"] for r in env["rules"] if not r["ok"]]

    def routed(self, env):
        return [r["staff_id"] for r in env["route_to"]]


@pytest.fixture
def h(tmp_path):
    return Harness(approver=approve_as("STF-103"), audit_dir=tmp_path)


@pytest.fixture
def make(tmp_path):
    def build(**kwargs):
        kwargs.setdefault("audit_dir", tmp_path)
        return Harness(**kwargs)
    return build
