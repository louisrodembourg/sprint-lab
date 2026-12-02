# Protocole de captation : filmer un départ pour Sprint Lab

🇬🇧 English version: [capture-protocol.md](capture-protocol.md)

La qualité de l'analyse se joue **au moment de filmer**. Aucun algorithme ne récupère un pied rendu flou par le mouvement, ni une image qui n'a jamais été enregistrée. Compte environ 5 minutes d'installation.

## 1. Réglages du téléphone
| Réglage | Valeur | Pourquoi |
|---|---|---|
| Résolution et fps | **1080p à 60 fps** (pas de 4K) | À 60 fps, une frame dure 16,7 ms, ce qui fixe la précision des temps de contact. Le 1080p suffit pour la pose et garde des fichiers légers. |
| Fps automatique en basse lumière | **Désactivé** (iPhone : Réglages › Appareil photo › Enregistrement vidéo › *FPS auto* désactivé) | Sinon le téléphone repasse en 30 fps sans prévenir dès que la lumière baisse. |
| Exposition et mise au point | **Verrouillées** sur la zone où se trouve l'athlète (appui long sur iPhone, mode Pro sur Android) | Évite que l'exposition et la netteté varient pendant la course. |
| Vitesse d'obturation (mode Pro, si disponible) | **1/500 s ou plus rapide** | C'est le principal levier contre le flou des pieds. |
| Stabilisation et mode Action | **Désactivés** | Ils recadrent et déforment l'image, ce qui fausse la calibration. |
| Vidéo HDR | Désactivée | Meilleure compatibilité, exposition constante. |
| Objectif | Objectif principal **1×** | L'ultra grand-angle déforme les distances sur les bords. |

## 2. Placement de la caméra
- **Trépied**, téléphone à l'**horizontale**, à **hauteur de hanche (environ 1 m)**, **perpendiculaire** au couloir : la caméra regarde droit en travers de la piste.
- Distance : environ **7 à 9 m** du couloir de l'athlète, pour que le cadre couvre **de 1 m derrière la ligne de départ jusqu'à 8–10 m**. Centre le cadre vers la marque des 4 m.
- Ne touche pas le téléphone pendant le départ : utilise une télécommande, le retardateur, ou une personne qui lance l'enregistrement avant.
- Lumière : soleil **dans le dos** de la caméra ou ciel couvert. Jamais à contre-jour.
- Tenue : vêtements près du corps, qui contrastent avec le fond. Hanches, genoux et chevilles doivent rester visibles.

**Filmé à la main ou en suivant le coureur ?** L'analyse mesure le déplacement de l'arrière-plan et
répond « non concluant » (« la caméra a bougé ») s'il dérive : tous les temps supposent une caméra fixe.

## 3. Repères de calibration (conversion pixels → mètres)
- Pose **4 plots sur la ligne de couloir la plus proche de la caméra**, à **0 m (ligne de départ), 2 m, 5 m et 10 m**, ou aussi loin que le cadre le permet. Mesure au mètre ruban.
- Note la **distance entre la caméra et cette ligne de couloir** (au mètre ruban, ou nombre de couloirs × 1,22 m) et le couloir utilisé par l'athlète.
- Laisse les plots dans le champ pendant toute la séance. Dans l'appli, ouvre un départ et utilise **Étalonner avec les cônes** : clique sur le pied de chaque plot, indique sa distance et la distance de la caméra ; tous les départs de la séance sont réanalysés. En ligne de commande : `--cones cones.json`. Sans plots, les distances viennent de ta cuisse et ta jambe mesurées (`data/athlete.yaml`, confiance plus faible), sinon seulement en rapports.

## 4. À chaque séance
1. **Clip de référence debout** (3 s) : immobile, de profil, au niveau du plot des 2 m. Il sert à vérifier l'échelle et les longueurs de segments.
2. **5 à 8 départs**, avec une récupération complète entre chaque. Une vidéo par départ ; lance l'enregistrement environ 3 s avant le « prêts ».
3. **Clap** : une personne frappe dans ses mains à la place du coup de pistolet, de façon visible et audible. Cela permet de mesurer le temps de poussée à partir du signal de départ.
4. Note pour chaque départ : réglages des blocs (distance du bloc avant et du bloc arrière à la ligne), ressenti, temps chronométré éventuel (main ou cellules), vent, chaussures.

**Sans blocs (départ trois appuis) ?** Même installation, même position du téléphone. Lance
l'analyse avec `sprintlab analyze <vidéo> --start three-point` : les mesures sans référence trois
appuis publiée sont comparées à la référence la plus proche (départ accroupi sans blocs, sinon
départs en blocs pour les premiers appuis), toujours signalée comme empruntée ; les angles de la
position de départ ne sont pas comparés.

**Toute la séance :** `sprintlab session data/raw/own/<date>/ --start three-point` analyse chaque
départ et donne ta régularité (écart-type, changement minimal réel) — il faut au moins 3 départs
concluants.

## 5. Transfert et contrôle
- Transfère les **fichiers originaux** (AirDrop avec l'option *Toutes les données de photos*, ou câble USB). **Jamais via WhatsApp ni un réseau social** : ils recompressent la vidéo et changent le fps.
- Range-les dans `data/raw/own/<AAAA-MM-JJ>/start_<n>.<ext>`. Ce dossier n'est jamais commité.
- Vérifie chaque fichier : `uv run sprintlab qc data/raw/own/<date>/start_1.mov`.
  - Verdict `fail` : corrige l'installation et refilme.
  - Lignes `warn` : elles indiquent quelles métriques auront une confiance réduite.

## 6. Profil athlète (une seule fois)
Copie `examples/athlete.example.yaml` dans `data/athlete.yaml` et remplis-le. Mesure les segments au mètre ruban, debout :
- **thigh** (cuisse) : du grand trochanter (bosse osseuse sur le côté de la hanche) jusqu'à l'interligne articulaire externe du genou ;
- **shank** (jambe) : de l'interligne externe du genou jusqu'à la malléole externe (os saillant à l'extérieur de la cheville) ;
- **foot** (pied) : du talon jusqu'au bout de l'orteil le plus long ;
- **trunk** (tronc) : du grand trochanter jusqu'à l'acromion (pointe de l'épaule) ;
- **leg** (membre inférieur) : du grand trochanter jusqu'au sol, pieds nus.

Valide le fichier avec `uv run sprintlab athlete`.
