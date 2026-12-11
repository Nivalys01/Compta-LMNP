-- ====================================================================
-- Seed DÉMONSTRATION — dossier FICTIF, CONSTRUIT par outils_demo.py.
--
-- Identité, bien, composants, dates, loyers et charges sont INVENTÉS ;
-- le dossier est tenu par le logiciel lui-même de 2021 à 2025. Rien
-- n'est dérivé d'un dossier réel (audit holistique, constat H-01).
--
-- Ne pas modifier à la main : régénérer avec `python outils_demo.py`.
-- ====================================================================

-- --- Exploitant & bien -------------------------------------------------
INSERT INTO exploitant (id, nom, siren, adresse) VALUES (1, 'MARTIN CAMILLE', '000000000', '1 rue de la Démonstration, 99999 Exempleville');
INSERT INTO bien (id, exploitant_id, libelle, adresse, date_acquisition, prix_total, quote_part_terrain) VALUES (1, 1, 'Appartement de démonstration', '1 rue de la Démonstration, 99999 Exempleville', '2021-04-15', 146700.0, 0.12);

-- --- Composants ------------------------------------------------------
INSERT INTO composant (bien_id, code_immo, libelle, categorie, valeur_brute, duree_annees, date_mise_service, compte_immo, compte_amort, amortissable) VALUES
  (1, 'DEMO01', 'Terrain', 'Terrain', 17604.0, NULL, '2021-05-01', '211550', NULL, 0),
  (1, 'DEMO02', 'Gros oeuvre', 'Bâtiment', 64000.0, 50, '2021-05-01', '213150', '281315', 1),
  (1, 'DEMO03', 'Toiture et étanchéité', 'Bâtiment', 9000.0, 25, '2021-05-01', '213150', '281315', 1),
  (1, 'DEMO04', 'Installations techniques', 'Bâtiment', 11500.0, 20, '2021-05-01', '213150', '281315', 1),
  (1, 'DEMO05', 'Agencements intérieurs', 'Agencements', 26000.0, 15, '2021-05-01', '218100', '281810', 1),
  (1, 'DEMO06', 'Cuisine équipée', 'Agencements', 9800.0, 10, '2021-05-01', '218100', '281810', 1),
  (1, 'DEMO07', 'Mobilier', 'Mobilier', 5650.0, 7, '2021-05-01', '218400', '281840', 1),
  (1, 'DEMO08', 'Électroménager', 'Mobilier', 3146.0, 5, '2021-05-01', '218400', '281840', 1),
  (1, 'DEMO09', 'Travaux - Fenêtres double vitrage', 'Travaux', 6200.0, 20, '2023-09-20', '213150', '281315', 1),
  (1, 'DEMO10', 'Mobilier - Literie', 'Mobilier', 1180.0, 5, '2024-03-02', '218400', '281840', 1);

-- --- Reports fiscaux à la clôture 2025 -----------------------------------
INSERT INTO suivi_39c (exercice_annee, plafond_deductible, dotation_exercice, stock_ouverture, report_annee, utilisation_annee, stock_cloture) VALUES (2025, 6549.12, 6910.67, 5745.76, 361.55, 0.0, 6107.31);
INSERT INTO deficit_lmnp (annee_origine, montant_initial, solde, annee_expiration) VALUES
  (2021, 406.0, 406.0, 2031),
  (2022, 436.0, 436.0, 2032),
  (2023, 442.0, 442.0, 2033),
  (2024, 448.0, 448.0, 2034),
  (2025, 454.0, 454.0, 2035);
