import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import veccache


class HashTests(unittest.TestCase):
    def test_content_hash_matches_sha256(self):
        expected = 'b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9'
        self.assertEqual(veccache.content_hash('hello world'), expected)

    def test_content_hash_changes_with_text(self):
        self.assertNotEqual(veccache.content_hash('a'), veccache.content_hash('b'))


class VectorParsingTests(unittest.TestCase):
    def test_parse_vector_returns_floats(self):
        self.assertEqual(veccache.parse_vector('[1, 2.5, -3]'), (1.0, 2.5, -3.0))

    def test_parse_vector_rejects_empty_array(self):
        with self.assertRaises(ValueError):
            veccache.parse_vector('[]')

    def test_parse_vector_rejects_bool(self):
        with self.assertRaises(ValueError):
            veccache.parse_vector('[true]')


class CacheRoundTripTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tempdir.name) / 'cache.db'
        self.conn = veccache.connect(self.db_path)
        veccache.init_db(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tempdir.cleanup()

    def test_put_and_get_round_trip(self):
        entry = veccache.put_vector(self.conn, 'hello world', (0.1, 0.2))
        fetched = veccache.get_vector(self.conn, 'hello world')
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.text_hash, entry.text_hash)
        self.assertEqual(fetched.vector, (0.1, 0.2))
        self.assertEqual(fetched.dimensions, 2)

    def test_missing_text_returns_none(self):
        self.assertIsNone(veccache.get_vector(self.conn, 'not cached'))

    def test_put_updates_existing_hash(self):
        veccache.put_vector(self.conn, 'same', (1.0,))
        veccache.put_vector(self.conn, 'same', (2.0, 3.0))
        entry = veccache.get_vector(self.conn, 'same')
        self.assertEqual(entry.vector, (2.0, 3.0))
        self.assertEqual(entry.dimensions, 2)

    def test_stats_counts_entries_and_payload_bytes(self):
        veccache.put_vector(self.conn, 'a', (1.0,))
        veccache.put_vector(self.conn, 'b', (2.0, 3.0))
        stats = veccache.get_stats(self.conn)
        self.assertEqual(stats.entries, 2)
        self.assertGreater(stats.bytes_used, 0)

    def test_list_returns_entries(self):
        veccache.put_vector(self.conn, 'a', (1.0,))
        entries = list(veccache.iter_entries(self.conn))
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].text, 'a')


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tempdir.name) / 'cache.db'

    def tearDown(self):
        self.tempdir.cleanup()

    def test_put_then_get_prints_json(self):
        with redirect_stdout(io.StringIO()) as out:
            code = veccache.main(['put', 'hello', '--vector', '[1,2]', '--db', str(self.db_path)])
        self.assertEqual(code, 0)
        self.assertTrue(out.getvalue().strip())
        with redirect_stdout(io.StringIO()) as out:
            code = veccache.main(['get', 'hello', '--db', str(self.db_path)])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload['vector'], [1.0, 2.0])
        self.assertEqual(payload['dimensions'], 2)

    def test_get_miss_returns_one(self):
        with redirect_stderr(io.StringIO()) as err:
            code = veccache.main(['get', 'missing', '--db', str(self.db_path)])
        self.assertEqual(code, 1)
        self.assertIn('cache miss', err.getvalue())

    def test_bad_vector_returns_two(self):
        with redirect_stderr(io.StringIO()) as err:
            code = veccache.main(['put', 'hello', '--vector', 'nope', '--db', str(self.db_path)])
        self.assertEqual(code, 2)
        self.assertIn('vector must be valid JSON', err.getvalue())


if __name__ == '__main__':
    unittest.main()
