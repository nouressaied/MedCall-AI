"""Paired synthetic FR intent experiment. No application or database writes."""
import csv,json,hashlib,re,unicodedata
from pathlib import Path
from datetime import datetime
from time import perf_counter
from statistics import mean

CORPUS={
'GENERAL_INFO': '''À quelle heure fermez-vous le lundi soir ?
Puis-je régler la facture en espèces ?
Quel est le numéro de téléphone de votre accueil ?
Votre bâtiment possède-t-il un ascenseur ?
Comment accéder au centre en transports en commun ?
Acceptez-vous les chèques pour le paiement ?
Y a-t-il une salle d'attente pour les accompagnants ?
Le centre reste-t-il ouvert pendant les vacances scolaires ?
Pourriez-vous me communiquer votre adresse exacte ?
Est-ce que vous délivrez une facture après le paiement ?
Puis-je venir récupérer un compte rendu sans rendez-vous ?
Où se trouve l'entrée principale du bâtiment ?
Disposez-vous d'un accès pour les personnes en fauteuil roulant ?
Est-il possible de payer en plusieurs fois ?
Le secrétariat répond-il aux appels le dimanche ?
Quels justificatifs faut-il présenter à l'accueil ?
Peut-on obtenir un reçu par courrier électronique ?
Les enfants peuvent-ils attendre avec leur accompagnant ?
Est-ce que votre centre accepte ma carte bancaire ?
Comment joindre le service administratif ?''',
'EXAM_INFO': '''Combien de minutes dure un scanner des reins ?
Comment se déroule une radiographie du bassin ?
Dois-je enlever ma montre avant une IRM de la main ?
Une échographie de la vessie nécessite-t-elle de boire de l'eau ?
Le scanner cérébral utilise-t-il des rayons X ?
Quelle est la préparation prévue pour une IRM pelvienne ?
Une radiographie de la hanche se fait-elle debout ?
À quoi sert le produit de contraste pendant un scanner ?
Est-il nécessaire de retirer mes boucles d'oreilles pour une IRM ?
Combien de temps faut-il rester immobile pendant une IRM lombaire ?
Comment se passe une échographie du mollet gauche ?
Faut-il retirer ses chaussures pour une radiographie du pied ?
Quelle tenue faut-il porter lors d'une mammographie ?
Le scanner des sinus prend-il longtemps ?
Comment se déroule un examen par échographie de la thyroïde ?
Quelle préparation faut-il prévoir avant un scanner hépatique ?
Est-ce que la radiographie du poignet utilise des rayons X ?
Le scanner du rachis nécessite-t-il une injection de contraste ?
Combien de temps dure la radio du bassin en général ?
Comment se déroule une IRM de la cheville droite ?''',
'CHECK_AVAILABILITY': '''Quels créneaux restent libres pour une IRM de la hanche ?
Pouvez-vous vérifier les disponibilités pour un scanner des reins ?
Y a-t-il une place pour une radio du bassin mercredi prochain ?
Quelles heures sont encore libres pour une échographie pelvienne ?
Avez-vous des créneaux après 18 heures pour un scanner ?
Je voudrais connaître les disponibilités pour une IRM cervicale.
Pour une mammographie, reste-t-il un créneau cette semaine ?
Vérifiez le planning des radiographies pour mardi matin.
Quel est le premier créneau libre pour une échographie du coude ?
Des places sont-elles disponibles le 23 décembre pour un scanner thoracique ?
Puis-je connaître les horaires disponibles pour une IRM du pied ?
Quels rendez-vous sont libres entre 14 h et 17 h jeudi ?
Avez-vous un créneau disponible avant midi pour une radiographie ?
Pouvez-vous consulter le calendrier des scanners pour la semaine prochaine ?
Quels créneaux proposez-vous pour une échographie de la main gauche ?
Y a-t-il des disponibilités pour une radio du genou samedi ?
Quelles dates restent possibles pour une IRM du rachis dorsal ?
Est-ce qu'un créneau de scanner abdominal se libère vendredi ?
Quels sont les prochains créneaux libres après 15 h 30 ?
Vérifiez si une place est disponible pour une échographie lundi.''',
'BOOK_APPOINTMENT': '''Réservez-moi un scanner des poumons pour mardi.
Je souhaiterais prendre rendez-vous pour une radio du bassin.
Pouvez-vous programmer une IRM de mon épaule gauche ?
Je veux réserver une échographie de la vessie jeudi matin.
Fixez-moi un rendez-vous pour une radiographie du coude droit.
Merci de réserver une IRM du poignet pour vendredi.
Je souhaite prendre rendez-vous pour un scanner hépatique.
Pourriez-vous me réserver une mammographie lundi ?
Je voudrais programmer une échographie du mollet droit.
Prenez un rendez-vous à mon nom pour une IRM cervicale.
Réservez une radiographie du pied gauche à 14 heures.
Je veux fixer un rendez-vous pour un scanner de la hanche.
Inscrivez-moi pour une échographie de la thyroïde samedi.
Je souhaite réserver une radio du bassin demain matin.
Programmez mon scanner des sinus pour la semaine prochaine.
Je voudrais prendre rendez-vous pour une IRM du rachis dorsal.
Merci de me fixer un rendez-vous pour une échographie abdominale.
Je souhaite réserver un scanner du genou sans injection.
Pouvez-vous me programmer une radiographie de la main droite ?
Je veux prendre rendez-vous pour une IRM pelvienne après 16 heures.'''
}
def normalize(s):
    return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',s).casefold()))
