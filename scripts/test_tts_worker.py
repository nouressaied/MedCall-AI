import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from react_api.tts_worker import TTSWorker

FAKE = '''import sys,json,wave,time
for line in sys.stdin:
    r=json.loads(line)
    if r['text']=='FAIL':
        print(json.dumps({'ok':False}),flush=True);continue
    if r['text']=='SLOW':time.sleep(3)
    with wave.open(r['path'],'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(r['text'].encode().ljust(32,b' '))
    print(json.dumps({'ok':True}),flush=True)
'''
class Checks(unittest.TestCase):
    def setUp(self):
        self.worker=TTSWorker([sys.executable,'-u','-c',FAKE])
        self.addCleanup(self.worker.close)
    def test_reuse(self):
        a=self.worker.synthesize('A');pid=self.worker.process.pid
        self.assertEqual(a,self.worker.synthesize('A'));self.assertEqual(pid,self.worker.process.pid)
    def test_error_recovery(self):
        with self.assertRaises(RuntimeError):self.worker.synthesize('FAIL')
        self.assertIsNone(self.worker.process);self.assertTrue(self.worker.synthesize('A').startswith(b'RIFF'))
    def test_timeout_recovery(self):
        with self.assertRaises(Exception):self.worker.synthesize('SLOW',timeout=.2)
        self.assertIsNone(self.worker.process);self.assertTrue(self.worker.synthesize('A').startswith(b'RIFF'))
    def test_concurrency(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            outputs=list(pool.map(self.worker.synthesize,['A','B','C','D']))
        self.assertEqual(len(set(outputs)),4)
    def test_close(self):
        self.worker.synthesize('A');p=self.worker.process;self.worker.close();self.assertIsNotNone(p.poll())
if __name__=='__main__':unittest.main(verbosity=2)
