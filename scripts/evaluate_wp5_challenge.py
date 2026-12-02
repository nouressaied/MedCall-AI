"""Diagnostic ciblé sur 24 formulations de difficulté. Ne sert PAS à calibrer le seuil.
Attention: liste écrite après inspection d'erreurs V1, donc non indépendante.
"""
import csv
from pathlib import Path
from sklearn.metrics import classification_report,confusion_matrix
from src.frustration import WP5Detector
ROOT=Path(__file__).resolve().parents[1]
with (ROOT/'data/frustration/challenge_manual.csv').open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
d=WP5Detector(model_dir=ROOT/'models/frustration')
if d.neural is None:raise RuntimeError('Entraîner la V2 avant de lancer ce diagnostic')
y=[int(r['label']) for r in rows];p=[]
for r in rows:
 z=d.predict(r['text']);p.append(int(z['frustration_detected']))
 if int(z['frustration_detected'])!=int(r['label']):print('ERREUR',repr(r['text']),'attendu:',r['label'],'score:',z['frustration_score'])
print('Matrice [[TN,FP],[FN,TP]]:',confusion_matrix(y,p,labels=[0,1]).tolist())
print(classification_report(y,p,labels=[0,1],target_names=['NEUTRAL','FRUSTRATED'],zero_division=0))
