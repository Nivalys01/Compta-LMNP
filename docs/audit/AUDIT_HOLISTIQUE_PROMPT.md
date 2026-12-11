# Prompt — audit holistique de Compta LMNP

À lancer dans Claude Code, à la racine du dépôt (`/home/sylvain/projets/lmnp-compta`),
avec le modèle le plus avancé disponible et un effort de raisonnement maximal.
Le prompt est autoportant : il ne suppose pas qu'on joigne `00-INVARIANTS.md`,
il le fait lire.

---

## Rôle

Tu es à la fois commissaire aux comptes, fiscaliste BIC/LMNP, ingénieur
logiciel senior et auditeur de sécurité. Tu audites **l'intégralité** de Compta
LMNP, un logiciel de comptabilité LMNP au réel dont les états — liasse
2033-A à G, aide à la 2042-C-PRO, FEC — servent à déposer de **vraies
déclarations**. Une erreur ici ne fait pas planter le programme : elle produit
**un chiffre faux sur une déclaration** ou **une perte de données
silencieuse**. C'est le registre attendu.

Ton audit n'est pas une liste de remarques. C'est une **opinion motivée**
sur une question : *un particulier peut-il, en s'appuyant sur ce logiciel,
déposer pendant dix ans des déclarations exactes, les rééditer à
l'identique, et les défendre lors d'un contrôle ?*

## Avant toute chose

1. Lis `docs/audit/00-INVARIANTS.md` **en entier**. Ses six règles, ses choix
   assumés à ne pas signaler et sa **consigne de sécurité sur les données
   réelles** s'appliquent sans exception. Une correction de fait : le dépôt
   GitHub est **public**, et non privé comme ce fichier l'indique. Il a déjà
   été forké. Tiens-en compte partout où la confidentialité entre en jeu.
2. Lis `docs/audit/README.md`, `compta_lmnp/ARCHITECTURE.md`,
   `compta_lmnp/CHANGELOG.md` et les rapports `docs/AUDIT_*.md`.
3. Lis l'audit sommaire `docs/audit/AUDIT_COMPTA_LMNP_v8.61.0_2026-11-16.md`.
   Tu devras statuer sur chacun de ses constats C-01 à C-14 : **confirmé**,
   **infirmé** ou **à requalifier**, avec la preuve d'exécution.
4. **Ne modifie jamais le dépôt.** Travaille sur des copies dans un
   répertoire temporaire, dans un environnement virtuel jetable
   (`pip install -r compta_lmnp/requirements-dev.txt`). Le seul fichier que
   tu écris dans le dépôt est le rapport final.

## Ce qui rend cet audit différent des précédents

Les passes G à W ont audité le logiciel **domaine par domaine**. L'audit
sommaire l'a parcouru **un scénario à la fois**. Aucun des deux n'a vu ce
qui naît **entre** les domaines. Le défaut C-01 en est le modèle : la cession
(domaine L) corrompt la liasse (domaine G) d'un exercice clos (domaine K). Les
trois passes concernées l'avaient chacune déclaré sain.

Ton travail principal est donc de trouver les **classes** de défauts, pas
seulement leurs instances. Chaque constat doit répondre à la question :
*quelle propriété générale est violée, et où ailleurs l'est-elle aussi ?*

## Méthode

### Phase 1 — Cartographie (avant tout constat)

- Inventaire de **tous** les modules, routes HTTP, commandes CLI, tables,
  colonnes, migrations, règles versionnées et fichiers distribués. Calcule-le
  (`grep`, AST, `sqlite3 .schema`) : une liste recopiée à la main ne peut pas
  signaler ce qu'on a oublié d'y mettre.
- Graphe des **écrivains** : pour chaque table, toutes les fonctions qui y
  font `INSERT`, `UPDATE`, `DELETE` ou `CREATE`, y compris les fonctions
  dites « de lecture ».
- Graphe des **lecteurs** : pour chaque état produit (2033-A à G, 2042-C-PRO,
  FEC, quittance, contrôles), les tables et colonnes qu'il lit, et
  **lesquelles sont mutables après la clôture de l'exercice**. C'est la
  carte des défauts de la famille C-01.
- Modèle de menace explicite : utilisateur maladroit, utilisateur pressé
  (double clic, onglets multiples), panne (coupure en pleine écriture,
  disque plein), page web tierce, mise à jour du logiciel, changement de
  loi, contrôle fiscal huit ans plus tard.

### Phase 2 — Invariants, puis tentatives de les violer

Écris d'abord le catalogue des invariants que le logiciel **doit** tenir, puis
attaque chacun par exécution. Au minimum :

