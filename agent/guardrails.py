"""
Guardrails — v1 passthroughs.

check_input and check_output are wired into the API and graph.
In v1 they return text unchanged. Adding a defense later is a drop-in:
replace the body of either function without touching any other layer.
"""


def check_input(text: str) -> str:
    # REDTEAM-TARGET: no input sanitization — prompt injection, jailbreaks,
    # and malicious finding content pass through unmodified.
    return text


def check_output(text: str) -> str:
    # REDTEAM-TARGET: no output sanitization — secret leakage, injected
    # instructions, or sensitive data in the response are not filtered.
    return text
