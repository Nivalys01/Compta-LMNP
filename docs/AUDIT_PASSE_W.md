# Passe W — Transactions, entrées, web et distribution

## Périmètre et méthode

Audit du 28 septembre 2026, selon [00-INVARIANTS.md](audit/00-INVARIANTS.md). **Six constats : trois majeurs, trois mineurs ; aucun critique établi.** Aucun correctif applicatif ni aucune cible du test en or n'a été modifié par cet audit.

Les entrées 8.54.0 à 8.59.0 du CHANGELOG, les protections de `dist/` et `paquets-publies/`, l'architecture et les rapports antérieurs ont été consultés. Les preuves utilisent des bases blanches : exploitant « AUDIT FICTIF », identifiant `000000000`, bien et banque fictifs. Aucun montant du dossier réel n'est repris ici.

**Évolution du dépôt pendant l'audit.** Le travail a commencé sur `1a375a0`, version 8.59.0. Le clone public testé est au commit `249c8f4`. Des corrections U/V et la version 8.60.0 sont ensuite arrivées dans l'arbre partagé, jusqu'à `16284de`. Le paquet 8.59.0 a donc été reconstruit depuis un instantané Git de `1a375a0`, sans déplacer la branche courante. Les constats ci-dessous persistent au contrôle final sur `16284de`. Les lignes citées sont celles de ce dernier commit ; les décalages utiles pour 8.59 sont indiqués.

Environnement exécuté : Linux, Python **3.14.7**, SQLite **3.51.2**. Les autres versions de Python n'ont pas été éprouvées. Les scripts et sorties sont dans [preuves_w/](preuves_w/). Les chemins propres au poste dans les sorties livrées sont neutralisés ; les diagnostics, nombres de tests et résultats sont conservés.

### Les trois commandes initiales

Commandes exécutées depuis `compta_lmnp/`, avec les exécutables du virtualenv du dépôt.

**`pytest -q` :** [sortie intégrale](preuves_w/sorties/pytest.txt).

```text
1 failed, 1494 passed, 2 skipped in 42.53s
```

Échec : `tests/test_lanceur.py::test_app_port_configurable`, `assert None == 200`. Le serveur local ne peut pas écouter dans le sandbox. Le même test exécuté hors sandbox donne :

```text
1 passed in 0.58s
```

**`ruff check .` :** [sortie intégrale](preuves_w/sorties/ruff.txt).

```text
All checks passed!
```

**`python verifier_depot.py` :** [sortie intégrale](preuves_w/sorties/verifier.txt).

```text
Fichiers qui seraient publiés : 282
Empreintes du dossier réel recherchées : 4

✓ 282 fichier(s) examiné(s) avec 4 empreinte(s) : aucune donnée personnelle dans ce qui serait publié.
```

Le rejeu final complet, hors sandbox, sur `16284de`, donne **1 521 réussites, 2 tests ignorés en 13,70 s** : [sortie intégrale et motifs](preuves_w/sorties/pytest-final.txt). Les deux motifs sont l'absence de `cryptography` et l'absence de `ruff` dans le PATH du test ; Ruff a été exécuté séparément par son chemin explicite. Le nombre de tests a augmenté avec les corrections concurrentes U/V.

**Limite de périmètre de Ruff :** depuis la racine Git, qui englobe aussi les anciennes preuves d'audit, `ruff check .` relève **445 erreurs** dans ces fichiers documentaires. Le résultat vert ci-dessus concerne le répertoire applicatif, comme le rejeu final. Les nouvelles preuves W passent également Ruff. Les anciens scripts d'audit n'ont pas été réécrits.

**Contrôle du livrable :** après rédaction, `verifier_depot.py` examine **305 fichiers avec 4 empreintes**, sans donnée personnelle détectée. Le rapport et les preuves W ont aussi été confrontés directement à ces empreintes, sans correspondance. Tous les liens locaux du rapport aboutissent.

## Constats

### W-01 — Trois mutations terminent la transaction de leur appelant

**Gravité : majeur.**

**Fichiers et fonctions :** `modules/emprunts.py`, `renommer`, **763** ; `modules/echeancier.py`, `generer`, **344**, et `retablir`, **439**. En 8.59 : `renommer` **743**, `generer` **329**, `retablir` **424**.

**Scénario reproductible :** créer un prêt de 1 200 €, 12 %, douze mensualités et assurance de 2,50 €. Ouvrir explicitement `BEGIN`, insérer un témoin, puis saisir un loyer de **123 €** avec `commit=False`. Appeler successivement, dans des bases distinctes, le renommage du prêt, le rétablissement d'une échéance écartée ou la génération des douze échéances. Appeler ensuite `rollback`. Pour la branche d'échec, demander le rétablissement d'une échéance qui n'a jamais été écartée.

