# Emprunts — note de conception (branche `feature/emprunts`)

Statut : **à valider avant toute implémentation.** Aucun code n'a été écrit.
Base : `main` à `cf8d083` (8.58.0, schéma 10), charges récurrentes fusionnées.

Lectures faites : `compta_lmnp/ARCHITECTURE.md`, `docs/audit/00-INVARIANTS.md`.
`logiciel_concurrent/` n'a pas été ouvert, à une exception près, signalée :
le rapport comparatif ne se trouve pas dans `docs/` mais dans
`logiciel_concurrent/docs/AUDIT_COMPARATIF_OPENLMNP.md`. Seule sa ligne
« E4 Prêt » (section 4.3) en a été extraite, par `grep` (défauts repris au § 9).

---

## Décisions du 25/09/2026 (priment sur le reste de la note)

1. **Pas de capital au bilan.** Le tableau (capital, CRD) vit en base pour
   information et suivi ; il n'est jamais écrit en comptabilité. Une
   échéance = une écriture 661100 D (intérêts) + 616110 D (assurance) /
   108000 C. Pas d'écriture de déblocage. Le bilan reste celui d'aujourd'hui
   (sans dettes, convention du projet). Conséquences :
   - le contrôle 17 (CRD / 164000) ne joue que si le dossier porte déjà un
     compte 164000 mouvementé (FEC de cabinet repris) ; sinon il se tait ;
   - la concordance « en cours » avec les à-nouveaux suit la même règle ;
   - le contrôle 18 (intérêts du tableau / 661100) est le contrôle principal ;
   - le doublon par montant total reste : une mensualité importée (472000)
     porte capital + intérêts + assurance.
2. Seuil de l'écart de CRD : **5 € seuls**.
3. CRD non croissant pour les lignes saisies/importées ; tout report
   (capitalisation, CRD croissant) est une **erreur**.
4. Recalcul des lignes suivantes d'origine `calcul` : **oui** — par
   ré-amortissement à échéances constantes sur la durée restante (et non
   « même échéance, dernière ajustée ») : c'est ce que fait la banque après
   un différé, vérifié sur l'offre réelle (21 années identiques au centime).
5. Verrou d'une échéance écartée : **oui**, « Rétablir » la déverrouille.
6. CSV : les deux conventions, fixées par la première ligne : **oui**.
7. Borne de taux : **20 %**.
8. Vérification sur le tableau d'amortissement PDF réel : en local, rien
   versionné, aucune valeur recopiée dans le dépôt.
9. Libellé de la caution mutuelle : **corrigé dans ce lot**.
10. **8.59.0**, schéma 11.
- Sources : on s'en tient au **PCG et au CGI** ; les références au Code de
  la consommation sortent du code et des tests.

---

## 0. Inventaire de l'existant

### 0.1 Gabarits du catalogue (`modules/gabarits.py`)

| Fait | Gabarit | Compte | Nature | Ligne |
|---|---|---|---|---|
| Déblocage | `emprunt_recu` | 164000 | produit (108000 D / 164000 C) | 70 |
| Remboursement du capital | `emprunt_capital_rembourse` | 164000 | charge (164000 D / 108000 C) | 73 |
| Intérêts | `interets_emprunt` | 661100 | charge, périodicité « annuel » | 114 |
| Assurance emprunteur | `assurance_emprunteur` | 616110 | charge | 93 |
| Frais de dossier / garantie | `frais_dossier_emprunt` | 627810 | charge | 116 |
| Caution mutuelle restituable | — (aucun gabarit) | — | — | — |

Plan de comptes (`seed_referentiel.sql`) : 108000, 164000, 616110, 627810,
661100 existent. **Il n'existe aucun compte 275** (dépôts et cautionnements
versés) ni aucun compte 512 : il n'y a pas de trésorerie (choix assumé, voir
ARCHITECTURE). Conséquence directe : **« la banque » des règles 12 et 13 est
ici le compte 108000 (Exploitant)**, comme pour toute autre opération.

