# AMW — arXiv Math Watch

Veille des annonces arXiv en mathématiques. AMW classe les nouveautés et les
soumissions croisées par pertinence et place d’abord les articles des auteurs
suivis. Les catégories, mots-clés et auteurs se règlent dans un fichier JSON
local, conservé hors du dépôt et du site publié.
[`settings.example.json`](settings.example.json) illustre une veille fictive
en logique avec des noms d’auteurs inventés.

- `categories` détermine les catégories prises en compte par le score.
- `bonus_categories` ajoute un point au score des articles concernés.
- `high_keywords` et `medium_keywords` définissent les deux niveaux de mots-clés.
  Un astérisque final indique un préfixe.
- `authors` contient les auteurs suivis, au format « Prénom Nom ».

AMW requiert Python 3.9 ou ultérieur sur un système Unix. Il utilise uniquement
la bibliothèque standard.

## Installation

Exécuter les commandes avec le compte qui lancera la veille. Le dépôt est
installé dans `~/.local/opt/amw`. Les réglages et le journal ont chacun un
répertoire accessible au seul propriétaire.

```sh
install -d "$HOME/.local/opt"
git clone https://github.com/djalilchafai/amw.git "$HOME/.local/opt/amw"
install -d -m 0700 "$HOME/.config/amw" "$HOME/.local/state/amw"
install -m 0600 "$HOME/.local/opt/amw/settings.example.json" "$HOME/.config/amw/settings.json"
touch "$HOME/.local/state/amw/cron.log"
chmod 0600 "$HOME/.local/state/amw/cron.log"
```

Modifier `~/.config/amw/settings.json` pour choisir les catégories, mots-clés
et auteurs. Pour un premier essai dans le terminal, lancer la veille sans
`--output-dir`.

```sh
/usr/bin/python3 "$HOME/.local/opt/amw/amw.py" --config "$HOME/.config/amw/settings.json"
```

Avec un serveur web sur la même machine, créer le répertoire public, par
exemple `/srv/www/amw`, et configurer le serveur pour le servir à l’adresse
`/amw/`. Le compte de la veille en est propriétaire et le serveur web peut
le lire. Vérifier aussi que le serveur web peut traverser les répertoires
parents.

```sh
sudo install -d -o "$(id -un)" -g "$(id -gn)" -m 0755 /srv/www/amw
umask 022
/usr/bin/python3 "$HOME/.local/opt/amw/amw.py" \
  --config "$HOME/.config/amw/settings.json" --output-dir /srv/www/amw
```

| Fichier ou répertoire | Droits | Accès |
|---|---|---|
| `~/.config/amw/` et `~/.local/state/amw/` | `0700` | Propriétaire uniquement |
| `settings.json` et `cron.log` | `0600` | Lecture et écriture par le propriétaire |
| Répertoire web et sous-répertoire `archives/` | `0755` | Écriture par le propriétaire, lecture et traversée par le serveur web |
| Pages HTML générées | `0644` | Écriture par le propriétaire, lecture par le serveur web |

## Mise à jour quotidienne avec cron

Ouvrir `crontab -e` avec le compte qui lance la veille. Ajouter la ligne
suivante pour une publication quotidienne à 6 h 31 dans le fuseau horaire
du serveur. Adapter `/usr/bin/python3` si nécessaire.

```cron
31 6 * * * umask 022 && /usr/bin/python3 "$HOME/.local/opt/amw/amw.py" --config "$HOME/.config/amw/settings.json" --output-dir /srv/www/amw > "$HOME/.local/state/amw/cron.log" 2>&1
```

Vérifier l’entrée et consulter le journal après le premier passage.

```sh
crontab -l
tail -n 30 "$HOME/.local/state/amw/cron.log"
```

Le journal contient la dernière exécution. La collecte accepte l’adresse de
contact facultative `ARXIV_CONTACT_EMAIL`.

Le site contient la dernière édition (`index.html`) et les éditions datées
(`archives/`). La date provient du bulletin arXiv. Une relance du même bulletin
actualise son édition. Si un flux est illisible ou tronqué, la version publiée
reste disponible et la commande signale l’échec.

Chaque article possède un lien « Télécharger le PDF ». Le navigateur récupère
le document auprès d’arXiv au clic. AMW applique aux métadonnées du bulletin
la règle de l’alias Bash `a` (`arXivID2PDF.py`), sous la forme
`Noms - Titre - arXiv_ID.pdf`. Si le téléchargement direct échoue, la page
propose d’ouvrir le PDF sur arXiv.

```sh
python3 -m unittest discover -s tests
```
