# Audit du logiciel Compta LMNP — version 8.61.0

**Date des travaux :** 16 novembre 2026 — **Objet :** archive `Compta-LMNP-main.zip` (25 200 lignes de code, 23 200 lignes de tests)
**Nature :** audit indépendant, mené sans reprendre les conclusions des passes G à W présentes dans `docs/`.

---

## 1. Opinion

**Avis favorable avec réserves.**

Le cœur comptable et fiscal est fiable sur le périmètre testé. Un dossier neuf déroulé sur quatre exercices par l'interface web (acquisition, exploitation, bénéfice, cession) restitue **au centime** les montants que j'ai calculés séparément : dotations, plafond 39 C, reports, déficits, résultat fiscal, à-nouveaux, bilan. Les FEC produits sont équilibrés, séquentiels, et se rejouent à l'octet près. Les verrous de clôture et les protections web tiennent.

Quatre réserves empêchent un avis sans restriction :

1. **Un défaut reproductible de la liasse** : après la cession d'un bien, la 2033-C des exercices *antérieurs* se vide (C-01).
2. **L'intangibilité des exercices clos n'est garantie que par l'application** : une modification directe de la base passe inaperçue (C-02).
3. **La piste d'audit ne porte aucune date réelle de saisie** : `ValidDate` est recopiée de la date d'écriture (C-03).
4. **Le FEC n'est pas remis sous son nom réglementaire** et le SIREN n'est pas contrôlé (C-04).

Aucune de ces réserves ne fausse un résultat fiscal dans les scénarios testés.

---

## 2. Périmètre et méthode

| Procédure | Travaux réalisés |
|---|---|
| Prise de connaissance | Lecture de l'architecture, du schéma, du guichet d'écritures (`ecritures.py`), de la clôture (`fiscal.py`), de l'export et du validateur FEC, des gardes HTTP, de l'archivage |
| Ré-exécution des contrôles existants | Suite `pytest`, `ruff`, `bandit`, mesure de couverture |
| Test de cheminement | Dossier neuf, 4 exercices (2024-2027), tout par l'interface web ; valeurs attendues calculées à part |
| Conformité FEC (art. A. 47 A-1 du LPF) | Validateur écrit pour l'audit + validateur du logiciel ; aller-retour export → rejeu → export |
| Intangibilité et piste d'audit | Tentatives d'écriture dans un exercice clos ; falsification directe de la base, d'une archive et du manifeste |
| Contrôles de saisie | 35 entrées limites ou invalides (dates, montants, référentiels, exercices) |
| Sécurité applicative | CSRF, hôte forgé, XSS stocké et réfléchi, traversée de chemin, en-têtes |
| Veille réglementaire | Rapprochement des règles livrées avec les seuils en vigueur |

**Limites.** Non testés : multi-biens, emprunts, charges récurrentes, quittances, import bancaire, restauration, lanceurs Windows/macOS, rendu PDF. Les 157 tests calés sur le dossier privé n'ont pas pu tourner. Aucun passage dans l'outil officiel Test Compta Demat. Je ne suis pas expert-comptable : les points fiscaux relevés sont à faire confirmer avant de modifier une règle.

---

## 3. Résultats chiffrés

### 3.1 Contrôles automatiques

| Contrôle | Résultat |
|---|---|
| Tests | **1 426 réussis, 1 échec, 157 sautés** (64 s) |
| Lint `ruff` | Aucune erreur |
| Couverture (clone public) | **85 %** — cœur métier entre 86 et 100 %, `app.py` 73 %, `immobilisations_web.py` 68 % |
| `bandit` | 21 alertes B608 (SQL construit par chaîne) ; dans les requêtes relues, les fragments viennent de constantes et les valeurs sont paramétrées |

### 3.2 Cheminement indépendant

Bien de 207 000 € acquis le 15/03/2024 (terrain 30 000 €, cinq composants de 7 à 50 ans), loyers et six postes de charges, cession le 30/06/2027 pour 230 000 €.

