# Audit holistique de Compta LMNP — version 8.61.0

**Travaux :** 16 et 17 novembre 2026 · **Commit audité :** `af3b523ff6a0f58708a9ef17962336d37a6a26af` (8.61.0), arbre de travail portant trois fichiers modifiés non commités (épinglage de Werkzeug, voir H-21) et trois documents non suivis.
**Prompt exécuté :** `docs/audit/AUDIT_HOLISTIQUE_PROMPT.md`, sous les règles de `docs/audit/00-INVARIANTS.md`. Le dépôt GitHub est **public et forké** : c'est la prémisse retenue partout où la confidentialité entre en jeu.

Aucune valeur réelle du dossier de l'auteur ne figure dans ce rapport. Tous les scénarios portent sur des dossiers fictifs (« AUDIT FICTIF », SIREN 000000000). Les contrôles faits contre le dossier privé n'impriment que des comptes et des verdicts.

---

## 1. Opinion

**Avis favorable avec réserves**, assorti d'**un constat critique de confidentialité** sans rapport avec l'exactitude des déclarations.

*Un particulier peut-il, avec ce logiciel, déposer pendant dix ans des déclarations exactes, les rééditer à l'identique, et les défendre lors d'un contrôle ?*

**Déposer des déclarations exactes : oui, sur le chemin nominal.** Un oracle a été écrit sans importer une ligne du logiciel. Il a calculé trois dossiers synthétiques : 28 exercices, dont un 29 février, une cession un 31 décembre bissextile, un composant vendu seul, deux révisions de durée, un déficit qui périme et une imputation par ancienneté sur six millésimes. Le logiciel le restitue **au centime sur les 28 exercices** : dotations, 39 C, déficits, résultat fiscal, cases 2033-A/B/C, 2031 et 2042-C-PRO. 25 dossiers aléatoires (183 exercices) ne s'en écartent que d'un à deux centimes, sauf une chaîne à 42,52 € (H-18). La partie double, la numérotation, les à-nouveaux et l'aller-retour FEC à l'octet tiennent. Les 5 352 pannes injectées n'ont produit aucun état comptable partiel, ni les 1 119 `kill -9`.

**Mais trois chemins ordinaires mènent à une déclaration fausse, et deux d'entre eux passent par un conseil du logiciel lui-même :**
- après une cession, un contrôle bloquant réclame à tort des « amortissements antérieurs », et le clic qu'il conseille fausse le bilan (H-03) ;
- une durée corrigée à la hausse suivie du même clic fait déduire 13 800 € pour un bien de 12 000 € (H-04) ;
- deux onglets ouverts sur deux dossiers envoient une saisie dans la mauvaise comptabilité (H-08), et un double clic sur l'import bancaire double les recettes (H-07).

**Rééditer à l'identique : non, aujourd'hui.**
- Toute cession, toute vente d'un composant seul et tout composant saisi avec une date de mise en service antérieure réécrivent la 2033-C de **tous** les exercices clos (H-02, qui confirme C-01 et l'élargit). Les 2033-A et 2033-B, le résultat, les reports et la 2042-C-PRO restent identiques.
- Le PDF de la liasse imprime les colonnes « Brut fin » et « Diminutions » de la 2033-C sous les en-têtes l'une de l'autre, sur **toute** liasse (H-05).
- Une base créée avant 8.50.0 perd à la migration une ligne de la 2042-C-PRO rééditée (H-23).

**Défendre lors d'un contrôle : partiellement.**
- La comptabilité est numérotée, équilibrée, non modifiable par l'interface, archivée en FEC horodaté, et sa restauration est identique à l'octet.
- En revanche, l'intangibilité n'est garantie que par l'application. Une modification SQL d'un exercice clos (stock 39 C gonflé de 50 000 €, déficit inventé de 30 000 €) laisse la liasse « conforme » (H-12).
- Un exercice peut rester clos sans archive FEC, sans aucun signal (H-12).
- Le FEC s'écarte du texte sur quatre points de forme (H-15).

**Confidentialité (I9) : critique.** Le jeu de démonstration publié se ramène aux données réelles par une division par un coefficient publié dans le code (H-01). Le contrôle anti-fuite saute tout fichier dont le nom est accentué (H-10). Le dépôt étant public et forké, ce qui a été publié l'est durablement.

Les réserves portent sur des défauts **localisés et corrigeables**. Le cœur de calcul n'est pas en cause. Les corriger demande surtout des changements **structurels** (§ 5) : un instantané figé à la clôture, un accès unique aux « actifs détenus à une date », des garde-fous à trois états, et une identité de dossier portée par chaque formulaire.

---

## 2. Périmètre, méthode et limites

### 2.1 Environnement

| Élément | Version |
|---|---|
| Système | Linux (Fedora 45), noyau 7.3 |
| Python / SQLite | 3.15.2 / 3.53.4 |
| Flask / Werkzeug / reportlab | 3.1.3 / 3.1.8 (et 3.1.9 en essai séparé) / 5.0.1 |
| pytest / hypothesis / coverage | 9.1.1 / 6.170.15 / 7.17.3 |
| ruff / bandit / pip-audit / mutmut | 0.16.0 / 1.9.4 / 2.10.1 / 3.8.1 (mutateur AST maison, voir § 7) |
| Navigateur (encadrement) | Firefox 160, mode headless |

Le dépôt d'origine n'a été ni modifié ni exécuté. Tout le travail s'est fait sur des copies, dans un environnement virtuel jetable. **Le seul fichier écrit dans le dépôt est ce rapport.**

### 2.2 Organisation

Cinq domaines ont été confiés en parallèle à des sous-agents tenus à la même discipline de preuve :
- fiscal (F) ;
- intégrité et FEC (G) ;
- atomicité et pérennité (A) ;
- web, distribution et confidentialité (S) ;
- qualité et tests (Q).

La coordination a gardé la cartographie, le banc métamorphique transverse « clôture = gel », la mesure de couverture, l'inventaire des dépendances, la contre-vérification indépendante de chaque constat majeur et la synthèse. Les numéros de travail (F-, G-, A-, S-, Q-) sont repris entre parenthèses après chaque constat H.

### 2.3 Techniques employées

| Technique imposée | Mise en œuvre | Volume |
|---|---|---|
| Oracle indépendant | Script en `Decimal` sans import du logiciel ; 3 dossiers dirigés et 25 aléatoires | 211 exercices, environ 60 grandeurs chacun |
| Métamorphique | (a) banc « clôture = gel » : 21 événements postérieurs appliqués à un dossier dont 2024 à 2026 sont clos, tous les états des exercices clos comparés (liasse, FEC, 2042, 39 C par bien, dépôts, contrôles, PDF) ; (b) permutation, scission et saisie puis annulation | 21 événements ; 75 tirages |
| Propriétés (hypothesis) | Amortissement, prorata, arrondi, 39 C, déficits, répartition, parseur FEC | 1 500 exemples par propriété ; 40 000 plans ; 1 500 FEC × 5 lecteurs |
| Mutation | Mutateur AST maison sur les six modules du cœur (voir § 7) | voir § 7 |
| Injection de pannes | Exception à chaque instruction SQL de 29 opérations web, deux types d'erreur, comparaison de toutes les tables | 5 352 injections |
| `kill -9` | Processus réels pendant clôture, sauvegarde, archivage, restauration, saisie | 1 119 morts |
| Concurrence | Deux serveurs, deux onglets, double clic sur 12 gestes, 240 saisies concurrentes | 12 répétitions par geste |
| Falsification | SQL direct sur exercice clos (15 variantes), archive, manifeste, sauvegarde | — |
| Web | CSRF (8 variantes), hôte forgé (9), XSS (28 rendus), traversée, encadrement dans un vrai navigateur, téléversements hostiles | — |
| Distribution | Paquet construit, décompressé ailleurs, démarré à vide ; comparé au paquet publié et à SHA256SUMS ; lanceur Linux exécuté | — |
| Historique git | 94 commits, 880 objets, messages et auteurs, contre les empreintes du dossier privé (comptes seulement) | — |
| Migrations | Bases créées par le code de six anciennes versions tirées de git, ouvertes par 8.61.0 | 8.41.0 à 8.59.0 |

### 2.4 Suite existante, rejouée

| Exécution | Résultat |
|---|---|
| Arbre complet (copie avec dossier privé, sans `.git`) | 1 576 réussis, 2 échecs, 6 sautés, 14 à 17 s. Les deux échecs (`test_controle_de_publication_disponible_et_strict`, `test_f01_le_verdict_positif…`) tiennent à l'absence de `.git` dans la copie : `verifier_depot` y voit 0 fichier publié. Ce sont des artefacts de la méthode, non retenus. |
| Même suite sous Werkzeug 3.1.9 | `test_t01_les_hotes_locaux_restent_acceptes[[::1]:5000]` échoue (C-07 confirmé) |
| `ruff check .` (répertoire applicatif) | Aucune erreur |
| Couverture par branche (arbre complet) | 88 % ; voir § 7 |

### 2.5 Limites

- **Non exécutés** :
  - lanceurs Windows et macOS (lus seulement) ;
  - Test Compta Demat (outil indisponible) ;
  - encadrement depuis un site public sous Chromium ;
  - disque plein réel (simulé par des erreurs SQL injectées) ;
  - effet de la vulnérabilité Werkzeug sous Windows.
- **Lecture partielle** :
  - `emprunts.py`, `echeancier.py`, `recurrentes.py` n'ont été éprouvés que pour leur effet fiscal et leur atomicité ;
  - les rapports des passes D2, E et F, supprimés du dépôt, n'ont pas été relus.
- **Pas d'expertise comptable.** L'oracle reprend en paramètre trois règles documentées du logiciel :
  - exclusion des honoraires et de la CFE du plafond 39 C ;
  - perte du stock 39 C à la cession ;
  - révision de durée en parts égales.

  L'accord au centime prouve leur mise en œuvre, pas leur bien-fondé : elles sont posées en questions au § 11.
- **Sources primaires.** Le formulaire `2033-sd_5394.pdf` cité par le prompt **n'est pas dans le dépôt**. Il a été téléchargé depuis impots.gouv.fr (cerfa 15948*08, millésime 2026) pour le rapprochement des cases. Les articles 155-IV et 156 du CGI et le BOI du seuil de 500 € n'ont pas été relus en version en vigueur sur Légifrance ou BOFiP.

---

## 3. Matrice de couverture

Invariants du prompt :
- **I1** partie double ;
- **I2** clôture = gel ;
- **I3** à-nouveaux ;
- **I4** FEC à l'octet ;
- **I5** atomicité ;
- **I6** 39 C, déficits et cases ;
- **I7** fait générateur ;
- **I8** garde-fou qui le dit ;
- **I9** confidentialité ;
- **I10** réédition à dix ans.

Invariants ajoutés par la cartographie :
- **I11** un remède proposé par un contrôle ne viole aucun autre invariant ;
- **I12** une requête agit sur le dossier qu'elle affiche, une seule fois.

Légende : ✔ vérifié · ✘ violé (constat) · — non applicable · ? non vérifiable (justifié en note).

| Module | I1 | I2 | I3 | I4 | I5 | I6 | I7 | I8 | I9 | I10 | I11 | I12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `ecritures.py` | ✔ | ✔ | — | ✘ H-09 | ✔ | — | ✔ | — | — | ✘ H-09 | — | ✔ |
| `operations.py` | ✔ | ✔ | — | ✔ | ✔ | — | ✔ | ✘ mineur | — | — | ✘ H-03, H-04 | ✔ |
| `gabarits.py` | ✔ | — | — | — | ✔ | — | — | ✘ mineur | — | — | — | — |
| `amortissement.py` | — | ✔ | — | — | ✔ | ✔ | ✔ | ✘ mineur | — | ✔ | — | — |
| `plan_immo.py` | — | — | — | — | — | ✔ | — | — | — | — | — | — |
| `fiscal.py` | ✔ | ✔ | ✔ | ✔ | ✔ | ✘ H-18 | ✔ | ✔ | — | ✔ | — | ✔ |
| `cession.py` | ✔ | ✘ H-02 (cause) | ✔ | — | ✔ | ✔ | ✔ | — | — | ✘ H-02 | — | ✔ |
| `parametres.py` | — | ✔ | — | — | ✔ | ✔ | ✔ (mineur) | ✔ | — | — | — | — |
| `liasse.py` | — | ✘ H-02 | ✔ | — | — | ✘ H-19 | ✔ | ✘ H-14, H-25 | — | ✘ H-02 | — | — |
| `liasse_pdf.py` | — | — | — | — | — | ✘ H-05 | ✔ | — | ✔ | ✘ H-05 | — | — |
| `depots.py` | — | ✔ | — | — | ✘ mineur | ✔ | ✔ | ✘ H-11 | — | ✘ H-11 | — | — |
| `controles.py` | — | ✘ mineur | ? ¹ | — | — | — | ✔ | ✘ H-14 | — | — | ✘ H-03, H-04 | — |
| `audit_cycle.py` | — | — | ✔ | — | — | — | — | ✘ H-14 | — | — | — | — |
| `export_fec.py` | ✔ | ✔ ² | — | ✔ | — | — | — | ✔ | — | ✔ | — | — |
| `valider_fec.py` | ✔ | — | — | — | — | — | — | ✘ H-14 | — | — | — | — |
| `fec_io.py` | ✔ | — | — | ✘ H-09 | — | — | — | ✘ mineur | — | — | — | — |
| `rejeu_fec.py`, `migration_fec.py` | ✔ | — | ✔ | ✔ | ✔ | — | — | ✔ | — | ✘ H-16 | — | — |
| `reprise.py` | ✔ | — | ✘ H-06 | ✔ | ✔ | — | — | — | — | — | — | — |
| `import_bancaire.py` | ✔ | — | — | — | ✔ | — | — | — | — | — | — | ✘ H-07 |
| `emprunts.py`, `echeancier.py`, `recurrentes.py` | ✔ | — | — | — | ✔ | ✔ | ✔ | ✔ | — | — | — | ✔ |
| `quittances.py` | — | — | — | — | ✔ | — | — | — | ✘ mineur (RGPD) | — | — | ✔ |
| `perennite.py` | — | ✘ H-12 | — | ✔ | ✔ base / ✘ fichiers | — | — | ✘ H-11, H-12 | — | ✔ | — | ✔ |
| `migrations.py`, `init_db.py` | — | ✘ H-23 | — | ✘ H-23 | ? ³ | — | — | ✘ mineur | — | ✘ H-23 | — | — |
| `dossiers.py`, `app.py` (routeur) | — | — | — | — | ✔ | — | — | ✘ mineur | ✘ H-20 | — | — | ✘ H-08 |
| `gardes_http.py`, `routes.py`, `*_web.py` | — | — | — | — | ✔ | — | — | ✔ | ✔ | — | — | ✔ |
| `immobilisations_web.py`, `exercices_web.py` | — | ✘ H-02 | ✘ H-06 | — | ✔ | — | — | ✘ H-13 | — | — | — | ✔ |
| `integrite.py` | — | — | — | — | — | — | — | ✘ mineur | — | ✔ | — | — |
| `verifier_depot.py`, `.githooks/` | — | — | — | — | — | — | — | ✘ H-10, H-22 | ✘ H-10, H-22 | — | — | — |
| `outils_demo.py`, `seed_demo.sql`, `demo/` | — | — | — | — | — | — | — | — | ✘ H-01 | — | — | — |
| `construire_distribution.py`, lanceurs | — | — | — | — | — | — | — | ✘ mineur | ✘ H-01 (livre la démo) | ✔ Linux / ? ⁴ | — | — |
| Historique git | — | — | — | — | — | — | — | — | ✘ H-01 / ✔ identité | — | — | — |

