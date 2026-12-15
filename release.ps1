# Crée un tag Git avec la version de l'add-on (jojo_billing\config.yaml) et l'envoie sur GitHub.
# Utilisation, depuis la racine du dépôt, une fois le code poussé :   .\release.ps1
$cfg = Get-Content "jojo_billing\config.yaml" -Raw
if ($cfg -notmatch 'version:\s*"([^"]+)"') { Write-Error "Version introuvable dans config.yaml"; exit 1 }
$ver = $Matches[1]
$tag = "v$ver"
if (git tag --list $tag) { Write-Host "Le tag $tag existe déjà."; exit 0 }
git tag -a $tag -m "Version $ver"
git push origin $tag
Write-Host "Tag $tag envoyé."
Write-Host "Pour publier la release (avec le texte du changelog) : https://github.com/Sobox88/FacPDF-Homeassistant/releases/new?tag=$tag"
