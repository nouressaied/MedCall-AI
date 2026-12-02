# MedCall-AI — WP7 (transfert humain simulé)

Installation depuis la racine du projet Windows, application arrêtée, environnement .venv activé.
```powershell
Expand-Archive -Path .\MedCall_WP7_integration.zip -DestinationPath . -Force
python -m scripts.install_wp7
python -m scripts.install_wp7 --apply
python -m scripts.test_wp7
python -m scripts.test_wp5
python -m scripts.test_wp5_v2
python -m scripts.test_wp5_wp6_correctifs
python -m scripts.run_wp6_tests_complets
python -m scripts.test_wp6_integrite_base --verify
```
Ne lancer --apply que si la prévisualisation réussit. L'installateur modifie seulement app.py, crée app.py.bak_wp7_<date>, refuse les structures non reconnues. Il ne remplace ni les modèles ni SQLite.
Le transfert est simulé, sans téléphonie, et bloque le dialogue jusqu'à `nouveau`. Un signal de frustration offre le transfert avant les opérations métier. Oui/non répond à cette offre, jamais à une confirmation métier simultanément; un refus demande une nouvelle formulation. Deux échecs audio consécutifs ou deux ambiguïtés identifiées consécutives déclenchent le transfert (seuils proposés, à valider). Le filtre de sécurité existant est appelé avant les parcours métiers.
Les événements sont enregistrés dans data/logs/wp7_events.jsonl (identifiant aléatoire, métadonnées, pas de transcription ni nom). Cet identifiant est pseudonyme; contrôler l'accès et la rétention. Certaines traces de l'application sont masquées; les modules en aval et l'affichage de la conversation ne sont pas audités intégralement. Ne pas partager les logs de console bruts.
Tests manuels: lancer python app.py, faire `nouveau` entre scénarios.
1. texte: Je veux parler à une secrétaire. Puis texte: Oui je confirme. Le transfert reste simulé; aucun outil métier ne doit s'exécuter.
2. texte: Est-ce que mes symptômes sont graves ? Transfert, pas de conseil médical.
3. texte: Je voudrais réserver une IRM du genou gauche. Puis texte: Oui. Le parcours normal continue.
4. texte: Je vous ai déjà dit trois fois que je ne sais pas ! Puis texte: Non merci. Le dialogue reprend sans action automatique.
5. Même frustration puis texte: Oui. Transfert simulé.
6. texte: (vide), deux fois. Le second échec déclenche le transfert.
7. Une demande d'examen ambiguë puis une clarification insuffisante, si les statuts d'ambiguïté sont signalés. Transfert après deux ambiguïtés consécutives.
8. `Get-Content data\logs\wp7_events.jsonl -Tail 10` : vérifier absence de texte patient.
Ne pas confirmer de réservation/annulation finale sur la base réelle. Vérifier l'intégrité après tests.
Les tests unitaires fournis utilisent des doubles de test et un journal temporaire. Le patch est vérifié syntaxiquement sur une reconstruction du app.py transmis. L'intégration réelle Windows, les réponses du filtre existant et du MLP, la couverture des cas médicaux et des traces de modules restent à valider. Le contrôle qualité audio SNR/confiance STT et l'évaluation complète ne sont pas ajoutés ici. Les questions de sécurité pré-examen doivent encore être vérifiées selon le cahier des charges. Aucun transfert réel. En cas d'échec de l'installation, ne pas forcer les ancres; transmettre l'erreur. Pour annuler l'installation, arrêter app.py et restaurer la sauvegarde indiquée par l'installateur.
