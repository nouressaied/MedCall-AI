# MedCall-AI — migration React locale

À extraire **dans la racine du projet MedCall-AI existant**, à côté de app.py. Ne pas remplacer src/, models/, data/, scripts/, interface.py ou la base. Ce ZIP est une extension et ne contient pas les modèles ni les données.

## Démarrage Windows (PowerShell)

Terminal 1, racine :
```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-react.txt
ollama list
python -m uvicorn react_api.main:api --host 127.0.0.1 --port 8000
```
Attendre `Application startup complete`. Pas de `--reload` ni de workers multiples (GPU et sessions en mémoire). L'initialisation existante du calendrier réalise une sauvegarde SQLite. Si Ollama ne tourne pas, ouvrir Ollama ou `ollama serve` dans un terminal séparé. Le modèle utilisé reste celui de votre projet.

Terminal 2, racine :
```powershell
cd frontend-react
npm install
npm run dev
```
Ouvrir http://localhost:5173 (Node.js 22 recommandé). Autoriser le micro. L'API est accessible sur http://127.0.0.1:8000/docs. Vite transmet /api via proxy local. Arrêter Streamlit pendant les essais.

## Comportement
- Assistant : démarrage/arrêt manuel, WAV PCM mono 16 kHz, transcription avant envoi, correction, refaire/supprimer, texte alternatif, réponse texte puis WAV séparé, lecture automatique désactivable. L'audio rejeté est transmis au mécanisme WP7 seulement sur envoi explicite. Le navigateur peut bloquer l'autoplay, le lecteur reste disponible.
- Agenda : recherche par examen, dates et fermetures, créneaux réels, contrôle des ressources. Lecture seule, pas de modification directe. Les créneaux non générés restent non vérifiés.
- Analyse : données de la dernière réponse, temps mesurés, rapports JSON existants, pas de valeurs inventées. Le préchargement couvre Whisper et WP5 ; les autres modèles restent gérés par le backend existant.
- API : sessions éphémères, isolation des brouillons, appels métier sérialisés, pas d'authentification. Usage local avec données fictives uniquement. Les réservations app.py restent réelles dans la base locale de démonstration. Les annulations par nom/date ne constituent pas une vérification d'identité. Aucun transfert réel.

## Validation
`python -m compileall -q react_api` puis `npm run build` dans frontend-react. Tester horaires deux fois, noter STT / API tour / TTS + processus, puis réservation fictive et annulation de ce même rendez-vous. Vérifier les pages Agenda et Analyse. La vitesse du LLM n'est pas changée par React ; les mesures ne sont pas comparables au temps de lecture sonore. En cas d'erreur après une confirmation, vérifier l'agenda avant de réessayer. Les tests métier WP6/WP7 existants restent nécessaires.

## Choix et limites
Adaptateur basé sur les signatures app.py, STT et SQLite communiquées dans les échanges ; il faut valider sur le vrai projet Windows. La voix SAPI5 existante est conservée. Pas de nouveau modèle, pas de dépendance Gemini, pas de remplacement des données par celles de Yosr. Inspiration : capture microphone et conversion WAV du projet MedicalCallAgent, séparation API/UI. Maquette : bleu/blanc, trois pages, panneau d'analyse latéral, aucun compte fictif. Aucun changement de logique métier. Les résultats d'évaluation sont affichés dans leur format réel. Les temps de sous-modules internes non instrumentés ne sont pas inventés. Ne pas exposer sur Internet.
