"""Demo-only appointment dialogue. No model calls, no OTP, no identity claim."""
from __future__ import annotations
import os, re
from datetime import datetime
from zoneinfo import ZoneInfo
from src.agent.confirmation import normaliser as norm, decision_confirmation
from src.agent.booking_dialogue import _date_orale, _heure_orale, _nom_reservation, _date_preferee, _extraire_heure_demandee
from src.agent.conversation_v3 import weekday_reference, DAYS, abandon, courtesy, keyboard_name_request, name_retry
from src.agent.calendar_tools import chercher_creneaux
from src.storage.reschedule_v4 import rechercher, deplacer
from src.storage.appointment_management import annuler_rendez_vous

KEY = '_existing_v4'

def enabled():
    return os.getenv('MEDCALL_CONVERSATION_V4') == '1'

def intent(text):
    t=norm(text)
    if re.search(r'\b(?:ne|pas|ni|ou|mais|peut etre)\b',t): return None
    a=[]
    if re.search(r'\b(?:annuler|annulez|supprimer)\b',t): a.append('cancel')
    if re.search(r'\b(?:deplacer|modifier|reporter|decaler|recaler|reprogrammer|changer|avancer)\b',t): a.append('move')
    if re.search(r'\b(?:consulter|retrouver|verifier|connaitre|quand|voir|quelle date|quelle heure)\b',t): a.append('read')
    return a[0] if len(a)==1 else None

def ref(text):
    m=re.fullmatch(r'(?:(?:mon )?numero(?: de (?:reservation|rendez vous))?(?: est| c est)? |(?:le )?numero |reference )?(\d{1,12})',norm(text))
    return int(m[1]) if m and int(m[1])>0 else None

def without_reference(text):
    return norm(text) in {
        'non', 'non merci', 'sans numero', 'je ne sais pas',
        'sans numero je l ai oublie', 'sans numero j ai oublie',
        'je l ai oublie', 'j ai oublie mon numero de reservation',
        'je n ai pas de numero', 'je ne connais pas mon numero',
        'je n ai pas mon numero', 'j ai oublie mon numero',
        'j ai oublie le numero', 'j ai oublie les numeros',
        'je ne m en souviens plus', 'je ne l ai pas',
        'je ne connais pas le numero', 'je ne l ai plus',
        'rechercher par date', 'recherche par date',
    }


def date_input(text):
    t=norm(text)
    if re.search(r'\b(?:ne|pas|ni|ou|mais|sauf|avant|apres le|peut etre)\b',t): return None
    today=datetime.now(ZoneInfo('Africa/Tunis')).date()
    base=re.sub(r' (?:a (?:[01]?\d|2[0-3]) ?(?:heures?|h)(?: ?[0-5]\d)?|a (?:[01]?\d|2[0-3]) [0-5]\d|(?:l )?apres midi|(?:le )?matin)$','',t)
    base=re.sub(r'^(?:j ai dit )?(?:finalement )?(?:je (?:voudrais|souhaite|veux|prefere|choisis) (?:le deplacer |le reporter )?(?:a |au )?|pour |a |au |plutot )?','',base)
    base=re.sub(r'^le ','',base)
    base=re.sub(r' (?:merci|s il vous plait)$','',base)
    recognized,d=weekday_reference(base,today)
    if recognized: return d.isoformat() if d else None
    if re.fullmatch(r'(?:'+ '|'.join(DAYS)+r'|demain|apres demain|aujourd hui)',base):
        return _date_preferee(base)
    from src.agent.availability_followup import resolve_reference
    try:
        d=resolve_reference(base,None,today)
        # Explicit year is preserved; yearless dates follow the future convention.
        if d<today and not re.search(r'\b\d{4}\b',base):
            d=d.replace(year=today.year+1)
        return d.isoformat()
    except (ValueError,OverflowError): return None

def exam_label(exam_id):
    from src.exams.matcher import charger_examens
    try:
        return next((r['nom_examen'] for r in charger_examens() if r['exam_id']==exam_id),'votre examen')
    except (OSError,KeyError,ValueError): return 'votre examen'

def when(row):
    return f"le {_date_orale(row['slot_date'])} à {_heure_orale(row['slot_time'])}"

def business_reply(text, session):
    """Only suppress false positives for exact confirmations or valid offered choices."""
    flow=session.get(KEY) or {}; stage=flow.get('step')
    if stage in {'CONFIRM_MOVE','CONFIRM_CANCEL'}:
        return decision_confirmation(text, 'cancellation' if stage=='CONFIRM_CANCEL' else 'move') in {'YES','NO'}
    if stage=='CHOOSE': return (choose(text,flow.get('slots',[])) is not None or date_input(text) is not None or hour_choice(text) is not None)
    if stage=='ACTION' and intent(text): return True
    if stage in {'DATE','NEW_DATE'}: return date_input(text) is not None
    if stage=='REF': return ref(text) is not None or without_reference(text)
    if stage=='NAME':
        return (without_reference(text) or keyboard_name_request(text) or ref(text) is not None or norm(text) in {
            'changer le numero','corriger le numero','autre numero','modifier le numero'
        } or abandon(text) or courtesy(text))
    return abandon(text) or courtesy(text)

