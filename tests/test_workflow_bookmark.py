"""Unit tests for Workflow Bookmark node contract."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nodes.node_workflow_bookmark import (  # noqa: E402
    AusBossWorkflowBookmark,
    NODE_CLASS_MAPPINGS,
    NODE_DISPLAY_NAME_MAPPINGS,
)


class WorkflowBookmarkNodeTests(unittest.TestCase):
    def test_mappings_and_metadata(self):
        self.assertEqual(
            NODE_CLASS_MAPPINGS,
            {"AUSBOSS_NODES_WorkflowBookmark": AusBossWorkflowBookmark},
        )
        self.assertEqual(
            NODE_DISPLAY_NAME_MAPPINGS,
            {"AUSBOSS_NODES_WorkflowBookmark": "Workflow Bookmark 🆎"},
        )
        self.assertEqual(AusBossWorkflowBookmark.CATEGORY, "🆎 AusBoss/Utility")
        self.assertIn("bookmark", AusBossWorkflowBookmark.SEARCH_ALIASES)
        self.assertIn("ausboss", AusBossWorkflowBookmark.SEARCH_ALIASES)
        self.assertEqual(AusBossWorkflowBookmark.INPUT_TYPES(), {"required": {}})
        self.assertEqual(AusBossWorkflowBookmark.RETURN_TYPES, ())
        self.assertEqual(AusBossWorkflowBookmark.OUTPUT_TOOLTIPS, ())
        self.assertEqual(AusBossWorkflowBookmark().noop(), ())


if __name__ == "__main__":
    unittest.main()