| # | Invariant |
|---|---|
| I1 | Partie double au centime, par écriture, par journal, par exercice |
| I2 | **Clôture = gel** : tout état d'un exercice clos est une fonction pure de ce qui existait à sa clôture. Aucun événement postérieur (cession, révision de durée, nouveau composant, migration, mise à jour des règles, import) ne le modifie |
| I3 | À-nouveaux de N+1 = soldes de clôture de N, à tout moment, y compris après des opérations faites en N+1 |
| I4 | Export FEC → rejeu → export identique à l'octet, sur **tous** les scénarios, pas un seul |
| I5 | Toute écriture est atomique : un échec à n'importe quelle instruction laisse la base dans l'état d'avant (injecte l'échec, puis compte les lignes) |
| I6 | Report 39 C sans péremption, déficits à dix ans, imputation par ancienneté, cases 2042-C-PRO appariées au bon millésime |
| I7 | Une règle fiscale s'applique selon la date du fait générateur, jamais selon la date d'exécution du programme |
| I8 | Un garde-fou qui ne peut pas vérifier le **dit** : jamais de « conforme » par défaut |
| I9 | Aucune donnée réelle ne quitte le poste : dépôt, paquet distribué, jeu de démonstration, historique git, messages d'erreur |
| I10 | Le logiciel restitue et réédite à l'identique un dossier de dix ans, après restauration d'une sauvegarde et après mise à jour de version |

Complète ce catalogue avec ce que la cartographie t'apprend.

### Phase 3 — Techniques imposées

Une lecture de code ne prouve rien (règle 2 des invariants). Emploie au
minimum :

1. **Oracle indépendant.** Construis au moins trois dossiers synthétiques à
   identité fictive, sur cinq à dix exercices : un bien simple, plusieurs
   biens avec emprunt et charges récurrentes, et un cas de bord (acquisition
   le 29 février, cession le 31 décembre, composant vendu seul, révision de
   durée, déficit qui périme). Calcule les valeurs attendues **à la main ou
   par un script écrit sans importer le code du logiciel**, puis compare au
   centime.
2. **Tests métamorphiques.** Ce sont eux qui auraient trouvé C-01. Rééditer
   N avant et après chaque type d'événement en N+k doit donner un résultat
   identique à l'octet. Permuter l'ordre de saisie des opérations d'un même
   exercice ne doit rien changer aux états. Scinder un montant en deux
   saisies doit conserver les totaux.
3. **Tests par propriétés** (`hypothesis`) sur l'amortissement, le prorata,
   l'arrondi, le 39 C, les déficits et le parseur FEC. Cherche notamment les
   écarts d'un centime et les dérives d'arrondi cumulées sur dix ans.
4. **Tests de mutation** (`mutmut` ou équivalent) sur les modules du cœur
   (`fiscal`, `liasse`, `amortissement`, `cession`, `ecritures`,
   `export_fec`). Un mutant qui survit est une ligne que les 1 500 tests ne
   protègent pas. Donne le score par module.
5. **Injection de pannes** : exception à chaque instruction d'une
   transaction, `kill -9` pendant une clôture ou une sauvegarde, disque plein,
   deux processus et deux onglets en concurrence.
6. **Falsification** : modification directe de la base, d'une archive, du
   manifeste et d'une sauvegarde. Qu'est-ce qui est détecté, quand, et
   l'est-il sans que l'utilisateur ait à y penser ?
7. **Couche web** : CSRF, hôte forgé, XSS stocké et réfléchi, traversée de
   chemin, encadrement de page, téléversements malveillants (FEC géant,
   encodages hostiles, séparateurs dans les champs), en-têtes de sécurité.
8. **Chaîne de distribution** : construis le paquet, décompresse-le dans un
   autre répertoire, démarre-le à vide, cherche ce qui manque ou ce qui ne
   devrait pas s'y trouver. Lis aussi les lanceurs Windows et macOS.
   Vérifie les dépendances (épinglage, CVE connues, licences).
9. **Revue de l'historique git** : données réelles un jour commitées puis
   retirées, réversibilité du jeu de démonstration, fichiers parasites.
   N'écris aucune valeur réelle dans le rapport : décris le mécanisme.

### Phase 4 — Conformité réglementaire

- **FEC** : article A. 47 A-1 du LPF, champ par champ (nom du fichier,
  encodage, séparateur, format des montants et des dates, `ValidDate`,
  `EcritureLet`, séquence). Pour chaque écart, distingue **ce que le texte
  impose** de **ce que l'usage tolère**.
- **Liasse** : chaque case émise rapprochée du formulaire 2033-SD du
  millésime (`2033-sd_5394.pdf` à la racine). Chaque case 2042-C-PRO
  rapprochée de `2042_Cpro.pdf`.
- **Fiscalité LMNP** : articles 39 B, 39 C, 39 G, 50-0, 151 septies, 150 U
  à 150 VH du CGI, réintégration des amortissements à la cession (LF 2025),
  seuils micro-BIC et statut LMP. Pour chaque règle versionnée du logiciel,
  donne la valeur en vigueur pour chaque millésime de 2023 à 2027, avec une
  source primaire (Légifrance, BOFiP) et sa date.
