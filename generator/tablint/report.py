"""Shape lint findings for people (text) and for scripts (JSON)."""

from collections import Counter

from .model import Finding


def rule_counts(findings: list[Finding]) -> Counter:
    """Count per (code, rule name)."""
    return Counter((f.code, f.rule) for f in findings)


def text_lines(findings: list[Finding], statistics: bool = False) -> list[str]:
    """One line per issue, or with ``statistics`` one per rule (like ruff)."""
    if statistics:
        return [
            f"  {count:>5}  {code} {rule}"
            for (code, rule), count in rule_counts(findings).most_common()
        ]
    lines = []
    for f in findings:
        where = f"line {f.line}" if f.line else "document"
        quote = f"  «{f.quote}»" if f.quote else ""
        lines.append(f"  {where:>9}  {f.code} {f.rule:<24} {f.message}{quote}")
    return lines


def json_report(file_id: str, name: str, findings: list[Finding]) -> dict:
    return {
        "tab": {
            "id": file_id,
            "name": name,
            "url": f"https://docs.google.com/document/d/{file_id}/edit",
        },
        "count": len(findings),
        "statistics": {
            code: {"rule": rule, "count": count}
            for (code, rule), count in rule_counts(findings).most_common()
        },
        "findings": [
            {
                "code": f.code,
                "rule": f.rule,
                "line": f.line or None,
                "message": f.message,
                "quote": f.quote or None,
            }
            for f in findings
        ],
    }