Placement fiscal : 661100 → ligne 294 du 2033-B (`liasse.py:158`), 616110
en charges externes ; les deux comptent dans le plafond 39 C (ni l'un ni
l'autre ne figure dans `compte_hors_plafond_39c`, `fiscal.py:97`). Le compte
164000 n'est lu par **aucun** calcul de liasse : le 2033-A est construit sans
dettes (`liasse.py:289`, capitaux propres = actif net). Un solde 164000 n'a
donc aucun effet sur la liasse — ni en bien, ni en mal.

### 0.2 Ce que font aujourd'hui la démo et le jeu de référence

Constaté en comptant les comptes des FEC (`demo/FEC_DEMO_2025.txt`,
`reference/FEC_REFERENCE_2023..2025.txt`), sans reproduire de libellé réel :

- **aucune ligne sur 164000 ni sur 661100**, ni dans les à-nouveaux, ni dans
  les flux : le capital emprunté n'a jamais été au bilan, les remboursements
  de capital ne sont pas comptabilisés ;
- les intérêts sont passés **une fois par an**, en une ligne, sur 628800
  « Autres charges » (2023, 2025) ou 627810 « Frais de tenue de compte »
  (2024) ; c'est le cas réel à l'origine du contrôle `INTERETS_MAL_CLASSES`
  (`controles.py:968`) ;
- l'assurance emprunteur est passée en 616110, annuellement ou en une ligne
  « x € par mois ».

Conséquence : le test en or rejoue des exercices **sans emprunt décrit** ; il
ne voit rien de cette fonction tant qu'on ne déclare pas d'emprunt, et il ne
doit pas en voir. Mais le jour où l'auteur décrira son emprunt réel, il sera
« en cours » sans capital dans les à-nouveaux : c'est le point de décision
n° 1 (§ 10).

### 0.3 Contrôles existants

- `POSTE_HABITUEL_ABSENT` (`c_postes_habituels_absents`, `controles.py:622`) :
  INFO « Aucun intérêt d'emprunt » si aucune opération `interets_emprunt` sur
  l'exercice (dès 3 saisies). Les échéances générées créent des opérations
  `interets_emprunt` : le contrôle se tait de lui-même, sans modification.
- `INTERETS_MAL_CLASSES` (`controles.py:968`) : exclut déjà
  `interets_emprunt`, `assurance_emprunteur`, `frais_dossier_emprunt`. Les
  libellés générés contiendront « emprunt » / « échéance » sur ces seuls
  types : pas de faux positif.
- Import bancaire : une mensualité n'est **jamais** catégorisée d'office
  (`VENTILATION_REQUISE`, `import_bancaire.py` ~l. 84) ; elle part en attente
  472000, qui bloque la liasse. C'est la forme sous laquelle une échéance
  « déjà importée » existera le plus souvent (§ 5.4).
- Seuil de matérialité existant : `operations.ecart_materiel` —
  5 € **et** 1 % de la référence (`operations.py:161-174`).

### 0.4 Caution mutuelle (v8.34.0)

Traitée **uniquement par le pense-bête** (`pense_bete.py:98-110`) : la part
versée au fonds mutuel est une créance, pas une charge (sources citées : CGI
art. 39-1, PCG compte 275). Aucun gabarit, aucun compte 275.
**Écart relevé** : le CHANGELOG 8.34.0 dit « Le libellé du gabarit le dit
désormais », mais le libellé de `frais_dossier_emprunt` est toujours « Frais
de dossier / garantie emprunt » (inchangé depuis `2c97bae`). Hors périmètre
du lot 1 ; à trancher séparément (§ 10, point 9). La consigne « n'invente
aucun compte » exclut d'ajouter 275 dans ce lot.

### 0.5 Moteur des dépenses récurrentes (`modules/echeancier.py`)

Se réutilise tel quel :
- aperçu à statuts (à générer / déjà générée / écartée / à venir / ignorée
  avec motif), refus des exercices clos ou absents, motif « postérieure à la
  cession du bien » ;
- génération sous `BEGIN IMMEDIATE`, aperçu recalculé sous verrou, tout ou
  rien (`LotAnnule`), `echeance_generee` / `echeance_operation` ;
- écart et rétablissement d'une échéance ; horloge `_aujourd_hui` pour les
  tests.
- Le calendrier ancré (`recurrentes.date_du_rang`, 31/01 → 28-29/02 → 31/03)
  est exactement la règle 7.

À généraliser (petites extensions, rétrocompatibles, tests des récurrentes
inchangés) :
1. **Une écriture pour plusieurs opérations.** Le moteur appelle
   `operations.saisir` une fois par opération → une écriture chacune. La
   règle 13 exige **une** écriture. Extension : drapeau
   `Echeance.ecriture_unique` ; le moteur appelle alors une nouvelle
   `operations.saisir_ventilee` qui passe UNE écriture par `ecritures.inserer`
   (164000 D, 661100 D, 616110 D / 108000 C) et crée une ligne `operation`
   par part, toutes sur le même `ecriture_id`. Les contrôles qui raisonnent
   par type d'opération continuent de voir intérêts et assurance.
2. **Idempotence par rang.** La clé en base est (source, id, **date**). Ajout
   d'une colonne `rang` facultative à `echeance_generee` et d'un index unique
   partiel `(source, source_id, rang) WHERE rang IS NOT NULL`. La clé date
   reste unique elle aussi ; les dates d'un tableau sont strictement
   croissantes (invariant), donc les deux clés coïncident.
3. **Doublon par montant total.** Le contrôle actuel compare compte + montant
   par opération ; une mensualité importée (472000, montant global) lui
   échappe. Extension : `Echeance.montant_total` facultatif → recherche en
   plus des opérations non annulées de ce montant exact à ± 7 jours, tous
   comptes. Et correction de la jointure actuelle : avec plusieurs opérations
   par écriture, `o.montant = ? AND l.compte_num = ?` peut apparier la part
   « capital » à la ligne « intérêts » de la même écriture ; il faut exiger
   aussi que la ligne porte le montant.
4. **Calendrier** : `date_du_rang` déplacée dans `echeancier` sous un nom
   générique (`date_ancree`), `recurrentes` l'appelle. Comportement identique.

Conséquence à traiter hors moteur : `operations.annuler` contre-passe toute
l'écriture de l'opération mais ne marque qu'elle. Sur une écriture
d'échéance, il faut **annuler toutes les opérations de l'écriture ensemble**
(une contre-passation, toutes marquées), et le dire à l'écran. `dupliquer`
refusera une opération d'échéance (on régénère, on ne duplique pas). Je
relèverai toutes les requêtes `FROM operation` pour vérifier qu'aucune ne
suppose « une écriture = une opération » (déjà vu : `init_db.py:238`, démo,
« une opération par écriture » — lecture seule, sans effet).

### 0.6 Garantie « aucun emprunt, rien ne change »

- Tables nouvelles vides ; aucun gabarit ni compte modifié.
- Les deux contrôles nouveaux rendent `[]` s'il n'y a aucun emprunt décrit
  (ou si la table n'existe pas) ; les pages n'affichent la section
  « Emprunts » dans Immobilisations que s'il y en a.
- Extensions du moteur inactives par défaut (drapeaux à `False`/`None`).
- Test dédié : sur le dossier de démonstration et sur les trois exercices
  réels, liasse (tous tableaux), FEC (octet pour octet) et liste des
  anomalies identiques avant/après migration. Le test en or n'est pas touché.

---

## 1. Modèle de données (schéma 11)

Montants en **centimes entiers** (`INTEGER`), taux en **texte décimal**
(`'0.035'`) : aucun `REAL` dans ces tables, donc aucun float stocké. La
conversion en `float` n'a lieu qu'au guichet (`operations.saisir` le
requiert), sur un nombre déjà exact au centime.

```
emprunt
  id, bien_id → bien, preteur TEXT, reference TEXT (n° de prêt, facultatif)
  capital_c INTEGER > 0            capital emprunté
  taux_nominal TEXT                 taux débiteur annuel, ≥ 0
  nb_echeances INTEGER 1..480
  periodicite  'mensuelle'|'trimestrielle'|'annuelle'
  date_deblocage TEXT, date_premiere_echeance TEXT (≥ déblocage)
  assurance_c INTEGER NULL          par échéance, montant fixe
  capital_au_bilan INTEGER 0/1      voir décision n° 1
  cree_le TEXT

emprunt_ligne                        LE tableau (une seule copie, lue par les deux onglets)
  emprunt_id, rang, date,
  echeance_c, capital_c, interets_c, assurance_c, crd_c,
  origine 'calcul'|'saisie'|'import'
  PRIMARY KEY (emprunt_id, rang)
```

Verrou : un rang est verrouillé s'il existe dans `echeance_generee`
(source `emprunt`) une échéance de rang ≥ lui, **générée ou écartée**
(écartée = « passée autrement », décision n° 5). Le déblocage est le rang 0.
Tout suit la base : sauvegarde (`backup()` SQLite du fichier entier) et
restauration, bac à sable (fichier distinct) sans rien à ajouter ;
testé quand même.

Palier 11 dans `migrations.py` : `emprunts.assurer_schema` + colonne `rang`
et index de l'échéancier. Déclaration dans `schema.sql`,
`VERSION_SCHEMA = 11`. Tests : base neuve, et copie du dossier de
démonstration au schéma 10.

---

## 2. Calcul — lot 1 (module `modules/emprunts.py`, fonctions pures)

- `i = taux × mois_de_période / 12` (taux proportionnel). Source : règle
  fixée par la demande ; la base réglementaire du taux de période
  proportionnel pour un prêt à taux fixe : **[À VÉRIFIER]** — je n'ai pas de
  texte à citer, je ne l'invente pas. Le test de l'offre réelle le
  confirmera ou non (§ 10, point 8).
- Échéance hors assurance `a = C·i / (1 − (1+i)^−n)`, `ROUND_HALF_UP` au
  centime ; `i = 0` → `C / n`. Formule de l'annuité constante (mathématiques
  financières ; référence bibliographique **[À VÉRIFIER]**). Oracle du test :
  1 200 € à 12 % / 12 mois → i = 0,01 → 106,62 €, calculé dans le test par
  une autre voie (somme géométrique itérée en `Fraction`, pas la formule).
- `Decimal` de bout en bout sous `localcontext(prec=34)` ; `(1+i)**-n` avec
  exposant entier est exact à la précision du contexte ; aucun float.
- Ligne r : `intérêts = round(CRD·i)`, `capital = a − intérêts`,
  `CRD −= capital`. Dernière ligne : `capital = CRD` exact, échéance ajustée.
- Dates : `echeancier.date_ancree(première échéance, pas, rang)` — jour de la
  première échéance, borné au dernier jour du mois, calculé depuis l'ancre.
- Refus : capital ≤ 0 ; durée non entière, < 1 ou > 480 ; taux < 0 ; taux >
  **20 %** (borne proposée) avec le message « Un taux nominal de 35 % est
  invraisemblable pour un prêt immobilier : vérifiez la virgule (3,5 ?) et
  que vous n'avez pas saisi le TAEG. » ; première échéance < déblocage.
- Aide de saisie : « Taux nominal (taux débiteur) indiqué dans l'offre, pas
  le TAEG. Le TAEG inclut en plus les frais, l'assurance et les garanties
  (Code de la consommation, art. L314-1) ; il sert à comparer des offres,
  pas à calculer les intérêts. »

**Invariants** (création, remplacement, import — une seule fonction
`verifier_tableau`) : Σ capital = capital de départ du tableau au centime ;
CRD final = 0 ; aucun intérêt, capital, assurance négatif ; CRD de chaque
ligne = CRD précédent − capital au centime ; dates strictement croissantes ;
CRD strictement décroissant (**nuance : décision n° 3**).

---

## 3. Tableau de la banque

- **Remplacement ligne à ligne** d'un rang non verrouillé. Les lignes
  suivantes d'origine `calcul` sont recalculées depuis le nouveau CRD avec la
  même échéance (dernière ajustée) ; les lignes `saisie`/`import` ne sont
  jamais recalculées : si les invariants tombent, refus avec le motif
  (décision n° 4).
- **Import CSV** (date ; échéance ; capital ; intérêts ; assurance ; CRD),
  tout ou rien, numéro de ligne dans le message :
  - dates `JJ/MM/AAAA` ou `AAAA-MM-JJ`, construites par `date()` : un
    31/02 est refusé, jamais reporté ;
  - montants : au plus deux décimales, milliers séparés par espace ou espace
    insécable seulement ; un nombre contenant à la fois `.` et `,` est
    refusé ; le séparateur décimal doit être le même dans tout le fichier ;
    le signe est conservé (un capital négatif tombe sur l'invariant) ;
  - `échéance` doit valoir capital + intérêts, ou capital + intérêts +
    assurance — les banques présentent les deux ; la convention est
    constatée sur la première ligne et imposée à toutes les autres
    (décision n° 6) ;
  - un tableau d'emprunt « en cours » peut commencer au rang k : l'invariant
    devient Σ capital(k..n) = CRD d'ouverture (CRD de la ligne précédant
    le premier rang importé, ou saisi) ;
  - écart `intérêts ≠ round(CRD·i)` : affiché ligne par ligne, **non
    bloquant** — la banque fait foi.
- **Atomicité** : `BEGIN IMMEDIATE`, suppression des rangs non verrouillés,
  insertion, relecture et contrôle des invariants sur le tableau **relu en
  base**, commit. Toute exception → rollback, ancien tableau intact (défaut
  E4 : 12 lignes remplacées par 2).
- Paramètres d'un emprunt (capital, taux, durée, dates) non modifiables dès
  qu'un rang est verrouillé ; prêteur et référence restent modifiables.
  Suppression d'un emprunt refusée s'il a un rang verrouillé.

---

## 4. Écritures

- **Déblocage** (rang 0, par le moteur, idempotent) : gabarit existant
  `emprunt_recu`, 108000 D / 164000 C, à la date de déblocage. L'acquisition
  du bien reste passée comme aujourd'hui (2xx D / 108000 C) : l'effet net est
  2xx D / 164000 C sans créer de chemin nouveau. Uniquement si le déblocage
  tombe dans un exercice tenu et que l'emprunt est au bilan.
- **Échéance** : une écriture BQ par le guichet —
  164000 D (capital), 661100 D (intérêts), 616110 D (assurance) / 108000 C
  (total), une ligne `operation` par part (`emprunt_capital_rembourse`,
  `interets_emprunt`, `assurance_emprunteur`), pièce `ECH <id>-<rang>`,
  libellé « Échéance n/N — <prêteur> ». Parts nulles omises.
- Génération : moteur existant, échéances échues seulement, exercice ouvert,
  aperçu puis confirmation, idempotence (emprunt, rang), transaction unique,
  doublons signalés et décochés. Modifier le tableau ne touche jamais une
  écriture existante (seuls les rangs non verrouillés sont modifiables).
- **Emprunt en cours** : décrit en entier depuis l'offre (ou importé à partir
  du rang k). k = premier rang daté dans le premier exercice tenu. CRD
  d'ouverture théorique = CRD du rang k−1, comparé au solde à-nouveau de
  164000 : écart signalé (contrôle `EMPRUNT_OUVERTURE`).

