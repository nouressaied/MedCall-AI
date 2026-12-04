"""Isolated checks of the actual endpoint bodies, without initializing models or SQLite."""
import ast
import unittest
from pathlib import Path
from threading import RLock
from time import perf_counter
from types import SimpleNamespace
from io import BytesIO

ROOT = Path(__file__).resolve().parents[1]

class HTTPError(Exception):
    def __init__(self, status_code, detail):
        self.status_code = status_code
        super().__init__(detail)

class Tests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse((ROOT / 'react_api/main.py').read_text(encoding='utf-8'))
        names = {'finish_call', 'turn', 'transcribe'}
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
        for fn in functions:
            fn.decorator_list = []
            fn.returns = None
            for arg in fn.args.args:
                arg.annotation = None
            fn.args.defaults = []
        module = ast.fix_missing_locations(ast.Module(body=functions, type_ignores=[]))
        self.call = SimpleNamespace(closed=False, drafts={'draft': 1}, state={'booking': {'state': 'AWAITING_CONFIRMATION'}}, replies={})
        def reply(c, text):
            c.replies['goodbye'] = text
            return 'goodbye'
        self.ns = {'LOCK': RLock(), 'lookup': lambda _: self.call, 'reply': reply, 'HTTPException': HTTPError, 'perf_counter': perf_counter}
        exec(compile(module, '<actual endpoint bodies>', 'exec'), self.ns)
    def finish(self, reason='farewell'):
        return self.ns['finish_call']('test', SimpleNamespace(reason=reason))
    def test_farewell_closes_without_business_execution(self):
        before = repr(self.call.state)
        result = self.finish()
        self.assertTrue(self.call.closed)
        self.assertEqual(self.call.drafts, {})
        self.assertEqual(repr(self.call.state), before)
        self.assertEqual(result['reply_id'], 'goodbye')
        self.assertIn('Au revoir', self.call.replies['goodbye'])
    def test_idle_closure(self):
        self.assertIn('faute de réponse', self.finish('idle')['answer'])
        self.assertTrue(self.call.closed)
    def test_invalid_reason(self):
        with self.assertRaises(HTTPError) as err:
            self.finish('unknown')
        self.assertEqual(err.exception.status_code,400)
        self.assertFalse(self.call.closed)
        self.assertIn('draft',self.call.drafts)
    def test_closed_call_rejects_turn(self):
        self.finish()
        with self.assertRaises(HTTPError) as err:
            self.ns['turn']('test', SimpleNamespace(text='Oui je confirme',draft_id=None))
        self.assertEqual(err.exception.status_code,409)
    def test_closed_call_rejects_audio_upload(self):
        self.finish()
        audio=SimpleNamespace(file=BytesIO(b'RIFF'+b'\0'*4+b'WAVE'+b'\0'*32))
        with self.assertRaises(HTTPError) as err:
            self.ns['transcribe']('test',audio)
        self.assertEqual(err.exception.status_code,409)

if __name__ == '__main__':
    unittest.main(verbosity=2)