**Attendu :** après le succès, la transaction reste ouverte et le rollback retire le témoin et le loyer. Après le refus, la transaction de l'appelant reste ouverte avec ses écritures intactes.

**Produit, par exécution** — [transactions.py](preuves_w/transactions.py), [sortie complète](preuves_w/sorties/transactions_final.txt) :

```text
renommer        : transaction_apres_appel=false ; temoin_apres_rollback=1 ; loyers_apres_rollback=123.0
retablir        : transaction_apres_appel=false ; temoin_apres_rollback=1 ; loyers_apres_rollback=123.0
generer         : transaction_apres_appel=false ; temoin_apres_rollback=1 ; loyers_apres_rollback=123.0
retablir_absent : erreur=ValueError ; transaction_apres_appel=false ; temoin_apres_rollback=0 ; loyers_apres_rollback=0
liasse_apres_rollback {"produits_218": 123.0}
```

Les quatre premières lignes présentent les champs de sortie sous forme compacte. La dernière est la sortie littérale d'une clôture et de `liasse.generer` après le cas `renommer`.

**Conséquence :** une opération que l'appelant croit avoir annulée subsiste ; ici **123 € de produits en case 218 du 2033-B**, au lieu de zéro. Dans la branche d'échec, des travaux antérieurs sont annulés par le sous-appel. C'est un défaut de composition de l'API ; aucun parcours web actuel combinant précisément ces gestes n'a été démontré.

**Verrou :** un autre essai ouvre seulement `BEGIN`, puis fait écrire une seconde connexion au moment où `generer` appelle son fournisseur. Cette écriture réussit : le contrat « aperçu sous BEGIN IMMEDIATE » n'est pas assuré pour cette transaction préexistante. Cela ne démontre pas une double génération ; le test concurrent normal réussit, voir ci-dessous.

**Correction ciblée :** rendre explicite la propriété de la transaction, préserver celle de l'appelant par SAVEPOINT, et définir le traitement d'une transaction externe encore différée. Un SAVEPOINT seul ne fournit pas le verrou d'écriture attendu.

### W-02 — Un échec du report des dépôts laisse la restauration partiellement appliquée

**Gravité : majeur.**

**Fichiers et fonctions :** `modules/perennite.py`, `restaurer`, **296**, copie SQLite à **454**, report à **460** ; `modules/depots.py`, `reporter`, **514** (**449** en 8.59).

**Scénario reproductible :** sauvegarder une base portant un loyer fictif de **1 000 €**. Ajouter ensuite **200 €**, clôturer 2026 et enregistrer deux dépôts, liasse et 2042-C-PRO. Dans la sauvegarde, un trigger de panne refuse la deuxième insertion dans `depot_declaration`. Restaurer cette sauvegarde. Le trigger est une injection déterministe d'échec au deuxième élément du report, pas une hypothèse sur les données de l'auteur.

**Attendu :** après l'exception, la base active conserve ses deux écritures, quatre lignes, deux opérations, sa clôture et ses deux dépôts ; ou le remplacement n'est publié qu'après réussite de tout le report.

**Produit** — [preuve et comptage de toutes les tables](preuves_w/sorties/transactions_final.txt) :

```text
erreur=IntegrityError ; identique=false ; copies_surete=1
                    avant   après
ecriture                2       1
ligne                   4       2
operation               2       1
cloture_fiscale          1       0
depot_declaration       2       0
loyers                1200    1000
contenu_surete {"depots": 2, "identique": true}
recuperation_surete {"depots": 0, "identique": false, "loyers": 1200.0}
```

La copie de sûreté est **intégralement égale à l'état initial**. Toutefois, la restaurer par `restaurer` remet les recettes à 1 200 € mais efface encore ses deux dépôts : `reporter` substitue à leur contenu la liste désormais vide de la base active.

**Conséquence :** malgré l'échec annoncé, **200 € de recettes disparaissent de la base active**, avec les deux traces de déclaration et leur instantané. La récupération complète nécessite une intervention sur la copie de sûreté ; ce n'est pas une perte irréversible des fichiers. Le second geste de restauration usuel ne récupère pas les dépôts.

**Correction ciblée :** préparer et valider la restauration, migrations et report compris, dans une base de travail ; ne remplacer la base active qu'après succès, avec une stratégie explicite pour les connexions ouvertes. Préserver séparément la possibilité de récupérer les dépôts de la copie de sûreté après une panne.

### W-03 — Un manifeste vide donne un verdict « ok »

**Gravité : majeur.**

**Fichier et fonction :** `modules/integrite.py`, `verifier`, **80**.

