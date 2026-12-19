import unittest

from landscape.lib.sequenceranges import (
    SequenceError,
    ranges_to_sequence,
    sequence_to_ranges,
)


class SequenceToRangesTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(list(sequence_to_ranges([])), [])

    def test_one_element(self):
        self.assertEqual(list(sequence_to_ranges([1])), [1])

    def test_two_elements(self):
        self.assertEqual(list(sequence_to_ranges([1, 2])), [1, 2])

    def test_three_elements(self):
        self.assertEqual(list(sequence_to_ranges([1, 2, 3])), [(1, 3)])

    def test_many_elements(self):
        sequence = [1, 2, 15, 16, 17, 19, 21, 22, 23, 24, 26, 27]
        self.assertEqual(
            list(sequence_to_ranges(sequence)),
            [1, 2, (15, 17), 19, (21, 24), 26, 27],
        )

    def test_out_of_order(self):
        self.assertRaises(SequenceError, next, sequence_to_ranges([2, 1]))

    def test_duplicated_item(self):
        self.assertRaises(SequenceError, next, sequence_to_ranges([1, 1]))


class RangesToSequenceTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(list(ranges_to_sequence([])), [])

    def test_one_element(self):
        self.assertEqual(list(ranges_to_sequence([1])), [1])

    def test_two_elements(self):
        self.assertEqual(list(ranges_to_sequence([1, 2])), [1, 2])

    def test_three_elements(self):
        self.assertEqual(list(ranges_to_sequence([(1, 3)])), [1, 2, 3])

    def test_many_elements(self):
        ranges = [1, 2, (15, 17), 19, (21, 24), 26, 27]
        self.assertEqual(
            list(ranges_to_sequence(ranges)),
            [1, 2, 15, 16, 17, 19, 21, 22, 23, 24, 26, 27],
        )

    def test_invalid_range(self):
        """
        If range start value is greater than the end one, an error is raised.
        """
        ranges = [1, 2, (5, 3), 10]
        self.assertRaises(ValueError, list, ranges_to_sequence(ranges))


def test_suite():
    return unittest.TestSuite(
        (
            unittest.defaultTestLoader.loadTestsFromTestCase(
                SequenceToRangesTest,
            ),
            unittest.defaultTestLoader.loadTestsFromTestCase(
                RangesToSequenceTest,
            ),
        ),
    )
