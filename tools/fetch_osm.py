"""Télécharge l'extrait OpenStreetMap d'Arcachon (Overpass) dans data/arcachon_osm.json."""
import pathlib, requests

BBOX = "44.6350,-1.1850,44.6730,-1.1320"  # sud, ouest, nord, est (~4,2 km de côté)
Q = f"""[out:json][timeout:180][bbox:{BBOX}];
(
  way["building"]; relation["building"];
  way["highway"]; way["railway"="rail"];
  way["natural"~"^(coastline|water|wood|scrub|beach|sand)$"]; relation["natural"~"^(water|wood|beach|sand)$"];
  way["landuse"~"^(forest|grass|meadow|recreation_ground|village_green|cemetery|industrial|commercial)$"];
  relation["landuse"~"^(forest|grass)$"];
  way["leisure"~"^(park|garden|pitch|marina|track)$"]; relation["leisure"~"^(park|garden|marina)$"];
  way["man_made"~"^(pier|breakwater|groyne)$"]; relation["man_made"~"^(pier|breakwater)$"];
  way["amenity"="parking"];
  node["natural"="tree"];
);
out geom;"""

out = pathlib.Path(__file__).resolve().parent.parent / "data" / "arcachon_osm.json"
r = requests.post("https://overpass-api.de/api/interpreter", data={"data": Q},
                  headers={"User-Agent": "maquette-3d/1.0"}, timeout=240)
r.raise_for_status()
out.write_bytes(r.content)
print(len(r.content), "octets,", len(r.json()["elements"]), "éléments")
