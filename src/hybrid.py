"""HYBRID (neuro-symbolic) pipeline:

    problem text --(LLM formalizer)--> IR --(validation)--> Z3 solver --(presentation)--> answer

This is the main thing your team builds. The plumbing is here; the parts marked TODO(team) are yours.
Suggested order of work:
    1. write FORMALIZER_PROMPT and get formalize() returning sensible IR for one simple problem;
    2. implement validate_ir();
    3. add ONE retry with feedback in solve();
    4. fix run_solver() so that "unique" and "multiple" can be told apart;
    5. (extension) replace the LLM-based present() with deterministic code for some problem types.

See docs/ir.md for the IR format.
"""
import json
from typing import Any, Optional

from pydantic import BaseModel, Field

import ir_solver
import llm
from answer import Answer


class HybridError(Exception):
    """The hybrid pipeline could not produce an answer (recorded by run.py as an error, not as status "none")."""


class IRModel(BaseModel):
    """JSON schema the formalizer must follow. Keep it in sync with docs/ir.md."""
    variables: dict[str, Any]
    all_different: list[list[str]] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    objective: Optional[dict[str, str]] = None


# Compact IR description for the model. You may edit it, but keep it consistent with ir_solver.py.
IR_SPEC = """IR format (JSON):
{
  "variables": {"<name>": [lo, hi]  or  {"values": [v1, v2, ...]}},     integer variables and their domains
  "all_different": [["<name>", ...], ...],                                 groups whose values must all differ
  "constraints": ["<expression>", ...],                                    every expression must be true
  "objective": {"maximize": "<expression>"}  or  {"minimize": "<expression>"}   ONLY for optimisation problems
}
Expressions may use: integer numbers, variable names, + - * // %, == != < <= > >=, and, or, not, abs(), parentheses.
Inside arithmetic a comparison counts as 1 (true) or 0 (false), e.g. "(A == 1) + (B == 1) == 1".
Variable names must be identifiers: letters, digits and underscores only, no spaces."""

SYSTEM = "You translate logic puzzles into a formal constraint representation. You answer only with JSON."

FORMALIZER_PROMPT = """Translate the logic puzzle below into the IR JSON format. Do NOT solve the puzzle; only encode the variables, domains, all_different groups, and constraints.

{ir_spec}

General encoding guidelines:
1. Variable names must be simple identifiers (letters, digits, underscores only; no spaces or hyphens).
2. For ordering / line-up / bookshelf / photo problems (positions 1 to N from left to right):
   - Create one variable per entity with domain [1, N].
   - Add all entity variables to a single "all_different" group.
   - "at one of the two ends": (X == 1) or (X == N).
   - "at the left end": X == 1; "at the right end": X == N; "second from the left": X == 2.
   - "immediately to the right of": A == B + 1; "immediately to the left of": A == B - 1.
   - "next to": abs(A - B) == 1.
   - "somewhere to the left of": A < B; "somewhere to the right of": A > B.
   - "exactly K people/items stand between A and B": abs(A - B) == K + 1.
3. For zebra / grid puzzles (N houses/spots with multiple attribute categories):
   - Create one variable per attribute value with domain [1, N], representing the house/spot number (1..N) that has that value.
   - Add each category's variables as a separate list inside "all_different".
   - If two attributes belong to the same house/spot, write: Attr1 == Attr2.
   - Use the same spatial constraints (==, <, >, abs(A - B) == 1, etc.) on those variables.
4. For knights and knaves puzzles:
   - Create one variable per person with domain [0, 1], where 1 means knight (always tells the truth) and 0 means knave (always lies).
   - Each statement S made by person X becomes the constraint: X == (S).
   - "A and B are both knights": (A == 1) and (B == 1).
   - "A is a knave": A == 0.
   - "A or B is a knight": (A == 1) or (B == 1).
   - "A and B are of different kinds": A != B.
   - "Exactly K of us are knights": (P1 == 1) + (P2 == 1) + ... == K.
5. For optimisation problems:
   - Use binary [0, 1] or integer domains as needed and include "objective": {{"maximize": "..."}} or {{"minimize": "..."}}.
6. Do not invent unsupported functions (only abs() is allowed). Always use == for equality, never =.
7. Include every single clue from the puzzle as a constraint.

Worked example (ordering puzzle):
Puzzle: Three trains leave from platforms 1, 2 and 3: an intercity, a regional and an express, one per platform. The express does not leave from platform 1. The regional leaves from a platform with a lower number than the intercity. The intercity does not leave from platform 3.
IR:
{{
  "variables": {{"Intercity": [1, 3], "Regional": [1, 3], "Express": [1, 3]}},
  "all_different": [["Intercity", "Regional", "Express"]],
  "constraints": ["Express != 1", "Regional < Intercity", "Intercity != 3"]
}}

Puzzle:
{text}
{feedback}"""


