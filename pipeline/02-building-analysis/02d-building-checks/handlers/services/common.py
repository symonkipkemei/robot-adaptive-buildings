"""Helpers shared by two or more services handlers."""

from handlers.base import FAIL, Finding, PASS, Proposal, Result


def presence(pattern, what, proposal):
    """A facility found by room name: present passes; absent fails, with what it would take."""
    def evaluate(rule, ctx):
        found = [r for r in ctx.rooms if pattern.search(r["name"] or "")]
        if found:
            return Result(PASS, f"{len(found)} {what}", [Finding(r["name"], r["id"], r["storey"], verdict="pass") for r in found],
                          ["found by room name only"], dict(population=len(found)))
        return Result(FAIL, f"no {what}", [Finding(f"no {what} by room name")], ["found by room name only"],
                      dict(population=0), [Proposal(proposal)])
    return evaluate
