# Facture PDF (by JojoDomo)

## Première utilisation
1. Ouvre **Facture PDF** dans le menu latéral.
2. Renseigne l'en-tête (titre, ex. « Facture Jojo Domo », adresse, logo) et les **tarifs** (prix du kWh, abonnement annuel, prix de l'eau).
3. Dans **Énergie & eau**, coche les appareils à faire apparaître. Pour regrouper plusieurs capteurs sur une seule ligne (ex. deux plaques de cuisson), donne-leur **exactement le même nom**.
4. Choisis les **personnes** et les **lumières**, puis clique sur *Récupérer l'historique HA du mois* pour combler le début du mois.
5. Renseigne le **compte mail** d'envoi et les destinataires, puis *Enregistrer*, puis *Mail de test*.
6. *Aperçu avec données fictives* permet de voir la mise en page sans rien configurer.

## Sections de la facture
Dans **Contenu de la facture**, active ou désactive : électricité, gaz, eau, solaire, batterie, présence, lumières. Une énergie absente du tableau de bord Énergie de HA est grisée et n'apparaît jamais. Le solaire et la batterie s'affichent en mini colonne à côté de la consommation de chaque jour (ce qu'ils ont produit ou restitué) ; l'économie estimée est donnée à titre indicatif et n'est pas déduite du total.

## À savoir
- Électricité et eau viennent des statistiques long terme de HA : l'historique du mois est donc toujours complet.
- Présence et lumières sont **mesurées par l'add-on toutes les minutes** (l'historique de HA est purgé au bout de ~10 jours). Avant la première installation, seul ce que HA a gardé peut être récupéré.
- Le mot de passe SMTP est stocké dans le dossier privé de l'add-on (`/data`) et n'est jamais renvoyé à l'interface.
- Pour un compte Gmail, utilise un **mot de passe d'application**.
- OVH / Zimbra : serveur `ssl0.ovh.net` ou `ssl.mail.ovh.net`, port 587 en STARTTLS (ou 465 en SSL).
