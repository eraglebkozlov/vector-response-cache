import unittest

import veccache


class HashEdgeTests(unittest.TestCase):
    def test_whitespace_changes_hash(self):
        self.assertNotEqual(veccache.content_hash('hello'), veccache.content_hash('hello '))

    def test_unicode_text_hashes_as_utf8(self):
        digest = veccache.content_hash('café')
        self.assertEqual(len(digest), 64)
        self.assertNotEqual(digest, veccache.content_hash('cafe'))


if __name__ == '__main__':
    unittest.main()
