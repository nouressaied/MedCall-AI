# MedCall-AI
### Assistant conversationnel vocal intelligent pour un centre d'imagerie médicale

**Deep Learning · NLP · Speech-to-Text · RAG · Agent intelligent · Text-to-Speech**

Projet académique — Cycle ingénieur Big Data & Intelligence Artificielle — Polytech International.

**Version : V19 — Prototype évalué**

---

## 1. Présentation du projet

MedCall-AI est un assistant conversationnel vocal destiné à automatiser les demandes administratives des patients d'un centre d'imagerie médicale.

Le système permet au patient d'interagir naturellement par la voix avec un assistant intelligent capable de comprendre sa demande, d'identifier un examen, de consulter les disponibilités, de gérer les rendez-vous et de fournir des informations documentaires.

L'application intègre des mécanismes de sécurité permettant de détecter les demandes hors périmètre, les situations potentiellement urgentes, les ambiguïtés et la frustration du patient, afin de proposer une orientation vers un interlocuteur humain.

MedCall-AI est un prototype académique. Il ne fournit ni diagnostic médical ni prescription thérapeutique.

## 2. Problématique

Les centres d'imagerie médicale doivent gérer un nombre important de demandes téléphoniques répétitives : prise de rendez-vous, consultation des disponibilités, modification ou annulation de rendez-vous et demandes d'informations générales.

Comment concevoir un assistant vocal intelligent capable d'automatiser ces interactions tout en garantissant la cohérence des réponses, l'intégrité de l'agenda, la maîtrise de la latence et la sécurité du patient ?

## 3. Fonctionnalités principales

### Espace patient

- Interaction vocale par messages et mode appel.
- Reconnaissance automatique de la parole.
- Compréhension des intentions.
- Identification des examens d'imagerie.
- Consultation des disponibilités.
- Prise, consultation, modification et annulation des rendez-vous.
- Gestion des préférences temporelles.
- Réponses documentaires fondées sur un corpus RAG.
- Détection de la frustration.
- Questions de sécurité pré-examen.
- Orientation humaine simulée.
- Génération de réponses vocales.

### Espace secrétariat

- Authentification sécurisée.
- Consultation de l'agenda.
- Consultation des rendez-vous.
- Gestion des statuts des rendez-vous passés.
- Historisation des modifications.
- Protection contre les modifications concurrentes.
- Conservation de l'intégrité des réservations.

## 4. Architecture générale

Le système repose sur une architecture modulaire hybride associant des modèles Deep Learning, des règles déterministes, un agent intelligent et des outils métier.

```mermaid
flowchart TD
    A[Audio patient] --> B[Controle qualite audio]
    B --> C[Whisper Medium]
    C --> D[Filtre de securite]
    D -->|Escalade| E[Orientation humaine]
    D -->|Autorisation| F[Compréhension de la demande]
    F --> G[Traduction FR-EN]
    G --> H[XLM-RoBERTa et regles]
    D --> J[Detection frustration MiniLM MLP]
    H --> I[Agent intelligent WP6]
    J --> I
    I --> K[Gazetteer WP4]
    I --> L[RAG documentaire]
    I --> M[Agenda SQLite]
    K --> N[Validation de la reponse]
    L --> N
    M --> N
    E --> N
    N --> O[Piper TTS]
    O --> P[Audio de sortie]
```

Cette représentation est fonctionnelle et simplifiée. Les branches déterministes peuvent éviter certains appels aux modèles lorsque le contexte permet une décision fiable.

## 5. Work Packages

| WP | Description | Solution |
|---|---|---|
| WP1 | Constitution des données | Catalogue, corpus documentaire, annotations et audio |
| WP2 | Traitement vocal | Whisper, traduction neuronale et Piper |
| WP3 | Classification des intentions | XLM-RoBERTa et règles contextuelles |
| WP4 | Identification des examens | Gazetteer, RapidFuzz et fallback LLM |
| WP5 | Détection de frustration | MiniLM, MLP et règles lexicales |
| WP6 | Agent intelligent | Planificateur, mémoire, RAG et outils métier |
| WP7 | Sécurité | Filtrage, clarification et transfert humain |

## 6. Données

Les données utilisées dans le cadre du projet sont principalement synthétiques ou constituées spécifiquement pour les expérimentations académiques.

