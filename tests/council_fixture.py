"""Synthetic protocol fixture for existing execution-boundary integration tests."""
from test_council_intelligence import model_reply

def reply(context, decision="approve"):
    value=model_reply(context, "BUY" if decision=="approve" else "NO BUY" if decision=="reject" else "WAIT")
    return value
