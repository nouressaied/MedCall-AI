import sqlite3, tempfile, unittest
from contextlib import closing
from pathlib import Path
from datetime import datetime
try:
    from react_api import appointment_status as s
except ImportError:
    import appointment_status as s

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.db=Path(self.tmp.name)/'test.db'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.executescript('''CREATE TABLE appointments(appointment_id INTEGER PRIMARY KEY,slot_id INTEGER); CREATE TABLE slots(slot_id INTEGER PRIMARY KEY,exam_id TEXT,slot_date TEXT,slot_time TEXT); CREATE TABLE exam_requirements(exam_id TEXT PRIMARY KEY,duration_minutes INTEGER); INSERT INTO appointments VALUES(1,1),(2,2),(3,3); INSERT INTO slots VALUES(1,'EX001','2026-12-04','09:00'),(2,'EX001','2026-12-04','15:00'),(3,'UNKNOWN','2026-12-04','09:00'); INSERT INTO exam_requirements VALUES('EX001',30);''');c.execute(s.DDL)
        self.now=datetime(2026,12,4,10,tzinfo=s.ZONE)
    def update(self,id=1,slot=1,version=0,status='Terminé'):
        return s.update(self.db,id,slot,version,status,self.now)
    def test_finish(self):
        r=self.update();self.assertEqual(r['status'],'Terminé');self.assertEqual(r['status_history'][0]['previous_status'],s.PAST)
    def test_absent(self):self.assertEqual(self.update(status='Absent')['status'],'Absent')
    def test_correction(self):
        r=self.update();r=self.update(version=r['status_version'],status='Absent');self.assertEqual(len(r['status_history']),2)
    def test_future(self):
        with self.assertRaises(s.StatusError):self.update(2,2)
    def test_unknown_duration(self):
        with self.assertRaises(s.StatusError):self.update(3,3)
    def test_stale(self):
        self.update()
        with self.assertRaises(s.StatusError):self.update(status='Absent')
    def test_cancel_forbidden(self):
        with self.assertRaises(s.StatusError):self.update(status='Annulé')
    def test_missing(self):
        with self.assertRaises(s.StatusError):self.update(99,99)
    def test_no_booking_changes(self):
        self.update()
        with closing(sqlite3.connect(self.db)) as c, c:self.assertEqual(c.execute('SELECT * FROM appointments ORDER BY appointment_id').fetchall(),[(1,1),(2,2),(3,3)])
    def test_boundary(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            row={'id':1,'slot_id':1,'date':'2026-12-04','time':'09:00','duration_minutes':30}
            self.assertEqual(s.enrich(c,row,datetime(2026,12,4,9,29,tzinfo=s.ZONE))['status'],'Confirmé')
            self.assertEqual(s.enrich(c,row,datetime(2026,12,4,9,30,tzinfo=s.ZONE))['status'],s.PAST)
if __name__=='__main__':unittest.main(verbosity=2)
