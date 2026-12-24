# Rapport LaTeX

Source du rapport de projet en LaTeX : `Rapport-PixelWar.tex`, 19 pages, sortie
`Rapport-PixelWar.pdf` (copiée dans `livrables/Rapport-PixelWar-LaTeX.pdf`).

Le rapport historique produit par `tools/rapport.py` avec ReportLab reste disponible dans
`livrables/Rapport-PixelWar.pdf`. Les deux documents couvrent le même travail ; la version
LaTeX est plus détaillée sur la configuration, les variables du modèle et la
reproductibilité.

## Compiler

Le document utilise XeLaTeX (fontspec, polyglossia, TikZ et pgfplots). Le plus simple est
[Tectonic](https://tectonic-typesetting.github.io/), un binaire unique qui télécharge les
paquets dont il a besoin :

```sh
tectonic -X compile rapport/Rapport-PixelWar.tex
```

Avec une distribution TeX complète (TeX Live, MiKTeX), utiliser XeLaTeX, deux passes pour
la table des matières :

```sh
latexmk -xelatex rapport/Rapport-PixelWar.tex
```

Les images viennent de `docs/` par `\graphicspath`. Aucune autre ressource externe n'est
nécessaire.

## Origine des chiffres

Toutes les valeurs du rapport proviennent des fichiers de `livrables/` produits par les
scripts de mesure : `evaluation.csv`, `benchmark.json`, `charge.csv`, `conquete.csv`,
`reprise.json`, `federation.json`, `federation-direct.json`, `lac-jeu.json`,
`mllib-jeu.json`, `passage.json`, `mllib-rplace.json` et `comparaison-direct.json`.
Le tableau de la section « Protocole expérimental » associe chaque expérience à son script
et à son fichier de sortie.
