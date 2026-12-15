# Facture PDF (by JojoDomo)

## Première utilisation
1. Ouvre **Facture PDF** dans le menu latéral.
2. Clique sur **Aperçu avec données fictives** pour voir à quoi ressemble la facture.
3. Renseigne l'en-tête (titre, adresse, logo) et les **tarifs** (prix du kWh, abonnements, prix de l'eau et du gaz).
4. Dans **Énergies**, coche les appareils à faire apparaître. Pour regrouper plusieurs capteurs sur une seule ligne (ex. deux plaques de cuisson), donne-leur **exactement le même nom**.
5. Choisis les **personnes** et les **lumières**, puis clique sur *Récupérer l'historique HA du mois*.
6. Configure le **mail** : choisis ton fournisseur, renseigne identifiant et mot de passe, clique sur *Tester la connexion*.
7. Règle la **mise en page** si besoin, enregistre, puis *Générer le PDF*.

Chaque carte a un badge (✓ configuré / ⚠ à compléter) et un bouton **?** qui explique où trouver l'information.

## Sections de la facture
Dans **Contenu de la facture**, active ou désactive : électricité, gaz, eau, solaire, batterie, présence, lumières, faits marquants, comparaison, évolution sur 12 mois. Une énergie absente du tableau de bord Énergie de HA est grisée et n'apparaît jamais.

## Mise en page
- **Nombre de pages** : « Auto » répartit les blocs au mieux ; ou impose 1 à 4 pages.
- **Page d'un bloc** : tu peux imposer la page de chaque bloc.
- **Barres de remplissage** : chaque page est évaluée avant génération. Si elle est « resserrée », les graphiques sont réduits mais restent lisibles ; si elle est « très serrée » ou « trop chargée », déplace un bloc ou ajoute une page.

## Comparaisons
Les variations comparent la consommation **moyenne par jour** au mois précédent et au même mois de l'an dernier (donc valables aussi pour un mois en cours). Une prévision de fin de mois s'affiche si la facture est générée en cours de mois.

## À savoir
- Électricité, gaz, eau, solaire et batterie viennent des statistiques long terme de HA : l'historique du mois est toujours complet.
- Présence et lumières sont **mesurées par l'add-on toutes les minutes** (l'historique de HA est purgé au bout de ~10 jours).
- Le solaire et la batterie s'affichent en mini colonne à côté de la consommation de chaque jour ; l'économie estimée est indicative et n'est pas déduite du total.
- Le mot de passe SMTP est stocké dans le dossier privé de l'add-on (`/data`) et n'est jamais renvoyé à l'interface.
- Gmail et Outlook demandent un **mot de passe d'application**.
- Les factures générées sont conservées dans l'**historique** (téléchargement et renvoi par mail).
