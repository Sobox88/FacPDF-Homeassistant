# Facture PDF (by JojoDomo) – add-on Home Assistant

Génère chaque mois une **facture PDF de 2 pages** de ta maison et l'envoie par mail :

- **Électricité et eau** lues directement dans le **tableau de bord Énergie** de Home Assistant (statistiques long terme), avec graphiques par jour et par poste
- **Présence** de chaque personne (photo HA, anneau de présence, petite phrase d'humeur)
- **Lumières** : temps d'allumage cumulé
- **Logo**, adresse, tarifs, comptes mail : tout se règle dans une page de configuration (panneau latéral HA)
- Envoi automatique le mois suivant (optionnel)

## Installation

1. Home Assistant → Paramètres → Modules complémentaires → Boutique → ⋮ → **Dépôts**
2. Ajouter : `https://github.com/Sobox88/FacPDF-Homeassistant`
3. Installer **Facture PDF (by JojoDomo)**, démarrer, ouvrir **Facture PDF** dans le menu latéral.

Prérequis : le tableau de bord **Énergie** de HA doit être configuré (réseau, appareils individuels, eau).

Voir [DOCS](jojo_billing/DOCS.md) pour le détail.
