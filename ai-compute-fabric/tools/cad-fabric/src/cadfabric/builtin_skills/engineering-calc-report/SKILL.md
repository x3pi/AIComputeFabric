---
name: engineering-calc-report
description: Formal engineering calculation report structure for verifiable design packages — PASS/FAIL summary with margins of safety, sourced SI inputs, conservative assumptions, symbolic + substituted equations, and audit traceability.
license: MIT
metadata:
  audience: director
---

# Engineering Calculation Report Standards

Use this skill when producing formal calculation packages, verification notes, or expanding `calc_report.md` and `research.md` for human engineering review.

## 1. Required Report Structure

1. **Header block**: Title, document ID, revision, project, units (`mm, N, kN, MPa, kg, deg`), governing standards.
2. **Objective**: One concise paragraph stating what component or assembly behavior is verified and against which acceptance criteria.
3. **Summary of Results (First Table)**: Every check ID, criterion description, calculated demand, allowable limit, Margin of Safety (`MS`), Safety Factor (`SF`), and explicit `PASS` / `FAIL`.
4. **Inputs & Sources**: Parameter table listing value, unit, and source (specification line, catalog datasheet, material standard, or flagged design assumption).
5. **Assumptions & Conservatism**: Numbered boundary-condition, load-distribution, and friction assumptions, noting whether each is conservative.
6. **Method & Analytical Equations**: For each check, state the governing formula, substituted numeric values with units, final result, and standard/clause reference.
7. **Sensitivity & Limitations**: Identify dominant parameters (wall thickness, span, friction coefficient) and scope limits (e.g., linear elastic only, quasi-static screening).

## 2. Margin & Traceability Discipline

- Always report **Margin of Safety**: `MS = allowable / (applied * SF_req) - 1.0` (`MS >= 0.0` required to pass), or `SF_actual = allowable / applied` alongside the required safety factor `SF_req`.
- Compute every reported value programmatically inside `calc.py` (`englib.CalcSuite`); never copy unverified mental math into prose. Keep parameter names (`suite.set_param(...)`) identical between `calc.py`, `spec.md`, and `plan.py`.

