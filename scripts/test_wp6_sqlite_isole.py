"""Non-destructive WP6 storage tests: every database is temporary.
Run from project root: python -m scripts.test_wp6_sqlite_isole
The script never imports app.py, and never reads/writes data/database/medcall.db.
"""
from __future__ import annotations

import importlib.util
from contextlib import contextmanager
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BOOKING_SOURCE = ROOT / 'src' / 'storage' / 'booking.py'
MANAGEMENT_SOURCE = ROOT / 'src' / 'storage' / 'appointment_management.py'


def import_modules_safely():
    """Load two exact source files with dependency substitutions before import."""
    fake_database = types.ModuleType('src.storage.database')
    fake_database.get_connection = lambda: (_ for _ in ()).throw(
        AssertionError('Test SQLite connection was not configured'))
    fake_resources = types.ModuleType('src.storage.resources')
    fake_resources.verifier_ressources = lambda conn, slot: {
        'available': True, 'status': 'AVAILABLE',
        'resources': {'doctor_id': 1, 'equipment_id': 1, 'room_id': 1}}
    old = {name: sys.modules.get(name) for name in
           ('src.storage.database', 'src.storage.resources')}
    try:
        sys.modules['src.storage.database'] = fake_database
        sys.modules['src.storage.resources'] = fake_resources
        loaded = []
        for name, path in (('_wp6_test_booking', BOOKING_SOURCE),
                           ('_wp6_test_management', MANAGEMENT_SOURCE)):
            if not path.is_file():
                raise FileNotFoundError(f'Module absent: {path}')
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            loaded.append(module)
        return loaded
    finally:
        for name, previous in old.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous


booking, management = import_modules_safely()

SCHEMA = '''
PRAGMA foreign_keys = ON;

CREATE TABLE center_closures (
    closure_date TEXT PRIMARY KEY,
    reason TEXT NOT NULL
);

CREATE TABLE slots (
    slot_id INTEGER PRIMARY KEY,
    exam_id TEXT NOT NULL,
    slot_date TEXT NOT NULL,
    slot_time TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('AVAILABLE','BOOKED'))
);
CREATE TABLE appointments (
    appointment_id INTEGER PRIMARY KEY,
    slot_id INTEGER NOT NULL UNIQUE REFERENCES slots(slot_id),
    patient_name TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE appointment_resources (
    appointment_id INTEGER PRIMARY KEY REFERENCES appointments(appointment_id) ON DELETE CASCADE,
    doctor_id INTEGER NOT NULL,
    equipment_id INTEGER NOT NULL,
    room_id INTEGER NOT NULL
);
CREATE TABLE appointment_verifications (
    appointment_id INTEGER PRIMARY KEY REFERENCES appointments(appointment_id) ON DELETE CASCADE
);
CREATE TABLE appointment_cancellations (
    cancellation_id INTEGER PRIMARY KEY,
    original_appointment_id INTEGER NOT NULL,
    original_slot_id INTEGER NOT NULL,
    patient_name TEXT NOT NULL,
    exam_id TEXT NOT NULL,
    slot_date TEXT NOT NULL,
    slot_time TEXT NOT NULL,
    original_created_at TEXT,
    reason TEXT,
    verification_method TEXT,
    doctor_id INTEGER,
    equipment_id INTEGER,
    room_id INTEGER
);
INSERT INTO slots (slot_id,exam_id,slot_date,slot_time,status) VALUES
 (1,'EX_TEST','2099-01-02','09:00','AVAILABLE'),
 (2,'EX_TEST','2099-01-02','10:00','AVAILABLE'),
 (3,'EX_TEST','2099-01-02','11:00','BOOKED'),
 (4,'EX_OTHER','2099-01-02','12:00','AVAILABLE');
'''


class StorageIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='medcall_wp6_temp_only_')
        self.db = Path(self.temp.name) / 'test_only.sqlite'
        with self.transaction() as conn:
            conn.executescript(SCHEMA)
        self.conn_patch1 = patch.object(booking, 'get_connection', self.connection)
        self.conn_patch2 = patch.object(management, 'get_connection', self.managed_connection)
        self.conn_patch1.start()
        self.conn_patch2.start()
        self.addCleanup(self.conn_patch1.stop)
        self.addCleanup(self.conn_patch2.stop)
        self.addCleanup(self.temp.cleanup)

    def connection(self):
        c = sqlite3.connect(str(self.db), timeout=2)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        return c

    def managed_connection(self):
        # Proxy that acts like sqlite3.Connection, but closes on context exit.
        # This prevents Windows TemporaryDirectory cleanup failures.
        class AutoClosingConnection:
            def __init__(self, conn):
                self.conn = conn
            def __getattr__(self, name):
                return getattr(self.conn, name)
            def __enter__(self):
                self.conn.__enter__()
                return self.conn
            def __exit__(self, exc_type, exc, tb):
                try:
                    return self.conn.__exit__(exc_type, exc, tb)
                finally:
                    self.conn.close()
        return AutoClosingConnection(self.connection())

    @contextmanager
    def transaction(self):
        conn = self.connection()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def count(self, table):
        with self.transaction() as conn:
            return conn.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]

    def slot_status(self, slot_id):
        with self.transaction() as conn:
            return conn.execute('SELECT status FROM slots WHERE slot_id=?',
                                (slot_id,)).fetchone()[0]

    def make_booking(self):
        result = booking.reserver_creneau(1, 'Patient Demo')
        self.assertTrue(result['success'], result)
        return result

    def test_01_no_patient_name(self):
        self.assertFalse(booking.reserver_creneau(1, '')['success'])
        self.assertEqual(self.count('appointments'), 0)

    def test_02_bad_slot_id(self):
        self.assertFalse(booking.reserver_creneau('abc', 'Patient Demo')['success'])

    def test_03_missing_slot(self):
        self.assertEqual(booking.reserver_creneau(999, 'Patient Demo')['status'], 'NOT_FOUND')

    def test_04_booked_slot_rejected(self):
        self.assertFalse(booking.reserver_creneau(3, 'Patient Demo')['success'])
        self.assertEqual(self.slot_status(3), 'BOOKED')

    def test_05_resources_conflict_rejected(self):
        with patch.object(booking, 'verifier_ressources', return_value={'available':False,'status':'RESOURCE_CONFLICT'}):
            out = booking.reserver_creneau(1, 'Patient Demo')
        self.assertFalse(out['success'])
        self.assertEqual(self.slot_status(1), 'AVAILABLE')
        self.assertEqual(self.count('appointments'), 0)

    def test_06_success_booked_and_linked(self):
        res = self.make_booking()
        self.assertEqual(self.slot_status(1), 'BOOKED')
        self.assertEqual(self.count('appointments'), 1)
        self.assertEqual(self.count('appointment_resources'), 1)
        self.assertEqual(res['exam_id'], 'EX_TEST')

    def test_07_cannot_double_book(self):
        self.make_booking()
        second = booking.reserver_creneau(1, 'Other Demo')
        self.assertFalse(second['success'])
        self.assertEqual(self.count('appointments'), 1)

    def test_08_booking_rollback_on_constraint_error(self):
        with self.transaction() as conn:
            conn.execute('''CREATE TRIGGER fail_resource BEFORE INSERT ON appointment_resources
                 BEGIN SELECT RAISE(ABORT,'no resources'); END;''')
        out = booking.reserver_creneau(1, 'Patient Demo')
        self.assertFalse(out['success'])
        self.assertEqual(self.slot_status(1), 'AVAILABLE')
        self.assertEqual(self.count('appointments'), 0)

    def test_09_cancellation_requires_confirmation(self):
        res = self.make_booking()
        out = management.annuler_rendez_vous(res['appointment_id'],'Patient Demo','2099-01-02','09:00',False)
        self.assertFalse(out['success'])
        self.assertEqual(self.slot_status(1), 'BOOKED')

    def test_10_cancellation_wrong_patient_rejected(self):
        res = self.make_booking()
        out = management.annuler_rendez_vous(res['appointment_id'],'Wrong Person','2099-01-02','09:00',True)
        self.assertFalse(out['success'])
        self.assertEqual(self.slot_status(1), 'BOOKED')

    def test_11_cancellation_wrong_time_rejected(self):
        res = self.make_booking()
        out = management.annuler_rendez_vous(res['appointment_id'],'Patient Demo','2099-01-02','10:00',True)
        self.assertFalse(out['success'])
        self.assertEqual(self.slot_status(1), 'BOOKED')

    def test_12_cancel_archives_and_releases(self):
        res = self.make_booking()
        out = management.annuler_rendez_vous(res['appointment_id'],'Patient Demo','2099-01-02','09:00',True)
        self.assertTrue(out['success'],out)
        self.assertEqual(self.slot_status(1), 'AVAILABLE')
        self.assertEqual(self.count('appointments'), 0)
        self.assertEqual(self.count('appointment_resources'), 0)
        self.assertEqual(self.count('appointment_cancellations'), 1)

    def test_13_cancel_rollback_if_archive_fails(self):
        res = self.make_booking()
        with self.transaction() as conn:
            conn.execute('''CREATE TRIGGER fail_cancel BEFORE INSERT ON appointment_cancellations
                 BEGIN SELECT RAISE(ABORT,'archive blocked'); END;''')
        out = management.annuler_rendez_vous(res['appointment_id'],'Patient Demo','2099-01-02','09:00',True)
        self.assertFalse(out['success'])
        self.assertEqual(self.slot_status(1), 'BOOKED')
        self.assertEqual(self.count('appointments'), 1)

    def test_14_lookup_matches_patient_and_date(self):
        self.make_booking()
        rows = management.rechercher_rendez_vous('patient demo','2099-01-02','09:00')
        self.assertEqual(len(rows),1)
        self.assertEqual(management.rechercher_rendez_vous('Patient Demo','2099-01-02','10:00'),[])

    def test_15_cannot_cancel_twice(self):
        res = self.make_booking()
        kwargs = dict(appointment_id=res['appointment_id'],patient_name='Patient Demo',
                      date='2099-01-02',time='09:00',confirmation_explicite=True)
        self.assertTrue(management.annuler_rendez_vous(**kwargs)['success'])
        self.assertFalse(management.annuler_rendez_vous(**kwargs)['success'])
        self.assertEqual(self.count('appointment_cancellations'),1)



    # MEDCALL_CLOSURES_STORAGE_TEST_V1

    def test_16_closed_center_booking_rejected(self):

        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO center_closures "
                "(closure_date, reason) VALUES (?, ?)",
                ("2099-01-02", "Fermeture de test")
            )

        with patch.object(
            booking,
            "verifier_ressources"
        ) as resources:

            result = booking.reserver_creneau(
                1, "Patient Demo"
            )

            resources.assert_not_called()

        self.assertFalse(result["success"], result)

        self.assertEqual(
            result["status"],
            "CENTER_CLOSED"
        )

        self.assertEqual(
            self.slot_status(1),
            "AVAILABLE"
        )

        self.assertEqual(
            self.count("appointments"),
            0
        )

        self.assertEqual(
            self.count("appointment_resources"),
            0
        )

    def test_17_booking_after_center_reopening(self):

        with self.transaction() as conn:

            conn.execute(
                "INSERT INTO center_closures "
                "(closure_date, reason) VALUES (?, ?)",
                ("2099-01-02", "Fermeture de test")
            )

        rejected = booking.reserver_creneau(
            1, "Patient Demo"
        )

        self.assertEqual(
            rejected["status"],
            "CENTER_CLOSED"
        )

        with self.transaction() as conn:
            conn.execute(
                "DELETE FROM center_closures "
                "WHERE closure_date = ?",
                ("2099-01-02",)
            )

        result = self.make_booking()

        self.assertTrue(result["success"])

        self.assertEqual(
            self.slot_status(1),
            "BOOKED"
        )

        self.assertEqual(
            self.count("appointments"),
            1
        )


if __name__ == '__main__':
    print('[SECURITE] Base utilisée : SQLite TEMPORAIRE exclusivement')
    unittest.main(verbosity=2)