Notes :
- ¹ Aucun contrôle ne compare les à-nouveaux aux soldes de clôture ; seul leur nombre est testé.
- ² Le FEC d'un exercice clos se réexporte identique à son archive, tant qu'aucune table de référentiel n'est modifiée (voir la classe A, § 5).
- ³ Les DDL de migration sont autocommittées palier par palier : établi par lecture, déjà connu (Q-10).
- ⁴ Lanceurs Windows et macOS : lus, non exécutés.

---

## 4. Statut des constats C-01 à C-14 de l'audit sommaire

| Constat | Statut | Constat H | Preuve d'exécution (résumé) |
|---|---|---|---|
| **C-01** liasse antérieure après cession | **Confirmé sur `af3b523` et élargi** | H-02 | Le correctif `bb67f1e` ne traite que la durée. Après cession en 2025 : brut fin 2024 de 172 000 → 60 000 €, diminutions 0 → 112 000 €, liasse « non conforme ». Même effet après la vente d'un composant seul, ou l'ajout d'un composant à mise en service antérieure, sur **tous** les exercices clos. Effet induit : `DEPOT_ECART` invite à rectifier une déclaration exacte. |
| **C-02** intangibilité applicative | **Confirmé et élargi** | H-12 | 15 falsifications SQL, dont reports fiscaux, statut et date, passent sans alerte. Archive et manifeste réécrits ensemble sont servis. Dossier d'archives supprimé : « Aucune archive pour l'instant ». Exercice clos sans archive après `kill -9` : muet. Sauvegarde falsifiée restaurée : 1 000 € d'écart muet. |
| **C-03** `ValidDate` recopiée | **À requalifier : mineur** | — | Une `ValidDate` égale à la date d'écriture est admise sans brouillard (BOI-CF-IOR-60-40-20 § 250). Restent l'absence d'horodatage système (mineur) et l'écart entre numérotation et ordre chronologique (H-15). |
| **C-04** nom, SIREN, montants FEC | **Confirmé pour le nom et le SIREN ; à requalifier pour les montants** | H-15 | `FEC<année>-cloture-<horodatage>.txt` et `FEC.txt` en CLI. `valider_nom_fichier` n'est appelé par aucun chemin. SIREN quelconque accepté. Montant nul en champ vide : écart au § 210 (« obligatoirement une valeur numérique »). Zéros décimaux retirés : conformes au texte. |
| **C-05** contrôles de saisie | **Confirmé entrée par entrée et aggravé** | H-13 | Chaque valeur citée est acceptée par le serveur. En plus : une date de début illisible fait répondre `/saisie` et `/recurrentes` en HTTP 500 pour **tous** les exercices. Un composant sans date fait planter la clôture (`TypeError`). `compte_immo=614100` est accepté comme immobilisation. Exercices 1800, 0 et −5 clôturés. Loyer de 1e15 clôturé. Le volet « bien » est sans effet aval établi. |
| **C-06** pas de balance ni de grand livre | **Confirmé par inventaire calculé** | H-24 | 70 règles de routage et 30 commandes CLI : aucun état de consultation. Deux messages invitent pourtant à « vérifier la balance » (`exercices_web.py` l. 206 et 269). |
| **C-07** reproductibilité | **Confirmé ; la correction en cours est à revoir** | H-21 | Werkzeug 3.1.9 fait échouer `[::1]`. La correction non commitée épingle 3.1.8, visée par PYSEC-2026-4312 / CVE-2026-102598 et corrigée en 3.1.9. 157 tests sautés sur un clone public, dont le test en or. |
| **C-08** démonstration réversible | **Confirmé et aggravé : critique** | H-01 | Ratio constant sur 129 lignes sur 132 du FEC de démonstration et sur 26 montants sur 27 du seed. Les 15 dates et la quote-part sont conservées. En plus : 12 montants de calage réels en clair dans 9 fichiers suivis. Le fichier parasite `docs/gemini-code-*.md` est toujours suivi. |
| **C-09** en-têtes HTTP | **Confirmé, requalifié en significatif** | H-20 | Aucun en-tête de sécurité. Encadrement de la page Clôture du dossier principal démontré dans Firefox. `/cloturer` sans confirmation (38 formulaires POST sur 51 n'en ont pas). |
| **C-10** seuil micro-BIC 2026 | **Confirmé, mineur** | § 8 | 77 700 € au logiciel, 83 600 € en vigueur pour 2026-2028. Sans effet de calcul. |
| **C-11** flottants et arrondis | **Confirmé, à requalifier à la baisse** | mineur | `round()` binaire ne touche que des saisies à trois décimales. L'annuité arrondie avant prorata décale d'un centime la première dotation dans 12,7 % des plans, compensé sur la dernière. Effet cumulé nul sur 6 000 opérations (7,5 M€). Le vrai sujet est la coexistence de deux conventions (plan contre cession). |
| **C-12** faux positifs, libellé 2033-B | **Confirmé et étendu** | mineur | Également : `PERIODE_INCOHERENTE` sur une opération annulée. Les contrôles de loyers sont tenus au niveau du dossier et non du bien (faux `LOYER_ATYPIQUE`). Libellé « Produit de cession » sur une plus-value nette. |
| **C-13** lectures qui écrivent | **Confirmé, relevé en significatif** | H-17 | 30 fonctions de lecture prennent le verrou d'écriture. Sous un écrivain concurrent, `/immobilisations` et `/reglementation` répondent HTTP 500, et `/cloture` affiche des produits à 0,00 €. |
| **C-14** sauvegardes sur le même disque | **Confirmé** | mineur | Établi par exécution pour l'emplacement, par lecture pour l'absence d'export externe. Les sauvegardes ne portent aucune empreinte (H-12). |

---

## 5. Classes de défauts

Le prompt demandait les **classes**, pas seulement leurs instances. Sept propriétés générales sont violées.

### Classe A — Un état d'exercice clos se recalcule depuis l'état courant (I2, I10)

- **Propriété violée.** Un état d'un exercice clos doit être une fonction pure de ce qui existait à sa clôture. Or la 2033-C, les anomalies et le détail des composants imprimés dans la liasse, et le FEC lui-même (vue `v_fec` jointe aux tables `compte` et `journal`) **se recalculent à chaque édition** à partir de tables de référentiel modifiables.
- **Instances**, mesurées par le banc « clôture = gel » sur 21 événements postérieurs :

| Événement postérieur | Ce qui change dans les exercices CLOS | Gravité |
|---|---|---|
| Cession d'un bien | 2033-C de tous les exercices antérieurs (109 écarts sur 3 exercices), `conforme` qui passe à faux, `DEPOT_ECART` à tort | H-02 |
| Vente d'un composant seul | Idem (69 écarts) | H-02 |
| Composant ajouté avec mise en service antérieure (écriture sur l'exercice ouvert) | 2033-C 2025 : +4 000 € d'augmentations, +234,52 € de dotation, `conforme` qui passe à faux (42 écarts) | H-02 |
| Migration d'une base créée avant 8.50.0 | 2042-C-PRO rééditée sans sa ligne 5GJ ; FEC réexporté dans un autre ordre que l'archive | H-23 |
| Révision ou correction de durée | Durée imprimée dans le détail par composant (les montants sont justes) | mineur |
| Bien renommé, nouveau bien, nouveau composant | Libellés et anomalies du moteur rééditées | mineur |
| Libellé d'un compte modifié (aucun chemin applicatif aujourd'hui ; possible par une migration future) | **FEC de chaque exercice clos différent à l'octet de son archive** | mineur (dormant) |
| Identité de l'exploitant modifiée (idem) | Nom et SIREN de toutes les liasses closes | mineur (dormant) |

- **Ce qui tient.** Saisie en N+1, emprunt, clôture bénéficiaire ou déficitaire de N+1, règle fiscale future ou rétroactive, dépôt, sauvegarde puis restauration : **0 écart**.
- **Cause racine.** Seule la dotation par composant est figée (`plan_amortissement`). Pour le reste, la clôture fige des **résultats** (`suivi_39c`, `cloture_fiscale`, `exercice.resultat_*`), pas les **états**. Le correctif `bb67f1e` a traité une instance, la durée, en lisant la trace ; la classe reste ouverte, parce que `liasse.immobilisations_2033c` relit encore `bien.date_cession`, `composant.date_sortie` et `composant.date_mise_service` sans les borner à l'exercice édité.
- **Correctif structurel.**
  1. À la clôture, enregistrer en base un **instantané immuable** : liasse complète en JSON, FEC, aide 2042, chacun avec son empreinte SHA-256 (voir aussi H-12). Toute réédition d'un exercice clos **lit l'instantané** au lieu de recalculer.
  2. Ajouter un **contrôle permanent** qui compare l'instantané au recalcul et dit l'écart, sans le corriger.
  3. Le test métamorphique du banc, chaque type d'événement en N+k contre tous les états de N, devient un test de la suite.

### Classe B — Un événement d'un domaine n'est pas propagé aux lecteurs d'un autre (I2, I6, I11)

- **Propriété violée.** Tous les lecteurs doivent voir le même ensemble d'« actifs détenus » à une date donnée. Aujourd'hui, chaque module refait son `SELECT … FROM composant`, et chacun décide (ou oublie) de filtrer `date_sortie`, `bien.date_cession` et la date d'entrée en comptabilité.
- **Instances :**
  - `operations.amortissements_anterieurs_manquants` ignore les sorties (H-03) ;
  - `controles.c_amortissement_vs_plan_cumul` (`AMORT_CUMUL_FIN` bloquant chaque année après la vente d'un composant seul) ;
  - `fiscal._ventiler_39c_par_bien` ignore la pièce `DAA-SORTIE-<id>` (H-18) ;
  - `liasse.immobilisations_2033c` (H-02) ;
  - `DUREE_ALLONGEE` imprimé dans une liasse rééditée après cession ;
  - `LOYER_MANQUANT` et `LOYER_ATYPIQUE` tenus hors des dates de détention et au niveau du dossier (C-12).
- **Cause racine.** Pas d'accesseur unique. La table `composant` mêle une donnée de référentiel (le plan) et des événements datés (sortie, révision), sans date d'entrée en comptabilité.
- **Correctif structurel.** Un module `actifs` exposant `composants_detenus(conn, au=date)` et `mouvements(conn, annee)`, seul point de lecture autorisé. Un test d'architecture (lecture de l'AST, comme `test_refonte.py`) interdit tout autre `FROM composant` hors de ce module.

### Classe C — Un remède « en un clic » proposé par un contrôle viole un autre invariant (I11)

- **Instances :**
  - H-03 : reprise d'amortissements d'un actif vendu ;
  - H-04 : reprise d'un excédent d'amortissement déjà déduit, passée par 108000 hors résultat, d'où 1 800 € déduits deux fois.
- **Cause racine.** Le message bloquant affirme que « le résultat de l'exercice n'en est pas affecté ». C'est vrai pour l'exercice, faux pour les suivants. Le remède n'est jamais confronté aux invariants avant d'être proposé.
- **Correctif structurel.**
  - Tout remède proposé par un contrôle s'exécute d'abord **en simulation**, dans un SAVEPOINT annulé. On vérifie alors Σ dotations futures + cumul ≤ base, et 2033-C = 2033-A. Il n'est proposé que si tout tient.
  - Un excédent d'amortissement déjà déduit n'est jamais repris par 108000 (question Q-03 pour le traitement correct).

### Classe D — Un garde-fou approuve faute de pouvoir vérifier (I8)

C'est la règle 4 des invariants, encore violée **à dix endroits**.

| Garde-fou | Approuve quand… | Constat |
|---|---|---|
| `verifier_depot.py` | le nom de fichier n'est pas en ASCII (`git ls-files` sans `-z` → `continue`) ; fichier en UTF-16 ; fichier opaque (code 0) | H-10, H-22 |
| `liasse.generer["conforme"]` | une anomalie **BLOQUANTE** du moteur existe : seules les 5 vérifications internes comptent (`liasse.py` l. 870) | H-14 |
| `bilan_2033a["equilibre"]` | toujours : il compare l'actif net à lui-même | H-25 |
| `valider_fec.valider` | **jamais appelé** par un chemin de production : seul `audit_cycle` l'appelle, aucun export ni aucune clôture | H-14 |
| `controles.controler` | 8 clauses `except` locales avalent l'erreur ; 45 couples (contrôle, table indisponible) sur 104 ne donnent aucun signal | H-14 |
| `audit_cycle` | reste « CONFORME » quand on retire un contrôle, pour 25 contrôles sur 36, et quand le validateur FEC est remplacé par « toujours conforme » | H-14 |
| `perennite.restaurer` | la lecture des dépôts courants échoue : `None` est lu comme « la sauvegarde fait foi » | H-11 |
| `perennite.motif_archive_non_servable` | l'archive est hors du motif `FEC*.txt`, y compris au nom réglementaire : statut inconnu, donc servie | H-12 |
| `perennite.verifier_archives` | un exercice est clos sans archive : ne vérifie que ce que le manifeste annonce | H-12 |
| `integrite.verifier` | un module est en surplus, `tests/` est vide, ou l'appel vient de la CLI | mineur |
| `init_db.version_base` | la table `meta` est illisible : vaut « version 0 », la base est migrée puis marquée 11 | mineur |

- **Cause racine.** Un verdict booléen dont la valeur par défaut est « ok ».
- **Correctif structurel.** Tout contrôle rend un **verdict à trois états** (`ok` / `écart` / `impossible`), et `impossible` bloque comme `écart`. Une liste examinée dont la taille diffère de la liste attendue est un `impossible`. Un test générique injecte, pour chaque garde-fou, une lecture qui lève et exige un verdict non `ok`.

### Classe E — Lire, puis écrire hors verrou ; identité implicite de la requête (I12)

- **Instances :**
  - **H-07** : le jeton d'import est « consommé » par `os.remove` **après** l'écriture, si bien que deux validations simultanées écrivent deux fois.
  - **H-08** : le dossier actif est un cookie partagé par tous les onglets, et le formulaire ne porte pas l'identité de son dossier.
  - **H-17** : 30 fonctions de lecture prennent le verrou d'écriture ; une page de lecture tombe alors en erreur ou affiche des zéros.
  - Famille U-04/U-05, corrigée pour l'échéancier mais pas pour l'import.
- **Correctif structurel.**
  - Toute action non idempotente consomme son jeton **sous `BEGIN IMMEDIATE`**, par une ligne en table : clé unique, ou suppression comptée.
  - Chaque formulaire porte `dossier=<slug>`, refusé s'il diffère du cookie.
  - Les pages de lecture ouvrent une connexion `PRAGMA query_only=ON`, et les créations de schéma vont toutes dans `migrations.py`.

### Classe F — Validation asymétrique entre écrivain et lecteur (I4, I10)

- **Instances :**
  - **H-09** : le guichet interdit `\t \n \r`, alors que le lecteur FEC découpe sur les **11** séparateurs de `str.splitlines()` ;
  - le guichet accepte `2024-6-1`, des espaces, `+2024-06-01` et des chiffres pleine largeur, puis le FEC porte une date invalide (H-13) ;
  - les formulaires valident `type=date`, `min`, `required` **dans le navigateur seulement** (H-13) ;
  - le rejeu FEC accepte ce que le validateur refuse, et un octet UTF-8 invalide fait relire tout le fichier en CP1252 sans le dire (mineur).
- **Correctif structurel.** Une grammaire unique des champs :
  - date ISO stricte : `date.fromisoformat(d).isoformat() == d` ;
  - texte FEC : refus des catégories Unicode `Cc`, `Zl` et `Zp` ;
  - montant : fini, borné, deux décimales.

  Elle s'applique côté serveur à **toutes** les entrées : guichet, fiches et routes. Le lecteur FEC découpe sur `\r\n` et `\n` seulement.

### Classe G — Confidentialité par transformation réversible et par liste écrite à la main (I9)

- **Instances :**
  - **H-01** : un coefficient unique publié, avec dates, quote-part et libellés conservés ;
  - 12 montants de calage réels en clair dans des tests et dans `export_fec.py` ;
  - **H-22** : `verifier_depot` ne cherche que 4 empreintes (nom, SIREN, adresse, un terme) et aucun montant ni aucune date ;
  - **H-10** : noms de fichiers non ASCII sautés.
- **Cause racine.** La règle 5 des invariants (« une liste écrite à la main ne peut pas signaler ce qu'on a oublié d'y mettre ») appliquée au **contenu** : on cherche ce qu'on a pensé à interdire, pas ce qui ressemble au dossier réel.
- **Correctif structurel.**
  - Démonstration **régénérée** à partir d'un dossier fictif construit, et non dérivée du réel.
  - Garde anti-fuite par **empreintes de contenu** : chaque montant, date et libellé du seed et des FEC réels, normalisés.
  - Contrôle porté sur **les commits poussés**, pas sur l'arbre de travail.

---

## 6. Constats

Format des invariants : scénario, attendu, produit (exécution), fichier, fonction et ligne, conséquence, gravité, confiance. Les huit constats marqués **(R)** sont reproduits par le script autonome de l'annexe A, exécuté par la coordination sur une copie **sans** données privées, indépendamment des sous-agents.

### Critique

#### H-01 — Le jeu de démonstration publié restitue les données réelles par une division (S-02, S-03, C-08)

- **Propriété violée :** I9.
- **Scénario :** comparaison structurelle, sur le poste qui détient le dossier privé, de `seed_demo.sql` et `demo/FEC_DEMO_2025.txt` avec leurs sources réelles. Seuls des comptes sont imprimés.
- **Attendu :** aucune relation exploitable entre la démonstration et le réel.
- **Produit :**
  - **Seed :** 174 littéraux de part et d'autre, même séquence de types. 26 montants sur 27 valent exactement réel × coefficient. Les 15 dates sur 15 et la quote-part de terrain sont conservées, ainsi que 55 chaînes sur 74.
  - **FEC 2025 :** 132 lignes de part et d'autre. Le ratio est constant sur 129 lignes sur 132 ; la division restitue le réel **au centime** sur 115 lignes. Sont identiques au réel : 120 libellés sur 132, 79 pièces sur 132, toutes les dates.
  - Le coefficient figure dans `outils_demo.py` l. 58 et dans l'en-tête de `seed_demo.sql`, **livré dans chaque paquet client**. Le titulaire est nommé dans chaque en-tête de fichier : le dossier est attribuable.
  - **En plus, sans aucun coefficient :** 12 montants réels distincts figurent dans 9 fichiers suivis : cibles de calage de `tests/test_j4_j5.py`, `tests/test_passe_h.py`, `modules/export_fec.py`, `modules/audit_cycle.py`… Ils sont dans l'historique depuis septembre 2026. Par un second relevé indépendant, `tests/test_or_liasses_reelles.py` et `tests/test_j4_j5.py` portent aussi des **dates** réelles de mise en service et les composants du bien réel (libellé, valeur brute, durée, cumul déclaré), absents de la démonstration. Ces fichiers sont publiés.
- **Conséquence :** patrimoine, loyers et charges de l'auteur restituables par quiconque clone le dépôt ou un fork. **Irréversible** pour ce qui est déjà publié. Non chiffrable en euros.
- **Gravité :** critique. **Confiance :** établi par exécution.
- **Script :** `web/scripts/reversibilite.py` et `montants_head.py`. Ils lisent le dossier privé et ne sont donc pas reproduits ici ; le mécanisme est décrit ci-dessus.
- **Correctif :**
  1. Régénérer la démonstration depuis un dossier **construit**, avec d'autres dates, durées, libellés et une autre quote-part.
  2. Remplacer les cibles de calage réelles par celles de l'oracle synthétique (annexe B).
  3. Retirer `docs/gemini-code-*.md`.
  4. Réécrire l'historique (`git filter-repo`), en sachant que les forks existants conservent l'ancien.

### Majeurs

#### H-02 — Clôture ≠ gel : la 2033-C de tous les exercices clos est réécrite par une cession, une vente de composant ou un composant antidaté (F-02, C-01) (R)

- **Propriété violée :** I2, I10. C'est la classe A.
- **Scénario :** annexe A, cas H-02. Deux logements fictifs acquis le 01/01/2023, exercices 2023 et 2024 clos ; en 2025, cession du logement 1 (ou vente du mobilier seul).
- **Attendu :** 2033-C 2024 inchangée (brut fin 172 000,00 €, diminutions 0,00 €, amortissements fin 12 000,00 €).
- **Produit :**

```
  bien entier vendu en 2025 — 2033-C de 2024 (exercice CLOS)
    brut_fin     attendu   172,000.00   produit    60,000.00
    diminutions  attendu         0.00   produit   112,000.00
    amort_fin    attendu    12,000.00   produit     7,000.00
    liasse 2024 « conforme » : False
  composant seul vendu en 2025 — 2033-C de 2024 (exercice CLOS)
    brut_fin     attendu   172,000.00   produit   162,000.00
    diminutions  attendu         0.00   produit    10,000.00
    amort_fin    attendu    12,000.00   produit    10,000.00
```

- **Autres instances (banc métamorphique) :**
  - Un composant à mise en service 2025, saisi en 2027, ajoute à la 2033-C 2025 close 4 000 € d'augmentations et 234,52 € de dotation, absents de ses écritures.
  - Le dépôt enregistré d'un exercice antérieur émet `DEPOT_ECART`, invitant à **rectifier une déclaration exacte**.
  - 2033-A, 2033-B, 2031, 39 C, déficits et 2042-C-PRO rééditées : identiques sur 28 exercices.
- **Cause :** `liasse.py`, `immobilisations_2033c`.
  - l. 451 : `seul` est vrai pour un exercice antérieur à la cession, puisque le bien n'est ni dans `cedes_avant` ni dans `cedes_annee`.
  - l. 453 : le test n'écarte que les sorties *antérieures*.
  - l. 465 : la branche « vendu seul pendant l'exercice » s'exécute sans vérifier que l'année de `date_sortie` est l'exercice édité.
  - l. 471-476 : un composant est classé par l'année de `date_mise_service`, non par celle de son écriture d'acquisition.
- **Conséquence :** impossible de rééditer à l'identique une liasse déposée (contrôle, rectificative, conservation décennale) ; le logiciel conseille une rectificative inutile. Aucun effet sur un résultat fiscal.
- **Gravité :** majeur. **Confiance :** établi par exécution (3 exécutions indépendantes).

#### H-03 — Après une cession, l'exercice suivant est bloqué par un faux « amortissements antérieurs », et le remède proposé fausse le bilan (F-01) (R)

- **Propriété violée :** I11, classes B et C.
- **Scénario :** annexe A, cas H-03. Logement 1 cédé le 31/12/2024, exercice 2025 ouvert avec ses à-nouveaux.
- **Attendu :** aucun bloquant en 2025.
- **Produit :**

```
  attendu : aucun bloquant en 2025 ; produit : [('AMORT_ANTERIEURS', "5000.00 € d'amortissements déjà courus avant 2025 ne sont pas comptabilisés (Bati 1, Agenc")]
  clic « Reprendre les amortissements antérieurs » : {'total': 5000.0, 'par_compte': {'281315': 5000.0}, 'ecriture_num': 15}
  2033-A case 030 (amortissements) : 12500.0 — 2033-C amort. fin : 7500.0 — conforme : False
```

- **Cause :**
  - `operations.py`, `amortissements_anterieurs_manquants` (l. 275-373) boucle sur les composants sans exclure `date_sortie` ni les biens cédés ;
  - `controles.py`, `c_amortissements_anterieurs` (l. 1124-1165), classe l'écart BLOQUANT et recommande le clic ;
  - `operations.reprendre_amortissements_anterieurs` (l. 375-433) l'exécute sans autre garde.
  - Même classe : `AMORT_CUMUL_FIN` bloquant chaque année après la vente d'un composant seul.
- **Conséquence :** tout dossier ayant connu une cession ne clôture plus l'exercice suivant sans « Forcer ». S'il suit le conseil, la case 030 est majorée du cumul de l'actif vendu, pour tous les exercices suivants : 5 000 € ici, 26 360,27 € dans un dossier de l'oracle. Si le compte 28 est partagé avec un composant conservé, les dotations futures sont réduites d'autant (non chiffré).
- **Gravité :** majeur. **Confiance :** établi par exécution.

#### H-04 — Durée corrigée à la hausse : le remède conseillé fait déduire deux fois la même fraction du bien (F-03) (R)

- **Propriété violée :** Σ des dotations sur la vie d'un actif = base amortissable. Classe C.
- **Scénario :** annexe A, cas H-04. Agencement de 12 000 € sur 10 ans, mis en service le 01/01/2020 ; 2020-2022 clos ; en 2023, durée corrigée à 20 ans par la route « durée » (correction d'erreur). Le contrôle bloquant `AMORT_ANTERIEURS` invite à « aligner les comptes ».
- **Attendu :** 12 000,00 € déduits sur la vie, quel que soit le chemin.
- **Produit :**

```
  clic « Reprendre » = False : total déduit 2020-2041 = 12,000.00 € pour une valeur brute de 12 000,00 €
  clic « Reprendre » = True  : total déduit 2020-2041 = 13,800.00 € pour une valeur brute de 12 000,00 €
```

- **Cause :** `operations.reprendre_amortissements_anterieurs` (l. 375-433) débite le compte 28 par 108000, hors résultat. Le message de `controles.py` (l. 1141-1157) affirme que « le résultat de l'exercice n'en est pas affecté » : vrai pour 2023, faux pour 2023 à 2025, qui redéduisent 1 800 €.
- **Conséquence :** 1 800 € de charges déduites deux fois, **sur conseil du logiciel**, soit un résultat fiscal minoré sur trois déclarations. Sans le clic, le total est juste, mais chaque clôture de 2023 à 2025 exige « Forcer ».
- **Gravité :** majeur. **Confiance :** établi par exécution. Le traitement comptable correct est la question Q-03.

#### H-05 — PDF de la liasse : la 2033-C imprime « Brut fin » et « Diminutions » sous les en-têtes l'une de l'autre (F-09) (R)

- **Scénario :** annexe A, cas H-05. Toute liasse ; ici 2024, sans cession.
- **Attendu :** sous « Brut fin », 172 000,00 € ; sous « Diminutions », 0,00 €.
- **Produit :**

```
  en-tête PDF : Brut fin / Diminutions
  valeurs imprimées dessous (ligne Totaux) : 0,00 € / 172 000,00 €
```

- **Cause :** `liasse_pdf.py`, `generer_pdf`. Les en-têtes (l. 341-343) sont dans l'ordre `Brut début, Augment., Brut fin, Diminutions`, mais les lignes (l. 355-356 et 360-361) écrivent `diminutions` **avant** `brut_fin`. La page web est juste.
- **Conséquence :** le document conçu pour le « report champ à champ » sur le formulaire officiel (commentaire du code) fait reporter la valeur brute en case de diminution et 0 en brut de fin, **sur toute liasse**.
- **Gravité :** majeur. **Confiance :** établi par exécution et par lecture.

#### H-06 — Exercice N+1 ouvert avant la clôture de N : les à-nouveaux deviennent impossibles (G-01) (R)

- **Propriété violée :** I3.
- **Scénario :** annexe A, cas H-06, par l'interface web. 2025 ouvert ; on ouvre 2026 (la reprise est refusée tant que 2025 est ouvert), on saisit un loyer de janvier, puis on clôture 2025.
- **Attendu :** un geste construit les à-nouveaux de 2026.
- **Produit :**

```
  à-nouveaux en 2026 — attendu > 0, produit : 0
  rouvrir 2026 avec reprise        : ERR L'exercice 2026 existe déjà.
  clôturer 2026                    : WARN 4 anomalie(s) bloquante(s) — cochez « Forcer » …
  clôturer 2026 en forçant         : OK Exercice 2026 clôturé. …
  2033-A 2026 brut 028 — attendu 100 000, produit : 0
```

- **Cause :** `reprise.ouvrir_exercice` (l. 230-243) ne construit les à-nouveaux qu'à l'ouverture. Aucune route ni commande CLI n'appelle `reprise.construire_an_interne` après coup, alors que le message `AN_ABSENTS` dit « Reprenez le bilan (Nouvel exercice → reprise) ».
- **Conséquence :** parcours courant (saisir janvier avant d'avoir clôturé) qui débouche sur un 2033-A faux (brut 0 € au lieu de 100 000 €, actif net négatif) si l'utilisateur force. Le résultat fiscal n'est pas faussé. Par l'API, `construire_an_interne` répare l'état (écart 0).
- **Gravité :** majeur. **Confiance :** établi par exécution.

#### H-07 — Double validation d'un import bancaire : chaque ligne est saisie deux fois (A-05) (R)

- **Propriété violée :** I12, classe E.
- **Scénario :** annexe A, cas H-07. Relevé de deux lignes (loyer 820,00 €, assurance −45,10 €) ; deux POST simultanés de `/import/valider` avec le même jeton (double clic, ou deux onglets).
- **Produit :**

```
  deux validations simultanées du même relevé (2 lignes) — attendu 2 opérations, produit 4
```

- **Résultats complémentaires :** 12 fois sur 12 entre deux processus serveurs ; +820 € de recettes et +45,10 € de charges. Le second fil journalise ensuite un `FileNotFoundError` sur `os.remove`, sans rien annuler.
- **Cause :** `app.py`, `import_valider` (l. 1514-1545). Le fichier du jeton est lu, les lignes sont enregistrées, puis seulement le fichier est supprimé. Aucun verrou entre la lecture et l'écriture, aucune clé d'idempotence.
- **Conséquence :** recettes et charges doublées sans alerte ; seul le contrôle de doublons pourrait les signaler.
- **Gravité :** majeur. **Confiance :** établi par exécution.

#### H-08 — Deux onglets sur deux dossiers : la saisie part dans le dossier ouvert par l'autre onglet (A-06) (R)

- **Propriété violée :** I12.
- **Scénario :** annexe A, cas H-08. L'onglet A affiche le formulaire de saisie du dossier principal ; l'onglet B ouvre un second dossier ; l'onglet A soumet un loyer de 820 €.
- **Produit :**

```
  onglet A soumet un loyer de 820 € : OK Opération enregistrée : Loyer hors charges locatives — 820.00 € …
  opérations (principal, second) avant (0, 0) après (0, 1) — attendu : +1 dans le principal
```

- **Cause :** le dossier actif est le cookie `dossier` (`app._dossier_actif`, l. 352-364), partagé par tous les onglets. Aucun formulaire ne porte l'identité de son dossier. Par lecture, le même mécanisme vaut pour la clôture, la cession et la restauration ; il vaut aussi pour la bascule vers le bac à sable.
- **Conséquence :** une opération entre dans la comptabilité d'un autre dossier, avec un message de succès : deux déclarations fausses, dans deux dossiers. C'est précisément l'usage que permet la fonction multi-dossiers.
- **Gravité :** majeur. **Confiance :** établi par exécution.

#### H-09 — Un séparateur de ligne Unicode dans un libellé rend le FEC illisible par le logiciel lui-même (G-02) (R)

- **Propriété violée :** I4, I10, classe F.
- **Scénario :** annexe A, cas H-09. Saisie web d'un loyer dont le libellé contient U+2028, fréquent dans un copier-coller de PDF ou de page web.
- **Produit :**

```
  saisie avec U+2028 : OK Opération enregistrée …
  validateur du logiciel sur son propre export — attendu conforme, produit : {'conforme': False, 'erreurs': ['L.2: 11 champs au lieu de 18.', …]}
```

- **Résultats complémentaires :** même résultat pour `\x0b` (retour à la ligne de Word), `\x0c`, `\x1c`, `\x1d`, `\x1e`, `\x85` et U+2029 : 8 sur 8 acceptés. Le rejeu refuse le fichier.
- **Cause :** `ecritures.py` l. 27 : `_CARS_INTERDITS = ("\t", "\n", "\r")`. `fec_io.lire_brut` (l. 250) découpe avec `str.splitlines()`. L'export, lui, n'écrit que des CRLF : le fichier est sans doute recevable, mais le logiciel ne peut plus ni le valider, ni le rejouer, ni le migrer.
- **Conséquence :** l'écriture est irréversible (pas de modification ; la contre-passation recopie le libellé), et rien ne le signale à la clôture (voir H-14 : le validateur n'est jamais appelé). Un FEC de cabinet portant ces caractères est refusé à la reprise avec un message trompeur.
- **Gravité :** majeur. **Confiance :** établi par exécution.

#### H-10 — Le contrôle anti-fuite saute en silence tout fichier dont le nom n'est pas en ASCII (S-01)

- **Propriété violée :** I8, I9, classes D et G.
- **Scénario :** dépôt git jetable avec empreintes fictives : `relevé.txt` (nom et SIREN), `comptabilité.db`, `Capture d’écran.png`.
- **Attendu :** bloquants, ou à défaut avertissements.
- **Produit :** `relevé.txt` et `comptabilité.db` passent avec 0 bloquant ; la capture n'a même plus l'avertissement « format opaque ». Témoins ASCII détectés. Sur une copie du dépôt : « ✓ 314 fichier(s) examiné(s) … aucune donnée personnelle », code 0, alors que la capture d'écran non suivie de la racine est dans ce cas.
- **Cause :** `verifier_depot.py`, `_fichiers_publies` (l. 197-212). `git ls-files` est appelé sans `-z` : git rend `"relev\303\251.txt"` entre guillemets. Dans `verifier` (l. 253-254), `os.path.isfile` est faux, d'où un `continue`. La contre-vérification de la coordination montre la forme citée sur le dépôt d'origine même.
- **Conséquence :** les noms d'un utilisateur francophone (« relevé », « déclaration », « comptabilité ») sont exactement ceux qui échappent au hook `pre-push`. Une fuite dans un dépôt public est irréversible.
- **Gravité :** majeur. **Confiance :** établi par exécution.

#### H-11 — Restauration : une lecture en échec fait perdre les dépôts de déclaration, avec un succès annoncé (A-02)

- **Propriété violée :** I8, I10.
- **Scénario :** sauvegarde, puis enregistrement d'un dépôt de liasse, puis restauration de la sauvegarde ; une erreur est injectée à la lecture des dépôts de la base courante.
- **Attendu :** refus, ou report du dépôt.
- **Produit :** la restauration réussit, le dépôt postérieur à la sauvegarde disparaît, aucun message (2 injections sur 29).
- **Cause :** `depots.lire_pour_report` rend `None`, et `perennite.restaurer` interprète `None` comme « la sauvegarde fait foi ». Même travers, par lecture, dans `_identite` et `_version_trop_recente` : la garde approuve faute de pouvoir lire.
- **Conséquence :** la trace d'une déclaration déposée et son instantané disparaissent en silence. Ils servaient à détecter qu'un chiffre a changé depuis le dépôt (`DEPOT_ECART`).
- **Gravité :** majeur. **Confiance :** établi par exécution, avec injection.

### Significatifs

| N° | Constat | Preuve d'exécution, cause | Correctif |
|---|---|---|---|
| **H-12** | **Intangibilité garantie par l'application seule ; la preuve d'archive peut manquer sans signal** (C-02 ; G-04, G-05, A-03, A-04) | 15 falsifications SQL d'un exercice clos. Reclassement, libellé, date, fraude cohérente avec `exercice.resultat_*` recalé, statut `clos` → `ouvert`, **stock 39 C +50 000 €, déficit inventé de 30 000 €** : liasse « conforme », 0 anomalie. Rien ne compare la base à l'archive FEC. Archive et manifeste réécrits ensemble : servie « ok ». Archive renommée au nom réglementaire : servie sans contrôle (`perennite.motif_archive_non_servable` l. 699-700). Dossier d'archives supprimé : « Aucune archive pour l'instant ». `kill -9` entre le commit de clôture et l'archivage : exercice clos sans archive, muet (7 cas). Sauvegarde falsifiée restaurée : résultat figé à 1 303,31 € contre 303,31 € dans les écritures, muet. 0 déclencheur. | Déclencheurs refusant `UPDATE`/`DELETE` sur `ecriture`, `ligne`, `suivi_39c`, `deficit_lmnp`, `cloture_fiscale` d'un exercice clos. Instantané et empreinte en base (classe A), recalculés à l'ouverture. Manifeste chaîné. Archive manquante d'un exercice clos signalée et régénérable. Empreinte des sauvegardes. |
| **H-13** | **Contrôles de saisie dans le navigateur seulement** (C-05 ; G-06, G-08) | Voir § 4. En plus : une date de début illisible fait tomber `/saisie` et `/recurrentes` en HTTP 500 pour **tous** les exercices, sans route de suppression (exécuté par la coordination). Composant sans date : clôture en `TypeError`. Date `2025-6-1` : écriture datée telle quelle, puis clôture en `ValueError`. `compte_immo=614100` : 10 000 € passés en charge par la route des composants. Loyer de 1e308 : `liasse.generer` lève `InvalidOperation`. | Grammaire unique côté serveur (classe F) ; exercice civil imposé ; `normaliser_quote_part` à la création ; SIREN contrôlé par la clé de Luhn. |
| **H-14** | **Garde-fous de conformité qui approuvent faute de vérifier** (G-09) | `liasse.generer["conforme"]` ignore les anomalies BLOQUANTES du moteur (`liasse.py` l. 870 : `all(ok for _, ok, _ in controles)`). `valider_fec.valider` n'est appelé que par `audit_cycle`, ni à l'export ni à la clôture. 8 `except` locaux dans `controles` ; 45 couples sur 104 sans signal. `audit_cycle` reste vert sans 25 de ses 36 contrôles. Aucun contrôle ne vérifie AN = soldes de clôture N−1. | Classe D. Valider chaque FEC à l'export et à la clôture. `conforme` = vérifications internes ET aucun bloquant. Contrôle `AN_EGAUX_CLOTURE`. |
| **H-15** | **FEC : écarts au texte** (C-04 ; G-07) | Sur 3 exports de 75 à 93 lignes. Nom `FEC<année>-cloture-<horodatage>.txt` et `FEC.txt` en CLI, au lieu de `<SIREN>FEC<AAAAMMJJ>` (A. 47 A-1, IX) ; `valider_nom_fichier` existe mais n'est jamais appelé. Debit/Credit **vides** au lieu de `0` (BOI-CF-IOR-60-40-20 § 210). Un résultat nul produit une OD d'affectation dont les deux lignes sont entièrement vides, déclarée conforme par le validateur interne. Numérotation dans l'ordre de saisie alors que le fichier est trié par date : 11 à 16 inversions par exercice (§ 40). « NA » en PieceRef sans la notice descriptive du § 390. | Téléchargement sous le nom réglementaire. `0,00` dans les montants. Pas d'écriture nulle. Numérotation chronologique à la clôture, ou ordre du fichier par numéro (question Q-13). |
| **H-16** | **Un FEC rejoué ne peut plus être clôturé par l'interface** (G-03) | Après une reprise multi-FEC : « Dotation aux amortissements déjà générée pour 2024 », avec ou sans « Forcer ». `generer_dotation=False` n'existe que dans `fiscal.cloturer` ; aucune route ni commande ne l'expose. Pas de résultat fiscal ni de reports reconstitués depuis les FEC. | Détecter une dotation déjà présente et la proposer comme telle. |
| **H-17** | **Les lectures prennent le verrou d'écriture** (C-13 ; A-01) | 30 fonctions de lecture sur 143 mesurées laissent une transaction d'écriture ouverte, dont `liasse.generer`, `fiscal.agregats` et `controles.controler`. Sous un écrivain concurrent : `/immobilisations` et `/reglementation` en HTTP 500 ; `/cloture` affiche 0,00 € de produits au lieu de 8 200 € avec des « CONTROLE_IMPOSSIBLE ». `/immobilisations` modifie durablement le schéma dès la première visite (2 `ALTER TABLE`). 13 `CREATE TABLE` et 8 `ALTER TABLE` sont faits hors de `migrations.py`. | Classe E : connexions de lecture `query_only`, schéma entièrement dans les paliers de migration. |
| **H-18** | **Ventilation 39 C par bien : la dotation de sortie d'un composant vendu seul n'est attribuée à aucun bien** (F-05) | Dossier aléatoire, mobilier du bien 1 vendu seul et bien 2 cédé la même année. Σ des dotations par bien : 11 384,10 € contre 12 319,58 € au global (il manque exactement les 935,48 € de la pièce `DAA-SORTIE`). **42,52 € de report 39 C perdus à tort** avec le bien 2. Cause : `fiscal._ventiler_39c_par_bien` (l. 616-642) ne relit que `plan_amortissement` et `DAA-CESSION-<bien>`. | Accesseur unique des mouvements (classe B). Invariant Σ dotations par bien = dotation globale, vérifié à chaque clôture. |
| **H-19** | **2033-A : le total net est émis sous « case 112 »** (F-10) | Sur le cerfa 15948*08, la case 112 est le total de la colonne Amortissements ; le net n'a pas de case. `liasse.py` l. 297 (`total_actif_net_112`), `liasse_pdf.py` l. 265, `pages.py` l. 1657. | Émettre 112 = total des amortissements ; libeller le net sans numéro de case. |
| **H-20** | **Encadrement et absence d'en-têtes de sécurité ; clôture sans confirmation** (C-09 ; S-05) | Aucun en-tête de sécurité (vérifié par la coordination et par le serveur réel). Une page tierce sur la boucle locale encadre `/cloture` du **dossier principal** dans Firefox 160. Sans cookie, l'application retombe sur le principal. Un POST de même origine clôture réellement l'exercice. 38 formulaires POST sur 51 sans confirmation. Non testé : un site public sous Chromium. | `after_request` posant `Content-Security-Policy: frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`, `Cache-Control: no-store`. Confirmation sur clôture, cession et restauration. |
| **H-21** | **Dépendances : la correction en cours épingle une version vulnérable ; la garantie centrale reste invérifiable** (C-07 ; S-06) | Werkzeug 3.1.9 fait échouer `test_t01…[[::1]:5000]` (exécuté). `pip-audit` signale sur la 3.1.8 PYSEC-2026-4312 / CVE-2026-102598 : `safe_join` et noms de périphériques Windows, `/static/` exposé, corrigé en 3.1.9. La correction non commitée (`werkzeug>=3.1.8,!=3.1.9`) installe 3.1.8 (vérifié par le lanceur Linux). La CI ne lance pas `pip-audit`. Le lanceur Windows ne resynchronise pas les dépendances d'une installation existante. Clone public : 157 tests sautés, dont le test en or. | Garder 3.1.9 et rendre `TRUSTED_HOSTS` robuste : `_garde_hote` filtre déjà l'hôte avant Flask. `pip-audit` en CI. Jeu en or public : les trois dossiers de l'oracle, annexe B. |
| **H-22** | **`verifier_depot.py` : 4 empreintes, 20 contournements sur 24, et il ne regarde pas ce qui est poussé** (S-04) | Empreintes fictives : nom inversé, SIREN espacé, fichier UTF-16 (lu en CP1252 sans un mot), base64, entité HTML, nom dans le nom de fichier ou dans un message de commit, fichier commité puis retiré : tous passent. Opaques et trop gros : avertissement, mais **code 0**. Avec les empreintes réelles, la base réelle renommée `docs/base.bin` passe. Ce qui tient : FEC réels et seed réel renommés détectés. | Classe G : empreintes de contenu (montants, dates, libellés) ; tout fichier non lu fait échouer ; inspection de la plage de commits poussée. |
| **H-23** | **Migration depuis 8.41.0 : la base migrée diffère d'une base neuve, et un exercice clos se réédite autrement** (A-09) | Base créée par le code 8.41.0 (schéma 6), ouverte par 8.61.0. `suivi_deficits` absente ; contrainte UNIQUE de quittance conservée. Liasse 2025 rééditée : « historique des déficits indisponible » et **ligne 5GJ de 3 281 € (montant fictif) perdue** dans l'aide 2042-C-PRO. FEC réexporté : mêmes lignes, ordre différent de l'archive. Depuis 8.50.0, tout est identique (5 versions éprouvées). | Palier de migration reconstruisant `suivi_deficits` depuis `deficit_lmnp` ; test d'égalité de schéma depuis chaque version publiée. |
| **H-24** | **Aucun état de consultation : balance, grand livre, journal** (C-06) | Inventaire calculé : 70 routes, 30 commandes CLI, aucun état. Pas d'export FEC web d'un exercice ouvert. | Balance par exercice, grand livre par compte, en lecture seule. |
| **H-25** | **Le contrôle « bilan 2033-A équilibré » est une tautologie** (Q-03) | `liasse.py`, `bilan_2033a` (l. 288-302) : `total_passif = immo_net`, puis `equilibre = abs(immo_net - total_passif) < TOL`. La case 120 est calculée par différence. Le mutant qui fausse la case 120 survit à **toute** la suite, test en or compris : avec la case 120 falsifiée, 120 + 136 ≠ 142 et la liasse reste « conforme ». Le calcul actuel est juste ; c'est le garde-fou qui ne vérifie rien (classe D). Contre-vérifié par lecture par la coordination. | Calculer le passif indépendamment de l'actif (capitaux d'ouverture + apports nets du 108000 + résultat) et contrôler 120 + 136 = 142 = 112. |
| **H-26** | **La suite protège moins qu'elle n'en a l'air** (Q-02, Q-04, Q-05) | La mutation tue 35 à 52 % des mutants des modules fiscaux, alors que leur couverture de branche dépasse 87 % (§ 7). Le survivant `fiscal#216` (`_insuffisances_par_bien` l. 534) ventile le report 39 C entre deux biens en 0 / 1 200 € au lieu de 700 / 500 €, global inchangé, sans qu'aucun test ne le voie : la suite ne vérifie que des sommes. 68 tests relisent le code source, dont 53 n'exécutent rien ; certains « garantissent » ainsi l'échec d'archivage ou l'atomicité d'une migration (`test_d203`, `test_d206`). La liste `CALAGE_SUR_DOSSIER_REEL` saute des modules entiers : levée sur une copie, 99 tests de calage sur 125 passent avec la démonstration, si bien que la CI publique en perd autant pour rien. Un test dépend de l'ordre d'exécution (`test_erreur_500_masquee_mais_journalisee`, 3 graines sur 3). | Tests de propriétés sur les clés de ventilation ; remplacer les tests de source par des exécutions ; sauter test par test, pas module par module ; jeu en or synthétique (annexe B). |

### Mineurs

| N° | Constat (origine) | Établi par |
|---|---|---|
| H-27 | Nouvelle estimation de durée répartie en parts égales par exercice civil, non sur la durée résiduelle : 1 164,76 € contre 1 177,39 € par an (−1,07 %) ; exposition théorique à l'art. 39 B (Q-04) (F-04) | exécution |
| H-28 | Deux conventions de dotation : le plan arrondit l'annuité puis proratise (Decimal), la cession proratise l'annuité exacte (float) ; 0,01 à 0,02 € sur 17 exercices de cession sur 183 (F-06, C-11) | exécution |
| H-29 | `amortissement.plan(60, 50, "2024-12-31")` rend `[]` : correctif annoncé dans la docstring, incomplet (bases inférieures au seuil d'immobilisation seulement) (F-07) | exécution |
| H-30 | `amortissement._repartir` peut rendre une part de −0,01 € (corrigé dans `fiscal._repartir`, pas dans l'homonyme) (F-08) | exécution (hypothesis) |
| H-31 | Liasse provisoire : 2033-B et aide 2042 ignorent la dotation à venir (5NA positif pour un exercice finalement déficitaire). Choix documenté ; dépôt impossible sur exercice ouvert (F-11) | exécution |
| H-32 | Après une correction de durée, la 2033-C provisoire et la simulation divergent : 2 514,76 € contre 2 088,60 € (F-12) | exécution |
| H-33 | Une règle versionnée rétroactive est acceptée sans alerte sur des exercices clos : les états ne bougent pas, mais l'historique des règles ne justifie plus ce qui a été appliqué (F-13) | exécution |
| H-34 | Seuil micro-BIC sans millésime 2026 (C-10) | exécution et source |
| H-35 | Faux positifs : `LOYER_MANQUANT` avant acquisition, `PERIODE_INCOHERENTE` sur une période annuelle et sur une opération annulée, contrôles de loyers tenus au niveau du dossier ; libellé 2033-B « Produit de cession » (C-12, F-15, G-11) | exécution |
| H-36 | Lecteur FEC : un octet UTF-8 invalide fait relire tout le fichier en CP1252 sans le dire ; UTF-16 annoncé « en-tête non conforme » ; chiffres non ASCII acceptés (G-10) | exécution |
| H-37 | RGPD des quittances : aucune route d'effacement ou de rectification du locataire ; un nom saisi en libellé part dans le FEC archivé et dans jusqu'à 30 sauvegardes. Minimisation réelle : ni date ni lieu de naissance (G-12) | exécution |
| H-38 | Schéma : 44 altérations, 38 acceptées (champs FEC NULL, déficit négatif ou en double, stock 39 C négatif…). `PRAGMA foreign_keys` à 0 sur toute connexion nue. Montants en `REAL` dans 11 tables (G-13) | exécution |
| H-39 | Échec annoncé après commit : « Saisie refusée » alors que tout est enregistré, d'où un risque de ressaisie (même classe que Q-08) (A-07) | exécution (injection) |
| H-40 | Instantané d'un dépôt figé « indisponible » ou « partiel » par une erreur transitoire, annoncé « Dépôt enregistré » (A-08) | exécution (injection) |
| H-41 | Arrêts brutaux : sauvegardes de 0 octet qui consomment le quota de rotation, fichiers `.restauration-en-cours` jamais nettoyés, manifeste annonçant une restauration qui n'a pas eu lieu (2 cas) (A-10) | exécution (`kill -9`) |
| H-42 | Version de schéma illisible traitée comme « version 0 » : migration appliquée et base marquée 11, garde « base du futur » contournée (A-11) | exécution |
| H-43 | `imports_tmp/` jamais purgé : 19 fichiers de relevés et de FEC en clair après 36 envois abandonnés ; un champ CSV de plus de 131 072 caractères donne une erreur 500 (S-07) | exécution |
| H-44 | Contrôle d'intégrité de l'installation : un module en surplus est chargé sous « ok » ; un `tests/` vide le neutralise ; la CLI ne l'appelle pas (S-08) | exécution |
| H-45 | Lanceurs : aucune borne de version de Python ; Windows sur port 5000 fixe, « [OK] » affiché avant un plantage, renvoi à un `INSTALLATION.md` absent ; `/tmp/compta-venv.err` à nom fixe (S-09) | exécution (Linux) et lecture |
| H-46 | Documentation contredite par le code : « 1 150 tests » (1 584 collectés), « 37 gabarits » (43), certificat auto-signé décrit comme défaut ; bannière « debug désactivé » alors que `/console` répond 200 sous `COMPTA_DEBUG=1` ; page 500 « vos données ne sont pas affectées » après une insertion (S-10) | exécution |
| H-47 | Fichiers parasites : `docs/gemini-code-*.md` suivi ; un fichier nommé littéralement `demo/*.db` ; `.gitignore` sans les images de la racine (S-11) | exécution |
| H-48 | Aucune authentification : tout processus local écrit sans `Origin`. Choix documenté dans le code, pas pour l'utilisateur d'une machine partagée (S-12) | exécution |
| H-49 | Divers : écriture vide à la reprise d'un bilan nul (déjà signalé en K) ; la CLI cite une commande `exporter-fec` inexistante ; sauvegardes sur le même disque (C-14) ; pas d'horodatage système de saisie (C-03) (G-14) | exécution |

---

## 7. Scores

### 7.1 Mutation (cœur)

mutmut 3.8.1 n'a pas été retenu : le paquet n'est pas installé et ses modules sont ajoutés au `sys.path`. Un mutateur AST maison a donc été utilisé. Il applique un seul mutant à la fois sur une copie : comparaisons, opérateurs arithmétiques, constantes ±1, `and`/`or`, retrait de `not`, `return None`, suppression d'un arrondi. La **suite complète** est lancée à chaque mutant. L'échantillon est tiré avec la graine 20261116 ; ecritures et export_fec sont exhaustifs.

| Module | Points de mutation | Joués (taux) | Tués | Survivants | Délais | **Score** | Survivants « arrondi » / « logiques » |
|---|---|---|---|---|---|---|---|
| `fiscal` | 346 | 80 (23 %) | 36 | 44 | 0 | **45 %** | 28 / 16 |
| `liasse` | 331 | 80 (24 %) | 33 | 47 | 0 | **41 %** | 25 / 22 |
| `amortissement` | 360 | 80 (22 %) | 42 | 38 | 0 | **52 %** | 13 / 25 |
| `cession` | 215 | 80 (37 %) | 28 | 52 | 0 | **35 %** | 21 / 31 |
| `ecritures` | 68 | 68 (100 %) | 50 | 18 | 0 | **74 %** | 6 / 12 |
| `export_fec` | 18 | 18 (100 %) | 14 | 4 | 0 | **78 %** | 2 / 2 |

Environ la moitié des survivants sont des arrondis quasi équivalents. Les survivants « logiques » les plus graves ont été confrontés à un scénario :
- **`fiscal#216`** (`_insuffisances_par_bien`, l. 534) : **chiffre faux non détecté.** Avec deux biens, le report 39 C est ventilé 0 / 1 200 € au lieu de 700 / 500 €, le global restant inchangé (H-26).
- **`liasse#94`** : la case 120 est faussée sans qu'aucun test échoue (H-25).
- **`amortissement#162`** : le plafond de l'annuité en année bissextile n'est gardé par aucun test. Le mutant porte la dotation d'un composant de 10 000 € mis en service le 01/01/2024 de 1 000 à 1 002,74 €.
- **`liasse#234` et `liasse#285`** (traces N−1 du 2033-C) et `cession._cumuls_a_solder` à plusieurs composants : non gardés. Scénarios non construits.
- **`ecritures#55`** (rejeu sur collision de numéro) : la transaction de l'appelant peut-elle être perdue ? Non construit, c'est une question.

Équivalents exclus après vérification : `ecritures#27`, `ecritures#33` et `amortissement#254`.

**Dépendance au dossier privé.** Sur les 203 mutants tués avec le dossier privé, **199 le sont aussi sur un clone public**. Le test en or n'a été le premier à tuer qu'un seul mutant.

### 7.2 Couverture par branche

Arbre complet (`coverage run --branch -m pytest`) : **88 %** (8 030 instructions, 2 500 branches, 286 partielles).

| Module du cœur | Couverture | Module | Couverture |
|---|---|---|---|
| `liasse.py` | 97 % | `depots.py` | 98 % |
| `fiscal.py` | 95 % | `echeancier.py` | 99 % |
| `amortissement.py` | 94 % | `controles.py` | 93 % |
| `export_fec.py` | 94 % | `perennite.py` | 93 % |
| `ecritures.py` | 89 % | `app.py` | 74 % |
| `cession.py` | 87 % (15 branches partielles) | `cli.py` | 68 % |
| `liasse_pdf.py` | 99 % | `immobilisations_web.py` | **64 %** |

La couverture élevée de `liasse.py` (97 %) et de `liasse_pdf.py` (99 %) n'a empêché ni H-02 ni H-05 : aucun test n'édite une liasse **antérieure** après une cession, ni ne lit l'**ordre** des colonnes du PDF. Une ligne exécutée n'est pas une ligne vérifiée.

### 7.3 Garanties invérifiables par un tiers

Clone public simulé (`git clone` sans `reference/` ni `seed_exemple.sql`) : **1 428 à 1 429 réussis, 0 échec, 155 sautés**, en 10 à 14 s. 154 de ces sauts tiennent au dossier privé.

| Famille | Nombre | Statut pour un tiers |
|---|---|---|
| Tests de calage **vraiment** dépendants du dossier réel | **26** | invérifiables : test en or (3 exercices « à l'euro », reports finaux, imputation 2023 : 5), `test_j0_j1` (7), conformité des 3 FEC réels (6), `test_j4_j5` (2), `test_reprise_liasse` (2), `test_j9_release` (4) |
| Gardes de publication (exigent les empreintes privées) | **29** | invérifiables par construction (geste local, choix assumé) |
| Tests de calage sautés **à tort** (liste `CALAGE_SUR_DOSSIER_REEL` par module) | **99** | vérifiables : ils passent sur la démonstration quand on lève le saut (14 rejets du validateur FEC, 19 robustesse web, 39 C, FIFO, péremption, prorata en jours) |

**55 garanties sont invérifiables par un tiers.** Parmi elles figurent les deux promesses centrales : l'invariant 2 d'ARCHITECTURE.md (« reproduire À L'EURO chaque montant des liasses réellement télétransmises ») et le « au centime » du README. Le jeu en or synthétique de l'annexe B les rendrait vérifiables.

Stabilité de la suite :
- 3 passes identiques, et mêmes résultats sous `pytest-xdist -n 8` (2,8 à 4,8 s) ;
- en ordre aléatoire, `test_erreur_500_masquee_mais_journalisee` échoue 3 fois sur 3 (`app.logger` global survit à `importlib.reload`) ;
- `test_lanceur::test_app_port_configurable` est instable sous charge.

Tests qui relisent le code au lieu de l'exécuter : 68, dont 53 n'exécutent rien du logiciel (H-26).

### 7.4 Autres mesures

- `bandit -r app.py cli.py modules` : 35 alertes, dont 29 B608 (SQL construit par chaîne). Triées une à une : **aucun fragment ne vient d'une entrée utilisateur**. Les autres : 2 B110, 2 B112, 1 B101, 1 B406.
- `pip-audit` : une vulnérabilité, sur Werkzeug 3.1.8 (H-21) ; aucune sur le gel résolu du paquet publié (Werkzeug 3.1.9).
- Licences : toutes compatibles AGPL-3.0-or-later ; `NOTICES-TIERS.md` couvre les dix paquets installés.
- Architecture : deux cycles d'imports (`cession`, `controles`, `echeancier`, `emprunts`, `fiscal`, `operations`, et `init_db` ↔ `perennite`) ; SQL présent dans 7 modules web ; 1 176 fragments HTML dans `pages.py` seulement.

---

## 8. Veille réglementaire

| Règle (`parametres.py`) | Logiciel 2023-2027 | En vigueur 2023 | 2024 | 2025 | 2026 | 2027 | Source primaire |
|---|---|---|---|---|---|---|---|
| `seuil_micro_bic_meuble` (cas général) | 77 700 € | 77 700 € | 77 700 € | 77 700 € (15 000 € pour les meublés de tourisme non classés, loi n° 2024-1039 du 19/11/2024, art. 7) | **83 600 €** | **83 600 €** (période 2026-2028) | CGI art. 50-0 ; BOFiP, actualité du 19/08/2026 (BOI-BAREME-000044) |
| `seuil_lmp_recettes` | 23 000 € | 23 000 € | 23 000 € | 23 000 € | 23 000 € | 23 000 € | CGI art. 155, IV-2 (non relu en version en vigueur) |
| `duree_report_deficit_lmnp` | 10 ans | 10 | 10 | 10 | 10 | 10 | CGI art. 156, I-1° ter (non relu en version en vigueur) |
| `seuil_immobilisation` | 500 € | 500 € HT | 500 € HT | 500 € HT | 500 € HT | 500 € HT (aucune révision trouvée) | BOI-BIC-CHG-20-30-10 (version du 01/03/2017 ; version en vigueur non relue, Q-08) |
| `retraitement_alur_auto` | 1 | Règle de traitement, pas une valeur légale | idem | idem | idem | idem | BOI-BIC-CHG-40-20 (paragraphe non relu, Q-07) |

**Hors règles versionnées :**
- **Plus-value de cession** (CGI art. 150 VB, III, loi n° 2025-127 du 14/02/2025, art. 84, cessions à compter du 15/02/2025) : les amortissements admis en déduction sont réintégrés dans la plus-value des particuliers. Le logiciel la **rappelle** sans en calculer l'assiette (Q-05).
- **PLF 2027** : un article plafonnant les amortissements LMNP aurait été supprimé en séance en novembre 2026. Ce n'est pas établi : à suivre lors de la veille 2027.
- **Fait générateur (I7)** : vérifié. Le dossier de 13 exercices est identique sous l'horloge réelle et sous une horloge forcée au 01/03/2040. Les règles ajoutées au millésime 2027, puis rétroactives au 01/01/2015, ne modifient aucun exercice clos.

**Formulaires, sur pièce :**
- **2033-SD 2026 (cerfa 15948*08)** :
  - 2033-A : 028, 030, 110, 120, 136, 142, 180 conformes ; **112 non conforme** (H-19) ; 044/048 non émis.
  - 2033-B : 218 à 370 conformes ; 312/314 non émis.
  - 2033-C : cadres I et II conformes ; cadre III (plus et moins-values) non émis, y compris pour un composant vendu seul dont la plus-value reste au BIC (Q-06).
- **2042-C-PRO (11222*28, revenus 2025)** : 5NA « revenus imposables », 5NY « déficits » ; 5GA = N−10 … 5GJ = N−1 : appariement conforme. Non émises : 5CF, 5NM, 5EY, 5CD.

**FEC (art. A. 47 A-1 du LPF ; BOI-CF-IOR-60-40-20) :** encodage, séparateur, CRLF, 18 champs, dates, champs texte non vides et numérotation continue sont conformes. Les écarts sont en H-15. Ce que **le texte impose** et ce que **l'usage tolère** sont distingués dans H-15 et au § 4 (C-03, C-04).

---

## 9. Ce qui a été vérifié et tient

- **Cœur fiscal :**
  - Oracle indépendant : 28 exercices sur 28 au centime, environ 60 grandeurs chacun.
  - 25 dossiers aléatoires : 165 exercices sur 183 sans écart, le reste relevant de H-18 et H-28.
- **Propriétés (hypothesis, 1 500 exemples par propriété) :**
  - Σ dotations = base pour toute base ≥ 500 € (40 000 tirages) ; VNC jamais négative ;
  - conservation du stock 39 C sur 10 à 50 exercices ; déficits créé = imputé + périmé + stock ; imputation par ancienneté ; aucune imputation au-delà de dix ans ;
  - Σ stock 39 C par bien = global sur 211 exercices ;
  - `fiscal._repartir` exact et sans part négative.
- **Cases 2042 au millésime, I6 :** déficit 2014 imputable jusqu'en 2024 (5GA) ; 712,64 € périmés en 2025 ; imputation 2025 sur six millésimes par ancienneté.
- **Duplication de calcul :** `simuler` = `cloturer` = liasse close = `depots`, résultat fiscal identique sur 28 exercices sur 28.
- **Partie double (I1) :**
  - fuzz de 3 000 écritures, 0 déséquilibre au centime ;
  - NaN, inf, négatifs, arrondis de 0,005, écriture à une ligne, compte ou journal inconnu : refusés ;
  - 240 saisies concurrentes : numérotation contiguë, sans doublon.
- **À-nouveaux (I3, chemin nominal) :** 8 jonctions, écart 0 compte par compte.
- **FEC (I4) :**
  - 12 exports sur 12 identiques à l'octet après rejeu (cession, emprunt ventilé, Unicode, CJK, emoji, 0,01 € et 1 234 567,89 €, contre-passations) ;
  - 54 fichiers hostiles et 1 500 fichiers hypothesis × 5 lecteurs : aucune reprise partielle, aucune ligne perdue en silence ;
  - 200 000 lignes : validation en 1,0 s, rejeu en 2,9 s.
- **Métamorphique intra-exercice :** 75 tirages (permutation, scission, saisie puis annulation), 43 grandeurs de liasse et 15 soldes identiques.
- **Clôture = gel (I2), pour les événements comptables ordinaires :**
  - saisie en N+1, emprunt, clôture bénéficiaire ou déficitaire de N+1, dépôt, sauvegarde puis restauration, règle future ou rétroactive : 0 écart ;
  - verrous : saisie, annulation, suppression de composant et cession refusées sur exercice clos, avec un message utile.
- **Atomicité (I5) :**
  - 5 352 injections sur 29 opérations, aucun état comptable partiel ;
  - 1 119 `kill -9` : base toujours « avant » ou « après », `integrity_check` toujours ok ;
  - les correctifs Q-03, Q-05, Q-06, Q-07, Q-09, Q-11, W-01 et U-04/U-05 (échéancier) tiennent à l'exécution.
- **Concurrence :** double clic tenu 24 fois sur 24 pour clôture, échéances, récurrentes, cession, vente de composant, annulation, suppression, ouverture d'exercice, dépôt, restauration et quittance.
- **Pérennité (I10) :**
  - sauvegarde puis restauration : FEC, liasse, page et PDF des trois exercices identiques à l'octet ;
  - bases créées par 8.50 à 8.59 : données, FEC et liasses identiques après migration ;
  - schéma futur refusé en 409 sans modification ;
  - 227 tests sous `-W error::DeprecationWarning` en Python 3.15 ; aucun adaptateur sqlite3 déprécié.
- **Web :**
  - XSS stocké et réfléchi : 0 occurrence brute sur 28 rendus ;
  - CSRF : 8 variantes refusées en 403, dont `Origin: null` ;
  - hôte forgé : 9 cas refusés ;
  - traversée de chemin sans effet ; aucune clé secrète ni session à voler ; écoute sur 127.0.0.1 seulement ;
  - **aucune requête sortante** au démarrage et sur les 19 pages (crochet d'audit Python), aucune ressource externe.
- **Distribution :**
  - SHA256SUMS conforme pour 6 paquets sur 6 ;
  - paquet publié démarré à vide : 19 pages, PDF, bac à sable et audit de cycle fonctionnels ;
  - paquet reconstruit identique au publié à deux fichiers près, ceux de la correction non commitée.
- **Historique git :** 94 commits et 880 objets, 0 occurrence des quatre empreintes d'identité. Aucune base, aucun FEC ni aucun seed réel, aucune clé jamais commités. Auteurs en adresse noreply.

---

## 10. Contre-audit

**Méthode.** Chaque constat majeur rapporté par un sous-agent a été **reproduit à nouveau par la coordination**, sur une copie **sans aucune donnée privée**, par le script autonome de l'annexe A, écrit sans reprendre le code des sous-agents. Huit sur huit se reproduisent avec les mêmes chiffres. H-10 a été contre-vérifié sur le dépôt d'origine (forme citée de `git ls-files`). H-11 n'a pas été reproduit par la coordination : il exige une injection, voir le script du sous-agent.

Pour chaque constat majeur, on a cherché le test, la garde ou le choix documenté qui le neutraliserait :

| Constat | Tentative de réfutation | Verdict |
|---|---|---|
| H-02 | Le commit `bb67f1e` annonce « Le 2033-C d'un exercice clos ne dépend plus de l'état actuel du composant ». Lu : il traite la durée et l'état amortissable, pas `date_sortie`. Aucun test ne relit une 2033-C antérieure après une cession. | Maintenu |
| H-03, H-04 | Aucun test n'ouvre N+1 après une cession, ni ne somme les dotations d'une vie après une reprise d'excédent. Le « résultat non affecté » du message est faux pour les exercices suivants. | Maintenus |
| H-05 | Aucun test ne lit l'ordre des colonnes du PDF ; la page HTML est juste. | Maintenu |
| H-06 | Recherche d'un remède dans les routes, la CLI, LISEZ-MOI et les passes K et M : aucun. | Maintenu |
| H-07 | Q-08 traitait la relance après un échec annoncé, pas la course. | Maintenu |
| H-08 | Aucun champ `dossier` dans les formulaires ; aucun test multi-onglets. | Maintenu |
| H-09 | Le fichier exporté est découpé en CRLF : il est probablement recevable par l'administration, mais **le logiciel** ne le relit plus. Le constat porte sur I4 et I10, pas sur la recevabilité. | Maintenu, cause précisée |
| H-10, H-22 | Le seul choix assumé sur `verifier_depot` est son refus de conclure en CI ; il ne couvre pas ces cas. | Maintenus |

**Retirés ou requalifiés :**
- **Retiré.** HTTP 500 « database is locked » sur `/immobilisations` lors d'un premier essai de saisie : provoqué par la connexion de test laissée ouverte par le sous-agent après `controles.controler`, une fonction de lecture qui écrit. Le phénomène réel est requalifié dans H-17.
- **Retiré.** Première série de falsifications où le réexport semblait égal à l'archive : le sélecteur SQL du script ne trouvait aucune écriture. Les conclusions viennent de la seconde exécution.
- **Retiré.** `VENTILATION_ABSENTE` sur un bien créé avant son année d'acquisition : artefact du pilote de l'oracle.
- **Retiré.** Clôture annoncée en échec après un archivage en échec (10 injections) : le message dit correctement que l'exercice EST clos.
- **Retiré.** « Origine absente acceptée » comme faille CSRF : un navigateur envoie toujours `Origin`, ou `null`, sur un POST inter-site. `Host` absent : inexploitable par un navigateur.
- **Retiré.** Les deux échecs de la suite sur la copie (`verifier_depot` sans `.git`) : artefacts de la méthode.
- **Requalifiés :**
  - C-03 (conforme au § 250) et C-11 (effet nul sur les agrégats), à la baisse ;
  - C-09 et C-13, à la hausse ;
  - G-03 de majeur à significatif (H-16), la restitution par sauvegarde restant possible ;
  - A-09 de majeur à significatif (H-23), le défaut n'étant pas silencieux et ne touchant que les dossiers d'avant 8.50 ;
  - la fiche « bien » de C-05, sans effet aval, en mineur.
- **Non élucidé.** Un cas d'injection sur la génération des charges récurrentes aboutit à une génération complète, mais avec un état différent de la référence (1 cas sur 318). Il n'est **pas** retenu comme constat ; il est à reprendre.

---

## 11. Questions pour un expert-comptable

**Plafond 39 C et cession**
- **Q-01.** L'exclusion des honoraires comptables (622610) et de la CFE (635110) des « charges afférentes au bien » du plafond 39 C est-elle fondée ? Elle transforme ces charges en déficit décennal au lieu d'un report illimité.
- **Q-02.** Le stock 39 C d'un bien cédé est-il définitivement perdu en LMNP ? La répartition du report entre biens au prorata de l'insuffisance est-elle la bonne clé ?

**Durées d'amortissement**
- **Q-03.** Correction d'une durée erronée sur un bien déjà amorti : reprise par le résultat, par les capitaux propres, ou étalement ? Quel sort fiscal pour l'excédent déjà déduit ? (H-04)
- **Q-04.** Une nouvelle estimation répartie en parts égales par exercice civil expose-t-elle à l'art. 39 B ? (H-27)

**Plus-values et cessions**
- **Q-05.** Amortissements « admis en déduction » à réintégrer (art. 150 VB, III) : faut-il exclure le stock 39 C non déduit et le mobilier ? Le logiciel doit-il en restituer le montant au notaire ?
- **Q-06.** Composant vendu seul après plus de deux ans : la fraction à long terme sort-elle du résultat, et figure-t-elle au cadre III de la 2033-C ?

**Charges et produits**
- **Q-07.** Fonds de travaux ALUR : la réintégration doit-elle majorer le plafond 39 C ? La déduction ultérieure des travaux financés est-elle prévue ?
- **Q-08.** La tolérance de 500 € HT s'applique-t-elle au mobilier d'équipement initial d'un logement meublé ?
- **Q-09.** Une indemnité d'assurance (758) compte-t-elle dans les « loyers acquis » du plafond 39 C ?

**Statut et régimes particuliers**
- **Q-10.** Seuil LMP : prorata l'année de début d'activité, et raisonnement au niveau du foyer (le logiciel ne voit qu'un dossier) ?
- **Q-11.** Censi-Bouvard (art. 39 G), non géré : faut-il un avertissement ?

**Intangibilité et FEC**
- **Q-12.** Un LMNP au réel tenant sa comptabilité avec un outil sans verrou technique encourt-il un rejet de comptabilité pour défaut d'intangibilité (BOI-BIC-DECLA-30-10-20-40), ou l'archive FEC horodatée suffit-elle en pratique ?
- **Q-13.** Sans brouillard, faut-il numéroter dans l'ordre chronologique (renumérotation à la clôture), ou garder l'ordre de saisie avec une `ValidDate` au jour de saisie ? (BOI-CF-IOR-60-40-20 § 40 et § 250)
- **Q-14.** Test Compta Demat accepte-t-il un Debit/Credit vide, une écriture à deux lignes nulles, U+2028 ou `\x0c` dans un libellé ? Et « NA » en PieceRef sans notice descriptive (§ 180, § 390) ?

**Conservation et données personnelles**
- **Q-15.** Durée et fondement de conservation du nom du locataire dans les écritures et le FEC : faut-il l'en exclure ?
- **Q-16.** Une liasse rééditée sous un moteur plus récent, qui affiche « historique indisponible » à la place d'une ligne 5GJ, est-elle acceptable comme document de conservation ? Ou le PDF d'origine doit-il rester la seule pièce probante ? (H-23)

---

## 12. Plan d'action

Chaque action est figée par un test de `tests/test_audit_holistique.py`, nommé d'après le constat. Les priorités tiennent compte du coût d'un retard : ce qui est publié ne se retire pas, et ce qui fausse une déclaration se reproduit chaque année.

| Priorité | Action | Constats | Test de non-régression |
|---|---|---|---|
| **0 — immédiat** | Régénérer la démonstration depuis un dossier construit ; remplacer les cibles de calage réelles ; retirer `docs/gemini-code-*.md` ; décider d'une réécriture d'historique en connaissance des forks | H-01, H-47 | `test_h01_demo_non_reversible` (local, avec dossier privé), `test_h01_aucun_montant_reel_publie` |
| 0 | `git ls-files -z` ; tout chemin listé mais introuvable, et tout fichier non lu, fait échouer ; inspecter les commits poussés | H-10, H-22 | `test_h10_verifier_depot_nom_accentue`, `test_h22_fichier_non_lu_bloque`, `test_h22_pre_push_inspecte_les_commits` |
| 0 | Ne pas commiter l'épinglage de Werkzeug 3.1.8 : garder 3.1.9, adapter `TRUSTED_HOSTS`, ajouter `pip-audit` en CI | H-21 | `test_h21_hotes_locaux_sous_toute_version`, `test_h21_dependances_sans_cve` |
| **1** | Corriger l'ordre des colonnes de la 2033-C dans le PDF | H-05 | `test_h05_pdf_2033c_ordre_des_colonnes` |
| 1 | Borner `immobilisations_2033c` à l'exercice édité (sortie, entrée) ; puis **instantané de clôture** et réédition depuis l'instantané (classe A) | H-02, H-23 | `test_h02_2033c_close_inchangee_apres_cession`, `…_apres_vente_composant`, `…_apres_composant_antidate`, `test_h02_clos_gele_pour_tout_evenement` (le banc métamorphique) |
| 1 | Accesseur unique `composants_detenus(au=…)` ; `amortissements_anterieurs_manquants` et `AMORT_CUMUL_FIN` l'utilisent (classe B) | H-03, H-18 | `test_h03_cession_puis_exercice_suivant_sans_amort_anterieurs`, `test_h18_dotations_par_bien_egalent_le_global` |
| 1 | Remède simulé avant d'être proposé ; jamais de reprise d'un excédent déduit par 108000 (classe C) | H-03, H-04 | `test_h04_correction_duree_puis_reprise_ne_deduit_pas_deux_fois` |
| 1 | Jeton d'import consommé sous verrou ; identité du dossier dans chaque formulaire (classe E) | H-07, H-08 | `test_h07_import_double_validation_meme_jeton`, `test_h08_formulaire_d_un_autre_dossier_refuse` |
| 1 | Grammaire unique des champs côté serveur ; lecteur FEC sur CRLF/LF (classe F) | H-09, H-13 | `test_h09_libelle_separateurs_unicode`, `test_h13_dates_canoniques_et_fiches_validees`, `test_h13_exercice_illisible_sans_500` |
| 1 | Construire les à-nouveaux après coup (route « Reprendre le bilan ») | H-06 | `test_h06_an_apres_cloture_tardive` |
| 1 | Restauration : une lecture en échec refuse (classe D) | H-11 | `test_h11_restauration_lecture_depots_en_echec_refuse` |
| **2** | Verdicts à trois états ; `conforme` intègre les bloquants ; validation du FEC à l'export et à la clôture ; contrôle AN = clôture N−1 ; équilibre 2033-A calculé des deux côtés | H-14, H-25, H-42, H-44 | `test_h14_liasse_non_conforme_si_bloquant`, `test_h14_fec_valide_a_la_cloture`, `test_h14_garde_fou_qui_ne_peut_pas_lire_le_dit`, `test_h25_bilan_2033a_passif_se_somme_et_concorde_aux_comptes` |
| 2 | Déclencheurs d'intangibilité ; empreinte de l'instantané ; manifeste chaîné ; archive manquante signalée ; empreinte des sauvegardes | H-12 | `test_h12_update_exercice_clos_refuse_par_la_base`, `test_h12_exercice_clos_sans_archive_signale`, `test_h12_manifeste_chaine` |
| 2 | FEC : nom réglementaire, `0,00`, pas d'écriture nulle, numérotation chronologique (après Q-13), SIREN contrôlé ; passage par Test Compta Demat | H-15, H-13 | `test_h15_nom_reglementaire`, `test_h15_montant_nul_numerique`, `test_h15_ordre_numero_date` |
| 2 | En-têtes de sécurité ; confirmation sur clôture, cession, restauration | H-20 | `test_h20_entetes_securite_sur_toutes_les_reponses` |
| 2 | Lectures en `query_only` ; tout le schéma dans `migrations.py` | H-17 | `test_h17_lecture_sans_verrou`, `test_h17_base_neuve_a_le_schema_final` |
| 2 | Clôture d'un dossier rejoué ; migration depuis 8.41 reconstruisant `suivi_deficits` | H-16, H-23 | `test_h16_cloture_apres_rejeu_natif`, `test_h23_schema_migre_egal_base_neuve_depuis_chaque_version` |
| 2 | Case 112 du 2033-A | H-19 | `test_h19_2033a_case_112_total_amortissements` |
| **3** | Balance et grand livre en lecture ; jeu en or public (dossiers A, B, C de l'oracle) ; sauts de calage test par test ; tests de source remplacés par des exécutions ; propriétés sur les clés de ventilation | H-24, H-21, H-26 | `test_h24_balance_egale_soldes`, `test_h21_oracle_dossiers_synthetiques`, `test_h26_sauts_de_calage_par_test`, `test_h26_ventilation_39c_tient_compte_des_charges_du_bien` |
| **4** | Mineurs H-27 à H-49 | — | un test `test_h<NN>_…` par constat, chacun nommé dans les rapports de domaine |

---

## Annexe A — Script de reproduction des constats majeurs

À lancer depuis `compta_lmnp/` d'une **copie** du dépôt, avec les dépendances de `requirements-dev.txt` : `python repro_majeurs.py [H-02 … H-09]`. Chaque cas porte le numéro du constat qu'il reproduit. Chaque cas crée sa base fictive dans un répertoire temporaire. Sortie obtenue par la coordination le 17/11/2026 : voir les blocs de chaque constat.

```python
"""Audit holistique Compta LMNP 8.61.0 — reproduction des constats majeurs.

Autonome : à lancer depuis `compta_lmnp/` d'une COPIE du dépôt, avec les
dépendances de requirements-dev.txt :

    python repro_majeurs.py            # tous les cas
    python repro_majeurs.py H-02 H-07  # une sélection

Chaque cas crée une base blanche à identité FICTIVE dans un répertoire
temporaire et imprime « attendu » contre « produit ». Aucune donnée réelle
n'est lue.
"""
import importlib
import io
import os
import shutil
import sqlite3
import sys
import tempfile
import threading

ICI = os.getcwd()
sys.path[:0] = [ICI, os.path.join(ICI, "modules")]

import cession  # noqa: E402
import controles  # noqa: E402
import fiscal  # noqa: E402
import init_db  # noqa: E402
import liasse  # noqa: E402
import operations  # noqa: E402
import reprise  # noqa: E402

RACINE = tempfile.mkdtemp(prefix="audit_holistique_")


def base(nom, annee):
    d = os.path.join(RACINE, nom)
    os.makedirs(d)
    db = os.path.join(d, "compta.db")
    conn = init_db.init(db, "blanc", annee_cible=annee)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("INSERT INTO exploitant(nom,siren,adresse) VALUES "
                 "('AUDIT FICTIF','000000000','1 rue Fictive')")
    conn.commit()
    return conn, db, d


def bien(conn, libelle, acquisition, prix):
    bid = conn.execute(
        "INSERT INTO bien(exploitant_id,libelle,date_acquisition,prix_total,"
        "quote_part_terrain) VALUES (1,?,?,?,0.1)",
        (libelle, acquisition, prix)).lastrowid
    conn.commit()
    return bid


def composant(conn, bien_id, lib, vb, duree, dms, immo, amort, exercice):
    cid = conn.execute(
        "INSERT INTO composant(bien_id,libelle,valeur_brute,duree_annees,"
        "date_mise_service,compte_immo,compte_amort,amortissable) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (bien_id, lib, vb, duree, dms, immo, amort,
         1 if duree else 0)).lastrowid
    operations.saisir_acquisition(conn, compte_immo=immo, montant=vb,
                                  date_operation=dms, libelle=lib,
                                  exercice=exercice)
    conn.commit()
    return cid


def loyers(conn, bien_id, annee, montant):
    for m in range(1, 13):
        operations.saisir(conn, type="loyer", montant=montant,
                          date_operation=f"{annee}-{m:02d}-05",
                          periode=f"{annee}-{m:02d}", bien_id=bien_id,
                          exercice=annee)


def client(db, d):
    os.environ["COMPTA_DB"] = db
    os.environ["COMPTA_DB_BAC_A_SABLE"] = os.path.join(d, "bac.db")
    import app as app_mod
    importlib.reload(app_mod)
    app_mod.HERE = d
    return app_mod, app_mod.app.test_client()


def message(r):
    from urllib.parse import unquote_plus
    loc = unquote_plus(r.headers.get("Location", ""))
    for cle in ("ok=", "err=", "warn="):
        if cle in loc:
            return cle[:-1].upper() + " " + loc.split(cle, 1)[1][:150]
    return f"HTTP {r.status_code}"


def dossier_deux_biens(nom):
    """Deux logements acquis le 01/01/2023, 2023 et 2024 clos, 2025 ouvert."""
    conn, db, d = base(nom, 2023)
    b1 = bien(conn, "Logement fictif 1", "2023-01-01", 112000)
    b2 = bien(conn, "Logement fictif 2", "2023-01-01", 60000)
    ids = {
        "terrain1": composant(conn, b1, "Terrain 1", 12000, None,
                              "2023-01-01", "211550", None, 2023),
        "bati1": composant(conn, b1, "Bati 1", 100000, 40, "2023-01-01",
                           "213150", "281315", 2023),
        "agen2": composant(conn, b2, "Agencements 2", 50000, 20,
                           "2023-01-01", "218100", "281810", 2023),
        "mob2": composant(conn, b2, "Mobilier 2", 10000, 10, "2023-01-01",
                          "218400", "281840", 2023),
    }
    for an in (2023, 2024):
        if an > 2023:
            reprise.ouvrir_exercice(conn, an)
        loyers(conn, b1, an, 900)
        loyers(conn, b2, an, 900)
        fiscal.cloturer(conn, an)
    reprise.ouvrir_exercice(conn, 2025)
    return conn, db, d, ids


# ── H-02 : la 2033-C d'un exercice clos est réécrite par une cession ──────

def h01():
    for geste in ("bien entier", "composant seul"):
        conn, db, d, ids = dossier_deux_biens("h01_" + geste[:4])
        avant = liasse.immobilisations_2033c(conn, 2024)["totaux"]
        if geste == "bien entier":
            cession.ceder_bien(conn, 1, "2025-06-30", 130000)
        else:
            cession.ceder_composant(conn, ids["mob2"], "2025-06-30", 6000)
        apres = liasse.immobilisations_2033c(conn, 2024)["totaux"]
        print(f"  {geste} vendu en 2025 — 2033-C de 2024 (exercice CLOS)")
        for k in ("brut_fin", "diminutions", "amort_fin"):
            print(f"    {k:12} attendu {avant[k]:>12,.2f}   produit "
                  f"{apres[k]:>12,.2f}")
        print("    liasse 2024 « conforme » :",
              liasse.generer(conn, 2024)["conforme"])


# ── H-03 : après cession, faux AMORT_ANTERIEURS et remède qui fausse 2033-A ─

def h02():
    conn, db, d, ids = dossier_deux_biens("h02")
    # La cession a lieu le 31/12/2024 : on rouvre le scénario sur 2024.
    conn.close()
    conn, db, d = base("h02b", 2023)
    b1 = bien(conn, "Logement fictif 1", "2023-01-01", 112000)
    composant(conn, b1, "Bati 1", 100000, 40, "2023-01-01", "213150",
              "281315", 2023)
    b2 = bien(conn, "Logement fictif 2", "2023-01-01", 60000)
    composant(conn, b2, "Agencements 2", 50000, 20, "2023-01-01", "218100",
              "281810", 2023)
    for an in (2023, 2024):
        if an > 2023:
            reprise.ouvrir_exercice(conn, an)
        loyers(conn, b1, an, 900)
        loyers(conn, b2, an, 900)
        if an == 2024:
            cession.ceder_bien(conn, b1, "2024-12-31", 130000)
        fiscal.cloturer(conn, an)
    reprise.ouvrir_exercice(conn, 2025)
    loyers(conn, b2, 2025, 900)
    bl = [a for a in controles.controler(conn, 2025)
          if a.niveau == "BLOQUANT"]
    print("  attendu : aucun bloquant en 2025 ; produit :",
          [(a.code, a.message[:90]) for a in bl])
    r = operations.reprendre_amortissements_anterieurs(conn, 2025)
    print("  clic « Reprendre les amortissements antérieurs » :", r)
    fiscal.cloturer(conn, 2025)
    L = liasse.generer(conn, 2025)
    print("  2033-A case 030 (amortissements) :",
          L["f2033a"]["amortissements_030"], "— 2033-C amort. fin :",
          L["f2033c"]["totaux"]["amort_fin"], "— conforme :", L["conforme"])


# ── H-04 : durée corrigée à la hausse + clic = double déduction ───────────

def h03():
    for clic in (False, True):
        conn, db, d = base(f"h03_{clic}", 2020)
        b = bien(conn, "Logement fictif", "2020-01-01", 12000)
        cid = composant(conn, b, "Agencements", 12000, 10, "2020-01-01",
                        "218100", "281810", 2020)
        total = 0.0
        for an in range(2020, 2042):
            if an > 2020:
                reprise.ouvrir_exercice(conn, an)
            operations.saisir(conn, type="loyer", montant=9000,
                              date_operation=f"{an}-06-05",
                              periode=f"{an}-06", bien_id=b, exercice=an)
            if an == 2023:
                # Geste de la route /immobilisations/composant/<id>/duree
                # (motif « correction d'erreur »).
                conn.execute("UPDATE composant SET duree_annees=20 "
                             "WHERE id=?", (cid,))
                conn.commit()
                if clic:
                    operations.reprendre_amortissements_anterieurs(conn, an)
            try:
                r = fiscal.cloturer(conn, an)
            except ValueError:
                conn.rollback()
                r = fiscal.cloturer(conn, an, forcer=True)
            total += r["agregats"]["dotation"]
        print(f"  clic « Reprendre » = {clic!s:5} : total déduit 2020-2041 = "
              f"{total:,.2f} € pour une valeur brute de 12 000,00 €")


# ── H-05 : PDF de la liasse, en-têtes 2033-C décalés des données ──────────

def h04():
    import liasse_pdf
    conn, db, d, ids = dossier_deux_biens("h04")
    tables = []
    original = liasse_pdf._table

    def espion(lignes, *a, **k):
        tables.append(lignes)
        return original(lignes, *a, **k)
    liasse_pdf._table = espion
    try:
        liasse_pdf.generer_pdf(liasse.generer(conn, 2024), io.BytesIO())
    finally:
        liasse_pdf._table = original
    t = next(x for x in tables if x and len(x[0]) == 9 and x[0][3] == "Brut fin")
    c = liasse.immobilisations_2033c(conn, 2024)["totaux"]
    print("  en-tête PDF :", t[0][3], "/", t[0][4])
    print("  valeurs imprimées dessous (ligne Totaux) :", t[-1][3], "/",
          t[-1][4])
    print(f"  attendu : Brut fin = {c['brut_fin']:,.2f} / Diminutions = "
          f"{c['diminutions']:,.2f}")


# ── H-06 : exercice N+1 ouvert avant la clôture de N : à-nouveaux perdus ──

def h05():
    conn, db, d = base("h05", 2025)
    b = bien(conn, "Studio fictif", "2025-01-01", 100000)
    composant(conn, b, "Bâtiment", 100000, 40, "2025-01-01", "213150",
              "281315", 2025)
    loyers(conn, b, 2025, 800)
    conn.close()
    app_mod, c = client(db, d)
    p = lambda u, **k: message(c.post(u, data=k))  # noqa: E731
    print("  ouvrir 2026 (2025 encore ouvert) :",
          p("/exercice/ouvrir", annee="2026")[:70])
    print("  saisir un loyer 2026             :",
          p("/saisir", type="loyer", montant="800",
            date_operation="2026-01-05", annee="2026", bien_id="1",
            periode="2026-01")[:70])
    print("  clôturer 2025                    :",
          p("/cloturer", annee="2025")[:70])
    k = sqlite3.connect(db)
    n = k.execute("SELECT COUNT(*) FROM ecriture WHERE exercice_annee=2026 "
                  "AND journal_code='AN'").fetchone()[0]
    print("  à-nouveaux en 2026 — attendu > 0, produit :", n)
    print("  rouvrir 2026 avec reprise        :",
          p("/exercice/ouvrir", annee="2026", reprise="1")[:70])
    print("  clôturer 2026                    :",
          p("/cloturer", annee="2026")[:70])
    print("  clôturer 2026 en forçant         :",
          p("/cloturer", annee="2026", forcer="1")[:70])
    k.row_factory = sqlite3.Row
    a = liasse.generer(k, 2026)["f2033a"]
    print("  2033-A 2026 brut 028 — attendu 100 000, produit :",
          a["immo_corporelles_brut_028"])


# ── H-09 : séparateur de ligne Unicode dans un libellé : FEC illisible ────

def h06():
    import export_fec
    import valider_fec
    conn, db, d = base("h06", 2025)
    bien(conn, "Studio fictif", "2025-01-01", 100000)
    conn.close()
    app_mod, c = client(db, d)
    r = c.post("/saisir", data={
        "type": "loyer", "montant": "800", "date_operation": "2025-01-05",
        "annee": "2025", "bien_id": "1", "periode": "2025-01",
        "libelle": "Loyer janvier copié depuis un PDF"})
    print("  saisie avec U+2028 :", message(r)[:60])
    k = sqlite3.connect(db)
    chemin = os.path.join(d, "FEC.txt")
    export_fec.exporter(k, 2025, chemin)
    v = valider_fec.valider(chemin, comme_dict=True)
    print("  validateur du logiciel sur son propre export — attendu conforme,"
          " produit :", {x: v[x] for x in v if x in ("conforme", "erreurs")})


# ── H-07 : double validation d'un import bancaire ─────────────────────────

def h07():
    conn, db, d = base("h07", 2026)
    bien(conn, "Studio fictif", "2026-01-01", 100000)
    conn.close()
    app_mod, c = client(db, d)
    csv = ("Date;Libellé;Montant\n05/03/2026;VIR LOYER MARS;820,00\n"
           "06/03/2026;PRLV ASSURANCE HABITATION;-45,10\n").encode("utf-8")
    r = c.post("/import/proposer", data={
        "annee": "2026", "releve": (io.BytesIO(csv), "r.csv")},
        content_type="multipart/form-data")
    import re
    jeton = re.search(r'name="jeton" value="([0-9a-f]{32})"',
                      r.get_data(as_text=True)).group(1)
    lignes = re.findall(r'name="ligne" value="(\d+)"',
                        r.get_data(as_text=True))
    depart = threading.Barrier(2)

    def valider():
        cl = app_mod.app.test_client()
        depart.wait()
        cl.post("/import/valider", data={"jeton": jeton, "ligne": lignes})
    fils = [threading.Thread(target=valider) for _ in range(2)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    k = sqlite3.connect(db)
    n = k.execute("SELECT COUNT(*) FROM operation WHERE source LIKE "
                  "'import%'").fetchone()[0]
    print(f"  deux validations simultanées du même relevé ({len(lignes)} "
          f"lignes) — attendu {len(lignes)} opérations, produit {n}")


# ── H-08 : deux onglets, deux dossiers : écriture dans le mauvais dossier ─

def h08():
    conn, db, d = base("h08", 2026)
    bien(conn, "Studio fictif", "2026-01-01", 100000)
    conn.close()
    app_mod, c = client(db, d)
    import dossiers
    c.post("/dossiers/creer", data={"nom": "Second fictif"})
    db2 = dossiers.chemin_db(d, "second-fictif")
    c.post("/immobilisations/exploitant",
           data={"nom": "AUTRE FICTIF", "siren": "000000001"})
    c.post("/immobilisations/bien", data={
        "libelle": "Autre bien fictif", "date_acquisition": "2026-01-01",
        "prix_total": "50000"})
    c.post("/dossiers/ouvrir", data={"slug": "principal"})
    c.get("/saisie?annee=2026")          # onglet A : formulaire du principal
    c.post("/dossiers/ouvrir", data={"slug": "second-fictif"})  # onglet B

    def n(p):
        k = sqlite3.connect(p)
        x = k.execute("SELECT COUNT(*) FROM operation").fetchone()[0]
        k.close()
        return x
    avant = (n(db), n(db2))
    r = c.post("/saisir", data={
        "annee": 2026, "type": "loyer", "montant": "820",
        "date_operation": "2026-11-05", "periode": "2026-11",
        "bien_id": "1"})
    print("  onglet A soumet un loyer de 820 € :", message(r)[:70])
    print("  opérations (principal, second) avant", avant, "après",
          (n(db), n(db2)), "— attendu : +1 dans le principal")


CAS = {"H-02": h01, "H-03": h02, "H-04": h03, "H-05": h04, "H-06": h05,
       "H-07": h07, "H-08": h08, "H-09": h06}

if __name__ == "__main__":
    choix = sys.argv[1:] or list(CAS)
    for nom in choix:
        print(f"\n== {nom}")
        try:
            CAS[nom]()
        except Exception as exc:              # noqa: BLE001
            import traceback
            print("  ÉCHEC DU SCRIPT :", type(exc).__name__, exc)
            traceback.print_exc(limit=3)
    shutil.rmtree(RACINE, ignore_errors=True)
```

H-10 se reproduit en trois commandes, dans un dépôt git jetable :

```bash
git init t && cd t && printf 'AUDIT FICTIF 000000000\n' > relevé.txt && git add . && git commit -qm t
git ls-files                 # → "relev\303\251.txt"  (guillemets : os.path.isfile est faux)
git ls-files -z | tr '\0' '\n'   # → relevé.txt
```

H-01, H-11 et les constats significatifs se reproduisent avec les scripts des rapports de domaine. Les scripts H-01 lisent le dossier privé et n'impriment que des comptes ; ils ne sont pas reproduits ici.

## Annexe B — Jeu en or synthétique proposé

Les trois dossiers de l'oracle, A, B et C, avec leurs valeurs attendues calculées sans le logiciel, répondent à C-07 et à H-21.

| Dossier | Contenu |
|---|---|
| A | 2019-2026, un bien, 6 composants dont trois sur le même compte, fonds ALUR, frais d'acquisition |
| B | 2020-2026, deux biens, emprunt de 120 000 € à 3,6 % sur 240 mois, deux charges récurrentes, cession le 20/05/2025 |
| C | 2014-2026, mises en service un 29 février, cession un 31/12 bissextile, mobilier vendu seul, deux révisions de durée, déficit qui périme, imputation sur six millésimes |

Ils sont prêts à devenir `tests/test_or_synthetique.py`, vérifiable par un tiers. Repères chiffrés :
- A 2019 : dotation 4 953,42 € ;
- B 2025 : VNC de sortie 126 567,82 €, plus-value neutralisée 44 432,18 € ;
- C 2025 : cases 5GA à 5GF = 517 / 517 / 517 / 517 / 517 / 326, et 712,64 € périmés.

---

## Suivi des correctifs — version 8.62.0 (23 novembre 2026)

Chaque correctif est figé par un test de `compta_lmnp/tests/test_audit_holistique.py`, nommé d'après son constat. Les huit scripts de reproduction de l'annexe A ont été rejoués avant correction et donnaient les sorties du rapport. Après correction, la suite complète passe : 1 672 tests en local, dossier privé compris, et sur un clone public simulé, sans `reference/` ni seed réel. Reprise du 10 décembre 2026 : 1 682 tests en local ; chacun des 10 tests ajoutés échoue sur le code du 23 novembre.

| Constat | Statut | Ce qui a été fait |
|---|---|---|
| H-01 | Corrigé | Démonstration **construite** de toutes pièces et tenue par le logiciel (`outils_demo.py`), sans rien lire du dossier privé. Cibles de calage réelles déplacées dans `reference/tests_calage/` (privé) ; `test_passe_h` est passé sur des valeurs fictives. **11 décembre** : historique public réécrit, avec l'accord du titulaire. Le dépôt repart d'un commit unique à la 8.62.0 ; tags et releases v8.54.0 à v8.61.0 retirés. Restent hors de portée : les forks antérieurs, et l'ancien historique encore accessible sur GitHub par identifiant de commit et par la référence de la PR n° 1, tant que le support GitHub ne les a pas purgés. |
| H-02 | Corrigé | Sorties bornées à l'exercice édité. **Instantané de clôture** : toute réédition d'un exercice clos le lit, et l'écart au recalcul est affiché sans être appliqué (classe A). |
| H-03 | Corrigé | Accès unique `actifs.composants_detenus(au=…)`, utilisé par la reprise des amortissements antérieurs, `AMORT_CUMUL_FIN`, `DUREE_ALLONGEE` et les dotations. |
| H-04 | Corrigé | Un excédent déjà déduit n'est plus repris par 108000. Nouvel avertissement `AMORT_EXCEDENT_DEDUIT`, sans remède en un clic. Le traitement fiscal reste la question Q-03. |
| H-05 | Corrigé | En-têtes du PDF dans l'ordre du CERFA. |
| H-06 | Corrigé | Route et bouton « Reprendre le bilan dans N » ; message `AN_ABSENTS` mis à jour. |
| H-07 | Corrigé | Jeton consommé par un renommage atomique **avant** l'écriture. |
| H-08 | Corrigé | Chaque formulaire POST porte le champ `_dossier` ; un écart provoque un refus 409 (`modules/identite_dossier.py`). |
| H-09, H-13 | Corrigés | `modules/grammaire.py` : dates ISO strictes, texte sans `Cc`/`Zl`/`Zp`, montants bornés, SIREN avec clé de Luhn, exercice civil imposé, fiches bien, composant et exploitant validées côté serveur. Le lecteur FEC ne coupe que sur CRLF/LF. Période d'exercice illisible : plus de 500. |
| H-10, H-22 | Corrigés | `git ls-files -z` ; tout fichier non lu bloque, sauf s'il est épinglé par son SHA-256 (`opaques_verifies.txt`) ; UTF-16, entités HTML, nom inversé, SIREN espacé, montants réels distinctifs. Les commits poussés et leurs messages sont inspectés (`--plage`, hook `pre-push`). |
| H-11, H-42 | Corrigés | Restauration refusée si les dépôts ou l'identité d'une base saine ne se lisent pas. Une version de schéma illisible n'est plus lue comme « version 0 ». |
| H-12 | Corrigé | Déclencheurs d'intangibilité ; instantanés chaînés ; contrôle bloquant `INTEGRITE_EXERCICE_CLOS` ; manifeste chaîné et ancré sur l'instantané ; exercice clos sans archive signalé et régénérable ; archive de statut inconnu non servie ; empreinte des sauvegardes. Horodatage système de saisie (C-03). |
| H-14 | Corrigé (10 déc.) | `conforme` intègre les bloquants ; FEC validé à l'export et à la clôture ; contrôle `AN_EGAUX_CLOTURE` ; la page Clôture n'avale plus un contrôle en échec. **10 décembre** : les huit `except` locaux de `controles` ne rendent plus de liste vide ni ne sautent un objet en silence (bloquant `CONTROLE_IMPOSSIBLE` nommant le contrôle et le composant) ; même correction dans `amortissement.cumul_ouverture`, `_cumul_comptabilise` et `fiscal._insuffisances_par_bien`. `audit_cycle` annonce sa portée : 14 contrôles sur 38 déclenchés par son scénario, et le retrait de chacun le fait échouer (test). Mesure sur la suite : le retrait de chacun des 38 contrôles fait échouer au moins un test. **Reste** : les gardes `_table_existe` de `fiscal` et `emprunts` traitent encore une table absente comme « rien » (sans objet depuis le schéma complet du palier 12). |
| H-15 | **Partiel** | Nom réglementaire (téléchargement, export web, CLI) ; montants `0,00` à deux décimales ; plus d'écriture ni de ligne nulle. **En attente** : numérotation chronologique (Q-13), « NA » en PieceRef (Q-14), passage dans Test Compta Demat (outil externe, à faire par le titulaire). |
| H-16 | Corrigé | Case « la dotation figure déjà dans les écritures » à la clôture. |
| H-17 | Corrigé | Connexions GET en `query_only` ; schéma complet dans `migrations.schema_complet` (palier 12), appelé aussi par `init_db.init`. |
| H-18 | Corrigé | Dotation `DAA-SORTIE-<id>` attribuée au bien du composant. |
| H-19, H-25 | Corrigés | Case 112 = total des amortissements ; le passif est calculé depuis les comptes des classes 1, 3, 4, 5, 6 et 7. |
| H-20 | Corrigé | En-têtes CSP `frame-ancestors`, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, `no-store` ; confirmation de clôture. |
| H-21 | Corrigé | Werkzeug 3.1.9 conservé, `TRUSTED_HOSTS` adapté à la version installée ; `pip-audit` en CI ; jeu en or synthétique `tests/test_or_synthetique.py`, avec un oracle qui n'importe rien du logiciel. |
| H-23 | Corrigé (10 déc.) | Base neuve et base migrée ont le même schéma ; `suivi_deficits` reconstitué et vérifié contre les soldes actuels. **10 décembre** : cause de l'ordre différent établie (8.41 triait par numéro d'écriture, le moteur actuel par date). Un exercice clos se remet tel qu'archivé à sa clôture, par `/fec/exporter` comme par `cli.py exporter` (`perennite.fec_a_remettre`) ; faute d'archive valide dans l'histoire en cours, il est réexporté. La question Q-16 reste posée pour la liasse rééditée. |
| H-24 | Corrigé | Pages Balance et Grand livre en lecture seule. |
| H-26 | **Partiel** | Sauts de calage test par test : 68 tests rendus au clone public. D-203 et D-206 passent par l'exécution ; test de propriété sur la ventilation 39 C par bien. **Restent** : 66 tests qui relisent le code, et la campagne de mutation n'a pas été rejouée. |
| H-27, H-32 | Non traités | Dépendent des questions Q-03 et Q-04 à l'expert-comptable. |
| H-28 | Corrigé | La cession suit la convention du plan (annuité arrondie puis proratisée ; année entière = dotation du plan). La généralisation de `Decimal` à tous les montants (C-11) **n'est pas faite**. |
| H-29, H-30 | Corrigés | Plan d'un petit montant au 31/12 ; répartition au plus fort reste. |
| H-31 | Inchangé | Choix documenté. |
| H-33 | Corrigé | Une règle dont la date d'effet tombe dans un exercice clos est refusée. |
| H-34 | Corrigé | Seuil micro-BIC 83 600 € à compter du 01/01/2026. |
| H-35 | Corrigé | `LOYER_MANQUANT` par bien et borné à la détention ; `PERIODE_INCOHERENTE` sans les périodes annuelles ni les opérations annulées ; libellé de la 2033-B. **10 décembre** : `LOYER_ATYPIQUE` jugé bien par bien sur le total de chaque mois (deux logements à 900 € et 500 € donnaient 12 faux positifs ; un loyer réglé en deux fois sortait deux fois). |
| H-36 | Corrigé | UTF-16 lu ; UTF-8 abîmé refusé en nommant la ligne ; chiffres ASCII seuls. |
| H-37 | Corrigé | Rectification et effacement d'un ancien locataire, après la durée de conservation ; consigne de ne pas saisir de nom dans un libellé. |
| H-38 | **Partiel** | Déclencheurs de domaine : déficits, suivi 39 C, champs FEC obligatoires. **Non faits** : `PRAGMA foreign_keys` sur une connexion nue (limite de SQLite) et montants en `REAL`. |
| H-39, H-40 | Corrigés | Un succès n'est plus annoncé comme un échec, ni l'inverse. |
| H-41 | Corrigé | Restes d'un arrêt brutal nettoyés au démarrage ; la coupure de restauration est inscrite au manifeste **après** le remplacement. |
| H-43 | Corrigé | `imports_tmp/` purgé après 24 h ; un champ CSV géant ne provoque plus de 500. |
| H-44 | Corrigé | Modules en surplus signalés ; un `tests/` vide ne neutralise plus la garde ; la CLI l'appelle. |
| H-45 | Corrigé | Python ≥ 3.12 exigé ; port libre sous Windows (`port_libre.py`) ; statut annoncé après coup ; fichier temporaire à nom unique. Le lanceur Windows n'a été vérifié qu'à la lecture. |
| H-46 | Corrigé | Effectifs retirés de la documentation ; bannière debug conforme à l'état réel ; la page 500 ne garantit plus ce qu'elle ignore. |
| H-47 | Corrigé | `docs/gemini-code-*.md` retiré du suivi ; `/*.png` et autres images de la racine ignorés ; fichier `demo/*.db` supprimé. |
| H-48 | Documenté | LISEZ-MOI, section « Où sont mes données ? ». |
| H-49 | Corrigé | Pas d'écriture vide à la reprise d'un bilan nul ; commande CLI citée corrigée ; téléchargement des sauvegardes. |

**Questions encore ouvertes pour l'expert-comptable :** Q-01 à Q-16, inchangées. Les plus urgentes sont Q-03 (excédent d'amortissement déjà déduit) et Q-13 (numérotation).
