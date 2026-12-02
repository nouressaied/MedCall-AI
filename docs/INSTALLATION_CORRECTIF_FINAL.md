CORRECTIF INSTALLATEUR V2 : compatible avec lexical_detector.py ayant deja polite_correction.\n# MedCall-AI — Correctifs finaux ciblés WP5 + WP6

## Ce ZIP ne remplace pas vos fichiers métiers automatiquement

Il ajoute `scripts/install_wp5_wp6_correctifs.py` et `scripts/test_wp5_wp6_correctifs.py`.
Le premier modifie **uniquement après `--apply`** quatre fichiers Python existants, avec sauvegardes `.bak_wp5_wp6_final` :

- `src/frustration/lexical_detector.py` : reconnaît `oui`, `exactement`, `je confirme` comme acquiescements sans reproche.
- `src/frustration/hybrid_detector.py` : protège ces acquiescements des faux positifs MLP.
- `src/agent/conversation_state.py` : extrait `sauf lundi et samedi` en deux exclusions.
- `src/agent/smart_booking_dialogue.py` : corrige `genou gauche → genou droit` avant la confirmation, puis **revalide avec WP4**.

Aucun changement à `app.py`, aux poids du MLP, ou à `data/database/medcall.db`.

## Installation PowerShell depuis la racine `MedCall-AI`

1. Arrêter `python app.py`.
2. Copier `MedCall_WP5_WP6_correctifs_finaux.zip` dans le dossier du projet.
3. Installer les scripts puis vérifier les 4 fichiers :

```powershell
Test-Path .\MedCall_WP5_WP6_correctifs_finaux.zip
Expand-Archive -Path .\MedCall_WP5_WP6_correctifs_finaux.zip -DestinationPath . -Force
python -m scripts.install_wp5_wp6_correctifs
```

4. Si `Prévisualisation OK`, installer :

```powershell
python -m scripts.install_wp5_wp6_correctifs --apply
python -m scripts.test_wp5_wp6_correctifs
python -m scripts.test_wp5
python -m scripts.test_wp5_v2
python -m scripts.run_wp6_tests_complets
python -m scripts.test_wp6_integrite_base --verify
```

5. Tests manuels à faire avec `python app.py` :

- Scanner thoracique → `Oui.` doit produire `WP5 NEUTRAL`.
- IRM genou gauche → `Non, je voulais le genou droit, merci.` doit **proposer le genou droit pour confirmation**, sans remise à zéro totale.
- IRM genou gauche → confirmation → `la semaine prochaine sauf lundi et samedi` doit tracer `exclusions: [0, 5]`.
- `Je vous ai déjà dit trois fois que je ne sais pas !` doit rester `FRUSTRATED`.

**Ne confirmez pas de réservation finale pendant ces tests sur la base principale.**

En cas de refus de patch (`structure inattendue`), ne remplacez rien manuellement ; communiquez le message d'erreur.

## Restauration

Chaque fichier modifié possède son ancienne version `<nom>.py.bak_wp5_wp6_final`. Arrêter l'application et recopier la sauvegarde si nécessaire.

## Limites

- Les tests unitaires ne remplacent pas les échanges réels.
- Les corrections de latéralité sont limitées aux formulations explicites et passent obligatoirement par le catalogue WP4.
- Le diagnostic des échecs réseau `LLM_RESPONSE_OR_CONNECTION_ERROR` n'est pas modifié.
- Le transfert humain WP7 et la confirmation réelle sur une copie SQLite restent à valider séparément.
