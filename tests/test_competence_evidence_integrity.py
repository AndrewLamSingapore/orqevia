"""Regression tests for evidence-bound competence and transfer claims."""

import unittest

from app.competence_frontier import (
    CapabilityEvidence,
    CapabilityRecord,
    CompetenceState,
    classify_capability,
    evaluate_transfer,
)


SHA = "a" * 40


class CompetenceEvidenceIntegrityTests(unittest.TestCase):
    def evidence(self, identity, independent, held_out, transfer, retained, current=True):
        return CapabilityEvidence(identity, independent, held_out, transfer, retained, current, SHA)

    def classify(self, *evidence):
        record = CapabilityRecord(
            "c", "candidate", CompetenceState.LEARNING, "LAB", evidence=evidence, last_verified=10
        )
        return classify_capability(record, now=10)

    def test_unrelated_records_cannot_combine_into_mastery(self):
        self.assertEqual(
            self.classify(
                self.evidence("independent", True, False, 0, False),
                self.evidence("transfer", False, True, 7, True),
            ),
            CompetenceState.LEARNING,
        )

    def test_current_joint_evidence_can_establish_mastery(self):
        self.assertEqual(self.classify(self.evidence("joint", True, True, 5, True)), CompetenceState.MASTERED)

    def test_independent_low_transfer_only_establishes_capable(self):
        self.assertEqual(
            self.classify(
                self.evidence("independent", True, False, 1, False),
                self.evidence("transfer", False, True, 7, True),
            ),
            CompetenceState.CAPABLE,
        )

    def test_conflicting_evidence_identity_requires_revalidation(self):
        self.assertEqual(
            self.classify(
                self.evidence("same", True, True, 5, True),
                self.evidence("same", True, True, 5, True, current=False),
            ),
            CompetenceState.NEEDS_REVALIDATION,
        )

    def test_evidence_flags_and_transfer_levels_are_literal_types(self):
        for args in (("x", 1, True, 5, True), ("x", True, True, True, True), ("", True, True, 5, True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.evidence(*args)

    def test_duplicate_transfer_levels_are_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_transfer([(0, True), (0, False)])

    def test_invalid_transfer_levels_and_outcomes_are_rejected(self):
        for rows in ([(True, True)], [(0, "yes")], [(8, True)], [(0, 1)], [(0, True)] * 9):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                evaluate_transfer(rows)

    def test_transfer_stops_at_first_failure(self):
        result = evaluate_transfer([(0, True), (1, False), (2, True)])
        self.assertEqual(result.ceiling, 0)
        self.assertEqual(result.failed_level, 1)


if __name__ == "__main__":
    unittest.main()