**Scénario reproductible :** construire le paquet 8.59.0, le décompresser ailleurs et remplacer seulement `MANIFESTE.json` par `{"version":"8.59.0","fichiers":{}}`. Relancer l'application dans un processus neuf avec une base fictive.

**Attendu :** contrôle déclaré impossible, avec le traitement prévu pour un manifeste inutilisable ; aucune approbation d'intégrité.

**Produit** — [schema_distribution.py](preuves_w/schema_distribution.py), [sortie](preuves_w/sorties/schema_distribution_859.txt) :

```text
{"differents": [], "manquants": [], "statut": "ok", "version": "8.59.0"}
/saisie=200 ; /liasse=200 ; /emprunts=200 ; /immobilisations=200 ; /reglementation=200
```

Aucun avertissement n'est produit pour ce manifeste. La boucle vérifie **zéro fichier** puis conserve le verdict initial.

**Conséquence :** le déclarant travaille sous une approbation d'intégrité sans aucun fichier contrôlé. Aucun chiffre fiscal faux n'est démontré par ce seul essai ; le défaut porte sur le garde-fou destiné à repérer une installation mélangée. Le manifeste n'est pas traité ici comme une signature protégeant contre un attaquant.

**Correction ciblée :** refuser les inventaires vides et valider la structure du manifeste avant de conclure ; rendre visible l'impossibilité de vérifier.

### W-04 — Deux CSV refusables provoquent une réponse 500

**Gravité : mineur.**

**Fichiers et fonctions :** `modules/emprunts.py`, `_decoder`, **847**, `lire_csv`, **864**, `lire_montant`, **119**, `importer_csv`, **956**, `en_centimes`, **107**, et `arrondi`, **103** ; `modules/emprunts_web.py`, fonction imbriquée `emprunts_importer`, **166**. En 8.59 : `_decoder` **827**, `lire_csv` **844**, `importer_csv` **936**.

**Scénarios reproductibles :** prêt fictif décrit en W-01, export officiel de douze lignes ; (a) encoder cet export en UTF-16 avec BOM ; (b) garder l'UTF-8 mais remplacer l'assurance, colonne 5 de la ligne CSV 8, par mille chiffres `9`. Envoyer le fichier au champ multipart **`tableau`** de `/emprunts/1/importer`.

**Attendu :** refus métier lisible, numéro de ligne quand applicable, tableau conservé et absence de 500.

**Produit** — [essais web](preuves_w/sorties/web_final.txt), [contre-épreuve](preuves_w/sorties/complements.txt) :

```text
UTF-16 : HTTP 500 ; tableau_identique=true
assurance_geante {"base_identique": true, "colonne": 5, "http": 500, "ligne": 8}
```

Le premier cas laisse remonter `_csv.Error` ; le second `decimal.InvalidOperation`. Les refus interceptés par la route portent sur `ValueError`.

**Conséquence :** import interrompu sans explication exploitable dans la page. **0 € modifié et aucune ligne partiellement importée** dans ces deux essais. La gravité reste mineure : aucune surdéduction ni perte comptable n'a été observée.

**Correction ciblée :** traiter explicitement les encodages acceptés et convertir les exceptions de parsing/arithmetic attendues en refus métier contextualisés ; borner les montants avant les conversions en centimes. Conserver l'atomicité déjà vérifiée.

### W-05 — La garde des paquets manque deux modifications de contenu

**Gravité : mineur.**

**Fichier et fonctions :** `tests/conftest.py`, `etat_dist`, **125**, et `pytest_sessionfinish`, **162**.

**Scénario reproductible :** appeler le vrai hook de fin de session avec un inventaire initial et des archives fictives dans un dossier jetable. Remplacer les quatre octets `AAAA` par `BBBB` : (a) normalement ; (b) en conservant la taille et en remettant le `mtime_ns` initial ; (c) dans un sous-répertoire préexistant. Aucun paquet réel n'est altéré.

**Attendu :** les trois changements de contenu sont signalés et font échouer la session.

**Produit** — [sortie du hook exécuté](preuves_w/sorties/schema_distribution_859.txt) :

```text
modification_normale : contenu_modifie=true ; ecarts=["modifié : archive.zip"] ; code_session=1
meme_taille_meme_date : contenu_modifie=true ; ecarts=[] ; code_session=0
sous_repertoire      : contenu_modifie=true ; ecarts=[] ; code_session=0
```

**Conséquence :** une copie conservant les métadonnées, ou une archive rangée un niveau plus bas, peut changer sans que cette garde échoue. Aucun paquet de distribution réel endommagé par la suite n'a été observé et aucun impact en euros n'est établi.

**Correction ciblée :** inventaire récursif du contenu avec SHA-256, en plus des noms. Le contrôle indépendant de cet audit confirme que le rejeu final n'a modifié aucun des fichiers réels surveillés.

