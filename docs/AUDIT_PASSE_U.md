# Audit U — fonctions comptables des versions 8.54.0 à 8.59.0

Audit du 25 septembre 2026, arbre `f4f9043` (8.59.0), incluant les deux commits de protection de `dist/`. **Sept constats : six majeurs, un mineur. Aucun correctif appliqué.** Les montants ci-dessous désignent des charges, résultats ou postes de bilan, pas un impôt personnel calculé.

## Périmètre et preuves

Lecture des six entrées du CHANGELOG, de `docs/audit/00-INVARIANTS.md` et des récapitulatifs/suivis des audits précédents, notamment G à Q, R et T. Les défauts corrigés ne sont pas repris comme constats actuels. Toutes les pièces demandées sont présentes. Les choix comptables expressément exclus du diagnostic sont respectés.

Les scénarios complémentaires utilisent des bases temporaires créées par `init_db.init(..., 'blanc', annee_cible=2026)`, un exploitant et une banque fictifs. Pour les comparaisons de migration et de versions, le **seed de démonstration et le FEC de démonstration** sont sélectionnés : fournir seulement `fec_path` ne sélectionne pas le seed. Aucun identifiant personnel ne figure dans les preuves livrées.

Preuves conservées dans [preuves_u](preuves_u/) :

- [reproduire.py](preuves_u/reproduire.py), [sorties réelles](preuves_u/resultats.txt) : scénarios métier, injections de panne, compteurs SQL, migration et contrôles ;
- [canaux.py](preuves_u/canaux.py), [sorties web/CLI](preuves_u/canaux.txt) ;
- [migration_historique.py](preuves_u/migration_historique.py), [sorties](preuves_u/migration_historique.txt) : base réellement créée avec le code du tag 8.54.0, puis migrée ;
- [parcours_web.py](preuves_u/parcours_web.py), empreintes des cinq FEC intermédiaires [8.57.0](preuves_u/web857.json) et [8.59.0](preuves_u/web859.json) ; les cinq fichiers ont également été comparés directement en octets, tous identiques ;
- [résultat des tests existants](preuves_u/tests.txt) : **290 réussites, 4 exclusions explicites**. Les quatre fichiers métier demandés représentent 267 tests réussis.

Les tests existants ont tourné dans une copie temporaire des sources suivies, privée des données personnelles et des paquets. La version 8.57.0 a été extraite par `git archive` dans `/tmp`, plutôt que d'ajouter un worktree voisin et de modifier les métadonnées Git. Le code historique exécuté est bien celui du tag.

Pour rejouer les preuves métier depuis la racine :

```sh
.venv/bin/python docs/preuves_u/reproduire.py
.venv/bin/python docs/preuves_u/canaux.py
.venv/bin/python docs/preuves_u/migration_historique.py /chemin/source-v854/compta_lmnp
# Pour chacune des deux versions, dans un processus séparé :
.venv/bin/python docs/preuves_u/parcours_web.py /chemin/du/paquet/source
```

Les simulations de concurrence intercalent **un appel métier réel sur une deuxième connexion SQLite** à une frontière précise, puis reprennent l'appel initial. Elles ne remplacent ni le SQL ni le résultat du guichet. Elles démontrent un entrelacement possible de deux demandes, sans prétendre en mesurer la fréquence en usage réel.

## Constats

### U-01 — Une échéance sans assurance peut être dupliquée

**Gravité : majeur.**

**Scénario reproductible.** Prêt fictif de 1 200 €, taux nominal 12 %, 12 mensualités, première échéance le 31/01/2026, assurance zéro. Générer janvier : une opération d'intérêts de 12 €. Appeler `operations.dupliquer(conn, 1)`, ou cliquer « → M+1 » via le client Flask.

**Attendu.** Refus de duplication d'une échéance d'emprunt, quelle que soit la présence d'assurance ; une écriture et une opération conservées.

**Produit exécuté** (`duplication_sans_assurance`, `web_duplication_une_part`) :

```text
operations = [(2026-01-31, 12.00, emprunt),
              (2026-02-28, 12.00, duplication)]
solde débiteur 661100 = 24.00
web : ok = « Opération dupliquée au mois suivant : interets_emprunt
             12.00 € le 28/02/2026 (BQ n°2). »
écritures = 2
```

