"""Construit la maquette (arcachon.glb + arcachon.js pour la page) depuis data/arcachon_osm.json.

Unités : mètres. Repère glTF : X = est, Y = hauteur, Z = sud.
Dépendances : numpy, shapely >= 2.1.
"""
import base64, json, math, pathlib, random, struct

import numpy as np
import shapely
from shapely.geometry import LineString, MultiLineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union
from shapely.prepared import prep

ROOT = pathlib.Path(__file__).resolve().parent.parent
LAT0, LON0, HALF = 44.6545, -1.1555, 1500.0  # cadrage : le port en haut, la mer à droite
KX, KY = 111320 * math.cos(math.radians(LAT0)), 111320.0
FRAME = box(-HALF, -HALF, HALF, HALF)
random.seed(7)

els = json.loads((ROOT / "data" / "arcachon_osm.json").read_bytes())["elements"]


def xy(geom):
    return [((p["lon"] - LON0) * KX, (p["lat"] - LAT0) * KY) for p in geom]


def polys(g):
    """Tous les polygones d'une géométrie quelconque."""
    if g.is_empty:
        return
    if g.geom_type == "Polygon":
        yield g
    elif hasattr(g, "geoms"):
        for part in g.geoms:
            yield from polys(part)


def areas(e):
    """Surfaces d'un way fermé ou d'une relation multipolygone."""
    if e["type"] == "way":
        pts = xy(e.get("geometry", []))
        if len(pts) >= 4 and pts[0] == pts[-1]:
            yield from polys(shapely.make_valid(Polygon(pts)))
    elif e["type"] == "relation":
        lines = {"outer": [], "inner": []}
        for m in e.get("members", []):
            if m["type"] == "way" and m.get("geometry"):
                lines["inner" if m.get("role") == "inner" else "outer"].append(LineString(xy(m["geometry"])))
        outer = unary_union(list(polygonize(unary_union(lines["outer"]))))
        inner = unary_union(list(polygonize(unary_union(lines["inner"]))))
        yield from polys(outer.difference(inner))


def collect(test):
    return [p for e in els if e["type"] != "node" and test(e.get("tags", {})) for p in areas(e)]


def union(parts, simplify=1.5):
    return unary_union(parts).intersection(FRAME).simplify(simplify) if parts else Polygon()


# ---------- terre / mer : le trait de côte OSM a la terre à sa gauche ----------
coast = [LineString(xy(e["geometry"])) for e in els if e.get("tags", {}).get("natural") == "coastline"]
faces = list(polygonize(unary_union([unary_union(coast).intersection(FRAME), FRAME.boundary])))
probes = []
for line in coast:
    c = list(line.coords)
    for (ax, ay), (bx, by) in zip(c, c[1:]):
        d = math.hypot(bx - ax, by - ay)
        if d > 0.5:
            nx, ny = -(by - ay) / d, (bx - ax) / d
            mx, my = (ax + bx) / 2, (ay + by) / 2
            probes += [(Point(mx + nx * .3, my + ny * .3), 1), (Point(mx - nx * .3, my - ny * .3), -1)]
tree = shapely.STRtree([p for p, _ in probes])
land_faces = [f for f in faces if sum(probes[i][1] for i in tree.query(f, predicate="contains")) > 0]
if not land_faces:
    raise SystemExit("Aucune terre trouvée : trait de côte incomplet.")
inland_water = union(collect(lambda t: t.get("natural") == "water"))
land = unary_union(land_faces).difference(inland_water).simplify(1.5)

# ---------- couches ----------
sand = union(collect(lambda t: t.get("natural") in ("beach", "sand"))).difference(land.buffer(-1))
woods = union(collect(lambda t: t.get("natural") in ("wood", "scrub") or t.get("landuse") == "forest")).intersection(land)
parks = union(collect(lambda t: t.get("leisure") in ("park", "garden") or t.get("landuse") in
                      ("grass", "meadow", "recreation_ground", "village_green", "cemetery"))).intersection(land)
pitches = [p for p in collect(lambda t: t.get("leisure") == "pitch") if p.intersects(land) and p.area > 150]
paved = union(collect(lambda t: t.get("landuse") in ("industrial", "commercial") or t.get("amenity") == "parking")).intersection(land)

pier_parts = []
for e in els:
    t = e.get("tags", {})
    kind = t.get("man_made")
    if kind not in ("pier", "breakwater", "groyne"):
        continue
    found = list(areas(e))
    if found:
        pier_parts += found
    elif e["type"] == "way":
        width = {"breakwater": 14, "groyne": 6, "pier": 4.5}[kind]
        pier_parts.append(LineString(xy(e["geometry"])).buffer(width / 2, cap_style="flat", join_style="mitre"))
