"""WP5 V2: régénération déterministe depuis les CSV V1 figés, sans téléchargement ni base SQLite.
Remplace data/frustration/{dataset,train,val,test}.csv ; sauvegarder les éventuelles modifications manuelles avant de lancer.
"""
from pathlib import Path
import csv, random, json, collections
D=Path(__file__).resolve().parents[1]/'data'/'frustration'
NEG=[
"Aucun de ces horaires ne me convient.","Aucun des créneaux proposés ne me convient.","Ces créneaux ne me conviennent pas.","Je ne peux pas venir à {day}.","Ce n'est pas possible pour moi {day}.",
"Je préfère une autre date pour {exam}.","Je voudrais un autre horaire pour {exam}.","Pouvez-vous proposer un créneau différent ?","Je ne peux pas prendre ce rendez-vous.","Non merci, cet horaire ne m'arrange pas.",
"Je suis indisponible à {slot}.","Ce créneau est trop tôt pour moi.","Ce créneau est trop tard pour moi.","Les horaires proposés ne correspondent pas à mes disponibilités.","Je travaille {day}, est-ce possible une autre fois ?",
"Je souhaite consulter les dates de la semaine prochaine.","Je préfère changer la date de mon rendez-vous.","Je voulais plutôt {day}.","Je ne suis libre que le matin.","Je ne suis libre qu'après 15 heures.",
"Je cherche un rendez-vous sans samedi.","Il me faudrait un créneau après le travail.","Ce rendez-vous ne m'intéresse pas finalement.","Je refuse ce créneau, merci d'en proposer un autre.","Non, je préfère choisir plus tard.",
"Je ne sais pas quelle région doit être examinée.","Je ne comprends pas les mots de mon ordonnance.","Pourriez-vous reformuler la question, s'il vous plaît ?","Excusez-moi, pouvez-vous répéter la question ?","Je ne vous ai pas entendu, pourriez-vous répéter ?",
"Je suis hésitant sur la date de {exam}.","J'ai besoin de vérifier mon agenda avant de répondre.","Je ne suis pas sûr de mon horaire.","J'aimerais demander conseil à mon médecin avant de confirmer.","Je suis perdu dans les dates disponibles.",
"Je suis inquiet avant {exam}.","Je suis très stressé à l'idée de l'examen.","Je suis en colère contre mon médecin.","Je n'ai pas apprécié l'accueil de l'autre clinique.","L'hôpital m'a fait attendre trop longtemps.",
"J'en ai marre de mes douleurs au dos.","Cette maladie me fatigue énormément.","Les résultats de mon analyse m'inquiètent.","C'est pénible de subir ces examens médicaux.","Je suis frustré par les démarches de mon assurance.",
"Je voudrais parler directement à un agent humain.","Puis-je être transféré au secrétariat ?","Je souhaite parler à une personne, merci.","J'aimerais obtenir plus d'informations sur {exam}.","Quels documents dois-je présenter pour {exam} ?",
"Je me demande si le docteur est disponible {day}.","Je veux décaler la consultation à {slot}.","Je ne comprends pas pourquoi il faut une ordonnance.","Non, je pensais au genou droit et non au gauche.","Pardon, j'ai changé d'avis : je préfère {day}.",
"Je voudrais voir les prochaines disponibilités.","Le mardi ne me convient pas, le jeudi serait mieux.","Est-ce que je peux sélectionner le deuxième horaire ?","Ce n'est pas le bon examen, je parlais de {exam}.","Je n'arrive pas à choisir entre les deux dates.",
]
POS=[
"Je vous ai déjà dit que {day} ne me convient pas !","Vous me proposez encore les mêmes créneaux !","Arrêtez de me présenter des horaires que j'ai refusés !","Votre assistant ignore toujours mes préférences !","Vous m'avez déjà demandé le nom trois fois !",
"Pourquoi ne retenez-vous pas que je veux {exam} ?","Je vous ai expliqué mon problème et vous recommencez !","Ce chatbot ne comprend jamais ma demande.","Vous tournez en rond, ce n'est pas possible !","Je suis énervé parce que vous ne m'écoutez pas !",
"C'est la troisième fois que je refuse {slot} !","Vous répétez la même question sans arrêt !","Votre système oublie tout ce que je viens de dire !","Arrêtez de me demander encore la région anatomique !","Je vous ai déjà répondu que je ne sais pas !",
"Ça suffit, je ne veux plus répéter mon nom !","Pourquoi votre robot redemande-t-il toutes mes informations ?","Je perds patience avec cet assistant !","Vous me faites perdre mon temps avec ces réponses !","Je vous ai dit de ne pas proposer samedi, encore !",
"Votre système ne respecte aucune des contraintes indiquées.","Je veux un humain : ce chatbot est incapable de comprendre.","Je me répète et vous ne corrigez jamais l'erreur !","Encore cette question ? Vous venez juste de la poser !","Je vous l'ai précisé trois fois, vous n'écoutez pas !",
"Vos réponses n'ont rien à voir avec ce que je demande !","Je vous ai déjà signalé que ce n'est pas {exam} !","Vous avez encore confondu les examens !","Je ne supporte plus vos questions répétitives !","C'est insupportable : l'assistant continue à insister !",
"Je vous ai dit non, pourquoi insistez-vous ?","Vous n'avez toujours pas compris ma réponse !","Ce robot me force à recommencer la réservation !","Vous oubliez chaque fois la date que j'ai donnée !","L'assistant m'a encore proposé le même créneau refusé !",
"Je vous répète que {day} est impossible pour moi !","Je suis fatigué de corriger votre système !","Vous venez encore de mal comprendre ma demande de {exam}.","Arrêtez de tourner autour de la question et écoutez !","J'en ai assez de parler à un robot qui ne comprend pas !",
"Vous avez déjà la bonne information, cessez de la demander !","Le système refuse de prendre en compte mon changement de date !","Votre chatbot recommence exactement la même erreur !","Je vous ai dit que cet horaire est impossible, trois fois !","Je suis contrarié parce que votre assistant répète tout !",
"Je veux signaler que votre robot fonctionne très mal !","Il faut combien de fois pour que vous compreniez ?","Vous insistez avec des dates que j'ai rejetées !","Votre assistant ne me laisse pas expliquer mon besoin !","Je demande autre chose et vous me reposez encore la même question !",
]
EXAMS=['une IRM du genou','un scanner thoracique','une échographie','une radiographie du poignet']
DAYS=['vendredi','lundi','mardi','jeudi']
SLOTS=['9 heures','11 heures','14 heures','16 heures']
def gen_v2():
    original=[]
    with (D/'v1_original/dataset.csv').open(encoding='utf-8-sig',newline='') as f: original=list(csv.DictReader(f))
    assert len(original)==230,(len(original),'Expected V1 230')
    rows=[dict(x) for x in original]
    seen={r['text'].casefold().strip():r for r in rows}
    rng=random.Random(20261119)
    for label,templates in [(0,NEG),(1,POS)]:
        keys=list(range(len(templates)));rng.shuffle(keys)
        ntr=round(.70*len(keys));nval=round(.15*len(keys))
        split_by_i={i:('train' if p<ntr else 'val' if p<ntr+nval else 'test') for p,i in enumerate(keys)}
        for i,template in enumerate(templates):
            group=f'v2_{"neg" if label==0 else "pos"}_{i:03d}'
            # 3 per variable template, only 1 for literal, to limit oversampling exact duplicates.
            has_var='{' in template
            num=3 if has_var else 1
            for j in range(num):
                t=template.format(exam=EXAMS[(i+j)%len(EXAMS)],day=DAYS[(i+j)%len(DAYS)],slot=SLOTS[(i+j)%len(SLOTS)])
                k=t.casefold().strip()
                if k in seen:
                    # Preserve the original independent split. No duplicate allowed.
                    if int(seen[k]['label'])!=label: raise RuntimeError(f'Conflicting label for {t}')
                    continue
                r={'text':t,'label':str(label),'group':group,'split':split_by_i[i],'source':'SYNTHETIC_V2'}
                seen[k]=r;rows.append(r)
    assert 350<=len(rows)<=550,len(rows)
    for filename,items in [('dataset.csv',rows)]+[(s+'.csv',[r for r in rows if r['split']==s]) for s in ('train','val','test')]:
        with (D/filename).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=['text','label','group','split','source']);w.writeheader();w.writerows(items)
    info={'n_v1':len(original),'n_v2':len(rows),'splits':dict(collections.Counter(r['split'] for r in rows)), 'labels':dict(collections.Counter(r['label'] for r in rows)), 'source':'synthetic, manual annotation recommended'}
    (D/'dataset_info_v2.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
    return info

if __name__=="__main__":
    print(gen_v2())
