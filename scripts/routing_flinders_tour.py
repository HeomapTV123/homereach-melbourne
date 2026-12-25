"""Re-extract a small, attributed set of observations from Metro's public tour.

This optional local replay never downloads or redistributes the panoramas.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

from homereach.transport.gtfs import require, sha256_file

BASE = "https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/"
INDEX = "64510a92f838ba3fc542a295013b65a10d8130f9e230807ab24f4fa84b49b2e0"
MESSAGES = "01cfbb8181be9019bfa3db3f9a10666587c29ffc21be3cc0f4a18b4dc202b907"

# Desktop cube faces, front/right/back/left/up/down numbered 0..5.
FACES = {
    "P9-16": "15", "C13": "0", "C14": "015", "C15": "0125", "C16": "0235",
    "C43": "135", "C17": "0235", "C18": "0125", "C19": "03", "C21": "23",
    "C20": "013", "C37": "013", "C35": "3", "C36": "025", "C31": "23",
    "C38": "12", "C22": "3", "C30": "3", "C24": "3", "C25": "0", "C27": "2", "C28": "1",
}
THRESHOLDS = (132, 154, 176)
# Half-open rectangles on the original 2048 x 2048 pictures. The region
# stops before the next barrier group. Read from the ATM end in both views.
SAMPLES = {
    "C20": (3, "green", (864, 1050, 1360, 1265)),
    "C37": (1, "red", (1010, 1050, 1370, 1265)),
}


def _xml(path, digest):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, f"Different tour source: {path.name}")
    return ElementTree.fromstring(data)


def lamp_centres(rgb, colour, threshold):
    """Return x in tenths of a pixel. Require nine distinct indicator clusters."""
    import numpy as np

    red, green, blue = rgb.astype(np.int16).transpose(2, 0, 1)
    if colour == "green":
        mask = (green > threshold) & (green > red + 74) & (green > blue + 15)
    else:
        require(colour == "red", "Unknown indicator colour.")
        mask = (red > threshold) & (red > green + 83) & (red > blue + 45)
    columns = np.flatnonzero(mask.sum(axis=0) >= 2)
    runs = np.split(columns, np.flatnonzero(np.diff(columns) > 2) + 1)
    require(len(runs) == 9, "Expected nine separated indicator lights.")
    centres = []
    for run in runs:
        left, right = run[0], run[-1] + 1
        xs = np.nonzero(mask[:, left:right])[1]
        centres.append(round(10 * (int(xs.sum()) / len(xs) + int(left))))
    return centres if colour == "green" else centres[::-1]


def _sample(path, colour, box):
    import numpy as np
    from PIL import Image

    with Image.open(path) as photo:
        require(photo.size == (2048, 2048) and photo.mode == "RGB", "Review cube dimensions.")
        x0, y0, x1, y1 = box
        crop = np.asarray(photo)[y0:y1, x0:x1]
    return {str(t): [10 * box[0] + x for x in lamp_centres(crop, colour, t)] for t in THRESHOLDS}


def extract(directory):
    """Read the two exact XML files and the selected faces in their original subfolders."""
    folder = Path(directory)
    root = _xml(folder / "index.xml", INDEX)
    text = {t.get("name"): t.text for t in _xml(folder / "index_messages_en.xml", MESSAGES).findall("data")}
    names = {s.attrib["name"]: text["en_" + s.attrib["titleid"]] for s in root.findall("scene")}
    by_name = {names[s.attrib["name"]]: s for s in root.findall("scene")}
    concourse = {name for name, s in by_name.items() if text["en_" + s.attrib["group"] + "_title"] == "Concourse"}
    require(len(names) == len(by_name) == 272 and len(concourse) == 41, "Review station scene inventory.")

    scenes, samples = {}, {}
    for name in sorted(concourse | {"P9-16"}):
        scene = by_name[name]
        links, markers = [], {}
        for spot in scene.findall("hotspot"):
            if "ath" not in spot.attrib:
                continue
            target = names.get(spot.get("linktarget"))
            if target in FACES:
                links.append(target)
            label = text.get("en_" + spot.attrib["name"] + "_tooltip")
            if label == "Wide Barrier":
                require(name in FACES, "Unreviewed wide barrier view.")
            if label in ("Wide Barrier", "Directional Tactiles", "To Platform 8 & 9", "To Concourse"):
                key = spot.attrib["name"].removeprefix("spotpoint")
                markers[key] = [label, float(spot.attrib["ath"]), float(spot.attrib["atv"])]
        if name not in FACES:
            continue
        image = scene.find("image[@devices='desktop.or.html5']")
        require(image is not None and image.get("type") == "CUBE", "Expected a cube panorama.")
        subdir = image[0].attrib["url"].split("/")[0]
        hashes = {}
        for face in FACES[name]:
            src = image[int(face)].attrib["url"]
            require(src == f"{subdir}/html5/{face}.jpg", "Unexpected cube URL.")
            hashes[face] = sha256_file(folder / src)
        scenes[name] = dict(pano=scene.attrib["name"], directory=subdir, faces=hashes,
                            links=sorted(links), markers=markers)
        if name in SAMPLES:
            face, colour, box = SAMPLES[name]
            path = folder / subdir / "html5" / f"{face}.jpg"
            samples[name] = _sample(path, colour, box)
            require(sha256_file(path) == hashes[str(face)], "Gate image changed during sampling.")
    return dict(schema_version=1, publisher="Metro Trains Melbourne, Flinders Street virtual tour via Turbo360",
                tour_index="https://www.metrotrains.com.au/station-accessibility-features/virtual-station-tours/",
                base=BASE, index_sha256=INDEX, messages_sha256=MESSAGES, build_year=2021, capture_date=None,
                scene_count=len(names), concourse_count=len(concourse),
                marker_fields=["label", "horizontal_degrees", "vertical_degrees"],
                scenes=scenes, lamp_x_tenths_px=samples)
