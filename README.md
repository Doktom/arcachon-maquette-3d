# Arcachon en relief

Tableau 3D léger d'Arcachon (carré d'environ 3 km, port en haut), dans un cadre noir.

**Voir la maquette : https://doktom.github.io/arcachon-maquette-3d/**

- `index.html` : visionneuse (Three.js chargé depuis jsDelivr, connexion nécessaire).
- `arcachon.glb` : le modèle 3D seul. Unités en mètres.
- `arcachon.js` : le même modèle, embarqué pour la page.

## Lancer

    python -m http.server 8781

puis http://localhost:8781

## Régénérer

    python tools/fetch_osm.py   # crée data/ (non versionné), avant le premier build
    python tools/build.py       # numpy, shapely >= 2.1

Cadrage, couleurs et exagération des hauteurs se règlent dans `tools/build.py`.

## Données et limites

- © contributeurs OpenStreetMap, licence ODbL (mention à conserver).
- Hauteurs des bâtiments multipliées par 2 ; estimées quand OSM ne les donne pas.
- Une partie des arbres (jardins, bois, parcs) est placée au hasard.
- Les courbes au large sont décoratives, ce n'est pas la bathymétrie.
- Terrain plat (pas de relief du sol).
