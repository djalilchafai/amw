# AMW — arXiv Math Watch

Veille des annonces arXiv en mathématiques. AMW classe les nouveautés et les
soumissions croisées par pertinence et place d’abord les articles des auteurs
suivis. Les catégories, mots-clés et auteurs se règlent dans un fichier JSON
local, conservé hors du dépôt et du site publié. Partir de
[`settings.example.json`](settings.example.json), puis protéger le fichier
local avec des permissions de lecture et d’écriture pour son propriétaire.

- `categories` détermine les catégories prises en compte par le score.
- `bonus_categories` ajoute un point au score des articles concernés.
- `high_keywords` et `medium_keywords` définissent les deux niveaux de mots-clés.
  Un astérisque final indique un préfixe.
- `authors` contient les auteurs suivis, au format « Prénom Nom ».

AMW requiert Python 3.9 ou ultérieur sur un système Unix. Il utilise uniquement
la bibliothèque standard.

```sh
python3 amw.py --config /chemin/prive/settings.json
python3 amw.py --config /chemin/prive/settings.json --output-dir _site
```

Le site contient la dernière édition (`index.html`) et les éditions datées
(`archives/`). La date provient du bulletin arXiv. Une relance du même bulletin
actualise son édition. Si un flux est illisible ou tronqué, la version publiée
reste disponible et la commande signale l’échec.

Chaque article possède un lien « Télécharger le PDF ». Le navigateur récupère
le document auprès d’arXiv au clic. AMW applique aux métadonnées du bulletin
la règle de l’alias Bash `a` (`arXivID2PDF.py`), sous la forme
`Noms - Titre - arXiv_ID.pdf`. Si le téléchargement direct échoue, la page
propose d’ouvrir le PDF sur arXiv.

Pour maintenir la page, exécuter la commande avec `--output-dir` chaque matin
après les annonces arXiv. Le répertoire généré peut être servi par un serveur
web statique. La collecte accepte l’adresse de contact facultative
`ARXIV_CONTACT_EMAIL`.

Exemple de tâche quotidienne à 06 h 31, dans le fuseau horaire de la machine.
Adapter les chemins et créer le dossier du journal hors du site.

```cron
31 6 * * * /usr/bin/python3 /chemin/amw/amw.py --config /chemin/prive/settings.json --output-dir /chemin/site/amw >> /chemin/log/amw.log 2>&1
```

```sh
python3 -m unittest discover -s tests
```
