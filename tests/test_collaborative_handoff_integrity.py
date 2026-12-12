"""Collaborative workflow evidence must remain isolated across handlers."""

import unittest

from app.workflow_engine import Task, execute


class CollaborativeHandoffIntegrityTests(unittest.TestCase):
    def test_nested_input_mutation_does_not_reach_caller_or_next_agent(self):
        original = {"facts": [{"value": 7}]}

        def modify(task, inputs, dependencies):
            inputs["facts"][0]["value"] = 99
            return "local mutation"

        def review(task, inputs, dependencies):
            return inputs["facts"][0]["value"]

        result = execute(
            (Task("a", (), "a09", "modify"), Task("b", ("a",), "a18", "review")),
            {"modify": modify, "review": review},
            original,
        )
        self.assertEqual(result["tasks"]["b"]["result"], 7)
        self.assertEqual(original["facts"][0]["value"], 7)

    def test_downstream_cannot_rewrite_upstream_evidence_or_status(self):
        def produce(task, inputs, dependencies):
            return {"evidence": [{"count": 2}]}

        def modify(task, inputs, dependencies):
            dependencies["a"]["result"]["evidence"][0]["count"] = 99
            dependencies["a"]["status"] = "FAILED"
            return "local mutation"

        def review(task, inputs, dependencies):
            return dependencies["a"]["result"]["evidence"][0]["count"]

        result = execute(
            (
                Task("a", (), "a09", "produce"),
                Task("b", ("a",), "a18", "modify"),
                Task("c", ("a", "b"), "a26", "review"),
            ),
            {"produce": produce, "modify": modify, "review": review},
            {},
        )
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["tasks"]["a"]["result"]["evidence"][0]["count"], 2)
        self.assertEqual(result["tasks"]["c"]["result"], 2)

    def test_handler_owned_result_is_snapshotted_before_downstream_execution(self):
        shared = {"count": 3}

        def produce(task, inputs, dependencies):
            return shared

        def modify(task, inputs, dependencies):
            shared["count"] = 50
            return dependencies["a"]["result"]["count"]

        result = execute(
            (Task("a", (), "a09", "produce"), Task("b", ("a",), "a18", "modify")),
            {"produce": produce, "modify": modify},
            {},
        )
        self.assertEqual(result["tasks"]["a"]["result"]["count"], 3)
        self.assertEqual(result["tasks"]["b"]["result"], 3)

    def test_failed_dependency_still_blocks_descendant(self):
        def fail(task, inputs, dependencies):
            raise RuntimeError("fixture failure")

        result = execute(
            (Task("a", (), "a09", "fail"), Task("b", ("a",), "a18", "review")),
            {"fail": fail, "review": lambda *args: "unexpected"},
            {},
        )
        self.assertEqual(result["tasks"]["a"]["status"], "FAILED")
        self.assertEqual(result["tasks"]["b"]["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
