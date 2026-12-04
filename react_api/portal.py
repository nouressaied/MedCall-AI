"""MedCall portal: extends the installed voice API without replacing its warmup or core."""
import csv
import os
import secrets
import sqlite3
import time
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
from threading import RLock
from zoneinfo import ZoneInfo
from fastapi import HTTPException, Request, Response, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from . import main as base
from . import staff_auth
from . import appointment_status as attendance

api = base.api
COOKIE = 'medcall_staff'
TTL = 3600
sessions = {}
failures = []
lock = RLock()

def today():
    return datetime.now(ZoneInfo('Africa/Tunis')).date()

def require_staff(request: Request):
    token = request.cookies.get(COOKIE, '')
    with lock:
        expiry = sessions.get(token, 0)
        if expiry <= time.monotonic():
            sessions.pop(token, None)
            raise HTTPException(401, 'Connexion professionnelle requise.')
    return token

@api.middleware('http')
async def portal_protection(request: Request, call_next):
    path = request.url.path.rstrip('/')
    if path.startswith('/api/') and request.method not in ('GET','HEAD','OPTIONS'):
        # The local Vite proxy forwards requests from the same public origin.
        origin = request.headers.get('origin')
        allowed = {'http://localhost:5173','http://127.0.0.1:5173','http://localhost:8000','http://127.0.0.1:8000'}
        extra = os.environ.get('MEDCALL_PUBLIC_ORIGIN')
        if extra: allowed.add(extra.rstrip('/'))
        if origin and origin.rstrip('/') not in allowed:
            return JSONResponse({'detail':'Origine non autorisée.'}, status_code=403)
    if path in ('/api/agenda','/api/reports','/api/exams'):
        try: require_staff(request)
        except HTTPException as exc: return JSONResponse({'detail':exc.detail}, status_code=exc.status_code,headers={'Cache-Control':'no-store'})
    response = await call_next(request)
    if path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    return response

class Credentials(BaseModel):
    username: str = Field(max_length=128)
    password: str = Field(max_length=256)

@api.post('/api/staff/login')
def login(body: Credentials, request: Request, response: Response):
    now = time.monotonic()
    with lock:
        failures[:] = [v for v in failures if now-v < 60]
        if len(failures) >= 8: raise HTTPException(429,'Trop de tentatives. Réessayez dans une minute.')
        try:
            valid = staff_auth.verify(body.username, body.password)
        except staff_auth.AuthUnavailable:
            raise HTTPException(503,'Compte professionnel non configuré ou indisponible.')
        if not valid:
            failures.append(now)
            raise HTTPException(401,'Identifiants incorrects.')
        for token in list(sessions):
            if sessions[token] <= now: sessions.pop(token)
        sessions.pop(request.cookies.get(COOKIE,''),None)
        token = secrets.token_urlsafe(32)
        sessions[token] = now+TTL
    response.set_cookie(COOKIE, token, max_age=TTL, httponly=True, samesite='strict', secure=os.environ.get('MEDCALL_COOKIE_SECURE')=='1', path='/api')
    return {'authenticated':True}

@api.get('/api/staff/session')
def session(token=Depends(require_staff)):
    return {'authenticated':True}

@api.post('/api/staff/logout')
def logout(request: Request,response: Response):
    with lock: sessions.pop(request.cookies.get(COOKIE,''),None)
    response.delete_cookie(COOKIE,path='/api',httponly=True,samesite='strict',secure=os.environ.get('MEDCALL_COOKIE_SECURE')=='1')
    return {'ok':True}

def catalogue():
    labels={}
    path=base.ROOT/'data'/'catalogue_examens.csv'
    if path.exists():
        with path.open(encoding='utf-8-sig',newline='') as f:
            sample=f.read(4096); f.seek(0)
            try: dialect=csv.Sniffer().sniff(sample,delimiters=',;\t')
            except csv.Error: dialect=csv.excel
            for row in csv.DictReader(f,dialect=dialect):
                r={str(k).strip().casefold():str(v).strip() for k,v in row.items() if k is not None and v is not None}
                key=r.get('exam_id')
                label=next((r.get(k) for k in ('exam_name','nom_examen','libelle','name','label','exam_label','exam','intitule','exam_name_fr','label_fr','nom','canonical_name','canonical_label','libelle_examen','libelle_fr') if r.get(k)),None)
                if key: labels[key]={'exam':label or key,'modality':r.get('modality') or r.get('modalite') or r.get('modalité') or r.get('type') or ''}
    # Reuse the installed catalogue adapter as a fallback, not a fabricated label.
    if not labels or any(k==v['exam'] for k,v in labels.items()):
        for r in base.exams():
            item=labels.setdefault(r['id'],{'exam':r['id'],'modality':''})
            if item['exam']==r['id']: item['exam']=r['label']
    return labels

def normalize_modality(v, label):
    text=(v or label).casefold()
    if 'irm' in text or 'résonance' in text: return 'IRM'
    if 'scanner' in text or 'tomodensit' in text or text=='ct': return 'Scanner'
    if 'radiograph' in text or text in ('radio','rx','xray','x-ray'): return 'Radiographie'
    if 'échograph' in text or 'echograph' in text or 'ultrasound' in text or text=='us': return 'Échographie'
    return v or 'Autre / non renseignée'

