import unittest

from textkit import words


class WordsTest(unittest.TestCase):
    def test_splits_on_whitespace(self):
        self.assertEqual(words(" a  b\tc "), ["a", "b", "c"])