piers = union(pier_parts, 0.6)

WIDTH = {"motorway": 16, "trunk": 14, "primary": 13, "secondary": 11, "tertiary": 10, "residential": 7,
         "unclassified": 7, "living_street": 6, "pedestrian": 6, "service": 4}
roads = []
for e in els:
    t = e.get("tags", {})
    w = WIDTH.get(t.get("highway"), 9 if t.get("railway") == "rail" else None)
    if w and e["type"] == "way" and not t.get("tunnel"):
        roads.append(LineString(xy(e["geometry"])).buffer(w / 2, quad_segs=2))
roads = union(roads, 1.0).intersection(land)

buildings = []
for e in els:
    t = e.get("tags", {})
    if "building" not in t or e["type"] == "node":
        continue
    for p in areas(e):
        p = p.intersection(FRAME).simplify(1.2)
        for q in polys(p):
            if q.area < 18:
                continue
            try:
                h = float(t.get("height", "").replace("m", "").strip())
            except ValueError:
                try:
                    h = float(t["building:levels"]) * 3 + 1.5
                except (KeyError, ValueError):
                    h = 5.5 + min(q.area, 1500) / 300 + random.random() * 1.5
            buildings.append((q, min(h, 35)))

# ---------- arbres : relevés OSM, bois, parcs, puis jardins (indicatifs) ----------
blocked = unary_union([b for b, _ in buildings] + pitches).buffer(3)
blocked = prep(unary_union([blocked, roads.buffer(1.5), paved]))
trees = [xy([e])[0] for e in els if e["type"] == "node" and e.get("tags", {}).get("natural") == "tree"]


def scatter(area, step, keep=1.0):
    inside = prep(area)
    y = -HALF + step / 2
    while y < HALF:
        x = -HALF + step / 2
        while x < HALF:
            if random.random() < keep:
                p = Point(x + random.uniform(-.4, .4) * step, y + random.uniform(-.4, .4) * step)
                if inside.contains(p) and not blocked.contains(p):
                    trees.append((p.x, p.y))
            x += step
        y += step


green = unary_union([woods, parks])
scatter(woods, 13)
scatter(parks, 19, .8)
scatter(land.buffer(-12).difference(green), 21, .4)
trees = [t for t in trees if abs(t[0]) < HALF - 6 and abs(t[1]) < HALF - 6]


# ---------- maillage ----------
class Mesh:
    def __init__(self, color):
        self.color, self.v, self.i, self.n = color, [], [], 0

    def add(self, verts, tris):
        self.v.append(np.asarray(verts, "f4"))
        self.i.append(np.asarray(tris, "u4") + self.n)
        self.n += len(verts)

    def prism(self, geom, y0, y1, walls=True):
        """Extrude une surface du plan (est, nord) entre les hauteurs y0 et y1."""
        for p in polys(geom):
            if p.area < 1:
                continue
            p = shapely.geometry.polygon.orient(p, 1.0)
            index, verts, tris = {}, [], []

            def vid(x, y, h):
                key = (round(x, 2), round(y, 2), h)
                if key not in index:
                    index[key] = len(verts)
                    verts.append((x, h, -y))
                return index[key]

            for t in shapely.constrained_delaunay_triangles(p).geoms:
                c = list(t.exterior.coords)[:3]
                area2 = (c[1][0] - c[0][0]) * (c[2][1] - c[0][1]) - (c[2][0] - c[0][0]) * (c[1][1] - c[0][1])
                if area2 < 0:
                    c.reverse()
                tris.append([vid(x, y, y1) for x, y in c])
            if walls:
                for ring in [p.exterior, *p.interiors]:
                    c = list(ring.coords)
                    for (ax, ay), (bx, by) in zip(c, c[1:]):
                        a0, b0 = vid(ax, ay, y0), vid(bx, by, y0)
                        a1, b1 = vid(ax, ay, y1), vid(bx, by, y1)
                        tris += [[a0, b0, b1], [a0, b1, a1]]
            if tris:
                self.add(verts, tris)


M = {name: Mesh(color) for name, color in {
    "mer": "#a9c9c8", "courbes": "#93bfae", "sable": "#b9b6ab", "terre": "#a9aaa2", "amenagements": "#8e8f8b",
    "parcs": "#7fb98a", "bois": "#4f9a63", "routes": "#d9d9d2", "terrains": "#5fbf74", "lignes": "#eef5ee",
    "pontons": "#d8d8d2", "batiments": "#fbfaf6", "arbres": "#2f8a4c", "cadre": "#17181a"}.items()}

