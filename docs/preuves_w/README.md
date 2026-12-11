# Reproduire la passe W

Depuis la racine du dépôt, avec les dépendances applicatives et de test installées :

```sh
.venv/bin/python docs/preuves_w/transactions.py
.venv/bin/python docs/preuves_w/web_entrees.py
.venv/bin/python docs/preuves_w/calculs.py
.venv/bin/python docs/preuves_w/schema_distribution.py
```

Chaque script crée ses bases fictives dans un nouveau répertoire temporaire.
`calculs.py` exécute 148 millions de combinaisons et prend quelques minutes.
Les exceptions attendues des routes 500 apparaissent dans stderr ; leur statut
et l'état des données sont consignés dans stdout. Les scripts sont des sondes
de diagnostic : un défaut recherché et capturé ne fait pas nécessairement
sortir le script en erreur. La comparaison de schémas possède une assertion.

La variable `AUDIT_W_PACKAGE` permet de désigner le répertoire `compta_lmnp`
d'un instantané historique. L'audit a utilisé `git archive 1a375a0` pour le
paquet 8.59.0 et le tag `v8.54.0` pour créer le vrai schéma 8. Le script de
distribution requiert les tags Git et le dossier privé du poste pour la garde
de publication : il lit ses empreintes par l'outil du projet, sans les copier
ni les afficher. Il construit exclusivement dans un dossier temporaire.

`complements.py` reprend l'import d'assurance démesurée, le contrôle du tableau
absent et le million de centimes avec le sérialiseur FEC réel. Sa dernière
partie compare les archives du poste avec le relevé local initial
`/tmp/audit-w-initial/distribution-avant.json` ; ce relevé préalable est propre
à la session d'audit. Les trois premières contre-épreuves s'exécutent avant
cette lecture. Le relevé final avant/après pytest figure dans `sorties/`.

Les sorties indiquent l'état effectivement observé, y compris les défauts
ensuite corrigés par les travaux U/V concurrents. `calculs.txt` contient le
premier essai sur le tableau absent ; `complements.txt` contient sa
contre-épreuve après correction. Les lignes de rapport citent le commit
`16284de`, sauf mention contraire. Les chemins contenant l'identifiant du
poste ont été neutralisés dans les journaux livrés.

Les économies de factorisation sont des estimations ; `metriques.json`
contient les tailles des fonctions mesurées avant toute refonte.