def hour_choice(text):
    """Strict hour-only choice; never turn a negation or two times into a selection."""
    t=norm(text)
    t=re.sub(r'^(?:oui )?(?:(?:je (?:confirme|choisis|prends|prefere|voudrais)|plutot) )?(?:le creneau (?:de |a )?)?(?:a )?', '', t)
    t=re.sub(r' (?:merci|s il vous plait|me convient|me va)$', '', t)
    m=re.fullmatch(r'([01]?\d|2[0-3]) ?(?:heures?|h)(?: ?([0-5]\d))?', t)
    if not m:
        # A colon is preserved in the original, but normalization replaces it with a space.
        if ':' in str(text):
            m=re.fullmatch(r'([01]?\d|2[0-3]) ([0-5]\d)',t)
    return f'{int(m[1]):02d}:{int(m[2] or 0):02d}' if m else None


def choose(text, slots):
    t=norm(text)
    if t in {'oui','oui je confirme','oui ca me convient','oui ca me va','cet horaire me convient','oui exactement','d accord'} and len(slots)==1: return slots[0]
    m=re.fullmatch(r'(?:je (?:choisis|prends|confirme) )?(?:le |la )?(premier|premiere|deuxieme|second|troisieme)(?: (?:creneau|horaire))?(?: (?:(?:me )?convient(?: parfaitement)?|est parfait|me va))?',t)
    if m:
        i={'premier':0,'premiere':0,'deuxieme':1,'second':1,'troisieme':2}[m[1]]
        return slots[i] if i<len(slots) else None
    h=hour_choice(text)
    if h:
        candidates=[s for s in slots if s['slot_time']==h]
        if len(candidates)==1: return candidates[0]
    return None

