import unittest

from ledger import balanced, parse, total

ROWS = [("rent", "1.50"), ("refund", "-0.25"), ("fee", "2.25")]


class LedgerTest(unittest.TestCase):
    def test_parse_keeps_the_descriptions_in_order(self):
        self.assertEqual([d for d, _ in parse(ROWS)], ["rent", "refund", "fee"])

    def test_total_adds_the_amounts(self):
        self.assertEqual(total(parse(ROWS)), 3.5)

    def test_total_of_no_entries_is_zero(self):
        self.assertEqual(total([]), 0)

    def test_balanced_compares_the_total_with_the_expected_one(self):
        self.assertTrue(balanced(parse(ROWS), "3.50"))
        self.assertFalse(balanced(parse(ROWS), "3.51"))