---

## 5. Contrôles (dans `controles.CONTROLES`)

1. `EMPRUNT_CRD` (pré-clôture) : Σ CRD théoriques au dernier jour de
   l'exercice, emprunts au bilan, contre solde créditeur de 164000. Écart →
   AVERTISSEMENT chiffré (seuil : décision n° 2).
2. `EMPRUNT_INTERETS` : Σ intérêts du tableau datés dans l'exercice contre
   solde 661100 de l'exercice. Écart → AVERTISSEMENT chiffré. Couvre le cas
   réel d'intérêts saisis à la main en une ligne annuelle **et** générés : la
   double déduction se voit.
3. `EMPRUNT_OUVERTURE` : § 4.
4. Rappel INFO (page Emprunts et aperçu) : seules les parts intérêts et
   assurance sont des charges ; le capital remboursé n'en est pas une.
5. Dans l'aperçu : si l'exercice contient déjà des opérations d'intérêts ou
   d'assurance emprunteur non liées à un emprunt, avertissement « générer les
   compterait deux fois ».

Tous rendent `[]` sans emprunt décrit.

---

## 6. Interface

- Onglet **« Emprunts »** après « Immobilisations » (une ligne dans la liste
  des onglets de `_base`, `app.py:489` — seule ligne ajoutée à `app.py`,
  inévitable ; le routeur reste sous le seuil de 1 800 sans le relever).
