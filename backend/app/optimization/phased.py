"""Lexicographic CP-SAT solve: cover every passenger first, then make the trips cheap.

One weighted objective makes the search trade coverage against driving from the start,
and on a small CPU it often runs out of time with passengers left over. Solving for
coverage alone is quick; the second phase keeps that coverage and starts from it.
"""

from ortools.sat.python import cp_model

COVERAGE_SHARE = 0.4
FOUND = (cp_model.OPTIMAL, cp_model.FEASIBLE)


def new_solver(seconds: float, workers: int) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_search_workers = workers
    return solver


def solve_phased(model: cp_model.CpModel, coverage, objective, seconds: float, workers: int):
    """Returns the solver holding the final solution and its status."""
    first_seconds = max(1.0, seconds * COVERAGE_SHARE)
    model.maximize(coverage)
    first = new_solver(first_seconds, workers)
    first_status = first.solve(model)
    if first_status not in FOUND:
        return first, first_status
    if not isinstance(coverage, int):  # an empty day has no coverage variables
        model.add(coverage >= round(first.objective_value))
    model.clear_hints()
    for index, value in enumerate(first.response_proto.solution):
        model.proto.solution_hint.vars.append(index)
        model.proto.solution_hint.values.append(value)
    model.maximize(objective)
    second = new_solver(max(1.0, seconds - first_seconds), workers)
    second_status = second.solve(model)
    if second_status not in FOUND:
        return first, cp_model.FEASIBLE
    # Coverage is proven maximal only if the first phase proved it.
    optimal = first_status == cp_model.OPTIMAL and second_status == cp_model.OPTIMAL
    return second, cp_model.OPTIMAL if optimal else cp_model.FEASIBLE