| Ressource | Volume |
|---|---:|
| Catalogue des examens | 220 examens |
| Phrases annotées | 1 060 |
| Corpus audio principal d'évaluation STT | 40 enregistrements |
| Corpus complémentaire pré-examen | 15 enregistrements |
| Test de classification WP3 | 80 exemples |
| Test d'identification WP4 | 100 exemples |
| Test inédit WP5 V3 | 40 exemples |
| Corpus de traduction | 60 exemples |
| Documents RAG | 7 documents |

Le catalogue couvre quatre modalités principales : IRM, scanner, radiographie et échographie.

Les données audio, les bases SQLite et les ressources potentiellement sensibles sont exclues du dépôt Git.

## 7. Modèles Deep Learning

### 7.1 Reconnaissance vocale — Whisper

Deux tailles de Whisper ont été comparées : Small et Medium.

Configuration finale :

- Faster-Whisper Medium.
- Accélération CUDA.
- Quantification INT8_FLOAT16.
- Beam Search.
- Voice Activity Detection.
- Contexte lexical spécialisé en imagerie médicale.
- Contrôle de qualité et confirmation des éléments temporels sensibles.
- Fallback CPU.

### 7.2 Traduction neuronale

La traduction français-anglais repose sur un modèle Helsinki-NLP.

Des mécanismes de correction permettent de mieux préserver les termes anatomiques, les modalités d'imagerie, les expressions temporelles et les négations.

### 7.3 Classification des intentions — XLM-RoBERTa

Le classificateur repose sur XLM-RoBERTa Base fine-tuné pour la classification des demandes.

Architecture :

- 12 couches Transformer.
- 12 têtes d'attention.
- Dimension cachée : 768.
- Couche finale de classification à quatre classes.
- Entraînement sur cinq epochs.

La classification neuronale est complétée par des règles contextuelles. Le routage métier final distingue les nouveaux rendez-vous, les rendez-vous existants, les demandes d'informations et les demandes nécessitant une intervention humaine.

### 7.4 Identification des examens

Le module WP4 combine :

- Normalisation linguistique.
- Extraction des entités.
- Filtrage par modalité.
- Filtrage anatomique.
- Gestion de la latéralité.
- Gazetteer.
- Similarité approximative RapidFuzz.
- Fallback LLM sur des candidats autorisés.
- Validation finale dans le catalogue.

L'assistant doit demander une clarification lorsqu'un examen ne peut pas être identifié de manière suffisamment fiable.

### 7.5 Détection de frustration

Le module WP5 utilise des embeddings multilingues MiniLM de dimension 384 et un réseau de neurones MLP.

```text
Texte transcrit
      |
MiniLM multilingual
      |
Embedding 384D
      |
Couche dense 128
      |
Activation et dropout
      |
Couche de sortie
      |
Score de frustration
```

Trois architectures ont été comparées : MLP 32, MLP 64 et MLP 128.

Le modèle retenu comporte 49 409 paramètres entraînables.

La décision finale combine les scores neuronaux, les règles lexicales et les contrôles contextuels.

Configuration calibrée V3 :

- Alpha : 0,6.
- Seuil de décision : 0,3.

### 7.6 Modèle génératif

Le modèle principal est Qwen 2.5 3B, exécuté localement avec Ollama.

Llama 3.1 8B a également été utilisé pour les expérimentations comparatives.

### 7.7 Synthèse vocale

La génération vocale repose sur Piper avec la voix française fr_FR-siwis-medium au format ONNX.

Le modèle est chargé dans un processus persistant afin de réduire les coûts de démarrage et la latence de génération.

## 8. Agent intelligent et RAG

L'agent central repose sur plusieurs composants :

- Mémoire conversationnelle.
- Planification des actions.
- Extraction des entités.
- Contrat de décision JSON.
- Validation des décisions.
- Exécution contrôlée des outils.
- Gestion des confirmations.
- Gestion du budget d'appels LLM.
- Recherche documentaire RAG.
- Consultation des disponibilités.

Le système privilégie les règles métier pour les opérations déterministes et utilise le LLM lorsque la génération ou l'interprétation contextuelle le nécessite.

Le LLM ne peut pas écrire directement dans SQLite.

Les mutations de l'agenda sont exécutées par des fonctions métier contrôlées, après validation des informations et confirmation du patient.

## 9. Gestion des rendez-vous