def handle(text, session):
    session['_wp7_route']='EXISTING_APPOINTMENT'
    t=norm(text)
    flow=session.get(KEY)
    if flow and (abandon(text) or t in {'annuler la demande','je veux garder mon rendez vous','je ne veux plus modifier'}):
        session.pop(KEY,None); return "D'accord. Votre rendez-vous reste inchangé."
    if flow is None:
        session[KEY]={'step':'REF','operation':intent(text)}
        session.pop('_wp2_temporal_pending',None)
        embedded=re.search(r'\b(?:numero de reservation|reference) (?:est |c est )?(\d{1,12})\b',t)
        if embedded and int(embedded[1])>0:
            session[KEY].update(step='NAME',reference=int(embedded[1]))
            return 'Puis-je avoir votre nom et prénom ?'
        return 'Avez-vous votre numéro de réservation ? Sinon, nous pouvons rechercher par nom et date.'
    stage=flow['step']
    if stage=='REF':
        n=ref(text)
        if n is not None: flow['reference']=n
        elif not without_reference(text):
            return 'Donnez-moi votre référence, ou dites-moi si vous ne l’avez pas.'
        flow['step']='NAME'; return 'Puis-je avoir votre nom et prénom ?'
    if stage=='NAME':
        # Explicit alternatives only: never infer a new reference from a name.
        if without_reference(text) and t not in {'non','non merci','je ne sais pas'}:
            flow.pop('reference',None); flow.pop('name',None)
            return 'Puis-je avoir votre nom et prénom ? Nous rechercherons ensuite par date.'
        if t in {'changer le numero','corriger le numero','autre numero','modifier le numero'}:
            flow.pop('reference',None); flow.pop('name',None); flow['step']='REF'
            return 'Indiquez votre numéro de réservation.'
        n=ref(text)
        if n is not None:
            flow['reference']=n; flow.pop('name',None)
            return 'Puis-je avoir votre nom et prénom ?'
        if name_retry(text):
            return 'Redonnez-moi votre nom et prénom, ou saisissez-les au clavier.'
        name=_nom_reservation(text)
        if not name: return 'Pouvez-vous préciser votre nom et prénom ?'
        flow['name']=name
        if 'reference' not in flow:
            flow['step']='DATE'; return 'À quelle date est prévu votre rendez-vous actuel ?'
        rows=rechercher(name,reference=flow['reference'])
    elif stage=='DATE':
        day=date_input(text)
        if not day: return 'Pouvez-vous préciser la date complète de votre rendez-vous actuel ?'
        rows=rechercher(flow['name'],date=day)
    elif stage=='DISAMBIGUATE':
        h=_extraire_heure_demandee(text)
        rows=[r for r in flow['matches'] if r['slot_time']==h]
        if len(rows)!=1: return 'Plusieurs rendez-vous correspondent. Précisez votre référence en recommençant la recherche, ou donnez une heure unique.'
    else: rows=None
    if rows is not None:
        if not rows:
            # No disclosure of whether the reference exists. Keep the query
            # context but never authorize on a fuzzy name or failed lookup.
            flow.pop('name',None); flow.pop('original',None); flow.pop('matches',None)
            flow['step']='NAME'
            return ('Je ne trouve pas de correspondance avec ces informations. Répétez ou saisissez votre nom complet. '
                    'Vous pouvez aussi dire « changer le numéro » ou « rechercher par date ».')
        if len(rows)>1:
            flow.update(step='DISAMBIGUATE',matches=rows)
            return 'Plusieurs rendez-vous correspondent. À quelle heure est prévu celui que vous recherchez ?'
        row=rows[0]; flow['original']=row; flow.pop('matches',None)
        description=f"J'ai retrouvé votre rendez-vous : {exam_label(row['exam_id'])}, {when(row)}."
        op=flow.get('operation')
        if op=='read':
            flow['step']='ACTION'; return description+' Souhaitez-vous le déplacer, l’annuler ou autre chose ?'
        if op=='cancel':
            flow['step']='CONFIRM_CANCEL'; return description+' Confirmez-vous son annulation ?'
        if op=='move':
            flow['step']='NEW_DATE'; return description+' Quelle nouvelle date souhaitez-vous ?'
        flow['step']='ACTION'; return description+' Souhaitez-vous le déplacer ou l’annuler ?'
    row=flow.get('original')
    if stage=='ACTION':
        op=intent(text)
        if op=='move': flow['step']='NEW_DATE'; return 'Quelle nouvelle date souhaitez-vous ?'
        if op=='cancel': flow['step']='CONFIRM_CANCEL'; return f"Confirmez-vous l'annulation du rendez-vous {when(row)} ?"
        if t in {'non','non merci','merci'} or courtesy(text):
            session.pop(KEY,None); return 'Avec plaisir. Puis-je vous aider pour autre chose ?'
        return 'Souhaitez-vous consulter, déplacer ou annuler ce rendez-vous ?'
    if stage in {'NEW_DATE','CHOOSE'}:
        if stage=='CHOOSE':
            chosen=choose(text,flow.get('slots',[]))
            if chosen:
                flow.update(step='CONFIRM_MOVE',chosen=chosen)
                return f"Vous souhaitez déplacer le rendez-vous {when(row)} au {_date_orale(chosen['slot_date'])} à {_heure_orale(chosen['slot_time'])}. Confirmez-vous ce changement ?"
        day=date_input(text)
        if not day:
            if stage=='CHOOSE' and flow.get('slots'):
                options=' ou '.join(_heure_orale(s['slot_time']) for s in flow['slots'])
                return f'Le jour est bien enregistré. Je vous propose {options}. Cet horaire vous convient-il ?' if len(flow['slots'])==1 else f'Le jour est bien enregistré. Quel créneau choisissez-vous parmi {options} ?'
            return 'Quelle nouvelle date souhaitez-vous ? Précisez le jour et, si nécessaire, le mois.'
        period='APRES_MIDI' if 'apres midi' in t else 'MATIN' if 'matin' in t else None
        hour=_extraire_heure_demandee(text)
        result=chercher_creneaux(row['exam_id'],date=day,periode=period,apres=hour,avant=hour,limite=10)
        slots=result.get('slots',[])
        if not slots:
            flow.update(step='NEW_DATE',slots=[]); return 'Aucun créneau ne correspond. Quelle autre date ou heure souhaitez-vous ?'
        if hour and len(slots)==1:
            chosen=slots[0]; flow.update(step='CONFIRM_MOVE',chosen=chosen)
            return f"Vous souhaitez déplacer le rendez-vous {when(row)} au {_date_orale(chosen['slot_date'])} à {_heure_orale(chosen['slot_time'])}. Confirmez-vous ce changement ?"
        flow.update(step='CHOOSE',slots=slots)
        if len(slots)==1:
            return f"Un créneau est disponible le {_date_orale(day)} à {_heure_orale(slots[0]['slot_time'])}. Cela vous convient-il ?"
        return f"Pour le {_date_orale(day)}, je peux proposer "+' ou '.join(_heure_orale(s['slot_time']) for s in slots)+'. Quel horaire préférez-vous ?'
    if stage in {'CONFIRM_MOVE','CONFIRM_CANCEL'}:
        dec=decision_confirmation(text,'cancellation' if stage=='CONFIRM_CANCEL' else 'move')
        if dec=='NO':
            session.pop(KEY,None); return "D'accord. Votre rendez-vous reste inchangé."
        if dec!='YES': return 'Dites « oui, je confirme » ou « non ».'
        # Commit only the explicitly recapped change. No fallback to new booking.
        if stage=='CONFIRM_MOVE':
            chosen=flow['chosen']; ok=deplacer(row,chosen['slot_id'],confirmation_explicite=True,expected_slot=chosen)
            session.pop(KEY,None)
            return (f"Votre rendez-vous a été déplacé {when(chosen)}. Votre référence reste {row['appointment_id']}." if ok else "Le changement n'a pas été effectué. Votre demande doit être vérifiée auprès du secrétariat.")
        result=annuler_rendez_vous(row['appointment_id'],row['patient_name'],row['slot_date'],row['slot_time'],confirmation_explicite=True)
        session.pop(KEY,None)
        return 'Votre rendez-vous a été annulé.' if result.get('success') else "L'annulation n'a pas été effectuée. Veuillez vérifier auprès du secrétariat."
    session.pop(KEY,None); return 'Pouvez-vous reformuler votre demande ?'
