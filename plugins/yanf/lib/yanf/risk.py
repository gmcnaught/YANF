"""Risk = impact x likelihood (design §8.1). M1 covers the matrix only;
rule-based floors and `yanf risk assess` arrive in a later milestone."""

from .schemas import RISK_LEVELS


def tier(matrix, impact, likelihood):
    """Return the tier for an impact/likelihood pair, or None if either is unset."""
    if impact not in RISK_LEVELS or likelihood not in RISK_LEVELS:
        return None
    row = matrix.get(impact)
    if not row or len(row) != 3:
        return None
    return row[RISK_LEVELS.index(likelihood)]


def task_tier(config, task):
    """The task's effective tier: computed from the matrix when rated, else its stored risk."""
    computed = tier(config.risk_matrix, task.meta.get("impact"), task.meta.get("likelihood"))
    return computed or task.meta.get("risk")