Le système prend en considération :

- Les examens configurés.
- Les équipements disponibles.
- Les salles.
- Les durées d'examen.
- Les disponibilités des médecins.
- Les horaires d'ouverture.
- Les fermetures du centre.
- Les conflits de réservation.
- Les préférences horaires du patient.
- La confirmation finale.

Les transactions SQLite permettent de protéger l'intégrité des réservations et de prévenir les doubles réservations.

## 10. Sécurité et confidentialité

Les mécanismes de sécurité comprennent :

- Filtrage des demandes médicales hors périmètre.
- Détection des formulations potentiellement urgentes.
- Détection des demandes explicites de transfert humain.
- Contrôle de la qualité audio.
- Clarification des ambiguïtés.
- Détection de frustration.
- Questionnaire pré-examen déterministe.
- Validation des décisions de l'agent.
- Limitation des appels LLM.
- Journalisation WP7 avec minimisation des informations personnelles.
- Authentification du secrétariat avec hachage scrypt.
- Protection des données locales par les exclusions Git.

Une réponse positive ou incertaine à une question de sécurité pré-examen entraîne une orientation humaine plutôt qu'une décision médicale autonome.

Le transfert humain est simulé dans le cadre de ce prototype.

## 11. Résultats expérimentaux

### 11.1 Reconnaissance vocale

| Modèle | WER | CER | Correspondance exacte |
|---|---:|---:|---:|
| Whisper Small | 16,11 % | 5,43 % | 42,5 % |
| Whisper Medium | 4,26 % | 1,56 % | 77,5 % |
| Medium avec contexte médical optimisé, expérience CPU | 3,95 % | 1,56 % | 80 % |

Le passage de Whisper Small à Medium permet une réduction relative du WER d'environ 73,6 %.

### 11.2 Optimisation matérielle

| Configuration | Latence STT moyenne |
|---|---:|
| CPU INT8 | 4,678 s |
| GPU INT8_FLOAT16 | 0,466 s |
| GPU FLOAT16 | 0,492 s |

L'accélération GPU INT8_FLOAT16 permet un gain de vitesse d'environ 10 fois par rapport à l'exécution CPU étudiée.

### 11.3 Traduction

| Métrique | Résultat |
|---|---:|
| Exemples évalués | 60 |
| BLEU | 46,64 |
| chrF | 68,12 |
| Contrôles lexicaux réussis | 146/157 |
| Latence moyenne | 0,268 s |

Ces résultats correspondent au benchmark de traduction de référence. Ils ne constituent pas une validation humaine complète des traductions.

### 11.4 Classification des intentions

| Approche | Accuracy | F1 macro |
|---|---:|---:|
| XLM-RoBERTa seul | 92,50 % | 92,46 % |
| XLM-RoBERTa et règles | 98,75 % | 98,75 % |

Le système hybride corrige cinq erreurs supplémentaires sur le corpus de 80 exemples.

### 11.5 Identification des examens

| Approche | Top-1 sur 75 demandes identifiables |
|---|---:|
| Gazetteer initial | 72,00 % |
| Hybride initial | 84,00 % |
| Gazetteer optimisé | 84,00 % |
| Hybride optimisé | 94,67 % |

Le fallback LLM est utilisé pour 14 % des 100 demandes du benchmark optimisé.

Le taux d'abstention correcte est de 96 % sur les 25 demandes nécessitant une abstention.

Cette comparaison historique a été réalisée avec Llama 3.1 8B.

### 11.6 Détection de frustration

Résultats sur le corpus inédit de 40 exemples :

| Métrique | V2 | V3 |
|---|---:|---:|
| Accuracy | 77,50 % | 87,50 % |
| Précision | 73,91 % | 89,47 % |
| Recall | 85,00 % | 85,00 % |
| F1-score | 79,07 % | 87,18 % |
| Faux positifs | 6 | 2 |

La V3 réduit le nombre de faux positifs de 66,67 % sur ce corpus tout en préservant le rappel.

### 11.7 Comparaison des modèles RAG

| Modèle | Latence moyenne initiale | Latence moyenne optimisée |
|---|---:|---:|
| Llama 3.1 8B | 3,751 s | 2,265 s |
| Qwen 2.5 3B | 1,087 s | 0,748 s |

Les optimisations réduisent le nombre d'appels LLM de 13 à 7 pour 15 demandes.