def formalize(problem: dict, feedback: Optional[str] = None) -> dict:
    """Ask the model for an IR encoding of the problem. `feedback` = error messages from a previous attempt."""
    fb = f"\nYour previous encoding was rejected:\n{feedback}\nFix these problems.\n" if feedback else ""
    prompt = FORMALIZER_PROMPT.format(ir_spec=IR_SPEC, text=problem["text"], feedback=fb)
    parsed, raw = llm.ask_json(prompt, IRModel, system=SYSTEM)
    return parsed.model_dump(exclude_none=True)


def validate_ir(ir: dict) -> list:
    """Return a list of human-readable error messages; an empty list means the IR is valid."""
    errors = []
    variables = ir.get("variables")
    if not isinstance(variables, dict) or not variables:
        return ["'variables' must be a non-empty dict mapping variable names to domains."]

    for name, dom in variables.items():
        if not isinstance(name, str) or not name.isidentifier():
            errors.append(f"Invalid variable name '{name}': must be a valid identifier.")
        if isinstance(dom, dict):
            vals = dom.get("values")
            if not isinstance(vals, list) or not vals or not all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
                errors.append(f"Variable '{name}' has invalid explicit domain {dom}; expected {{'values': [int, ...]}}.")
        elif isinstance(dom, list) and len(dom) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in dom):
            if dom[0] > dom[1]:
                errors.append(f"Variable '{name}' has invalid range [{dom[0]}, {dom[1]}]: lower bound > upper bound.")
        else:
            errors.append(f"Variable '{name}' has invalid domain {dom}; expected [lo, hi] or {{'values': [...]}}.")

    for grp in ir.get("all_different", []):
        if not isinstance(grp, list):
            errors.append(f"all_different entry {grp} must be a list of variable names.")
            continue
        for g in grp:
            if g not in variables:
                errors.append(f"Unknown variable '{g}' in all_different.")

    if errors:
        return errors

    try:
        zv, cons, conv = ir_solver.build(ir)
        obj = ir.get("objective")
        if obj:
            if not isinstance(obj, dict) or len(obj) != 1:
                errors.append("objective must be a dict with exactly one key: 'maximize' or 'minimize'.")
            else:
                (sense, expr), = obj.items()
                if sense not in ("maximize", "minimize"):
                    errors.append(f"objective key must be 'maximize' or 'minimize', got '{sense}'.")
                else:
                    import ast
                    conv(ast.parse(expr, mode="eval"))
    except (ValueError, SyntaxError, KeyError, TypeError) as e:
        errors.append(str(e))

    return errors


def run_solver(ir: dict) -> dict:
    """Run Z3 on the IR. Returns {"status": ..., "solutions": [...], "objective": ...}.

    limit=2 is enough to distinguish "none" (0), "unique" (1), and "multiple" (>= 2).
    """
    return ir_solver.solve(ir, limit=2)


PRESENT_PROMPT = """A puzzle has been solved by a constraint solver. Rewrite the solver's result in the required
answer format. Do NOT solve the puzzle again - only translate the solver's assignment.

Puzzle:
{text}

Encoding used by the solver:
{ir}

Solver assignment (variable -> value):
{assignment}

{answer_format}"""


def present(problem: dict, ir: dict, result: dict) -> dict:
    """Turn the solver result into the required answer format.

    Provided baseline: the model translates the assignment. This is a weak point - the model can
    introduce errors AFTER the solver. Status and objective are always taken from the solver, never
    from the model. Extension: write deterministic code for problem types where the mapping is obvious.
    """
    status = result["status"]
    if status == "none":
        return Answer(status="none").model_dump()
    prompt = PRESENT_PROMPT.format(text=problem["text"], ir=json.dumps(ir, ensure_ascii=False),
                                   assignment=json.dumps(result["solutions"][0], ensure_ascii=False),
                                   answer_format=problem["answer_format"])
    parsed, raw = llm.ask_json(prompt, Answer)
    return Answer(status=status, solution=parsed.solution, objective=result.get("objective")).model_dump()


def solve(problem: dict) -> dict:
    """Returns {"answer": <Answer as dict>, "trace": {...}}. Raise HybridError if no answer can be produced."""
    trace = {"attempts": []}

    ir = formalize(problem)
    errors = validate_ir(ir)
    trace["attempts"].append({"ir": ir, "errors": errors})

    # One retry with validation error feedback
    if errors:
        ir = formalize(problem, feedback="\n".join(errors))
        errors = validate_ir(ir)
        trace["attempts"].append({"ir": ir, "errors": errors})

    if errors:
        raise HybridError("invalid IR: " + "; ".join(errors))

    try:
        result = run_solver(ir)
    except ValueError as e:                      # the solver rejected the IR
        raise HybridError(f"solver rejected the IR: {e}") from e
    trace["solver"] = {"status": result["status"], "n_solutions": len(result["solutions"]),
                       "objective": result.get("objective"),
                       "first_solution": result["solutions"][0] if result["solutions"] else None}

    answer = present(problem, ir, result)
    return {"answer": answer, "trace": trace}
