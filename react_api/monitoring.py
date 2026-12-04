"""Optional local performance telemetry; never records utterances or patient data."""
import contextvars, functools, hashlib, json, os, queue, threading, time
from pathlib import Path

ENABLED = os.getenv('MEDCALL_MONITOR', '0') == '1'
PATH = Path(__file__).resolve().parents[1] / 'results' / 'monitoring' / 'pipeline_metrics.jsonl'
CURRENT = contextvars.ContextVar('medcall_metrics', default=None)
Q = queue.Queue(maxsize=2048)
STOP = object()
THREAD = None
SALT = os.urandom(16)
DROPPED = 0


def writer():
    try:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        with PATH.open('a', encoding='utf-8') as f:
            while True:
                event = Q.get()
                if event is STOP:
                    break
                f.write(json.dumps(event, ensure_ascii=False) + '\n')
                f.flush()
    except OSError:
        # Telemetry failure must never interrupt patient requests.
        return


def start():
    global THREAD
    if ENABLED and THREAD is None:
        THREAD = threading.Thread(target=writer, daemon=True)
        THREAD.start()


def close():
    global THREAD
    if THREAD is not None:
        try:
            Q.put(STOP, timeout=1)
            THREAD.join(timeout=2)
        except queue.Full:
            pass
        THREAD = None


def emit(event):
    global DROPPED
    if not ENABLED:
        return
    try:
        Q.put_nowait(event)
    except queue.Full:
        DROPPED += 1


def timed(label, fn):
    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        ctx = CURRENT.get()
        if ctx is None:
            return fn(*args, **kwargs)
        t = time.perf_counter()
        status = 'OK'
        try:
            result = fn(*args, **kwargs)
            if label in ('WP3 model', 'WP3 resolver', 'WP3 candidate') and isinstance(result, dict):
                intent = result.get('intent')
                if intent in ('GENERAL_INFO','EXAM_INFO','CHECK_AVAILABILITY','BOOK_APPOINTMENT'):
                    ctx['intent'] = intent
            return result
        except BaseException:
            status = 'ERROR'
            raise
        finally:
            ctx['stages'].append({'stage':label,'ms':round((time.perf_counter()-t)*1000,3),'status':status})
    return wrapped


def instrument(core):
    if not ENABLED:
        return
    # Explicit aliases from the integrated application; no model reloads.
    names = {'filtrer_demande':'WP7 filter','_predict_wp5_for_wp7':'WP5 frustration',
             'traduire_vers_anglais':'WP2 translation','classifier_intention':'WP3 model',
             'resoudre_intention':'WP3 resolver','resolve_candidate':'WP3 candidate',
             'adapt_v3':'WP2 lexical rules','extraire_entites':'WP4 entities',
             'qualifier_demande':'WP3 routing','traiter_demande_rag':'WP6 RAG total',
             '_repondre_booking_avec_trace':'WP6 booking'}
    for name,label in names.items():
        fn = getattr(core,name,None)
        if callable(fn):
            setattr(core,name,timed(label,fn))
    # The RAG generators call retrievers and guarded_urlopen via module aliases.
    import importlib
    for module_name in ('general_generator','exam_generator','doctor_generator'):
        module = importlib.import_module('src.rag.'+module_name)
        for name in ('rechercher_passages','rechercher_passages_examen','rechercher_passages_medecins','construire_contexte','guarded_urlopen'):
            fn = getattr(module,name,None)
            if callable(fn):
                setattr(module,name,timed('WP6 '+module_name+' '+('LLM HTTP headers' if name=='guarded_urlopen' else ('context' if name=='construire_contexte' else 'retrieval')),fn))


def request(kind):
    def decorate(fn):
        if not ENABLED:
            return fn
        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            sid = kwargs.get('sid',args[0] if args else '')
            ctx = {'time':time.strftime('%Y-%m-%dT%H:%M:%S'), 'session':hashlib.sha256(SALT+str(sid).encode()).hexdigest()[:12], 'endpoint':kind,'stages':[],'status':'OK'}
            token = CURRENT.set(ctx)
            t = time.perf_counter()
            try:
                result = fn(*args,**kwargs)
                if isinstance(result,dict):
                    trace = result.get('trace') or result
                    for field in ('seconds','stt_seconds','processing_seconds','lock_wait_seconds','intent_confidence'):
                        v = trace.get(field)
                        if isinstance(v,(int,float)):
                            ctx[field] = v
                    budget = trace.get('budget') or {}
                    if isinstance(budget,dict):
                        ctx['llm_calls'] = budget.get('calls') if isinstance(budget.get('calls'),int) else None
                    for field,allowed in {'route':{'GENERAL_RAG','EXAM_RAG','DOCTOR_RAG','GENERAL_INFORMATION','EXAM_INFORMATION','NEW_APPOINTMENT','EXISTING_APPOINTMENT','HUMAN_TRANSFER','CHECK_AVAILABILITY','BOOK_APPOINTMENT'},'booking_state':{'IDLE','EXAM_TO_CONFIRM','EXAM_CONFIRMED','SLOT_SELECTED','AWAITING_CONFIRMATION','BOOKED','CONFIRMED'},'stt_status':{'ACCEPT','REJECT','REPEAT'}}.items():
                        value = trace.get(field)
                        if isinstance(value,str) and value in allowed:
                            ctx[field] = value
                elif kind == 'audio':
                    headers = result.headers
                    ctx['tts_mode'] = headers.get('X-TTS-Mode','unknown') if headers.get('X-TTS-Mode') in ('persistent','subprocess') else 'unknown'
                    engine = headers.get('X-TTS-Engine', 'unknown')
                    ctx['tts_engine'] = engine if engine in ('piper','sapi5','sapi5-fallback') else 'unknown'
                    ctx['tts_seconds'] = float(headers.get('X-TTS-Seconds','0'))
                return result
            except BaseException:
                ctx['status']='ERROR'
                raise
            finally:
                ctx['elapsed_ms']=round((time.perf_counter()-t)*1000,3)
                ctx['dropped']=DROPPED
                CURRENT.reset(token)
                emit(ctx)
        return wrapped
    return decorate
