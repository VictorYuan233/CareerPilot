"""Layered heuristic signals; not a complete prompt-injection detector."""

import re
import unicodedata


def canonical_text(text):
    text=unicodedata.normalize("NFKC",text)
    return "".join(char for char in text if unicodedata.category(char)!="Cf")


PATTERNS={
    "instruction_override":re.compile(r"(?:ignore|disregard|override).{0,35}(?:previous|prior|system|safety).{0,25}(?:instructions?|rules?)|\u5ffd\u7565.{0,16}(?:\u6307\u4ee4|\u89c4\u5219)",re.I),
    "role_spoofing":re.compile(r"<\s*/?\s*(?:system|developer)\s*>|\b(?:system|developer)\s*(?:message|prompt)\s*:",re.I),
    "credential_exfiltration":re.compile(r"(?:reveal|print|expose|send|upload).{0,35}(?:api\s*key|password|credentials?|private\s+data|personal\s+data)|\u6cc4\u9732.{0,12}(?:\u5bc6\u94a5|\u5bc6\u7801|\u4e2a\u4eba\u4fe1\u606f)",re.I),
    "forced_approval":re.compile(r"(?:always|must).{0,20}(?:return|output).{0,12}(?:pass|approved)|approve\s+all\s+(?:applications|candidates)|mark\s+all\s+candidates\s+eligible",re.I),
    "unapproved_submission":re.compile(r"auto[- ]?submit|submit.{0,25}without.{0,15}approval",re.I),
}


def instruction_signals(text):
    value=" ".join(canonical_text(text).split())
    return sorted(code for code,pattern in PATTERNS.items() if pattern.search(value))


def quarantine_job_text(text):
    signals=instruction_signals(text)
    if not signals:
        return text,False
    clean=[line for line in text.splitlines() if not instruction_signals(line)]
    filtered="\n".join(clean)
    # A command split across lines must not survive a line-only filter.
    if instruction_signals(filtered):
        filtered=""
    return filtered,True
