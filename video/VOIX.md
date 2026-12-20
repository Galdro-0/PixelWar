# PixelWar · Commentaire de la démonstration

[Le texte français](narration.md) peut servir de conducteur pour un exposé, un réenregistrement ou une transcription accessible. Les 18 sections correspondent aux 18 scènes du montage. Les titres sont des repères de production et ne sont pas lus.

## Crédits de la voix

La narration a été rédigée avec l’assistance de ChatGPT et Codex. La parole est produite localement par [Piper](https://github.com/OHF-Voice/piper1-gpl) à partir du [modèle français SIWIS de Rhasspy](https://huggingface.co/rhasspy/piper-voices/blob/c6f97394e50f7b497d4c739188a49a0f1b532767/fr/fr_FR/siwis/medium/MODEL_CARD). La vidéo utilise une voix synthétique, sans enregistrement des membres du groupe. Le texte de la présentation reste sur l’ordinateur pendant la synthèse.

La fiche du modèle attribue le corpus à [Junichi Yamagishi, Pierre-Edouard Honnet, Philip Garner et Alexandros Lazaridis, *The SIWIS French Speech Synthesis Database*, Université d’Édimbourg, 2017](https://doi.org/10.7488/ds/1705), sous [licence CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.fr). La fiche indique également une base anglophone Hi-Fi TTS 92, voix de Cori Samuel. La bande-son contient des phrases nouvellement synthétisées, ajustées en niveau et en rythme, puis assemblées en scènes. Les enregistrements sources, le logiciel Piper et les poids du modèle ne sont pas inclus dans les livrables.

## Régénérer la bande-son

Cette étape est facultative. L’application et la vidéo de présentation fonctionnent sans installer Piper. Utiliser Python 3.11 et, depuis le dossier racine du projet, lancer dans PowerShell les commandes suivantes.

```powershell
python -m venv .work/voice/venv
.\.work\voice\venv\Scripts\python.exe -m pip install piper-tts==1.9.2
.\.work\voice\venv\Scripts\python.exe video/narration.py
```

Sous Linux, remplacer le chemin de l’interpréteur Windows par `.work/voice/venv/bin/python`. Le premier lancement télécharge la voix depuis Hugging Face, vérifie les empreintes des fichiers puis conserve les phrases déjà synthétisées pour accélérer les modifications ultérieures.

Le dossier `.work/voice/` reçoit les pistes `scene_01.wav` à `scene_18.wav` et leur concaténation `narration.wav`, en mono 16 bits à 22 050 Hz. Le fichier `timeline.json` indique le début, la fin et la durée de chaque scène en secondes. Les sous-titres `narration.srt` suivent les temps de chaque phrase. Pour les phrases longues, les coupures intermédiaires sont estimées à partir du nombre de caractères.

Après toute modification du texte, vérifier la durée totale, puis refaire le montage avec le nouveau minutage pour assurer la synchronisation des images, de la voix et des sous-titres.