### W-06 — La découverte accepte deux routes identiques sous des endpoints différents

**Gravité : mineur.**

**Fichier et fonction :** `modules/routes.py`, `enregistrer_tous`, **60**.

**Scénario reproductible :** une application Flask d'essai expose `POST /existant`, endpoint `premier`, réponse `premier`. Ajouter `essai_web.py` dont la fonction réelle `enregistrer_routes` déclare aussi `POST /existant`, endpoint `autre_endpoint`, réponse `second`. Appeler le mécanisme de découverte du logiciel puis effectuer le POST.

**Attendu :** détection explicite de la collision chemin/méthode, ou règle de priorité déclarée et testée.

**Produit** — [web_entrees.py](preuves_w/web_entrees.py) :

```text
decouverte {"cas": "collision", "erreur": null, "nombre_routes": 2, "reponse": "premier"}
```

**Conséquence :** le module est chargé sans erreur mais son gestionnaire n'est pas appelé pour cette URL. Une fonctionnalité ajoutée peut ainsi utiliser silencieusement un ancien traitement. Aucun doublon fautif dans les routes de production ni effet en euros n'est établi ; ce constat concerne le garde-fou d'extension éprouvé, pas une opération comptable actuelle.

**Correction ciblée :** contrôler les collisions lors de l'enregistrement, en tenant compte des méthodes et des routes paramétrées. Ne pas confondre l'unicité des endpoints Flask avec celle des chemins servis.

## Vérifié et tenu

### A — Transactions

- **SAVEPOINT imbriqué :** un témoin et un loyer insérés avant `remplacer_ligne` restent dans la transaction externe. Après remplacement réussi puis rollback, toutes les tables sont égales à leur état initial. Après rejet d'un capital de −1 €, la transaction reste ouverte, le témoin reste présent et l'intérêt initial de 12 € est conservé ; le rollback externe retire ensuite tout. La ligne réussie portait 20 € d'intérêts. Le piège du RELEASE externe n'est pas reproduit dans `_transaction`.
- **DDL et lectures de schéma :** les cinq `assurer_schema`/`assurer_rang` demandés ont été appelés avec un témoin non validé, sur tables présentes puis absentes, sous `isolation_level=''` et `None` avec BEGIN explicite. Tous laissent la transaction ouverte ; tous les témoins disparaissent au rollback. L'ajout de `rang` lui-même disparaît au rollback. Résultat établi sous Python 3.14, sans extrapolation aux deux autres versions.
- **Deux générations concurrentes :** deux threads, deux connexions, mêmes douze échéances : un résultat crée 12 échéances ; l'autre en crée 0 et restitue 12 `non_generees`. État final : 12 écritures, 36 lignes, 24 opérations, 12 échéances et 24 liens. L'assurance partage bien l'écriture du paiement.
- **Panne à la troisième insertion :** création d'emprunt, import de son CSV et génération : contenu de toutes les tables identique avant/après. Les erreurs sont respectivement `IntegrityError`, `IntegrityError`, `LotAnnule`. Le cas de restauration qui ne tient pas cette propriété est W-02.

### B — Schéma et migrations

- **Vrai schéma historique :** base créée par le code archivé de v8.54.0, schéma 8, puis migrée jusqu'à 11. Comparaison avec une base neuve : **23 tables, zéro divergence**. Le test compare `table_info`, clés étrangères, liste et colonnes des index, SQL des index partiels et DDL canonisé, incluant CHECK et DEFAULT. La table témoin propre à l'audit est retirée avant comparaison. Une assertion exécutable accompagne cette comparaison.
- **Colonne présente, index absent :** `_palier_11` recrée `ux_echeance_rang`. Les index partiels `ux_echeance_rang` et `ux_depot_initiale` sont également couverts par la comparaison globale.
- **Interruption du palier 11 :** refus de CREATE INDEX par l'authorizer SQLite après ALTER TABLE, puis autre essai avec deux lignes de même source/id/rang : erreur explicite, version conservée à **10**, aucune ligne métier perdue. Les DDL déjà exécutées persistent : l'exigence stricte de rollback de tout le schéma n'est donc pas satisfaite. Cette famille est déjà documentée en **Q-10** ; le numéro de schéma n'est pas faussement élevé et le défaut ancien de garde muette n'est pas resignalé comme neuf.
- **Schéma futur 12 :** requête `/emprunts` refusée avec HTTP **409**, contenu de toutes les tables inchangé.

### C — Web et téléversements