def build_rows():
    rows=[{'id':f'I{i:03d}','fr':p,'expected':label} for i,(label,p) in enumerate(((label,p) for label,block in CORPUS.items() for p in block.splitlines()),1)]
    assert len(rows)==80 and all(len(x.splitlines())==20 for x in CORPUS.values())
    assert len({normalize(r['fr']) for r in rows})==80
    return rows

def main():
    from sklearn.metrics import accuracy_score,precision_recall_fscore_support,confusion_matrix
    from src.translation.translator import charger_modele,traduire_vers_anglais
    from src.qualification.intent_classifier import charger_classifieur,classifier_intention
    from src.qualification.intent_resolver import resoudre_intention
    from scripts.compare_translation_v2 import adapt
    from scripts.compare_translation_v3 import adapt_v3
    rows=build_rows(); labels=list(CORPUS)
    # Exclude exact normalized matches to available training/validation files and earlier translation source sentences.
    seen=set(); checked=[]
    paths=[p for d in ('intents','intents_v2','intents_v3') for p in (Path('data')/d).glob('*.csv') if p.stem in ('train','validation','val')]
    paths+= [p for p in Path('results/translation').rglob('*.csv') if p.name in ('corpus.csv','details.csv','comparison.csv')]
    for p in paths:
        with p.open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                for k in ('text','fr','text_fr','source_fr'):
                    if r.get(k): seen.add(normalize(r[k]))
        checked.append(str(p))
    overlap=[r['id'] for r in rows if normalize(r['fr']) in seen]
    if overlap: raise ValueError(f'Exact overlap found: {overlap}. Review corpus before running.')
    t=perf_counter(); charger_modele(); load_translation=perf_counter()-t
    t=perf_counter(); _,model=charger_classifieur(); load_classifier=perf_counter()-t
    if set(model.config.id2label.values())!=set(labels): raise ValueError('Unexpected model labels')
    warm=traduire_vers_anglais('Bonjour, merci de votre aide.'); classifier_intention(warm); classifier_intention('Bonjour, merci de votre aide.')
    configs=['A','B','C','D','E','F','G']
    for row in rows:
        fr=row['fr']; t=perf_counter(); en=traduire_vers_anglais(fr); tt=perf_counter()-t
        t=perf_counter(); v2,_=adapt(fr,en); t2=perf_counter()-t
        t=perf_counter(); v3,_=adapt_v3(fr,en); t3=perf_counter()-t
        row.update(v1=en,v2=v2,v3=v3,translation_seconds=tt)
        for key,text,extra,hybrid_key in [('A',fr,0,None),('B',en,tt,'E'),('C',v2,tt+t2,'F'),('D',v3,tt+t3,'G')]:
            t=perf_counter(); pred=classifier_intention(text); dt=perf_counter()-t
            row.update({key:pred['intent'],key+'_score':pred['score'],key+'_seconds':dt+extra})
            if hybrid_key:
                t=perf_counter(); result=resoudre_intention(text,pred); dr=perf_counter()-t
                row.update({hybrid_key:result['intent'],hybrid_key+'_seconds':extra+dt+dr,hybrid_key+'_rule':result.get('rule'),hybrid_key+'_clarification':result['clarification_recommandee']})
        print(row['id'],row['expected'],' '.join(f'{k}={row[k]}' for k in configs),flush=True)
    y=[r['expected'] for r in rows]; metrics={}
    for k in configs:
        pred=[r[k] for r in rows]; p,r,f,_=precision_recall_fscore_support(y,pred,labels=labels,average='macro',zero_division=0)
        times=sorted(x[k+'_seconds'] for x in rows)
        q=(len(times)-1)*.95; j=int(q); p95=times[j]+(q-j)*(times[min(j+1,len(times)-1)]-times[j])
        metrics[k]={'correct':sum(a==b for a,b in zip(y,pred)),'accuracy':accuracy_score(y,pred),'precision_macro':p,'recall_macro':r,'f1_macro':f,'confusion_matrix':confusion_matrix(y,pred,labels=labels).tolist(),'mean_seconds':mean(times),'p95_seconds':p95}
        if k in 'EFG': metrics[k]['clarifications']=sum(x[k+'_clarification'] for x in rows)
    pairs={}
    for a,b in [('A','B'),('B','C'),('B','D'),('E','G'),('F','G'),('D','G')]:
        pairs[a+'_'+b]={'corrected':sum(x[a]!=x['expected'] and x[b]==x['expected'] for x in rows),'regressed':sum(x[a]==x['expected'] and x[b]!=x['expected'] for x in rows)}
    summary={'protocol':'Paired synthetic French single-turn four-class benchmark; no human validation; exact normalized overlap screening only; hybrid rules English only; latencies reconstructed from shared translation and classifier calls, not end-to-end.', 'n':len(rows),'labels':labels,'checked_files':checked,'exact_overlap':overlap,'translation_load_seconds':load_translation,'classifier_load_seconds':load_classifier,'adaptation_hashes':{name:hashlib.sha256((Path('scripts')/name).read_bytes()).hexdigest() for name in ('compare_translation_v2.py','compare_translation_v3.py')},'metrics':metrics,'paired_changes':pairs}
    out=Path('results/translation')/('intent_impact_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));out.mkdir(parents=True)
    with (out/'details.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    (out/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(summary,indent=2,ensure_ascii=False)); print('RESULTS:',out)
if __name__=='__main__': main()