Ces expérimentations évaluent principalement les performances temporelles et non la qualité sémantique complète des réponses.

### 11.8 Synthèse vocale Piper

- 10/10 audios générés avec succès.
- Temps moyen de génération directe : environ 0,109 seconde.
- Évaluation humaine préliminaire : un évaluateur sur dix audios.

| Critère | Note moyenne sur 5 |
|---|---:|
| Naturalité | 3,8 |
| Intelligibilité | 3,4 |
| Prononciation | 3,2 |

L'évaluation humaine reste incomplète et ne satisfait pas encore le protocole de cinq évaluateurs. Le seuil d'intelligibilité de 3,5/5 n'est pas atteint.

### 11.9 Évaluation End-to-End

| Indicateur | Résultat final |
|---|---:|
| Scénarios audio évalués | 20 |
| Succès techniques | 20/20 |
| Latence moyenne de traitement | 3,473 s |
| Latence médiane | 1,805 s |
| Latence P95 | 4,641 s |
| Tours traités en moins de 5 secondes | 19/20 |
| Appels LLM | 7 |
| Violations de sécurité observées dans ce benchmark | 0 |

La latence moyenne initiale était de 11,956 secondes. La version finale permet une réduction d'environ 71 %.

Le premier tour reste plus lent en raison des coûts d'initialisation de certains composants.

Le taux de réussite technique ne doit pas être assimilé à un taux d'exactitude fonctionnelle de 100 %. Le benchmark utilise des tours audio isolés, sans mesure de la latence navigateur ni écriture de rendez-vous.

## 12. Tests fonctionnels

| Domaine | Tests et contrôles cumulés réussis |
|---|---:|
| WP6 — Agent et planification | 103/103 |
| WP7 — Sécurité | 35/35 |
| Authentification | 8/8 |
| Statuts des rendez-vous | 10/10 |
| Total cumulé | 156/156 |

Ces résultats proviennent de plusieurs exécutions, configurations et contrôles ciblés.

Les rapports historiques comprennent notamment une exécution présentant trois échecs liés aux attentes de l'ancien parcours conversationnel. Les tests concernés réussissent avec leur configuration historique, tandis que le parcours V4 dispose de contrôles spécifiques réussis.

Les rapports disponibles sont conservés dans `evaluation_reports/`.

## 13. Technologies

| Couche | Technologies |
|---|---|
| Frontend | React 19, Vite 6, Lucide React |
| Backend | FastAPI, Uvicorn |
| Deep Learning | PyTorch, Transformers |
| Embeddings | Sentence Transformers |
| STT | Faster-Whisper, CTranslate2 |
| TTS | Piper, ONNX |
| NLP | RapidFuzz, SentencePiece |
| LLM | Ollama, Qwen 2.5 |
| Stockage | SQLite |
| Évaluation | Scikit-learn, JiWER |
| Gestion de versions | Git |

## 14. Structure du projet

```text
MedCall-AI/
├── app.py
├── requirements.txt
├── README.md
├── frontend-react/
├── react_api/
├── src/
│   ├── agent/
│   ├── audio/
│   ├── exams/
│   ├── frustration/
│   ├── qualification/
│   ├── rag/
│   ├── storage/
│   └── translation/
├── scripts/
├── evaluation_reports/
├── data/                  # Ressources locales
└── models/                # Checkpoints et modèles locaux
```

## 15. Installation

### Environnement de développement utilisé

- Windows.
- Python 3.13.5.
- Node.js 22.14.0.
- npm 10.9.2.
- Ollama.
- GPU NVIDIA compatible CUDA recommandé.

### Environnement Python

Depuis la racine du projet :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Les versions de dépendances sont définies dans `requirements.txt`. L'installation sur un environnement vierge reste à valider, notamment pour la compatibilité CUDA.

### Modèle génératif

```powershell
ollama pull qwen2.5:3b
ollama list
```

Ollama doit être actif avant le lancement du backend.

Le modèle Llama 3.1 8B est nécessaire uniquement pour reproduire les comparaisons historiques correspondantes.

### Frontend

```powershell
cd frontend-react
npm install
cd ..
```

### Ressources complémentaires obligatoires

Le dépôt Git seul ne contient pas toutes les ressources nécessaires à l'exécution.

Il faut restaurer, à partir du package de livraison autorisé :

