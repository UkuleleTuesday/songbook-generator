"""Shape lint findings for people (text) and for scripts (JSON)."""

from collections import Counter

from .model import Finding


def errors(findings: list[Finding]) -> list[Finding]:
    """The findings that break a rule, as opposed to warnings."""
    return [f for f in findings if f.severity == "error"]


def count_line(findings: list[Finding], where: str = "") -> str:
    """``3 issue(s) found<where>.``, noting how many are only warnings."""
    warnings = len(findings) - len(errors(findings))
    note = f" {warnings} of them are warnings, not blockers." if warnings else ""
    return f"{len(findings)} issue(s) found{where}.{note}"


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
        level = "warning: " if f.severity == "warning" else ""
        lines.append(f"  {where:>9}  {f.code} {f.rule:<24} {level}{f.message}{quote}")
    return lines


def json_report(file_id: str, name: str, findings: list[Finding]) -> dict:
    severity = {f.code: f.severity for f in findings}
    return {
        "tab": {
            "id": file_id,
            "name": name,
            "url": f"https://docs.google.com/document/d/{file_id}/edit",
        },
        "count": len(findings),
        "errors": len(errors(findings)),
        "statistics": {
            code: {"rule": rule, "count": count, "severity": severity[code]}
            for (code, rule), count in rule_counts(findings).most_common()
        },
        "findings": [
            {
                "code": f.code,
                "rule": f.rule,
                "severity": f.severity,
                "line": f.line or None,
                "message": f.message,
                "quote": f.quote or None,
            }
            for f in findings
        ],
    }
