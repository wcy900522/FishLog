"""Run the actual read-only query with isolated rows; no application DB or counters."""
from pathlib import Path
import sqlite3
import unittest


SQL = (Path(__file__).resolve().parents[1] / 'app/services/post_reading.sql').read_text()


class ReadingTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
            CREATE TABLE users(id INTEGER PRIMARY KEY);
            CREATE TABLE posts(id INTEGER PRIMARY KEY, user_id, section, tag, created_at, title, image_urls, is_hidden DEFAULT 0);
            CREATE TABLE posts_classification(owner_id, term_key, is_primary);
            CREATE TABLE classification_terms(key, dimension, redirect_key, active);
            CREATE TABLE post_classification_spots(post_id, spot_id);
            CREATE TABLE fishing_spots(id, publish_status, fishing_status, catalog_data);
            CREATE TABLE comments(post_id, created_at);
            CREATE TABLE post_likes(post_id, created_at);
            INSERT INTO users VALUES (1);
        ''')
        self.add(5)

    def add(self, pid, tag='A', section='community', uid=1, created=10, images=None):
        self.db.execute('INSERT INTO posts VALUES (?,?,?,?,?,?,?,0)',
                        (pid, uid, section, tag, created, str(pid), images))

    def rows(self, pid=5):
        return self.db.execute(SQL, {'post_id': pid, 'recent_since': 6}).fetchall()

    def ids(self, kind, pid=5):
        return [r['id'] for r in self.rows(pid) if r['kind'] == kind]

    def test_no_peers_or_missing(self):
        self.assertIsNone(self.rows()[0]['kind'])
        self.assertFalse(self.rows(888))
        self.add(3, tag=None)
        self.assertEqual(self.ids('latest'), [3])
        self.assertFalse(self.ids('related', 3))
        self.assertIsNone(self.rows()[0]['cover'])

    def test_list_scope(self):
        self.add(6, section='guide')
        self.add(7, uid=2)
        self.add(8)
        self.db.execute('DELETE FROM posts WHERE id=8')
        self.add(9)
        self.db.execute('UPDATE posts SET is_hidden=1 WHERE id=9')
        # Guides have their own reading context, but are not peers of post 5.
        self.assertIsNone(self.rows(6)[0]['id'])
        for pid in (7, 8, 9):
            self.assertFalse(self.rows(pid))
        self.assertIsNone(self.rows()[0]['id'])

    def test_ties_boundaries_and_time_priority(self):
        for pid in (4, 6, 7):
            self.add(pid)
        self.add(9, created=8)
        self.assertEqual(self.ids('previous'), [4])
        self.assertEqual(self.ids('next'), [6])
        self.assertEqual(self.ids('previous', 4), [9])
        self.assertFalse(self.ids('previous', 9))
        self.assertFalse(self.ids('next', 7))

    def test_activity_order_limits_and_unique_groups(self):
        self.add(1, images='["first","second"]')
        for pid in range(6, 14):
            self.add(pid)
            self.add(pid + 10, tag='B')
        self.db.executescript('''
            INSERT INTO comments VALUES (1,8),(6,2),(6,2),(6,2),(7,8);
            INSERT INTO post_likes VALUES (1,6);
        ''')
        self.assertEqual(self.ids('related'), [1,7,13,12,11,10])
        self.assertEqual(self.ids('latest'), [23,22,21,20])
        self.assertEqual(self.rows()[0]['cover'], 'first')


if __name__ == '__main__':
    unittest.main()