def fetch_rows(conn, labels, cancelled=False):
    if cancelled:
        columns={r[1] for r in conn.execute('PRAGMA table_info(appointment_cancellations)')}
        required={'original_appointment_id','patient_name','exam_id','slot_date','slot_time'}
        if not required <= columns: raise HTTPException(503,'Table des annulations absente ou incompatible.')
        stamp=next((k for k in ('cancelled_at','canceled_at','cancellation_date','cancellation_timestamp','cancelled_on','cancelled_at_utc','canceled_at_utc','cancellation_at','annule_le','annulation_date') if k in columns),None)
        # Column is chosen from a fixed whitelist; never interpolates user input.
        sql=f'''SELECT original_appointment_id AS id,patient_name AS name,exam_id,slot_date AS date,slot_time AS time,{stamp or 'NULL'} AS cancelled_at FROM appointment_cancellations ORDER BY slot_date,slot_time,original_appointment_id'''
    else:
        sql='''SELECT a.appointment_id AS id,a.patient_name AS name,s.exam_id,s.slot_date AS date,s.slot_time AS time,a.created_at,a.slot_id,er.duration_minutes FROM appointments a JOIN slots s ON s.slot_id=a.slot_id LEFT JOIN exam_requirements er ON er.exam_id=s.exam_id ORDER BY s.slot_date,s.slot_time,a.appointment_id'''
    result=[]
    for raw in conn.execute(sql):
        r=dict(raw); label=labels.get(r['exam_id'],{'exam':r['exam_id'],'modality':''})
        r.update(exam=label['exam'],type=normalize_modality(label['modality'],label['exam']),status='Annulé' if cancelled else 'Confirmé')
        if not cancelled: attendance.enrich(conn,r)
        result.append(r)
    return result

@api.get('/api/staff/records')
def records(token=Depends(require_staff)):
    try:
        labels=catalogue()
        with closing(base.read_db()) as conn:
            conn.execute('BEGIN')
            return {'appointments':fetch_rows(conn,labels),'cancellations':fetch_rows(conn,labels,True),'today':str(today())}
    except sqlite3.Error as e: raise HTTPException(503,'Impossible de consulter la base du centre.') from e

@api.get('/api/staff/agenda')
def agenda(day:date, token=Depends(require_staff)):
    first=day.replace(day=1); end=(first.replace(day=28)+timedelta(days=4)).replace(day=1)
    try:
        labels=catalogue()
        with closing(base.read_db()) as conn:
            conn.execute('BEGIN')
            closures={r[0]:r[1] for r in conn.execute('SELECT closure_date,reason FROM center_closures WHERE closure_date>=? AND closure_date<?',(str(first),str(end)))}
            month_rows=[r for r in fetch_rows(conn,labels) if str(first)<=r['date']<str(end)]
        return {'day':str(day),'today':str(today()),'closures':closures,'counts':dict(Counter(r['date'] for r in month_rows)),'appointments':[r for r in month_rows if r['date']==str(day)]}
    except sqlite3.Error as e: raise HTTPException(503,'Agenda indisponible.') from e

@api.get('/api/staff/dashboard')
def dashboard(token=Depends(require_staff)):
    try:
        labels=catalogue(); d=today(); start=str(d)
        with closing(base.read_db()) as conn:
            conn.execute('BEGIN')
            rows=fetch_rows(conn,labels); cancels=fetch_rows(conn,labels,True)
            closure=conn.execute('SELECT closure_date,reason FROM center_closures WHERE closure_date>=? ORDER BY closure_date LIMIT 1',(start,)).fetchone()
        future=[r for r in rows if r['status']=='Confirmé' and r['date']>=start]
        return {'today':start,'today_count':sum(r['date']==start for r in rows),'total':len(rows),'cancellations':len(cancels),'catalogue_count':len(labels),'week':[{'date':str(d+timedelta(days=i)),'count':sum(r['date']==str(d+timedelta(days=i)) for r in rows)} for i in range(7)],'modalities':dict(Counter(r['type'] for r in rows)),'status_counts':dict(Counter(r['status'] for r in rows)), 'upcoming':future[:5],'closure':dict(closure) if closure else None}
    except sqlite3.Error as e: raise HTTPException(503,'Tableau de bord indisponible.') from e


class AttendanceChange(BaseModel):
    slot_id: int = Field(gt=0)
    version: int = Field(ge=0)
    status: str = Field(max_length=40)

@api.post('/api/staff/appointments/{appointment_id}/status')
def change_attendance(appointment_id: int, body: AttendanceChange, token=Depends(require_staff)):
    try:
        return attendance.update(base.ROOT/'data'/'database'/'medcall.db', appointment_id,
                                 body.slot_id, body.version, body.status)
    except attendance.StatusError as exc:
        raise HTTPException(exc.code, exc.message) from exc
    except sqlite3.Error as exc:
        raise HTTPException(503,'Modification indisponible.') from exc