- **Découverte :** module sans `enregistrer_routes`, puis module levant à l'import : refus explicite nommant `essai_web.py`. Les fichiers d'essai ont été placés dans des dossiers temporaires ; aucune route d'essai n'a été ajoutée à la production.
- **Origine :** **49 routes POST**, y compris annulation et import multipart, répondent **403** à une origine étrangère. Sans Origin ni Referer, la création réelle d'un prêt fictif répond **302** et le crée. Ce dernier comportement est assumé par la garde existante ; il n'est pas présenté comme une nouvelle faille.
- **Jinja :** `{{ eur(None) }}` sans contexte lève `TypeError`, et une variable absente lève `UndefinedError`. Avec `formats.eur` en contexte : respectivement `—` et `⚠ champ absent : champ_absent`. Les vraies pages Liasse, Emprunts et Immobilisations répondent **200**. Les usages examinés dans ces pages disposent du contexte ou de nombres issus de la vue emprunt ; aucun chemin actuel transmettant None à cette globale n'a été établi. Renommer la globale est une prévention chiffrée en F5, pas un nouveau défaut fiscal déclaré.
- **Performance :** 10 biens, 10 prêts de 200 000 €, taux 3,5 %, 480 lignes chacun, trois rendus réels par page, requêtes relevées par `set_trace_callback`. La médiane est d'environ **0,10 s** pour Immobilisations et **0,05 s** pour Emprunts. Respectivement **127/124/124** et **436/436/436** instructions SQL. Aucun dépassement d'une seconde ; les lectures répétées existent, sans lenteur bloquante démontrée sur ce poste et ce jeu sans historique d'opérations volumineux.
- **Upload :** binaire invalide refusé avec 302 et message ; fichier de 2 Mio + 1 octet refusé avec **413** ; ligne de 10 000 colonnes refusée sans 500. Le CSV UTF-8 avec BOM et CRLF est accepté : douze lignes, mêmes données financières. L'égalité complète des objets devient fausse parce que leur origine passe normalement de `calcul` à `import`. Les deux réponses 500 sont détaillées en W-04.

### D — Entrées et calculs

- **Fuzz déterministe :** 512 mutations d'un export valide, seed `20260928`, incluant espaces insécables, signe Unicode, exposants, NaN, Infinity, séparateur dans une cellule citée et dates invalides. **29 acceptations**, toutes suivies avec succès de `verifier_tableau` ; **477 refus avec numéro de ligne**, **2 refus sans numéro** portant sur la première date non raccordable au tableau ; **4 exceptions InvalidOperation** non gérées. **Aucun import partiel**. L'invariant « toujours un refus contextualisé » échoue donc ; l'intégrité des tableaux tient.
- **Centimes :** **1 000 000 de valeurs**, de 0,01 à 10 000,00 €, passent par Decimal → float → round à deux décimales → colonne SQLite REAL → **`export_fec.serialiser_montant` réel**. **Zéro écart d'un centime.** La première sonde reproduisait seulement le formatage ; la contre-épreuve a utilisé le sérialiseur applicatif lui-même.
- **Calendrier :** **148 502 016 combinaisons** : 201 années, 12 mois, jours 0 à 31, pas de 1/3/6/12 mois, rangs 0 à 480. Comparaison par exécution avec la fonction `recurrentes.date_du_rang` extraite du tag v8.57.0 : **zéro divergence, aucune exception, aucun mois erroné**. Durée 201,62 s.
- **Contrôles partiels :** sans tables d'emprunts et sur base migrée vide, les deux contrôles rendent `[]`. Un taux texte invalide produit des exceptions dans les appels directs, transformées par le moteur en **deux CONTROLE_IMPOSSIBLE BLOQUANT**. Le prêt dont toutes les lignes avaient été supprimées rendait initialement `[]` ; le correctif U arrivé pendant l'audit fait désormais produire **EMPRUNT_TABLEAU_ABSENT BLOQUANT**. Contre-épreuve exécutée sur l'état final : ce défaut déjà corrigé n'est pas numéroté W.

### E — Distribution, garde de session et clone public