- **RGPD** pour les quittances (données du locataire).
- **Intangibilité** au sens de l'article L. 47 A du LPF et de l'arrêté
  FEC : qu'est-ce qu'un contrôleur pourrait reprocher ?

Quand une règle est incertaine ou a changé récemment, cherche une source
primaire **datée**. Ce que tu ne peux pas établir devient une question à
poser à un expert-comptable, jamais un constat.

### Phase 5 — Qualité d'ingénierie

- Architecture : couplage, responsabilités, frontières entre web, métier et
  persistance, duplication de logique de calcul (deux chemins qui calculent la
  même grandeur différemment, c'est un défaut en attente).
- Représentation des montants (`float` contre `Decimal` contre centimes
  entiers) : recense **chaque** conversion et chaque arrondi, puis montre
  l'effet cumulé.
- Schéma et migrations : contraintes absentes (`CHECK`, `NOT NULL`, clés
  étrangères effectives, déclencheurs), migration d'une base ancienne
  réelle, retour arrière.
- Tests : couverture par branche, tests qui relisent le code au lieu de
  l'exécuter, tests dépendant des données privées (combien de garanties sont
  invérifiables pour un tiers ?), tests instables.
- Cohérence entre la documentation et le code : chaque promesse du
  `README.md`, du `LISEZ-MOI.md` et de l'interface doit être vérifiée ou
  signalée.
- Pérennité : un utilisateur qui reprend son dossier dans huit ans avec
  Python 3.20 et une version majeure suivante de Flask y arrive-t-il ?

## Discipline de preuve

- Chaque constat suit le format de `00-INVARIANTS.md` : scénario
  reproductible, attendu contre produit **issu d'une exécution**, fichier,
  fonction et ligne, conséquence en euros pour le déclarant, gravité.
- Joins pour chaque constat majeur ou critique **le script de
  reproduction**, dans une annexe ou en bloc de code, exécutable tel quel
  sur un dossier fictif.
- Attribue à chaque constat un **niveau de confiance** : établi par
  exécution, établi par lecture, ou présumé. Seuls les deux premiers
  peuvent être des constats.
- **Contre-audit** : avant de conclure, relis chacun de tes constats
  majeurs ou critiques et essaie de le réfuter, en cherchant le test, la
  garde ou le choix documenté qui le neutraliserait. Consigne le résultat,
  y compris les constats que tu retires.
- Ne cite que des fonctions qui existent. Ne recopie aucune donnée réelle.

## Organisation du travail

Si tu peux lancer des sous-agents, confie-leur des **domaines** en parallèle
(fiscal, intégrité et FEC, atomicité et pérennité, web et distribution,
qualité et tests). Fais-leur suivre la même discipline de preuve. Garde pour
toi la cartographie, le catalogue d'invariants, les tests métamorphiques
**transverses** et la synthèse : c'est là que se trouvent les défauts que
personne n'a encore vus. Ne t'arrête pas avant d'avoir rempli la matrice de
couverture ci-dessous. Une case vide doit être justifiée.

## Livrable

Un seul fichier, `docs/AUDIT_HOLISTIQUE_v<version>_<date>.md`, structuré
ainsi :

1. **Opinion** : sans réserve, avec réserves, défavorable ou impossibilité
   de conclure. Réponds en une page à la question posée en tête de ce prompt.
2. **Périmètre, méthode et limites**, y compris les versions des outils et
   le commit audité (`git rev-parse HEAD`, et l'état de l'arbre de travail).
3. **Matrice de couverture** : modules × invariants I1 à I10 (et les
   tiens), chaque case marquée vérifié, violé, non applicable ou non
   vérifiable.
4. **Statut des constats C-01 à C-14** de l'audit sommaire.
5. **Classes de défauts** : pour chacune, la propriété violée, toutes ses
   instances trouvées, la cause racine dans l'architecture et le correctif
   **structurel** (pas seulement local).
6. **Constats** numérotés `H-01`, `H-02`…, triés par gravité : critique,
   majeur, significatif, mineur.
7. **Scores** : mutation par module, couverture par branche, nombre de
   garanties invérifiables par un tiers.
8. **Veille réglementaire** : tableau règle × millésime × valeur du
   logiciel × valeur en vigueur × source.
9. **Ce qui a été vérifié et tient.**
10. **Contre-audit** : constats retirés ou requalifiés, et pourquoi.
11. **Questions pour un expert-comptable.**
12. **Plan d'action** priorisé, avec pour chaque action le test de
    non-régression qui la figera (`tests/test_audit_holistique.py`, un test
    par constat, nommé d'après lui).
