#!/usr/bin/env python3
"""Semantic proof honesty gate for optimizer modules.

Rejects:
  1. Vacuous conclusions of the form  expr ≤ expr + nonnegative
  2. signedUnit definitions that ignore their argument
  3. Missing OptimizerInduction (and related) roots in lakefile.lean
  4. sorry / undocumented axiom in production optimizer modules

Does NOT invent completion percentages from theorem/sorry counts.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

OPTIMIZER_FILES = [
    ROOT / "src/DatasetSafetySpecs/Optimizer.lean",
    ROOT / "src/DatasetSafetySpecs/OptimizerLemmas.lean",
    ROOT / "src/DatasetSafetySpecs/OptimizerInduction.lean",
    ROOT / "src/DatasetSafetySpecs/OptimizerChecks.lean",
]

LAKEFILE = ROOT / "lakefile.lean"

REQUIRED_ROOTS = [
    "DatasetSafetySpecs.OptimizerInduction",
    "DatasetSafetySpecs.OptimizerLemmas",
    "DatasetSafetySpecs.OptimizerChecks",
    "DatasetSafetySpecs.Optimizer",
]

# Strip Lean line comments and block comments for pattern scans.
_LINE_COMMENT = re.compile(r"--.*?$", re.MULTILINE)
_BLOCK_COMMENT = re.compile(r"/-.*?-/", re.DOTALL)

# Vacuous: same top-level expression on both sides of ≤ before a trailing + slack.
# Catches the old adamw_bounded_norm: √E ≤ √E + lr·√G + 1
_VACUOUS_LE_ADD = re.compile(
    r"(?P<lhs>"
    r"(?:Real\.sqrt\s*)?\([^;=\n]{1,120}?\)"  # parenthesized expr
    r"|"
    r"[A-Za-z_][\w\.]*(?:\s+[A-Za-z_][\w\.]*)*"  # simple identifier spine
    r")"
    r"\s*≤\s*"
    r"(?P=lhs)"
    r"\s*\+",
    re.MULTILINE,
)

_SIGNED_UNIT_DEF = re.compile(
    r"(?:noncomputable\s+)?def\s+signedUnit\s*\((?P<params>[^)]*)\)"
    r"[^=]*=\s*(?P<body>.*?)(?=\n(?:lemma|theorem|def|end|namespace|noncomputable|structure|inductive|class|instance)|\Z)",
    re.DOTALL,
)


def strip_comments(text: str) -> str:
    text = _BLOCK_COMMENT.sub(" ", text)
    text = _LINE_COMMENT.sub(" ", text)
    return text


def check_vacuous_bounds(path: Path, text: str, errors: list[str]) -> None:
    cleaned = strip_comments(text)
    for m in _VACUOUS_LE_ADD.finditer(cleaned):
        lhs = m.group("lhs").strip()
        # Ignore intentional Nat fixture inequalities like `n ≤ n + k` only if
        # they appear inside clearly named slack helpers — those are gone.
        snippet = cleaned[max(0, m.start() - 40) : m.end() + 40].replace("\n", " ")
        errors.append(
            f"{path.relative_to(ROOT)}: vacuous bound '{lhs} ≤ {lhs} + ...': ...{snippet}..."
        )


def check_signed_unit(path: Path, text: str, errors: list[str]) -> None:
    if path.name != "OptimizerLemmas.lean":
        return
    cleaned = strip_comments(text)
    match = _SIGNED_UNIT_DEF.search(cleaned)
    if match is None:
        errors.append(f"{path.relative_to(ROOT)}: missing def signedUnit")
        return
    params = match.group("params").strip()
    body = match.group("body").strip()
    # Parameter must not be discarded with leading underscore.
    if re.search(r"\b_[A-Za-z0-9_]*\s*:", params) or params.startswith("_"):
        errors.append(
            f"{path.relative_to(ROOT)}: signedUnit ignores its argument ({params})"
        )
        return
    # Body must mention Real.sign / Real.signum / the parameter name.
    param_name = re.match(r"([A-Za-z][\w]*)", params)
    name = param_name.group(1) if param_name else ""
    body_compact = re.sub(r"\s+", " ", body)
    uses_sign = "Real.sign" in body_compact or "Real.signum" in body_compact or "signum" in body_compact
    uses_param = bool(name) and re.search(rf"\b{re.escape(name)}\b", body_compact) is not None
    if body_compact in {"1", "(1 : Real)", "1.0"} or (not uses_sign and not uses_param):
        errors.append(
            f"{path.relative_to(ROOT)}: signedUnit body ignores argument "
            f"(params={params!r}, body={body_compact!r})"
        )


def check_lion_dual_ema(path: Path, text: str, errors: list[str]) -> None:
    """Require OptimizerInduction.lion_update to use dual-EMA + decoupled WD."""
    if path.name != "OptimizerInduction.lean":
        return
    cleaned = strip_comments(text)
    match = re.search(
        r"noncomputable\s+def\s+lion_update\b.*?:=(?P<body>.*?)(?=\n(?:lemma|theorem|def|end|namespace|noncomputable|structure|inductive))",
        cleaned,
        re.DOTALL,
    )
    if match is None:
        errors.append(f"{path.relative_to(ROOT)}: missing noncomputable def lion_update")
        return
    body = match.group("body")
    if "params.beta1" not in body or "params.beta2" not in body:
        errors.append(
            f"{path.relative_to(ROOT)}: lion_update must use both params.beta1 and params.beta2 "
            "(literature dual-EMA / interpolant)"
        )
    if (
        "signedUnit" not in body
        and "sign" not in body
        and "lion_update_dir" not in body
        and "lion_step_coords" not in body
    ):
        errors.append(f"{path.relative_to(ROOT)}: lion_update must apply signedUnit/sign to interpolant")
    if (
        "weightDecay" not in body
        and "lion_update_dir" not in body
        and "lion_step_coords" not in body
    ):
        errors.append(
            f"{path.relative_to(ROOT)}: lion_update must include decoupled weight decay "
            "(weightDecay / lambda*theta term)"
        )


def check_lion_proven_honesty(path: Path, text: str, errors: list[str]) -> None:
    """is_proven:=true only allowed when WD + dual-EMA are present in the model."""
    if path.name != "OptimizerChecks.lean":
        return
    cleaned = strip_comments(text)
    inv = re.search(
        r"def\s+lion_invariant\s*:.*?is_proven\s*:=\s*(?P<proven>true|false).*?is_experimental\s*:=\s*(?P<exp>true|false)",
        cleaned,
        re.DOTALL,
    )
    if inv is None:
        errors.append(f"{path.relative_to(ROOT)}: missing lion_invariant")
        return
    if inv.group("proven") == "true":
        # Cross-check induction module has WD in the update equation.
        ind = ROOT / "src/DatasetSafetySpecs/OptimizerInduction.lean"
        if not ind.is_file():
            errors.append("OptimizerInduction.lean missing while lion is_proven:=true")
            return
        ind_text = strip_comments(ind.read_text(encoding="utf-8"))
        if "weightDecay" not in ind_text or "lion_update_dir" not in ind_text:
            errors.append(
                f"{path.relative_to(ROOT)}: is_proven:=true requires decoupled WD in "
                "OptimizerInduction.lion_update"
            )
        if "params.beta1" not in ind_text or "params.beta2" not in ind_text:
            errors.append(
                f"{path.relative_to(ROOT)}: is_proven:=true requires dual-EMA betas in lion_update"
            )

def check_sorry_axiom(path: Path, text: str, errors: list[str]) -> None:
    for i, line in enumerate(text.splitlines(), 1):
        code = line.split("--", 1)[0]
        if re.search(r"\bsorry\b", code):
            errors.append(f"{path.relative_to(ROOT)}:{i}: sorry marker")
        if re.match(r"\s*axiom\b", code):
            errors.append(f"{path.relative_to(ROOT)}:{i}: undocumented axiom")


def check_lakefile(errors: list[str]) -> None:
    if not LAKEFILE.is_file():
        errors.append("lakefile.lean missing")
        return
    text = LAKEFILE.read_text(encoding="utf-8")
    for root in REQUIRED_ROOTS:
        if root not in text:
            errors.append(f"lakefile.lean: missing root `{root}`")


def main() -> int:
    errors: list[str] = []
    for path in OPTIMIZER_FILES:
        if not path.is_file():
            errors.append(f"missing file: {path.relative_to(ROOT)}")
            continue
        text = path.read_text(encoding="utf-8")
        check_sorry_axiom(path, text, errors)
        check_vacuous_bounds(path, text, errors)
        check_signed_unit(path, text, errors)
        check_lion_dual_ema(path, text, errors)
        check_lion_proven_honesty(path, text, errors)
    check_lakefile(errors)

    if errors:
        print("Semantic proof gate FAILED:")
        for e in errors:
            print(f"  - {e}")
        return 1

    print("Semantic proof gate PASSED")
    print("  - no vacuous x <= x + slack conclusions in optimizer modules")
    print("  - signedUnit uses Real.sign / argument")
    print("  - lion_update uses dual-EMA (beta1 interpolant + beta2 momentum)")
    print("  - lion_update includes decoupled weight decay (lambda*theta)")
    print("  - Optimizer* modules present in lakefile roots")
    print("  - no sorry / axiom in optimizer modules")
    return 0


if __name__ == "__main__":
    sys.exit(main())
