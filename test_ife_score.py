"""Run with python3 -m unittest test_ife_score.py."""
import json
from pathlib import Path
import unittest

from ife_score import strict

CASES = {q["key"]: q for q in json.loads(
    Path(__file__).with_name("ife_cases.json").read_text(encoding="utf-8"))}
# Each tuple contains inputs expected to pass and inputs expected to fail.
EXAMPLES = {
    32: (["one two", "a，b"], ["a,b", ","]),
    3595: (["Beautiful petals", "prettymuch"], ["Beauty!", "a PRETTY rose"]),
    281: ([' "one\ntwo" \n', '""'], ['"', '“text”', '"hello" done']),
    3057: (["<<Title>>", "Line\n<<A>>\nB"], ["<< >>", "<<two\nlines>>", "<<>>"]),
    2195: (["* one\n* two\n* three", " -a\n - b\n*c\nextra"],
           ["* a\n* b", "**a**\n* b\n* c", "- a\n- b\n- c\n- d"]),
    1246: (["P.P.S extra", "text p. P. s.\nmore"], ["P.S.", "P.  P. S"]),
}


class TestStrict(unittest.TestCase):
    def test_vectors(self):
        self.assertEqual(set(CASES), set(EXAMPLES))
        for key, (good, bad) in EXAMPLES.items():
            for expected, texts in [(True, good), (False, bad + ["", " \t\n"])]:
                for text in texts:
                    with self.subTest(key=key, text=text):
                        self.assertIs(strict(CASES[key], text), expected)

    def test_no_unchecked_rule(self):
        with self.assertRaises(ValueError):
            strict(dict(instruction_id_list=["unknown"], kwargs=[{}]), "Answer")


if __name__ == "__main__":
    unittest.main()
