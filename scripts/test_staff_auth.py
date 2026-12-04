import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from react_api import staff_auth as a

class StaffAuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'staff.db'
        self.password='fictional-test-passphrase-31!'
    def provision(self): a.provision(self.password,db=self.db)
    def test_missing(self):
        with self.assertRaises(a.AuthUnavailable): a.verify(a.USER,self.password,db=self.db)
        self.assertFalse(self.db.exists())
    def test_short(self):
        with self.assertRaises(ValueError): a.provision('short',db=self.db)
    def test_login(self):
        self.provision(); self.assertTrue(a.verify(a.USER,self.password,db=self.db))
    def test_wrong_password(self):
        self.provision(); self.assertFalse(a.verify(a.USER,'incorrect',db=self.db))
    def test_wrong_user(self):
        self.provision(); self.assertFalse(a.verify('patient',self.password,db=self.db))
    def test_no_plaintext(self):
        self.provision(); self.assertNotIn(self.password.encode(),self.db.read_bytes())
        with closing(sqlite3.connect(self.db)) as c:
            s,d=c.execute('SELECT salt,digest FROM staff_account').fetchone()
        self.assertEqual((len(s),len(d)),(32,32))
    def test_no_overwrite(self):
        self.provision()
        with self.assertRaises(ValueError): a.provision('different-test-password',db=self.db)
        self.assertTrue(a.verify(a.USER,self.password,db=self.db))
    def test_reset(self):
        self.provision(); a.provision('different-test-password',db=self.db,reset=True)
        self.assertFalse(a.verify(a.USER,self.password,db=self.db)); self.assertTrue(a.verify(a.USER,'different-test-password',db=self.db))

if __name__=='__main__': unittest.main()