| Exercice | Grandeur | Attendu | Obtenu |
|---|---|---|---|
| 2024 | Dotation (prorata 292/365 et 275/365) | 5 400,08 € | 5 400,08 € |
| 2024 | Plafond 39 C / report | 1 900,00 / 3 500,08 € | identiques |
| 2024 | Résultat fiscal (déficit créé) | −550,00 € | −550,00 € |
| 2025 | Report / stock 39 C fin | 2 308,33 / 5 808,41 € | identiques |
| 2026 | Utilisation du stock 39 C | 5 808,41 € | 5 808,41 € |
| 2026 | Résultat fiscal, puis imputation des déficits (ancien d'abord) | 933,26 € → 550,00 + 383,26 | identiques |
| 2027 | Dotation complémentaire (181 jours) | 3 376,18 € | 3 376,18 € |
| 2027 | VNC sortie / plus-value comptable | 184 607,08 / 45 392,92 € | identiques |
| 2027 | Résultat fiscal, plus-value neutralisée | 6 223,82 € | 6 223,82 € |
| 2027 | Revenu imposable après dernier déficit | 6 057,08 € | 6 057,08 € |

Autres vérifications conformes : équilibre par journal et par exercice, numérotation sans trou, à-nouveaux égaux aux soldes de clôture, bilan 2033-A équilibré, cases 5NA / 5GI / 5GJ de l'aide 2042-C-PRO, FEC rejoué puis ré-exporté identique à l'octet.

---

## 4. Constats

Gravité : **Majeur** = état déclaratif faux ou risque de rejet · **Significatif** = faiblesse de contrôle interne ou de conformité · **Mineur** = amélioration.

### C-01 — Majeur — La liasse d'un exercice antérieur est faussée par une cession ultérieure

- **Constat.** Après la cession du bien en 2027, la liasse 2025 ou 2026 rééditée montre, en 2033-C, tout l'actif en « diminutions », un brut de fin à 0 € et des amortissements à 0 €. Sans cession, les mêmes exercices sont corrects.
- **Preuve.** Liasse 2026 : contrôle « total brut fin » 0,00 € contre 207 000,00 € ; « amortissements fin » 0,00 € contre 19 016,74 €. La liasse s'annonce elle-même non conforme : le défaut n'est pas silencieux.
- **Cause.** `liasse.py`, `immobilisations_2033c` : `ceder_bien` renseigne `date_sortie` sur chaque composant ; pour une année antérieure à la cession, le bien n'est ni « cédé avant » ni « cédé dans l'année », et le composant tombe dans la branche « vendu seul pendant l'exercice », qui ne vérifie pas que l'année de sortie est bien l'exercice édité.
- **Risque.** Impossible de rééditer à l'identique une liasse déposée (rectificative, contrôle, conservation de dix ans).
- **Recommandation.** N'entrer dans cette branche que si l'année de `date_sortie` égale l'exercice ; ignorer une sortie postérieure. Ajouter un test « liasse N−1 inchangée après cession en N ».

### C-02 — Significatif — Intangibilité des exercices clos : garantie applicative seulement

- **Constat.** Le verrou est le statut `clos`, vérifié par le code. La base ne porte aucun déclencheur, et rien ne compare les écritures d'un exercice clos à son FEC archivé.
- **Preuve.** Par SQL direct sur l'exercice clos 2024 : reclassement de 400 € d'honoraires en charges de copropriété, réécriture d'un libellé et d'une date. La liasse reste « conforme », aucune alerte. Le FEC ré-exporté diffère de l'archive sans que rien ne le dise. Une falsification qui change le résultat est, elle, détectée.
- **Preuve (archives).** Une archive modifiée seule est bien repérée et son téléchargement refusé. Mais le manifeste est dans le même dossier, sans chaînage : archive et empreinte réécrites ensemble repassent à « ok ».
- **Recommandation.** (a) Déclencheurs SQLite refusant `UPDATE` / `DELETE` sur les écritures et lignes d'un exercice clos ; (b) empreinte du FEC de clôture stockée en base et recalculée à l'ouverture du dossier ; (c) manifeste chaîné (chaque ligne inclut l'empreinte de la précédente).

### C-03 — Significatif — Piste d'audit : aucune date réelle de saisie

- **Constat.** `valid_date` vaut par défaut la date d'écriture. Aucune colonne ne conserve le moment où l'écriture a été saisie.
- **Preuve.** Les écritures 2024 saisies le 16/11/2026 portent toutes une `ValidDate` de 2024.
- **Risque.** Le FEC affirme une validation à une date où elle n'a pas eu lieu ; une saisie tardive est indiscernable d'une saisie au fil de l'eau.
- **Recommandation.** Ajouter un horodatage système non modifiable à l'insertion. Décider ensuite, en connaissance de cause, ce que porte `ValidDate` (date de saisie ou de clôture). Le projet indique reproduire les conventions des logiciels du marché : le choix est défendable, mais il doit être explicite.

### C-04 — Significatif — FEC : nom de remise, SIREN, format des montants

- **Nom du fichier.** Le FEC est archivé et téléchargé sous `FEC2024-cloture-<horodatage>.txt`. Le nom attendu est `<SIREN>FEC<AAAAMMJJ>.txt` ; le validateur du logiciel connaît cette règle, l'export ne l'applique pas.
- **SIREN.** Aucun contrôle à la saisie : « PAS-UN-SIREN » est accepté.
- **Montants.** Un montant nul sort en champ vide, et les zéros décimaux sont retirés (« 30000 », « 8599,5 »). Le projet indique que des FEC de ce format ont été acceptés ; je n'ai pas pu le vérifier. Écrire « 0,00 » et deux décimales lèverait le doute — à confirmer par Test Compta Demat.
- **Recommandation.** Proposer le téléchargement sous le nom réglementaire ; contrôler le SIREN (9 chiffres, clé de Luhn) et l'exiger avant export.

### C-05 — Significatif — Contrôles de saisie insuffisants sur les référentiels

Le guichet d'écritures est strict ; les fiches qui l'entourent ne le sont pas. Entrées acceptées lors des tests :

| Écran | Valeur acceptée |
|---|---|
| Bien | Date d'acquisition `2025-13-45`, prix `-5`, quote-part terrain `15` (au lieu de 0,15) |
| Exercice | Date de début « n'importe quoi », fin au 30/06 ; exercice 1800 ouvert puis clôturé |
| Composant | Mise en service en 2030, avec écriture d'acquisition datée du 01/01/2025 |
| Opération | Loyer de 1e15 € |

**Recommandation.** Valider dates, bornes et signes à l'enregistrement ; imposer l'exercice civil (1er janvier – 31 décembre) puisque le modèle ne gère que lui ; appeler `normaliser_quote_part`, qui existe déjà, depuis la création du bien.

### C-06 — Significatif — Pas d'états comptables de consultation

Ni balance, ni grand livre, ni journal à l'écran. Un message de reprise invite pourtant à « vérifier la balance de chaque exercice ». Une erreur d'imputation ne se voit aujourd'hui qu'à travers la liasse ou le FEC brut.
**Recommandation.** Une balance par exercice et un grand livre par compte, en lecture seule.

### C-07 — Significatif — Reproductibilité : dépendance non épinglée, test en or non public

- **Test en échec.** `test_t01_les_hotes_locaux_restent_acceptes[[::1]:5000]` : avec Werkzeug 3.1.9, l'hôte `[::1]` est refusé (400). `requirements-dev.txt` épingle Flask mais pas ses dépendances : une installation fraîche de l'intégration continue peut donc virer au rouge sans changement de code. Sans effet pour l'utilisateur, le serveur n'écoutant que sur 127.0.0.1.
- **Garantie centrale invérifiable.** Les 157 tests sautés comprennent le « test en or » contre les liasses réelles. La promesse « au centime près » n'est donc vérifiable ni par un tiers ni par la CI publique.
- **Recommandation.** Fichier de verrouillage complet pour le développement ; jeu en or synthétique publié, avec valeurs attendues calculées à la main (le scénario du § 3.2 peut servir de base).

### C-08 — Significatif — Confidentialité : le jeu de démonstration est réversible

- **Constat.** `seed_demo.sql` et `demo/FEC_DEMO_2025.txt` dérivent du dossier réel par un coefficient unique, **publié dans le code** (`COEFFICIENT = 0.78`). Les dates d'acquisition et de mise en service sont conservées, ainsi que la quote-part de terrain exacte (0,073504).
- **Risque.** Diviser par 0,78 restitue les montants réels ; avec le nom figurant dans la licence, le patrimoine décrit est identifiable.
- **Autre.** `docs/gemini-code-1789578450149.md` est un prompt d'audit avec images encodées, sans rapport avec la documentation.
- **Recommandation.** Régénérer la démonstration avec un bruit aléatoire par ligne et des dates décalées ; retirer le fichier parasite ; purger l'historique git si le dépôt est déjà public.

### Constats mineurs

| N° | Constat | Recommandation |
|---|---|---|
| C-09 | Aucun en-tête de sécurité HTTP (`X-Frame-Options`, `Content-Security-Policy`, `X-Content-Type-Options`). Une page tierce peut encadrer l'application et piéger un clic | Ajouter `frame-ancestors 'none'` et `nosniff` sur toutes les réponses |
| C-10 | Règle `seuil_micro_bic_meuble` à 77 700 € « depuis 2023 », sans millésime 2026. Le seuil est de 83 600 € pour les revenus 2026. Sans effet sur les calculs | Ajouter la valeur datée du 01/01/2026 |
| C-11 | Montants stockés en flottants et arrondis par `round()` : 0,105 → 0,10 ; 1,005 → 1,00 ; 2,675 → 2,67. Les amortissements et emprunts utilisent déjà `Decimal`. L'annuité est arrondie avant le prorata (906,66 € contre 906,67 € exact) | Généraliser les centimes entiers ou `Decimal` |
| C-12 | Faux positifs : `LOYER_MANQUANT` avant l'acquisition et après la cession ; `PERIODE_INCOHERENTE` pour une charge à période annuelle. En 2033-B, la plus-value nette est libellée « Produit de cession » | Borner le contrôle aux dates de détention ; corriger le libellé |
| C-13 | Des fonctions de lecture écrivent (`CREATE TABLE IF NOT EXISTS`, `INSERT OR IGNORE` dans `controler` et `agregats`). Une simple consultation prend le verrou d'écriture : pendant les tests, une connexion de lecture non refermée a bloqué toutes les saisies | Sortir ces créations dans les migrations versionnées |
| C-14 | Sauvegardes sur le même disque que la base (30 conservées), base non chiffrée (documenté) | Proposer un export vers un support externe |

---

## 5. Points forts

- **Guichet unique d'écritures** : partie double au centime sur les montants réellement inscrits, exercice ouvert relu sous verrou, date dans l'exercice, caractères de structure interdits, pas de modification ni de suppression — l'annulation passe par contre-passation.
- **Clôture** : atomique, refusée deux fois, refusée hors ordre chronologique, bloquée par les anomalies bloquantes jusque dans la fonction métier. Sauvegarde automatique avant clôture, FEC archivé avec empreinte.
- **Verrous vérifiés** : saisie, annulation et cession refusées sur exercice clos, avec un message qui dit quoi faire.
- **Web** : écriture inter-origine refusée (y compris `Origin: null`), hôte forgé refusé, données utilisateur échappées, traversée de chemin sans effet, mode debug désactivé, écoute sur 127.0.0.1 seulement.
- **Deux files fiscales distinctes** (report 39 C sans limite, déficits à dix ans), règles datées par millésime, plus-value de logement neutralisée, rappel de la réintégration des amortissements (art. 150 VB).
- **Validateur FEC indépendant de l'export**, et export qui refuse un fichier incomplet.
- **Documentation et avertissements honnêtes** sur ce que le logiciel ne fait pas (trésorerie non suivie, pas de conseil fiscal, base non chiffrée).

---

## 6. Plan d'action proposé

| Priorité | Action | Constat |
|---|---|---|
| 1 | Corriger la branche « vendu seul » de la 2033-C et ajouter le test de non-régression | C-01 |
| 1 | Régénérer le jeu de démonstration, retirer le fichier parasite | C-08 |
| 2 | Déclencheurs d'intangibilité + empreinte de clôture en base | C-02 |
| 2 | Horodatage de saisie ; arbitrage explicite sur `ValidDate` | C-03 |
| 2 | Nom réglementaire du FEC, contrôle du SIREN, passage par Test Compta Demat | C-04 |
| 2 | Validation des fiches bien, exercice, composant | C-05 |
| 3 | Balance et grand livre en lecture | C-06 |
| 3 | Verrouillage des dépendances, jeu en or public | C-07 |
| 4 | En-têtes HTTP, seuil 2026, arrondis, faux positifs, écritures en lecture | C-09 à C-14 |

---

## 7. Sources externes

- Seuil micro-BIC 2026 : [BOFiP — actualité du 19/08/2026](https://bofip.impots.gouv.fr/node/382831) ; [service-public.gouv.fr — Meublés de tourisme](https://www.service-public.gouv.fr/particuliers/actualites/A18880?lang=fr)
