"""Local demo bridge: reuse MedCall's existing business logic, never bypass it."""
from contextlib import asynccontextmanager, closing
from functools import lru_cache
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from time import perf_counter, monotonic
from uuid import uuid4
from zoneinfo import ZoneInfo
import json, logging, subprocess, sys, sqlite3, os
from react_api.tts_worker import TTSWorker
from react_api import voice_backend as vb
from react_api import monitoring
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import Response
from pydantic import BaseModel, Field
import app as core
from src.audio.stt import get_model, transcrire_audio
from src.storage import database
from src.storage.calendar import horaires_autorises
from src.storage.resources import verifier_ressources, moment_slot

ROOT = Path(__file__).resolve().parents[1]
WELCOME = 'Bonjour, bienvenue chez MedCall. Comment puis-je vous aider ?'
LOG = logging.getLogger('medcall')
LOCK = RLock()  # single worker; serializes GPU/model and session access
WARMUP = {}
TTS_WORKER = TTSWorker()
PIPER = vb.VoiceBackend()
TTS_PERSISTENT = os.environ.get("MEDCALL_TTS_PERSISTENT", "1") == "1"
@dataclass
class Call:
    state: dict = field(default_factory=core.nouvelle_session)
    drafts: dict = field(default_factory=dict)
    replies: dict = field(default_factory=dict)
    touched: float = field(default_factory=monotonic)
    closed: bool = False
    voice_id: str | None = None
CALLS = {}

def warm(name, fn):
    start = perf_counter()
    try:
        fn(); WARMUP[name] = {'status':'ready','seconds':round(perf_counter()-start,3)}
    except Exception:
        LOG.exception('Warmup %s failed', name)
        WARMUP[name] = {'status':'unavailable','seconds':round(perf_counter()-start,3)}

@asynccontextmanager
async def lifespan(api):
    monitoring.start()
    monitoring.instrument(core)
    core.initialiser_calendrier()
    warm('Whisper', get_model)
    warm('Frustration', lambda: core._predict_wp5_for_wp7('Bonjour'))

    # MEDCALL_FULL_WARMUP_V1

    warm(
        'Translation',
        lambda: core.traduire_vers_anglais(
            'Bonjour', langue_source='fr'
        )
    )

    warm(
        'XLM-RoBERTa',
        lambda: core.classifier_intention(
            'How does an MRI examination work?'
        )
    )

    def warm_documentary_pipeline():
        session = core.nouvelle_session()

        core.traiter_message(
            'Comment se deroule une IRM du genou droit ?',
            session
        )

        assert session['booking'].memoire.booking_state == 'IDLE'

    warm('RAG and Qwen', warm_documentary_pipeline)

    def warm_general_pipeline():
        session = core.nouvelle_session()
        core.traiter_message('Quels sont les documents a apporter ?', session)
        assert session['booking'].memoire.booking_state == 'IDLE'

    warm('RAG general', warm_general_pipeline)

    if vb.available() and vb.wants_piper(None):
        warm('Piper TTS', lambda: PIPER.synthesize('Bonjour.'))
    if TTS_PERSISTENT:
        warm('TTS worker', lambda: TTS_WORKER.synthesize('Bonjour.'))
    try:
        yield
    finally:
        monitoring.close()
        PIPER.close()
        TTS_WORKER.close()
        CALLS.clear()

api = FastAPI(title='MedCall-AI local', lifespan=lifespan)

def lookup(sid):
    c = CALLS.get(sid)
    if not c or monotonic()-c.touched > 3600:
        CALLS.pop(sid,None); raise HTTPException(404,'Session expirée. Démarrez un nouvel appel.')
    c.touched = monotonic(); return c

def reply(c, text):
    rid = uuid4().hex; c.replies[rid] = text
    if len(c.replies)>100: c.replies.pop(next(iter(c.replies)))
    return rid

def safe(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))

@api.get('/api/health')
def health():
    return {'status':'ready','warmup':WARMUP,'today':datetime.now(ZoneInfo('Africa/Tunis')).date().isoformat()}

@lru_cache(maxsize=1)
def local_voices():
    # COM enumeration in an isolated Windows process, not an ASGI worker thread.
    raw = subprocess.check_output([sys.executable, '-m', 'scripts.preview_tts', '--list-json'], cwd=ROOT, timeout=15, encoding='utf-8', env={**os.environ, 'PYTHONIOENCODING':'utf-8'})
    return json.loads(raw)

