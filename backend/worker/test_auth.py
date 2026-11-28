import unittest
from auth import hash_password, verify_password, password_problem, token_hash


class Passwords(unittest.TestCase):
    def test_hash_roundtrip_and_salt(self):
        h1, h2 = hash_password("correct horse battery"), hash_password("correct horse battery")
        self.assertNotEqual(h1, h2)                       # salted
        self.assertTrue(verify_password("correct horse battery", h1))
        self.assertFalse(verify_password("correct horse batterY", h1))
        self.assertFalse(verify_password("x", "garbage"))  # malformed hash never verifies

    def test_policy(self):
        self.assertIsNotNone(password_problem("short"))
        self.assertIsNone(password_problem("a long enough passphrase"))

    def test_token_is_hashed(self):
        self.assertEqual(len(token_hash("abc")), 64)
        self.assertNotIn("abc", token_hash("abc"))


if __name__ == "__main__":
    unittest.main()
