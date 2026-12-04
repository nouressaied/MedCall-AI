import ast
import os
import unittest
from datetime import date
from pathlib import Path
from threading import RLock
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import Mock, patch
from src.agent.conversation_v3 import period_preference, weekday_with_hour
from src.agent import wp7
from scripts.test_conversation_v3 import dialogue
from react_api import voice_backend as vb

class Checks(unittest.TestCase):
    def test_period(self):
        for t in ["Je veux l'après-midi", 'Je voudrais le matin', 'Je souhaite le matin']:
            self.assertIn(period_preference(t), {'matin','apres midi'})
        self.assertIsNone(period_preference('Je ne veux pas le matin'))
    def test_hour(self):
        today=date(2026,12,4)
        self.assertEqual(weekday_with_hour('Mardi prochain à 11h',today),(True,date(2026,12,8),'11:00'))
        self.assertEqual(weekday_with_hour('Mardi 10 décembre à 11h',today),(True,None,'11:00'))
        self.assertFalse(weekday_with_hour('Mardi prochain à 11h ou 12h',today)[0])
    def test_search_preserves_hour(self):
        d=dialogue('EXAM_CONFIRMED')
        with patch.object(d,'_today_tunis',return_value=date(2026,12,4)),patch.object(d,'_rechercher',return_value={'status':'SLOTS_PROPOSED'}):
            d.repondre('Mardi prochain à 11h')
        self.assertEqual((d.memoire.date,d.memoire.time),('2026-12-08','11:00'))
        self.assertIsNone(d.memoire.slot_id)
    def test_period_business_priority(self):
        d=dialogue('EXAM_CONFIRMED');d.memoire.date='2026-12-10'
        self.assertTrue(wp7.is_business_confirmation("Je veux l'après-midi",{'booking':d}))
        with patch.object(d,'_rechercher',return_value={}) as search:
            d.creneaux_proposes=[{'slot_id':1}];d.repondre("Je veux l'après-midi")
            search.assert_called_once();self.assertEqual(d.preferences.periode,'APRES_MIDI')
    def test_voice_choice(self):
        with patch.dict(os.environ,{'MEDCALL_TTS_ENGINE':'piper'}):
            self.assertTrue(vb.wants_piper(None));self.assertFalse(vb.wants_piper('Hortense'))
        with patch.dict(os.environ,{'MEDCALL_TTS_ENGINE':'sapi5'}):
            self.assertFalse(vb.wants_piper(None));self.assertTrue(vb.wants_piper(vb.PIPER_ID))
    def endpoint(self,voice,fail=False):
        tree=ast.parse(Path('react_api/main.py').read_text(encoding='utf8'))
        f=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='audio');f.decorator_list=[]
        piper=Mock();piper.synthesize.return_value=b'piper'
        if fail:piper.synthesize.side_effect=RuntimeError('test')
        sapi=Mock();sapi.synthesize.return_value=b'sapi'
        ns=dict(LOCK=RLock(),lookup=lambda _:SimpleNamespace(replies={'r':'Bonjour'},voice_id=voice),perf_counter=perf_counter,vb=vb,PIPER=piper,TTS_WORKER=sapi,TTS_PERSISTENT=True,Response=lambda raw,**kw:SimpleNamespace(raw=raw,**kw),LOG=Mock())
        exec(compile(ast.fix_missing_locations(ast.Module(body=[f],type_ignores=[])),'<audio>','exec'),ns)
        with patch.object(vb,'available',return_value=True),patch.dict(os.environ,{'MEDCALL_TTS_ENGINE':'piper'}):
            result=ns['audio']('s','r')
        return result,piper,sapi
    def test_endpoint_piper(self):
        r,p,s=self.endpoint(None);self.assertEqual(r.headers['X-TTS-Engine'],'piper');s.synthesize.assert_not_called()
    def test_endpoint_fallback(self):
        r,p,s=self.endpoint(vb.PIPER_ID,True);self.assertEqual(r.headers['X-TTS-Engine'],'sapi5-fallback');s.synthesize.assert_called_once_with('Bonjour',voice_id=None)
    def test_endpoint_explicit_sapi(self):
        r,p,s=self.endpoint('Hortense');self.assertEqual(r.headers['X-TTS-Engine'],'sapi5');p.synthesize.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