@api.get('/api/voices')
def voices():
    items = [{'id': vb.PIPER_ID, 'label': 'Piper Siwis — voix neuronale française'}] if vb.available() else []
    try:
        items.extend(local_voices())
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {'voices': items, 'unavailable': not items}

class CreateCall(BaseModel):
    voice_id: str | None = Field(default=None, max_length=512)

@api.post('/api/sessions')
def create(body: CreateCall | None = None):
    voice_id = body.voice_id if body else None
    if voice_id:
        if voice_id not in {v['id'] for v in voices()['voices']}:
            raise HTTPException(400, 'Voix locale indisponible. Choisissez une autre voix.')

    with LOCK:
        for sid in list(CALLS):
            if monotonic()-CALLS[sid].touched>3600: del CALLS[sid]
        if len(CALLS)>=50: raise HTTPException(503,'Trop de sessions locales.')
        sid=uuid4().hex; c=Call(voice_id=voice_id); CALLS[sid]=c
        return {'session_id':sid,'answer':WELCOME,'reply_id':reply(c,WELCOME)}

@api.delete('/api/sessions/{sid}')
def delete(sid:str):
    with LOCK: CALLS.pop(sid,None)
    return {'ok':True}

class FinishCall(BaseModel):
    reason: str = Field(default='farewell', max_length=20)

@api.post('/api/sessions/{sid}/finish')
def finish_call(sid: str, body: FinishCall):
    # Read-only closure: no business tool, no SQLite mutation, no LLM.
    if body.reason not in {'farewell', 'idle'}:
        raise HTTPException(400, 'Motif de clôture invalide.')
    with LOCK:
        c = lookup(sid)
        c.closed = True
        c.drafts.clear()
        text = ('Je termine cet appel faute de réponse. Vous pouvez rappeler MedCall. Au revoir.'
                if body.reason == 'idle' else
                'Merci de votre appel, bonne journée et à bientôt. Au revoir !')
        return {'answer': text, 'reply_id': reply(c, text)}

def name_expected(session):
    from src.agent.preexam_safety import pending
    if pending(session):
        return False
    if (session.get('_wp7') or {}).get('phase') not in (None, 'ACTIVE'):
        return False
    flow = session.get('_existing_v4')
    if flow:
        return flow.get('step') == 'NAME'
    return getattr(getattr(session.get('booking'), 'memoire', None), 'booking_state', None) == 'SLOT_SELECTED'


@api.post('/api/sessions/{sid}/transcribe')
@monitoring.request("transcribe")
def transcribe(sid:str, audio:UploadFile=File(...)):
    raw=audio.file.read(4_000_001)
    if len(raw)>4_000_000 or len(raw)<44 or raw[:4]!=b'RIFF' or raw[8:12]!=b'WAVE':
        raise HTTPException(400,'WAV invalide ou trop long.')
    lock_start=perf_counter()
    with LOCK:
        lock_wait=perf_counter()-lock_start
        c=lookup(sid)
        if c.closed: raise HTTPException(409, "Appel terminé.")
        start=perf_counter()
        with TemporaryDirectory() as d:
            path=Path(d)/'input.wav'; path.write_bytes(raw)
            try: result=transcrire_audio(path, name_context=True) if name_expected(c.state) else transcrire_audio(path)
            except Exception:
                LOG.exception('STT failed'); raise HTTPException(422,'Transcription impossible. Réessayez.')
        did=uuid4().hex; elapsed=round(perf_counter()-start,3)
        c.drafts.clear(); c.drafts[did]=(result,elapsed)
        return {'draft_id':did,'text':result.get('transcription',''),'status':result.get('status'),'seconds':elapsed,'lock_wait_seconds':round(lock_wait,6),'quality':safe(result.get('quality',{}))}

class Turn(BaseModel):
    text: str = Field(default='', max_length=3000)
    draft_id: str | None = None
    name_entry: bool = False