M["mer"].prism(FRAME, -30, 0, walls=False)
for dist in (190, 450, 800):  # courbes décoratives au large (ce n'est pas la bathymétrie)
    ring = land.buffer(dist).simplify(25).boundary.intersection(FRAME.buffer(-8))
    M["courbes"].prism(ring.buffer(3.5, quad_segs=2), 0, 1.2, walls=False)
M["sable"].prism(sand, 0, 4)
M["terre"].prism(land, 0, 8)
M["amenagements"].prism(paved, 8, 8.5, walls=False)
M["parcs"].prism(parks.difference(woods), 8, 9)
M["bois"].prism(woods, 8, 9.4)
M["routes"].prism(roads, 8, 10, walls=False)
for p in pitches:
    M["terrains"].prism(p, 8, 10.6)
    rect = p.minimum_rotated_rectangle
    if p.area > 900:
        inner = rect.buffer(-4, join_style="mitre")
        M["lignes"].prism(inner.boundary.buffer(1.1, join_style="mitre").intersection(p), 8, 11, walls=False)
M["pontons"].prism(piers.difference(land), 0, 5)
for p, h in buildings:
    M["batiments"].prism(p, 8, 8 + h * 2.0)

octa = np.array([(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)], "f4")
faces_o = [(2, 4, 0), (2, 0, 5), (2, 5, 1), (2, 1, 4), (3, 0, 4), (3, 5, 0), (3, 1, 5), (3, 4, 1)]
for x, y in trees:
    r = random.uniform(4.2, 6.5)
    M["arbres"].add(octa * (r, r * 1.35, r) + (x, 8 + r * 1.2, -y), faces_o)

outer = box(-HALF - 75, -HALF - 75, HALF + 75, HALF + 75)
M["cadre"].prism(outer.difference(FRAME), -40, 130)
M["cadre"].prism(FRAME, -40, -30, walls=False)


# ---------- écriture GLB (positions seules : ombrage à facettes, fichier léger) ----------
def linear(hexa):
    c = [int(hexa[k:k + 2], 16) / 255 for k in (1, 3, 5)]
    return [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c] + [1]


gltf = {"asset": {"version": "2.0", "copyright": "Données © contributeurs OpenStreetMap (ODbL)"},
        "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [],
        "accessors": [], "bufferViews": []}
blob = bytearray()


def view(data, target):
    gltf["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), "target": target})
    blob.extend(data)
    blob.extend(b"\0" * (-len(blob) % 4))
    return len(gltf["bufferViews"]) - 1


for name, m in M.items():
    if not m.v:
        continue
    v, i = np.concatenate(m.v), np.concatenate(m.i).ravel()
    a = len(gltf["accessors"])
    gltf["accessors"] += [
        {"bufferView": view(v.tobytes(), 34962), "componentType": 5126, "count": len(v), "type": "VEC3",
         "min": v.min(0).tolist(), "max": v.max(0).tolist()},
        {"bufferView": view(i.tobytes(), 34963), "componentType": 5125, "count": len(i), "type": "SCALAR"}]
    k = len(gltf["meshes"])
    gltf["materials"].append({"name": name, "pbrMetallicRoughness":
                              {"baseColorFactor": linear(m.color), "metallicFactor": 0, "roughnessFactor": .9}})
    gltf["meshes"].append({"name": name, "primitives": [{"attributes": {"POSITION": a}, "indices": a + 1, "material": k}]})
    gltf["nodes"].append({"name": name, "mesh": k})
    gltf["scenes"][0]["nodes"].append(k)

gltf["buffers"] = [{"byteLength": len(blob)}]
head = json.dumps(gltf, separators=(",", ":")).encode()
head += b" " * (-len(head) % 4)
glb = (struct.pack("<III", 0x46546C67, 2, 28 + len(head) + len(blob))
       + struct.pack("<II", len(head), 0x4E4F534A) + head
       + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))
(ROOT / "arcachon.glb").write_bytes(glb)
(ROOT / "arcachon.js").write_text('window.ARCACHON_GLB="' + base64.b64encode(glb).decode() + '";', "ascii")
print(f"bâtiments {len(buildings)}, arbres {len(trees)}, terrains {len(pitches)}, "
      f"terre {land.area / 1e6:.1f} km², GLB {len(glb) / 1e6:.1f} Mo")
