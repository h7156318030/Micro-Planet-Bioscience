"""The detail panel of a resource: the same shape for every kind and what is in a group."""

import unittest

from fastapi import HTTPException

from biomni_ui import server


class Detail(unittest.TestCase):
    def test_a_database_connector_lists_its_tools(self):
        row = server.get_mounts("quick")["connectors"][0]
        d = server.mount_detail("connector", row["id"], "quick")
        self.assertEqual((d["kind"], d["id"], d["title"]), ("connector", row["id"], row["title"]))
        self.assertTrue(d["items"])
        self.assertTrue(all(i["name"] for i in d["items"]))

    def test_a_tool_group_lists_its_members(self):
        row = next(r for r in server.get_mounts("quick")["tools"] if r["tools"])
        d = server.mount_detail("tool", row["id"], "quick")
        self.assertEqual([i["name"] for i in d["items"]], row["tools"])

    def test_a_built_in_skill_cannot_be_edited_and_carries_its_text(self):
        row = next(r for r in server.get_mounts("quick")["skills"] if r["source"] == "builtin")
        d = server.mount_detail("skill", row["id"], "quick")
        self.assertFalse(d["editable"])
        self.assertTrue(d["body"])

    def test_a_local_app_shows_its_path(self):
        rows = server.get_mounts("quick")["apps"]
        if not rows:
            self.skipTest("no local apps are known on this computer")
        d = server.mount_detail("app", rows[0]["id"], "quick")
        self.assertIn("Path", [f["label"] for f in d["fields"]])

    def test_an_unknown_kind_or_resource_is_refused(self):
        with self.assertRaises(HTTPException) as c:
            server.mount_detail("nothing", "x", "quick")
        self.assertEqual(c.exception.status_code, 400)
        with self.assertRaises(HTTPException) as c:
            server.mount_detail("skill", "no-such-skill-id", "quick")
        self.assertEqual(c.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
