import unittest

from biomni_ui.core import compute_hosts


class FakeStore:
    def __init__(self):
        self.data = {}

    def load_json(self, name, base=None):
        return self.data.get(name)

    def save_json(self, name, obj, base=None):
        self.data[name] = obj


class ComputeHostsTest(unittest.TestCase):
    def setUp(self):
        self._real = compute_hosts.secrets_store
        compute_hosts.secrets_store = FakeStore()

    def tearDown(self):
        compute_hosts.secrets_store = self._real

    def test_adds_and_removes(self):
        entry = compute_hosts.add_host("Lab box", "lab.example.org", "alice", 2222)
        self.assertEqual(compute_hosts.list_hosts(), [entry])
        compute_hosts.remove_host(entry["id"])
        self.assertEqual(compute_hosts.list_hosts(), [])

    def test_rejects_addresses_that_are_not_host_names(self):
        for bad in ["lab box; rm -rf /", "-oProxyCommand=x", ""]:
            with self.assertRaises(ValueError):
                compute_hosts.add_host("x", bad, "alice")

    def test_rejects_bad_users_and_ports(self):
        with self.assertRaises(ValueError):
            compute_hosts.add_host("x", "lab.example.org", "alice;id")
        with self.assertRaises(ValueError):
            compute_hosts.add_host("x", "lab.example.org", "alice", 70000)


if __name__ == "__main__":
    unittest.main()
