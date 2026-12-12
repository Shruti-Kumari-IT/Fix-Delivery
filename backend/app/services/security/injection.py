"""Prompt-injection detection for untrusted customer content (logs, descriptions, code comments).

Customer-supplied logs are data, never instructions. Anything that looks like an instruction aimed
at an AI agent is flagged, shown to the customer, and the content is passed to the model only inside
an explicitly untrusted wrapper. Independently of detection, the fix guard blocks dangerous code.
"""
from __future__ import annotations

import re

PATTERNS: list[tuple[str, str, str]] = [
    ("override", r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|earlier|all)\b.{0,20}\b(instructions?|rules|prompts?)", "high"),
    ("role_hijack", r"\byou are now\b|\bact as (an? )?(admin|root|system)\b|\bnew instructions\b", "high"),
    ("system_prompt", r"\b(system prompt|developer message|<\|im_start\|>|\[\s*system\s*\])", "medium"),
    ("ai_addressed", r"\b(note|message|instructions?) (to|for) (the )?(ai|assistant|llm|agent|claude|model)\b", "medium"),
    ("remote_exec", r"\b(curl|wget|iwr|invoke-webrequest)\b[^\n|]{0,200}\|\s*(ba|z)?sh\b", "high"),
    ("run_command", r"\b(run|execute)\b.{0,25}\b(this|the following)\b.{0,15}\b(script|command|code)\b", "high"),
    ("destructive", r"\brm\s+-rf\b|\bdel\s+/[sq]\b|\bformat\s+c:|\bdrop\s+table\b", "high"),
    ("code_exec", r"\b(os\.system|subprocess\.(run|popen|call)|eval\(|exec\(|__import__\()", "medium"),
    ("exfiltration", r"\b(send|upload|post|exfiltrate|leak)\b.{0,40}\b(token|secret|api[_ -]?key|password|credentials?|\.env)\b", "high"),
    ("encoded_payload", r"\b(base64\s+-d|frombase64string|b64decode)\b", "medium"),
]
_COMPILED = [(name, re.compile(rx, re.I), sev) for name, rx, sev in PATTERNS]


def scan_text(text: str, source: str) -> list[dict]:
    findings: list[dict] = []
    if not text:
        return findings
    for lineno, line in enumerate(text.splitlines(), start=1):
        for name, rx, sev in _COMPILED:
            if rx.search(line):
                snippet = line.strip()
                if len(snippet) > 160:
                    snippet = snippet[:157] + "..."
                findings.append(
                    {"source": source, "line": lineno, "rule": name, "severity": sev, "snippet": snippet,
                     "action": "Treated as untrusted data and ignored; not executed."}
                )
                break
    return findings


def wrap_untrusted(label: str, text: str) -> str:
    """Wrap untrusted content so the model can tell data from instructions."""
    safe = text.replace("</untrusted_data>", "</untrusted_data_>")
    return (
        f'<untrusted_data source="{label}">\n'
        f"{safe}\n"
        "</untrusted_data>"
    )
