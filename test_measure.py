import unittest

from measure import summarize


class TimingTests(unittest.TestCase):
    def test_queue_and_publication_are_separate(self):
        def stamp(second):
            return f"2026-12-24T00:00:{second:02}Z"

        run = dict(createdAt=stamp(0), updatedAt=stamp(52), databaseId=42, attempt=1,
                   headSha="a"*40, headBranch="v1.0.0", conclusion="success",
                   jobs=[dict(name="release / "+name, conclusion="success", steps=[],
                              startedAt=stamp(start), completedAt=stamp(end))
                         for name, start, end in [("build", 3, 25), ("verify", 28, 37),
                                                  ("publish", 40, 51)]])
        logs = ("release-stage checks 0.900s\ntool verify: 123 bytes, download 1.300s, "
                "verify and extract 0.002s\ncaller text must stay private")
        result = summarize(run, {"published_at": stamp(49)}, logs)
        self.assertEqual(result["published_s"], 49)
        self.assertEqual(result["workflow_s"], 52)
        self.assertEqual(result["runner_s"], 42)
        self.assertEqual(result["gaps_s"], {"build": 3, "verify": 3, "publish": 3})
        self.assertEqual(result["stages_s"], [("checks", 0.9)])
        self.assertEqual(result["tools"][0]["bytes"], 123)
        self.assertNotIn("private", str(result))
        self.assertIsNone(summarize(run, None, "")["published_s"])