- Routes dans `modules/emprunts_web.py` (`enregistrer_routes`), logique dans
  `modules/emprunts.py`, gabarits `PAGE_EMPRUNTS*` dans `pages.py`
  (présentation pure). CSRF, `data-confirmer` sur génération, remplacement,
  import et suppression, messages flash.
- Contenu : liste (prêteur, capital, taux nominal, durée, CRD à ce jour, bien,
  mention « bien cédé ») ; création (neuf ou en cours) ; « Tableau de
  remboursement de l'emprunt » avec lignes verrouillées signalées (🔒 +
  n° d'écriture) et écarts d'intérêts marqués ; remplacement de ligne ;
  import CSV ; aperçu/génération ; export CSV (`;`, virgule décimale, comme
  le reste du logiciel).
- **Immobilisations** : sous chaque bien financé, « Tableau de remboursement
  de l'emprunt » en lecture seule, lien « Modifier dans l'onglet Emprunts » ;
  le titre existant devient/reste « Plan d'amortissement du bien ». Même
  fonction de lecture que l'onglet Emprunts : aucune copie.
- Base non migrée : les lectures attrapent la table absente et rendent une
  liste vide (même motif que `echeancier._cessions`).
- **CLI** : `cli.py emprunt {lister, creer, tableau, remplacer-ligne,
  importer, exporter, apercu, generer}`, avec l'annonce de la base visée
  comme les autres commandes.