@api.post('/api/sessions/{sid}/turn')
@monitoring.request("turn")
def turn(sid:str, body:Turn):
    lock_start=perf_counter()
    with LOCK:
        lock_wait=perf_counter()-lock_start
        c=lookup(sid)
        if c.closed: raise HTTPException(409, "Appel terminé.")
        s=c.state; start=perf_counter(); stt=None; stt_seconds=None
        text=body.text.strip()
        if body.draft_id:
            item=c.drafts.pop(body.draft_id,None)
            if item is None: raise HTTPException(409,'Enregistrement expiré ou déjà envoyé.')
            stt,stt_seconds=item
            if stt.get('status')=='ACCEPT' and not text: raise HTTPException(400,'Transcription vide.')
        elif not text: raise HTTPException(400,'Message vide.')
        name_entry = bool(getattr(body, 'name_entry', False))
        if name_entry and (body.draft_id or not name_expected(s) or len(text)>120):
            raise HTTPException(400,'Saisie du nom hors contexte.')
        for k in ('_wp7_status','_wp7_route','_wp7_exam','_wp7_confidence','_wp7_safety','_wp7_original_safety','_wp5_last','_llm_budget','_wp7_last_event'): s.pop(k,None)
        try:
            if stt is not None:
                if text and text!=stt.get('transcription'):
                    from src.agent.confirmation import normaliser
                    if normaliser(text) == normaliser(stt.get('transcription', '')):
                        stt = dict(stt, transcription_corrigee=text)
                    else:
                        stt = dict(stt, transcription_corrigee=text, words=[])
                answer=core.traiter_resultat_stt(stt,s)
            else:
                if name_entry: s['_wp7_typed_name'] = True
                try: answer=core.traiter_message(text,s)
                finally: s.pop('_wp7_typed_name',None)
        except Exception:
            LOG.exception('Turn failed'); raise HTTPException(500,'Erreur de traitement. Vérifiez l’agenda avant de réessayer une réservation.')
        if (s.get('_wp7') or {}).get('phase') == 'CLOSED':
            c.closed = True
            c.drafts.clear()
        mem=s['booking'].memoire
        fr=s.get('_wp5_last') or {}
        trace={'transcription':text if stt is not None else None,'stt_status':stt.get('status') if stt else None,'stt_seconds':stt_seconds,'route':s.get('_wp7_route'),'intent_confidence':s.get('_wp7_confidence'),'exam':s.get('_wp7_exam') or mem.exam_id,'frustration':{k:fr[k] for k in ('label','frustration_score','detected','source') if k in fr},'security':s.get('_wp7_safety'),'event':s.get('_wp7_last_event'),'budget':s.get('_llm_budget'),'lock_wait_seconds':round(lock_wait,6),'processing_seconds':round(perf_counter()-start,3),'booking_state':mem.booking_state,'phase':(s.get('_wp7') or {}).get('phase'),'booking':{'exam':mem.exam_name,'date':mem.date,'time':mem.time,'reference':mem.appointment_id}}
        return {'answer':str(answer),'reply_id':reply(c,str(answer)),'trace':safe(dict(trace, name_expected=name_expected(s)))}

@api.get('/api/sessions/{sid}/audio/{rid}')
@monitoring.request("audio")
def audio(sid:str,rid:str):
    with LOCK:
        c=lookup(sid); text=c.replies.get(rid); voice_id=c.voice_id
    if text is None: raise HTTPException(404,'Audio expiré.')
    start=perf_counter()
    fallback = False
    if vb.wants_piper(voice_id):
        try:
            if not vb.available():
                raise RuntimeError('Piper unavailable')
            from src.audio.tts import preparer_texte_vocal
            raw = PIPER.synthesize(preparer_texte_vocal(text))
            return Response(raw, media_type='audio/wav', headers={'X-TTS-Seconds':str(round(perf_counter()-start,3)), 'X-TTS-Mode':'persistent', 'X-TTS-Engine':'piper', 'Cache-Control':'no-store'})
        except Exception:
            LOG.warning('Piper unavailable; falling back to local SAPI')
            fallback = True
            voice_id = None
    if TTS_PERSISTENT:
        try:
            raw=TTS_WORKER.synthesize(text, voice_id=voice_id)
            return Response(raw,media_type='audio/wav',headers={'X-TTS-Seconds':str(round(perf_counter()-start,3)),'X-TTS-Mode':'persistent','X-TTS-Engine':'sapi5-fallback' if fallback else 'sapi5','Cache-Control':'no-store'})
        except Exception:
            LOG.warning('TTS worker unavailable; using isolated fallback')
    with TemporaryDirectory() as d:
        source=Path(d)/'text.txt'; dest=Path(d)/'voice.wav'; source.write_text(text,encoding='utf-8')
        try:
            subprocess.run([sys.executable,'-c',"import sys; from pathlib import Path; from src.audio.tts import generer_reponse_vocale; generer_reponse_vocale(Path(sys.argv[1]).read_text(encoding='utf-8'),sys.argv[2],voice_id=sys.argv[3] or None)",str(source),str(dest),voice_id or ""],cwd=ROOT,check=True,timeout=30,capture_output=True)
            raw=dest.read_bytes()
        except (OSError,subprocess.SubprocessError):
            LOG.exception('TTS failed'); raise HTTPException(503,'Voix indisponible.')
    return Response(raw,media_type='audio/wav',headers={'X-TTS-Seconds':str(round(perf_counter()-start,3)),'X-TTS-Mode':'subprocess','X-TTS-Engine':'sapi5-fallback' if fallback else 'sapi5','Cache-Control':'no-store'})