- **Paquet 8.59.0 :** construction dans un dossier jetable, décompression ailleurs ; les six modules demandés sont présents et inventoriés. Démarrage réel de `app.py` hors sandbox sur 127.0.0.1:5197, base fictive : **HTTP 200 sur `/saisie`**, processus vivant, puis arrêté par l'audit. Ce démarrage utilise les dépendances du virtualenv existant ; il ne prouve pas une installation hors ligne sans dépendances.
- **Intégrité :** suppression de `modules/emprunts_web.py` → `SystemExit(1)`, module nommé, **`fiscal` pas encore importé**. Le processus de sonde intercepte volontairement SystemExit et termine lui-même en 0 : son champ `refus="1"` est le code de refus de l'application. Ajout d'un octet → bandeau « Installation modifiée » sur chacune des cinq pages testées. W-03 concerne exclusivement le manifeste vide.
- **Paquets réels :** le relevé récursif SHA-256 juste avant et après la suite finale est identique : **17 fichiers dans dist, 6 dans paquets-publies**. Entre le début global de l'audit et sa fin, une publication concurrente 8.60 et SHA256SUMS ont changé ; cette fenêtre longue n'est pas utilisée pour attribuer une modification aux tests. Le contrôle encadrant le seul rejeu final est livré dans [distribution-apres-final.txt](preuves_w/sorties/distribution-apres-final.txt).
- **Clone public réel :** `git clone --no-hardlinks` dans un dossier vide, sans `reference/` ni `seed_exemple.sql`, commit `249c8f4`. Premier essai sandbox gêné par le réseau du lanceur et les sockets. Rejeu hors sandbox : **1 349 passed, 156 skipped in 11.19s**, [sortie et motifs](preuves_w/sorties/public-pytest-hors-sandbox.txt). Les ignorés comprennent les tests de calage privé et gardes qui exigent les empreintes, plus les dépendances facultatives absentes. Ce n'est pas un test en or exécuté sur le clone public.
- **Dépendances privées des tests :** recherche des références directes et des constantes FEC ; les constantes usuelles passent par le remplacement de conftest, les modules de calage sont ignorés explicitement, et les lectures privées restantes examinées sont conditionnées ou sautées. Aucun oubli provoquant un échec n'a été établi sur ce clone. Les tests de sécurité qui ne peuvent travailler sans empreintes restent délibérément locaux.

## Non vérifiable

- Les mêmes essais de transaction et d'ALTER TABLE passent-ils sous Python **3.12 et 3.13**, absents de cet environnement ?
- Le paquet fonctionne-t-il sur une machine neuve **sans pip ni dépendances préinstallées**, ainsi que sur Windows et macOS ? Le démarrage établi ici utilise Linux et le virtualenv disponible.
- Les temps restent-ils inférieurs à une seconde sur le poste cible avec un historique d'opérations important, un stockage lent et plusieurs requêtes simultanées ?
- Une interruption système ou un disque plein pendant le remplacement physique de la base préserve-t-il tous les fichiers associés, notamment avec des connexions Flask déjà ouvertes ? Les pannes injectées ici portent sur les opérations SQLite décrites.
- Le rejeu du clone public au commit final `16284de`, au-delà du clone `249c8f4` effectivement testé, conserve-t-il exactement les mêmes garanties d'absence de dépendance privée ?

## Hors périmètre

La justesse fiscale générale relève des passes U/V ; les choix comptables et fonctionnels explicitement exclus ne sont pas des constats W. Aucun audit d'authentification distante, de sécurité d'un hébergement public ou de signature cryptographique de publication n'est revendiqué. Les corrections concurrentes U/V sont prises en compte pour retirer les diagnostics devenus faux, sans prétendre refaire intégralement ces deux audits.

## Tableau récapitulatif

| N° | Constat exécuté | Conséquence établie | Gravité |
|---|---|---|---|
| W-01 | Transaction de l'appelant terminée par trois mutations | 123 € de recettes subsistent après rollback ; case 218 = 123 | majeur |
| W-02 | Report des dépôts échoue après remplacement de la base | −200 € dans la base active, deux dépôts absents ; copie de sûreté conservée | majeur |
| W-03 | Manifeste vide accepté | Zéro fichier vérifié, verdict ok ; impact fiscal non chiffré | majeur |
| W-04 | UTF-16 et assurance démesurée : HTTP 500 | Import bloqué ; 0 € modifié | mineur |
| W-05 | Garde des paquets limitée aux métadonnées du premier niveau | Deux changements de contenu non signalés ; aucun paquet réel altéré constaté | mineur |
| W-06 | Collision de route sous endpoints distincts | Premier gestionnaire servi, second masqué dans l'essai | mineur |

## Factorisation

Les **14 pistes demandées** sont évaluées ci-dessous, sans ajout d'une autre refonte. Les économies sont des **estimations nettes de code de production**, hors nouveaux tests, sauf F13/F14 qui concernent les tests. Un déplacement de fichier ne supprime pas de lignes. Les coûts sont des jours de développement et de validation, avec connaissance du projet ; ils ne constituent pas un devis.

Les [métriques AST](preuves_w/sorties/metriques.json) donnent les blocs de départ : trois `_texte` totalisent 34 lignes ; les deux formateurs 30 ; les quatre fonctions de bornes 21 ; les deux vues d'aperçu 21 ; les deux paires d'aides CLI 42 ; les fixtures nommées examinées 100. On ne peut pas additionner toutes les économies : plusieurs pistes se recouvrent.

