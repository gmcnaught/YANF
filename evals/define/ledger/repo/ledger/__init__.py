"""A small ledger: entries with amounts, their total, and a balance check."""

#: A sample statement, as rows of (description, amount text).
SAMPLE = [("coffee", "0.10"), ("stamps", "0.20"), ("parking", "0.30")]


def parse(rows):
    """Entries, as (description, amount), from rows of (description, amount text)."""
    return [(description, float(amount)) for description, amount in rows]


def total(entries):
    """The sum of the entries' amounts."""
    result = 0.0
    for _, amount in entries:
        result += amount
    return result


def balanced(entries, expected):
    """Whether the entries add up to the expected total, given as text."""
    return total(entries) == float(expected)
