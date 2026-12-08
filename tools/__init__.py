"""Northstar tools: deterministic, guarded tools over the back office, defined in JSON Schema.

    from backoffice import BackOffice
    from tools import Toolbox
    tb = Toolbox(BackOffice(signed_in_as="STF-103"), approve=lambda card: {...})
    tb.run("assess_excursion", {"shipment_id": "SHP-9002"})
"""
__all__ = ["Toolbox", "Refused"]


def __getattr__(name):
    if name == "Toolbox":
        from .registry import Toolbox
        return Toolbox
    if name == "Refused":
        from .errors import Refused
        return Refused
    raise AttributeError(name)