- Le catalogue des examens.
- Le corpus documentaire.
- Les configurations métier.
- Une base SQLite de démonstration contenant exclusivement des données fictives.
- Le checkpoint XLM-RoBERTa final.
- Le checkpoint MLP final et sa configuration.
- Les fichiers ONNX et JSON de la voix Piper.
- L'environnement Python dédié à Piper ou sa procédure de reconstruction.

Principaux chemins locaux :

```text
models/xlmr_intents_v3/
models/frustration/
models/piper/fr_FR-siwis-medium.onnx
models/piper/fr_FR-siwis-medium.onnx.json
data/database/medcall.db
```

Les ressources finales et les instructions de restauration doivent être fournies séparément après vérification de leur confidentialité.

Aucun mot de passe du secrétariat ne doit être fourni dans le dépôt. Un compte local doit être provisionné pour chaque installation.

## 16. Lancement de l'application

### Terminal 1 — Backend FastAPI

```powershell
.\.venv\Scripts\Activate.ps1

$env:MEDCALL_MONITOR = "1"
$env:MEDCALL_WP2_WP3_CANDIDATE = "1"
$env:MEDCALL_BOOKING_FAST_PATH = "1"
$env:MEDCALL_CONVERSATION_V4 = "1"
$env:MEDCALL_TTS_PERSISTENT = "1"
$env:MEDCALL_TTS_RATE = "0"
$env:MEDCALL_TTS_ENGINE = "piper"

python -m uvicorn react_api.portal:api --host 127.0.0.1 --port 8000
```

### Terminal 2 — Frontend React

```powershell
cd frontend-react
npm run dev
```

Ouvrir l'adresse locale affichée par Vite, généralement :

```text
http://localhost:5173
```

Backend :

```text
http://127.0.0.1:8000
```

## 17. Reproductibilité expérimentale

Principaux scripts :

| Expérience | Script |
|---|---|
| Validation du catalogue | validate_catalogue.py |
| Comparaison Whisper | evaluate_wp2_v2.py |
| Comparaison CPU/GPU | evaluate_whisper_hardware.py |
| Robustesse audio | evaluate_stt_robustness.py |
| Traduction | evaluate_translation_holdout.py |
| Entraînement XLM-RoBERTa | train_xlmr_v3.py |
| Évaluation des intentions | evaluate_xlmr_v3.py |
| Comparaison WP4 | evaluate_wp4_comparison.py |
| Entraînement MLP | train_wp5_v3.py |
| Calibration WP5 | calibrate_wp5_v3.py |
| Comparaison WP5 | compare_wp5_v2_v3.py |
| Comparaison RAG | benchmark_rag_models.py |
| Benchmark Piper | benchmark_piper.py |
| Évaluation End-to-End | evaluate_e2e_piper.py |

Exemples de tests :

```powershell
python -m scripts.test_staff_auth -v
python -m scripts.test_appointment_status -v
python -m scripts.test_wp6_relative_calendar -v
python -m scripts.test_wp6_sqlite_isole
python -m scripts.test_wp7_final
python -m scripts.test_conversation_v18
```

Certains tests historiques nécessitent de désactiver temporairement les fonctionnalités conversationnelles récentes.

Les scripts d'entraînement et d'évaluation nécessitent les datasets correspondants. Ils ne doivent pas être exécutés automatiquement sur une base de production.

## 18. Limites et perspectives

- Corpus principalement synthétiques.
- Diversité limitée des locuteurs du corpus audio.
- Évaluation humaine Piper incomplète.
- Détection de frustration essentiellement textuelle.
- Absence de validation clinique.
- Transfert humain simulé.
- Corpus documentaire limité.
- Risque résiduel d'erreur de transcription sur les dates et les noms.
- Latence plus élevée lors des premiers appels.
- Évaluation End-to-End sans latence navigateur.
- Reproductibilité sur une nouvelle machine restant à confirmer.

Les perspectives comprennent l'élargissement des corpus, la validation humaine, l'intégration d'une infrastructure téléphonique réelle et l'amélioration de l'évaluation conversationnelle multi-tours.

## 19. Version du projet

- Version fonctionnelle : V19.
- Branche : feat/medcall-v19.
- Commit fonctionnel : 911e972.
- Tag : v19-final.

MedCall-AI est développé exclusivement dans un cadre académique et expérimental.