def read_db():
    conn=sqlite3.connect(Path(database.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True,timeout=15)
    conn.row_factory=sqlite3.Row; return conn

@api.get('/api/exams')
def exams():
    # IDs are grounded in the real calendar. Catalogue labels when available.
    with closing(read_db()) as conn:
        ids=[r[0] for r in conn.execute('SELECT DISTINCT exam_id FROM slots ORDER BY exam_id')]
    labels={}
    try:
        from src.exams.matcher import charger_examens
        rows=charger_examens()
        if hasattr(rows,'to_dict'): rows=rows.to_dict('records')
        if isinstance(rows,dict): rows=list(rows.values())
        for r in rows:
            if isinstance(r,dict):
                key=r.get('exam_id'); label=r.get('exam_name') or r.get('nom_examen') or r.get('libelle') or r.get('name')
                if key and label: labels[key]=label
    except Exception: LOG.warning('Catalogue labels unavailable; using IDs')
    return [{'id':i,'label':labels.get(i,i)} for i in ids]

@api.get('/api/agenda')
def agenda(exam_id:str, day:date):
    today=datetime.now(ZoneInfo('Africa/Tunis')).date(); first=day.replace(day=1); end=(first.replace(day=28)+timedelta(days=4)).replace(day=1)
    with LOCK, closing(read_db()) as conn:
        closures={r[0]:r[1] for r in conn.execute('SELECT closure_date,reason FROM center_closures WHERE closure_date>=? AND closure_date<?',(str(first),str(end)))}
        rows=[dict(r) for r in conn.execute('SELECT slot_id,exam_id,slot_date,slot_time,status FROM slots WHERE exam_id=? AND slot_date=? ORDER BY slot_time',(exam_id,str(day)))]
        bytime={r['slot_time']:r for r in rows}; slots=[]
        for time in sorted(set(horaires_autorises(day))|set(bytime)):
            r=bytime.get(time); reason=None
            if str(day) in closures or day.weekday()==6: status='CLOSED'; reason=closures.get(str(day),'Dimanche')
            elif not r: status='UNKNOWN'; reason='Créneau non généré'
            elif r['status']=='BOOKED': status='BOOKED'
            elif (moment_slot(str(day),time) is None or moment_slot(str(day),time)<=datetime.now(ZoneInfo('Africa/Tunis'))): status='PAST'
            else:
                try:
                    check=verifier_ressources(conn,r); status='AVAILABLE' if check['available'] else 'UNAVAILABLE'; reason=None if check['available'] else check.get('status')
                except Exception: status='UNKNOWN'; reason='Ressources non vérifiées'
            slots.append({'time':time,'status':status,'reason':reason})
    return {'day':str(day),'today':str(today),'closures':closures,'slots':slots}

REPORTS={'Whisper Medium':'data/audio_benchmark/whisper_medium_summary.json','Robustesse STT':'data/audio_benchmark/stt_robustness_v2_summary.json','TTS':'data/audio_benchmark/tts/tts_summary.json','Intentions':'results/wp3/xlmr_v3_evaluation.json','Examens':'results/wp4/comparison_metrics.json','Frustration':'results/wp5_v3/final_comparison.json'}
@api.get('/api/reports')
def reports():
    out={}
    for label,filename in REPORTS.items():
        try: out[label]={'source':filename,'data':json.loads((ROOT/filename).read_text(encoding='utf-8-sig'))}
        except (OSError,ValueError): out[label]={'source':filename,'data':None}
    return out