**Localisation.** [modules/operations.py:171](../compta_lmnp/modules/operations.py#L171), `dupliquer` ; garde à la ligne 196, fondée sur le nombre d'opérations partageant l'écriture. `saisir_ventilee`, ligne 99, accepte légitimement une seule part. L'origine emprunt ne dépend donc pas de ce nombre.

**Conséquence.** 12 € de charge supplémentaire sans nouveau paiement, hors du suivi de l'échéancier ; résultat comptable minoré de 12 €. La duplication recopie en outre janvier au lieu d'utiliser les intérêts du tableau de février. Avec deux parts, le refus tient : ce n'est pas une absence générale de garde.

### U-02 — La suppression peut contre-passer l'acquisition d'un autre composant

**Gravité : majeur.**

**Scénario reproductible.** Créer un composant « Mobilier fictif », brut 1 200 €, durée 10 ans, mise en service le 01/01/2021, comptes 218400/281840, avec acquisition comptabilisée le 01/01/2026. Ajouter par erreur une seconde fiche identique **sans écriture d'acquisition**, puis supprimer cette seconde fiche pour corriger le doublon de référentiel.

**Attendu.** Supprimer uniquement la fiche en trop ; aucune acquisition propre à celle-ci à contre-passer. Le premier composant et son débit 218400 de 1 200 € doivent rester.

**Produit exécuté** (`suppression_homonyme`) :

```text
solde 218400 avant = 1200.00 ; après = 0.00
composants restants = 1
ecriture_annulation = 2
2033-A, brut 028 = 0.00
2033-C, brut_fin = 1200.00
```

**Localisation.** [modules/operations.py:559](../compta_lmnp/modules/operations.py#L559), `supprimer_composant`, recherche `acq` à partir de la ligne 617 : libellé, compte et montant, sans relation à l'identifiant du composant. Ce constat concerne la nouvelle suppression, pas la cession des homonymes déjà corrigée en passe I.

**Conséquence.** Actif brut sous-évalué de **1 200 €** et divergence de même montant entre 2033-A et 2033-C. Une correction de référentiel détruit économiquement une acquisition valable, tout en conservant une partie double parfaitement équilibrée.

### U-03 — Supprimer après reprise laisse un amortissement sans actif, sans anomalie

**Gravité : majeur.**

**Scénario reproductible.** Un seul composant de 1 200 €, durée 10 ans, mise en service le 01/01/2021, compte 281840. Acquisition comptabilisée dans le dossier ouvert 2026. Reprendre les amortissements antérieurs : 600 € au crédit du 28. Supprimer ensuite le composant, sans aucune clôture préalable.

**Attendu.** La suppression doit préserver la cohérence de la reprise et du bilan, ou refuser explicitement tant que les 600 € ne sont pas régularisés. Après retrait complet, brut et amortissements de ce composant doivent être nuls.

**Produit exécuté** (`suppression_apres_reprise`) :

```text
reprise initiale = +600.00
2033-A : brut 028 = 0.00 ; amortissements 030 = 600.00
         actif net 112 = -600.00 ; equilibre = True
2033-C : brut_fin = 0.00 ; amort_fin = 0.00
amortissements_anterieurs_manquants = {total: 0.0, par_compte: {}, detail: []}
controles.controler = []
```

**Localisation.** [modules/operations.py:559](../compta_lmnp/modules/operations.py#L559), `supprimer_composant`, contre-passation de l'acquisition seule puis suppression du référentiel ; [même fichier:257](../compta_lmnp/modules/operations.py#L257), `amortissements_anterieurs_manquants`, constitution des comptes attendus depuis les seuls composants restants puis boucle sur `attendu.items()`.

**Conséquence.** **600 € d'amortissements fictivement conservés**, actif net et capitaux propres minorés de 600 €. Le résultat courant reste inchangé dans ce scénario : il serait faux d'annoncer 600 € de charge de l'année. Le contrôle ne retrouve plus le compte à corriger une fois son dernier composant supprimé. La reprise au débit fonctionne bien lorsqu'un composant subsiste ; c'est ici la disparition du référentiel qui échappe au correctif 8.55.

### U-04 — Le verrou de génération ne protège pas la lecture de la source

**Gravité : majeur.**

**Scénario reproductible.** Deux connexions, prêt de 1 200 € à 12 %, 12 mensualités en 2026, assurance 2,50 €. A prépare les échéances dans `emprunts.generer`. Juste avant l'entrée dans le moteur commun, B appelle `emprunts.modifier(..., taux='6')` et valide. A poursuit sa génération. Horloge fixée au 31/12/2026.

**Attendu.** Relire la source sous le verrou, ou refuser la confirmation périmée. Les intérêts générés doivent correspondre au tableau enregistré à 6 % : 39,32 €.

**Produit exécuté** (`generation_tableau_perime`) :

```text
tableau enregistré : intérêts = 39.32
comptabilisé en 661100 = 79.42
écritures = 12 ; lignes = 36 ; opérations = 24 ; échéances = 12
```

Contre-épreuve sur les récurrentes : B suspend un modèle de 25 € après sa lecture par A. A génère tout de même une charge :

```text
recurrente_suspendue_concurrente : actif = 0 ; creees = 1 ; charges = 25.00
```

**Localisation.** [modules/emprunts.py:1083](../compta_lmnp/modules/emprunts.py#L1083), `generer`, et [modules/recurrentes.py:347](../compta_lmnp/modules/recurrentes.py#L347), `generer`, évaluent `echeances(...)` avant l'appel à [modules/echeancier.py:329](../compta_lmnp/modules/echeancier.py#L329), `generer`. Son `BEGIN IMMEDIATE` protège le nouvel aperçu, mais celui-ci reçoit des objets métier déjà construits.

**Conséquence.** **40,10 € d'intérêts en trop** dans le prêt modifié, ou 25 € de charge générée malgré la suspension. Le rapprochement d'intérêts peut dénoncer l'écart ensuite ; l'unicité et l'équilibre des écritures ne l'empêchent pas. La génération concurrente du même tableau inchangé reste idempotente.

### U-05 — Une suppression concurrente efface un tableau devenu verrouillé

**Gravité : majeur.**

**Scénario reproductible.** Même prêt fictif à 12 %, assurance 2,50 €. A commence `emprunts.supprimer` sans échéance générée : son contrôle de verrou passe. Avant sa transaction de suppression, B génère les douze échéances et valide. A reprend.

**Attendu.** Refus de suppression après relecture du verrou dans la transaction ; conservation des douze lignes du tableau justificatif.

**Produit exécuté** (`suppression_concurrente`) :

```text
emprunts restants = 0
écritures = 12 ; lignes = 36 ; opérations = 24 ; echeance_generee = 12
solde débiteur 661100 = 79.42
c_emprunt_interets = []
```

**Localisation.** [modules/emprunts.py:751](../compta_lmnp/modules/emprunts.py#L751), `supprimer` : lecture de `rang_verrouille` avant `_transaction`, puis suppression sans nouvelle vérification. `_transaction` existe à la ligne 605.

**Conséquence.** Perte du tableau justifiant **79,42 € d'intérêts et 30 € d'assurance**, alors que les écritures et marqueurs subsistent. Pas de variation immédiate du résultat ; perte de la donnée de suivi et du rapprochement futur. Le refus nominal d'un emprunt déjà généré ou écarté fonctionne ; ce constat porte sur le changement d'état entre le contrôle et la suppression.

### U-06 — Une assurance d'un autre emprunt décoche une échéance pourtant distincte

**Gravité : mineur.**

**Scénario reproductible.** Deux prêts du même bien, prêteurs fictifs distincts : 1 200 € et 2 400 €, taux 12 %, 12 échéances à partir du 31/01/2026, assurance 2,50 € chacun. Générer janvier du premier, puis afficher et générer la sélection par défaut du second.

**Attendu.** Ne pas présenter comme doublon l'assurance déjà identifiée en base comme appartenant à un autre emprunt. Janvier du second porte 24 € d'intérêts et 2,50 € d'assurance.

**Produit exécuté** (`deux_emprunts`, `deux_emprunts_generation`) :

```text
cochee_par_defaut = False
doublon = opération 2, source emprunt, assurance 2.50 du premier prêt
creees_second = 0
charges du second attendues = 26.50 ; charges créées du second = 0.00
```

**Localisation.** [modules/echeancier.py:226](../compta_lmnp/modules/echeancier.py#L226), `doublons_probables`, rapprochement compte/montant/bien/date sans exclure une autre source d'emprunt pourtant connue par les liens d'échéance.

**Conséquence.** **26,50 € de charges omises par la sélection par défaut** dans ce cas ; résultat supérieur d'autant si l'utilisateur confirme cette sélection. Gravité limitée : le soupçon est affiché et l'utilisateur peut cocher. Ce n'est pas une interdiction de comptabiliser ni une perte irréversible.

### U-07 — Un tableau absent ou vide fait disparaître le contrôle des intérêts

**Gravité : majeur.**

**Scénario reproductible.** Prêt fictif de 1 200 € à 12 %, douze échéances en 2026, aucune générée ; horloge au 31/12/2026. Le contrôle signale 79,42 € manquants. Simuler ensuite la perte de ses données de travail par `DELETE FROM emprunt_ligne`, puis, sur une autre base identique, par `DROP TABLE emprunt_ligne`. La fiche emprunt et la version de schéma 11 subsistent.

**Attendu.** Un contrôle impossible ou une incohérence bloquante explicitant que le prêt existe mais que son tableau n'est plus disponible. Le test n'exige pas de reconstituer automatiquement le tableau perdu.

**Produit exécuté**, identique pour les deux injections (`controle-tableau-vide`, `controle-tableau-absent`) :

```text
avant : EMPRUNT_INTERETS, écart -79.42
après : c_emprunt_interets = []
contrôle général : aucun EMPRUNT_* et aucun CONTROLE_IMPOSSIBLE
emprunts restants = 1
```

**Localisation.** [modules/emprunts.py:417](../compta_lmnp/modules/emprunts.py#L417), `_tables_presentes`, confond schéma ancien et perte partielle du schéma courant ; [même fichier:1136](../compta_lmnp/modules/emprunts.py#L1136), `ecart_interets`, traite les tableaux vides comme zéro attendu ; [modules/controles.py:990](../compta_lmnp/modules/controles.py#L990), `c_emprunt_interets`, rend alors une liste vide.

**Conséquence.** Le contrôle cesse de signaler **79,42 € d'intérêts omis** dès qu'il perd la capacité de les vérifier. L'injection établit un défaut du garde-fou ; elle ne démontre pas qu'une action utilisateur normale détruit cette table. L'absence complète de fonction emprunt sur une ancienne base reste un cas distinct et légitime.

## Ce qui a été vérifié et tenu

### A — Guichet et partie double

- La recherche des `INSERT INTO ecriture` et `INSERT INTO ligne` dans le code applicatif ne trouve que `ecritures.inserer` ; les autres occurrences sont des tests. Les chemins nouveaux ont été exécutés : récurrente, emprunt, contre-passation d'acquisition et reprise au débit. La requête de contrôle sur les 33 premières bases fictives trouve **zéro violation** : au moins deux lignes, somme débit/crédit arrondie au centime égale, date dans l'exercice, libellé et référence de pièce renseignés. Ces invariants restent vrais même dans plusieurs scénarios défectueux ci-dessus.
- `saisir_ventilee` accepte une seule part de 12 € et une part de 0,01 € : chaque fois `(écritures, lignes, opérations, échéances) = (1, 2, 1, 0)`. Zéro, négatif, NaN, infini, produit, bien 999 absent et 29/02/2026 sont refusés avec **(0, 0, 0, 0)**, compté immédiatement sans rollback de nettoyage. Les montants invalides sont aussi placés après une première part valide.
- Douze échéances avec assurance donnent douze égalités entre somme des opérations et crédit 108000. L'import CSV contenant `12,001` d'intérêts est refusé à la ligne 2 et laisse l'ancien tableau identique.

### B — Annulation, référentiel et lectures par opération

- Annuler une part d'une échéance unique ramène **661100 et 616110 à zéro**, marque les deux opérations, refuse l'annulation suivante sur l'autre part et ne régénère pas l'échéance. Sur une année complète, les onze autres échéances demeurent, comme attendu.
- La duplication à deux parts et la conversion d'une opération d'emprunt en modèle récurrent sont refusées. La duplication à une part fait l'objet de U-01.
- Avec un loyer de 800 € et une échéance ventilée de 14,50 €, `c_doublons` et le contrôle de période restent vides ; la quittance lit **800 € de loyer, zéro charge encaissée**. La complétude continue de signaler les mois de loyer absents : elle ne compte pas les intérêts ou l'assurance comme loyers.
- Une ventilation de 100 € de copropriété et 25 € d'ALUR donne **25 € de réintégration**, puis zéro après annulation groupée. L'import bancaire d'une autre charge de 25 € conserve les deux opérations de l'échéance à 14,50 € et ajoute une opération propre : aucune multiplication par jointure.
- La page Saisie affiche les deux natures de l'échéance ; les actions passent par les gardes métier. Les tests web d'annulation groupée et de refus du modèle sont passés. Le bouton de duplication aboutit effectivement au défaut U-01 lorsqu'il n'y a qu'une part.
- La suppression nominale conserve une numérotation dense ; les refus pour bien cédé et composant pris dans une clôture sont exécutés par les tests fournis et passent. Le parcours web comparatif conserve le FEC attendu. Les limites supplémentaires sont U-02 et U-03.
- À-nouveau créditeur 281840 de **900 €**, plan d'ouverture **600 €** : la reprise débite 300 €, le compte converge à 600 €, un deuxième appel refuse car déjà cohérent. Avec un autre compte 28 manquant de 300 €, la reprise ne comporte que **deux lignes de 300 € entre comptes 28**, aucune contrepartie zéro en 108000.

### C — Génération en lot

- Pour **les deux sources**, douze dates demandées donnent huit écritures seulement sur un exercice du 01/03 au 31/10 ; zéro sur exercice clos ; quatre au 15/05 ; trois avec une cession fixée au 31/03. Les échéances futures ou hors bornes ne sont pas écrites même si toutes les clés sont soumises.
- Deux connexions ouvertes sur le même aperçu : **12 puis 0 créations**, 12 écritures finales. Les insertions directes d'un doublon par date, puis par rang avec une autre date, sont refusées par SQLite. Deux confirmations web donnent **12 puis 12 écritures présentes** ; même résultat CLI pour emprunts et récurrentes. Le rejeu web des récurrentes passe aussi dans la suite existante.
- Exception injectée à la troisième saisie, dans chacun des deux chemins : compteurs avant/après **(0,0,0,0)**. Aucun reliquat d'écriture, opération ou marqueur de génération.
- Les tests exécutés couvrent la charge importée attachée au premier bien, la mensualité totale en attente 472000 et les intérêts annuels manuels : suspicion visible et échéance décochée. `ANNUEL_MULTIPLE` ignore les intérêts issus du tableau mais garde les doubles saisies annuelles.
- **Limite mesurée, sans nouveau constat de non-conformité :** charge déjà importée sept jours avant = un doublon, décochée ; huit jours avant = zéro doublon, cochée. Cela reproduit la fenêtre de sept jours annoncée, pas une garantie de rapprochement bancaire exhaustif. U-06 distingue un faux positif pour lequel l'origine exacte est déjà connue.

### D — Tableau et capital

- Le scénario de douze échéances ne mouvemente jamais 164000. Remplacer la deuxième ligne non verrouillée, puis exporter/réimporter le tableau, laisse `SELECT * FROM ligne` **strictement identique**. Le capital reste une donnée de suivi. Les tests de création, import, suppression nominale et migration passent ; aucune écriture de capital n'a été ajoutée par ces chemins.
- Refus nominal des modifications de rang verrouillé, de l'import modifiant un rang verrouillé et de la suppression après génération ; import identique accepté. Une échéance écartée verrouille aussi, et « Rétablir » libère le verrou. Les contre-exemples de concurrence sont isolés en U-04/U-05.
- Les tests d'oracle indépendant, de taux nul, de dernière échéance ajustée, de reliquat bancaire admis avec alerte et de remplacement atomique passent. Aucun reliquat bancaire accepté n'est signalé ici comme défaut.

### E — Absence de changement comptable

- Même démonstration alimentée du même FEC : **base créée avec le code historique du tag 8.54.0 au schéma 8**, migrée par le mécanisme normal jusqu'au 11, contre base neuve 11. Pour 2025 et 2026 : **FEC en octets, balance sérialisée et texte du rapport de contrôles identiques**. Après enregistrement d'un dépôt initial pour 2025, mêmes trois résultats inchangés sur chacune des bases. Une seconde comparaison par reconstruction du palier 8 aboutit aussi à l'identité. Les tests existants couvrent aussi le report des dépôts lors d'une restauration et les refus évitant leur perte.
- Rejeu Flask de création du bien, ventilation avec mobilier dédoublé, correction de durée, suppression d'un composant et cession : **cinq réponses 302 sans erreur et cinq FEC identiques en octets à la 8.57.0**. L'extraction des routes n'introduit donc pas d'écart dans ce parcours ; cela ne certifie pas tous les formulaires possibles.
- Les chemins comptables ont fonctionné hors manifeste d'installation, dans une arborescence source. Les tests d'intégrité et de branchement des routes passent dans la limite des exclusions ci-dessous. Aucun effet comptable du manifeste n'a été observé dans les scénarios exécutés.

## Non vérifiable avec les pièces fournies

- Les quatre tests explicitement exclus, qui exigent les empreintes privées pour construire ou altérer un paquet client, peuvent-ils être exécutés localement par le mainteneur et leur bilan joint à cette passe ? La présente exécution ne certifie pas la construction d'un paquet public ; elle ne transforme pas ces exclusions en succès.
- Existe-t-il un protocole de navigateur réel permettant de mesurer la fréquence des entrelacements U-04/U-05 ? Les deux connexions prouvent leurs effets mais pas leur fréquence.
- Les cadrages des passes V et W peuvent-ils être fournis pour attribuer précisément d'éventuels travaux hors métier ? Ils ne figurent pas dans `docs/audit/` au moment de cette passe.

## Hors périmètre

Aucun défaut V/W supplémentaire établi par exécution. La certification de distribution et l'ergonomie complète des interfaces ne sont pas déduites de cet audit comptable ; les quatre exclusions de tests sont détaillées ci-dessus.

## Tableau récapitulatif numéroté

| N° | Constat | Conséquence exécutée | Gravité |
|---|---|---|---|
| U-01 | Échéance sans assurance duplicable | 12 € de charge supplémentaire | majeur |
| U-02 | Acquisition d'un homonyme contre-passée | Brut du bilan minoré de 1 200 € | majeur |
| U-03 | Amortissement conservé après suppression | Actif net −600 €, aucun contrôle ne signale l'écart | majeur |
| U-04 | Source lue avant le verrou de génération | 40,10 € d'intérêts en trop ; variante récurrente 25 € | majeur |
| U-05 | Suppression après verrou acquis par une autre connexion | Tableau de 109,42 € de charges perdu, écritures conservées | majeur |
| U-06 | Assurance d'un autre emprunt tenue pour doublon | 26,50 € omis par la sélection par défaut | mineur |
| U-07 | Tableau absent/vide assimilé à absence d'écart | Alerte sur 79,42 € manquants supprimée | majeur |

## F — Pistes de factorisation métier

| Piste | Appréciation fondée sur l'exécution | Portée conseillée |
|---|---|---|
| Validation commune d'une part entre `operations.saisir` et `operations.saisir_ventilee` | Aucun écart comptable démontré sur les montants/bien demandés : tous les refus de la matrice A2 tiennent. Réduirait le risque de divergence lors d'une évolution, mais ne corrige aucun des sept constats à elle seule. | Factorisation préventive des montants finis, de l'arrondi et de l'existence du bien ; conserver la restriction « charge » propre à la ventilation et la maîtrise de transaction par l'appelant. |
| Identifiant explicite de paiement plutôt que partage d'`ecriture_id` | **Risque réel démontré par U-01** : un emprunt reste un paiement issu d'un tableau avec une seule opération. Le nombre de parts n'est pas son identité. En revanche, l'annulation à deux parts fonctionne avec `ecriture_id` ; un nouvel identifiant n'est pas démontré nécessaire. | S'appuyer sur l'origine et les liens déjà présents dans `echeance_operation` / `echeance_generee`, y compris à une part. Ne pas faire dépendre la règle d'un `len(...) > 1`. Pour U-02, c'est un lien explicite composant → acquisition qui manque : un identifiant de paiement ne le remplacerait pas. |
| Source unique des bornes d'exercice | Les bornes début/fin ont tenu pour les deux générateurs, y compris en soumettant les clés hors période. **Pas de divergence actuelle démontrée** entre `echeancier._exercices` (195), `recurrentes.periode_par_defaut` (334), `emprunts._exercice` (1114) et `emprunts_web._periode_exercice` (35). | Mutualisation de maintenance utile pour éviter qu'une future modification de date ne soit prise en compte que par l'écran. La relire sous le verrou reste nécessaire ; l'unification seule ne résout pas U-04, qui concerne aussi le montant et l'état de la source. |

Deux priorités supplémentaires ressortent des faits : prendre le verrou **avant de lire les données qui autorisent l'action** (U-04/U-05), et rapprocher l'ensemble des comptes 28 avec le référentiel, en rendant visibles les comptes sans composant (U-03). Elles réduisent des risques déjà reproduits, sans exiger une réécriture générale.