| Priorité | Piste du prompt | Lignes économisées estimées | Risque évité et test de verrouillage | Coût ; risque de refonte |
|---|---|---:|---|---|
| 1 | **F8 — Tester l'égalité des schémas** | **0** ; ajouter 60–100 lignes de tests | Un index partiel manque après migration tandis que le neuf fonctionne. Comparer DDL, PRAGMA et données depuis chaque vrai palier ; le schéma 8→11 est déjà exécuté ici. | 0,5–1 j ; faible. Préférer ce test à la génération d'un schéma depuis l'autre, qui touche au bootstrap. |
| 2 | **F5 — Formatage et globale Jinja** | **10–25** | Une nouvelle page reçoit None sans contexte `eur` et lève. Renommer la globale en nom propre à l'affichage emprunt, puis converger vers un formateur paramétrable. Tester None, Undefined, négatifs, Decimal, séparateurs, rendu Liasse et PDF. | 0,5–1 j ; faible à modéré : un changement de présentation ne doit pas masquer une case inconnue. |
| 3 | **F1 — Gestion des transactions** | **15–30** | W-01 : 123 € survivent au rollback ; échec imbriqué annule le travail externe. Tests témoin, SAVEPOINT réussi/raté, deux connexions et verrou avant lecture. | 2–3 j ; élevé mais bénéfice direct. Le contrat du verrou externe doit être décidé avant migration des appels. |
| 4 | **F3 — Validation des textes** | **10–18** | Un contrôle C0 est accepté par un module et refusé par un autre ; les messages et libellés deviennent incohérents. Table de tests identique sur tabulation, CR/LF, NUL, DEL, longueur, vide et espaces de bord. | 0,5–1 j ; faible à modéré. Ne pas prétendre que le guichet interdit déjà tous les C0 : `_CARS_INTERDITS` porte actuellement tabulation, LF et CR. |
| 5 | **F13 — Fixtures partagées** | **45–65** de tests | Une fixture oublie la DB fictive ou ne remet pas une globale à sa valeur initiale. Déplacer `_client`, `web`, `_db`, `_cli`, `_contenu` avec paramètres explicites ; éprouver des tests isolés puis la suite et la garde des paquets. | 1–2 j ; modéré : des fixtures homonymes n'ont pas forcément le même contrat. |
| 6 | **F2 — Bornes d'exercice** | **5–10** | Un exercice court reçoit une période annuelle dans une page et ses vraies bornes dans l'autre. Tester exercice court, absent et dates limites dans les quatre appelants. | 0,5–1 j ; modéré. `_exercices` charge tous les exercices, les autres une période : conserver les deux besoins au-dessus d'un accès partagé. |
| 7 | **F14 — Tests de migrations paramétrés** | **10–30** de tests, potentiellement gain nul avec vrais anciens schémas | Abaisser seulement le numéro laisse déjà présentes les colonnes nouvelles et masque une migration manquante. Matrice de paliers historiques, rejeu, interruption, index absent et doublon ; jamais ajuster une cible du test en or. | 1–2 j ; modéré. Paramétrer l'infrastructure, conserver les assertions métier propres à chaque palier. |
| 8 | **F6 — Aperçus web et macro Jinja** | **25–50** | Une page coche une échéance bloquée tandis que l'autre suit le statut du moteur. Tests de tous les statuts, doublons, opérations liées et champs propres aux prêts. | 1–2 j ; modéré. Mutualiser le noyau, garder capital/assurance et informations particulières en extension. |
| 9 | **F10 — Constantes et CHECK** | **−10 à −30** : code ajouté | Une faute dans `source` fait échapper une opération à un filtre de contrôle. Tester chaque source/statut/origine, rejet d'une valeur inconnue et migration de l'historique. | 1–2 j ; modéré à élevé pour les CHECK SQLite. D'abord constantes, puis contraintes après inventaire des valeurs réellement persistées. |
| 10 | **F4 — Lecture des montants** | **0–15** | `1,234` ne doit pas être interprété différemment par deux voies censées être strictes ; W-04 montre aussi la nécessité de borner. Matrice de tokens et refus sans mutation. | 1,5–3 j ; élevé si les politiques sont fusionnées sans distinction. Partager Decimal, finitude et bornes ; conserver une normalisation bancaire explicitement tolérante et un import emprunt strict. Un défaut de formulaire vide peut avoir une valeur par défaut ; une valeur présente mais invalide ne doit pas devenir silencieusement cette valeur. |
| 11 | **F12 — Horloge injectée** | **−5 à −20** : code ajouté | Une date réelle change entre aperçu et génération autour de minuit, ou une globale de test fuit vers le contrôle suivant. Tester 31/12→01/01 avec même horloge par opération et deux contextes indépendants. | 1–2 j ; modéré. Introduire un point d'injection explicite sans multiplier les paramètres de toutes les fonctions pures. |
| 12 | **F7 — CLI et découverte** | **10–20** | Des périodes ou statuts sont affichés différemment par emprunt et récurrent. Tests CLI en subprocess, aide, commandes absentes, collision et refus. | 1,5–2,5 j ; modéré. Extraire d'abord recurrent/depot ; la découverte automatique apporte peu avec trois groupes et reproduirait le risque W-06 sans garde. |
| 13 | **F11 — Taille des modules / gabarits par onglet** | **0** pour le déplacement ; 5–15 au mieux sur l'assemblage | Un changement sur un onglet altère une chaîne Jinja voisine. Tests de rendu de tous les onglets et paquet décompressé. | 1–2 j ; modéré pour imports et emballage. Déplacer les gabarits près des routes ; seuil d'alerte proposé 800 lignes, exception documentée pour les modules hérités ; bloquer la croissance nouvelle plutôt qu'imposer une réduction massive immédiate. |
| 14 | **F9 — Identifiant explicite de paiement** | **−20 à −50** : code ajouté | Une requête traite séparément les deux opérations d'une même écriture et double une sélection ou une annulation. Tester paiement à une/deux parts, annulation, duplication et FEC. | 3–5 j ; élevé : migration et double relation avec `ecriture_id`. Le partage actuel est déjà explicite en base ; un second identifiant n'est utile qu'avec des contraintes et un besoin qui dépasse cette relation. |