---

## 7. Sources à citer dans le code et les tests

| Règle | Source | État |
|---|---|---|
| Échéancier capital/intérêts joint à l'offre à taux fixe | Code de la consommation, art. L313-25, 3° (version en vigueur depuis le 24/05/2019) | relu sur Légifrance le 25/09/2026 |
| TAEG ≠ taux nominal : frais ajoutés aux intérêts, calcul actuariel | Code de la consommation, art. L314-1 | relu (résumé Légifrance) — citation exacte de l'alinéa **[À VÉRIFIER]** |
| Définition du « taux débiteur » | Code de la consommation, art. L311-1 | **[À VÉRIFIER]** (numéro d'alinéa) |
| Formule de l'annuité constante | mathématiques financières | référence **[À VÉRIFIER]** ; oracle indépendant dans le test |
| Taux de période proportionnel | — | **[À VÉRIFIER]** |
| Comptes 164, 616, 661 | plan de comptes du projet (`seed_referentiel.sql`), PCG (règlement ANC n° 2014-03) | numéro d'article de la liste des comptes **[À VÉRIFIER]** |
| Capital non déductible, intérêts déductibles | CGI art. 39-1 (déjà cité par le projet, `pense_bete.py`) | à relire pour les intérêts **[À VÉRIFIER]** |

Légifrance : [L313-25](https://www.legifrance.gouv.fr/codes/section_lc/LEGITEXT000006069565/LEGISCTA000032222241/),
[L314-1 et suivants](https://www.legifrance.gouv.fr/codes/section_lc/LEGITEXT000006069565/LEGISCTA000032228035/).

---

## 8. Tests prévus (`tests/test_emprunts.py`, un par règle et par refus)

Tous ceux de la demande, plus : liaison des trois opérations à une seule
écriture ; annulation d'une opération d'échéance → toutes annulées, une seule
contre-passation ; `dupliquer` refusé ; doublon par montant total en 472000 ;
jointure du doublon corrigée ; `recurrentes` inchangé (sa suite existante) ;
verrou d'un rang écarté ; import commençant au rang k ; `valider_fec` sur le
FEC produit après génération ; équivalence liasse/FEC/anomalies sans emprunt
sur la démo et les trois exercices réels.

## 9. Défauts E4 à ne pas reproduire (ligne du rapport comparatif)

Premier jour 31/01 → 3 mars (débordement) ; intérêts négatifs dès la 2e
ligne avec une mensualité trop forte ; capital amorti négatif avec une
mensualité trop faible ; durée zéro → division par zéro ; principal négatif
accepté ; tableau de 12 lignes remplacé par 2 lignes partielles sur
exception. Chacun a son test.

---

## 10. Points à décider

1. **Le capital au bilan ou non.** Le jeu réel ne porte ni 164000 ni
   remboursement de capital (convention des offres du marché ; le 2033-A ne
   lit pas les dettes). Décrire l'emprunt réel « en cours » et générer le
   capital en 164000 débit ferait apparaître une dette **négative** et un
   écart d'ouverture égal au CRD entier. Proposition : option par emprunt
   `capital_au_bilan`. **Oui** (défaut pour un emprunt né pendant la période
   tenue) : règles 12, 13, 17 telles quelles. **Non** (proposé quand les
   à-nouveaux n'ont pas de 164000) : l'échéance ne passe qu'intérêts +
   assurance (661100 + 616110 / 108000), pas de déblocage, contrôles 17 et
   `EMPRUNT_OUVERTURE` sans objet, contrôle 18 conservé. Cela s'écarte de la
   règle 13 : c'est votre décision.
2. **Seuil de l'écart de CRD.** `ecart_materiel` exige 5 € ET 1 % : sur
   150 000 € de CRD, un écart de 1 400 € passerait. Proposition : pour le
   CRD, le seul seuil absolu de 5 € (`SEUIL_MATERIALITE_EUROS`), le CRD
   étant connu au centime.
3. **Différé / capital nul.** « CRD strictement décroissant » interdit de
   recopier une ligne de différé partiel (capital 0) de la banque, alors que
   la règle 9 renvoie ces cas au tableau de la banque. Proposition :
   strictement décroissant pour un tableau calculé, **non croissant** pour
   les lignes saisies/importées ; la capitalisation (CRD croissant, différé
   total) reste refusée avec un message qui la nomme.
4. **Remplacement d'une ligne** : recalcul automatique des lignes suivantes
   d'origine `calcul` (proposé) ou refus tant que l'utilisateur n'a pas
   remplacé toute la suite ?
5. **Verrou d'une échéance écartée** (« déjà passée autrement ») : verrouillée
   comme une générée (proposé) ?
6. **Colonne « échéance » du CSV** : les deux conventions (avec ou sans
   assurance), fixées par la première ligne (proposé), ou une seule ?
7. **Borne de taux** : 20 % nominal proposé.
8. **Offre de prêt réelle** : pour respecter la règle des règles, j'aimerais
   vérifier le calcul sur le tableau d'une offre réelle (hors dépôt, rien
   versionné). En avez-vous une à me confier en local ?
9. **Caution mutuelle** : écart CHANGELOG 8.34.0 / libellé du gabarit à
   corriger dans ce lot, ou à part ?
10. Version : **8.59.0**, schéma 11, entrée CHANGELOG et LISEZ-MOI dans le
    style de 8.57.0.