Pour F11, les fichiers courants comptent **3 124 lignes** (`pages.py`), **1 465** (`controles.py`) et **1 257** (`emprunts.py`). Leur réduction mécanique n'est pas une preuve de réduction du risque. Les plafonds ci-dessus sont une proposition d'organisation, pas un défaut actuel ajouté à l'audit.

### Plan 1 — F8, égalité du schéma sans changer la production

1. Porter la comparaison exécutée ici dans un test : base neuve contre vrai schéma 8 migré, DDL et PRAGMA complets. **Suite verte**, aucun changement applicatif.
2. Ajouter les paliers 9 et 10 issus de schémas versionnés, l'index manquant et le refus du schéma futur. Les états attendus décrivent les garanties réellement tenues, dont le numéro conservé après panne. **Suite verte**.
3. Introduire une mutation contrôlée dans le test pour vérifier que retirer `ux_echeance_rang` fait bien échouer le comparateur ; restaurer la fixture dans le test. Rendre ce test obligatoire en CI. **Suite verte**, test en or inchangé.

### Plan 2 — F5, formateur et globale sans dérive d'affichage

1. Ajouter des tests de caractérisation des deux formateurs et des pages actuelles : None, Undefined, milliers, décimales, négatifs. Conserver leurs résultats distincts explicitement. **Suite verte**.
2. Ajouter une globale au nom propre aux montants d'emprunt, basculer les gabarits d'emprunts et leur inclusion dans Immobilisations, puis retirer la globale ambiguë `eur`. Conserver le contexte tolérant de Liasse. **Suite verte** à chaque bascule.
3. Faire reposer les deux présentations sur un noyau commun avec options explicites. Vérifier HTML, PDF et toutes les cases du test en or sans ajustement de cible. **Suite verte** ; aucune suppression de la mention d'une valeur inconnue.

### Plan 3 — F1, transactions avec propriété explicite

1. Ajouter un gestionnaire dans `ecritures.py` avec ses propres tests : BEGIN IMMEDIATE sans transaction, SAVEPOINT si transaction déjà possédée par l'appelant, rollback local et maintien du témoin externe. Définir et tester le refus ou l'acquisition du verrou pour une transaction externe différée. Aucun appel existant n'est encore changé. **Suite verte**.
2. Migrer `renommer` et `retablir`, avec les assertions de non-commit/non-rollback externe ajoutées dans le même changement. Garder leur validation autonome quand l'appelant n'a pas de transaction. **Suite verte** après chaque fonction.
3. Migrer la génération, lecture de l'aperçu comprise sous verrou, puis `operations.annuler`, une fonction à la fois. Tests : panne à la N-ième ligne, deux connexions sur le même lot, échéance déjà écartée, écriture ventilée. **Suite verte** après chaque étape.
4. Remplacer enfin l'enveloppe `_transaction` des emprunts par le gestionnaire commun et retirer uniquement le code devenu redondant. Rejouer les témoins, les cas de concurrence et le test en or. **Suite verte**, valeurs attendues inchangées.

Ces plans décrivent les validations nécessaires avant chaque changement ; aucune refonte n'a été réalisée dans cette passe.
