"""Compare photographed gate fronts. All locations and transcriptions are manual evidence."""
from __future__ import annotations

from datetime import date, datetime
from itertools import pairwise, product
from math import hypot, isfinite, sqrt
from statistics import median

from homereach.transport.gtfs import require

TARGET = "H7-H8"
LONG = "H1-H10"
FIVE = ("B1-B5", "M1-M5")
# Roles identify views, not gates. Neither a calendar date nor a code is a join key.
PHOTOS = {
    "H110_7078": ("long", {"to_rail": 9}),
    "H110_7238": ("long_end", {"reverse_end": 4}),
    "H111_7954": ("split", {"bakery": 5, "middle": 5}),
    "H111_8202": ("divider", {"rail_ends": 2}),
    "H111_8219": ("shop", {"seven": 7}),
    "H112_8807": ("wall", {"seven": 7}),
    "H117_7048": ("dusk", {"middle": 5}),
}


def ordered(xs):
    return all(isfinite(x) for x in xs) and all(a < b for a, b in pairwise(xs))


def fit(template, xs):
    """Fit a line projectivity using fixed ends and the median interior odds ratio.

    Template order is increasing. The photograph may run in either direction.
    Return the predictor as well as an RMS over all points, including the ends.
    """
    require(len(xs) == len(template) >= 4 and ordered(template)
            and (ordered(xs) or ordered(xs[::-1])), "Check corresponding panel order.")
    lo, hi = template[0], template[-1]
    left, right = xs[0], xs[-1]
    k = median((u - lo) / (hi - u) * (right - x) / (x - left)
               for u, x in zip(template[1:-1], xs[1:-1], strict=True))
    require(isfinite(k) and k > 0, "Invalid perspective.")

    def predict(u):
        return left + (right - left) * (u - lo) / ((u - lo) + k * (hi - u))

    errors = [predict(u) - x for u, x in zip(template, xs, strict=True)]
    return hypot(*errors) / sqrt(len(errors)), predict


def omission(templates, xs):
    """Keep both row ends and omit exactly one interior position."""
    errors = [fit(t, xs)[0] for t in templates]
    first, next_best = sorted(range(len(errors)), key=errors.__getitem__)[:2]
    return first, errors, errors[next_best] - errors[first]


def corners(xs, delta):
    for signs in product((-delta, delta), repeat=len(xs)):
        yield [x + dx for x, dx in zip(xs, signs, strict=True)]


def corner_test(templates, xs, best, delta):
    same = 0
    for shifted in corners(xs, delta):
        first, _, margin = omission(templates, shifted)
        same += int(first == best and margin > 1e-9)
    return dict(shift_px=delta, same_unique_minimum=same, cases=2 ** len(xs))


def hidden_panel(template, xs):
    """Test an omitted panel and an alternative split of the unobserved span."""
    require(len(template) == 10 and ordered(template) and len(xs) == 9 and ordered(xs),
            "Expected ten historical positions and nine distinct fronts.")
    trials = [template[:j] + template[j + 1:] for j in range(1, len(template) - 1)]
    best, errors, margin = omission(trials, xs)
    j = best + 1  # zero-based template index, H2 is the first trial
    require(margin > 1e-9, "No unique omission under the historical template.")
    _, predict = fit(trials[best], xs)
    swapped = template[j - 1] + template[j + 1] - template[j]
    residuals = {f"H{i}": round(v, 3) for i, v in enumerate(errors, 2)}
    return dict(omitted=f"H{j + 1}", rms_px_by_omission=residuals, margin_px=round(margin, 3),
                historical_x_px=round(predict(template[j]), 1), swapped_x_px=round(predict(swapped), 1),
                corners=[corner_test(trials, xs, best, delta) for delta in (2, 5)])


def short_row(xs, sections, expected):
    # From the street the B and M order is reversed relative to the historical count.
    def score(coords):
        return {name: {scene: fit(v["base_fractions"], coords[::-1])[0]
                       for scene, v in sections[name]["views"].items()} for name in FIVE}

    def separates(scores):
        other = next(name for name in FIVE if name != expected)
        return max(scores[expected].values()) < min(scores[other].values())

    baseline = score(xs)
    require(separates(baseline), "Reassess the five-front comparison.")
    return dict(expected=expected, rms_px={k: {s: round(e, 3) for s, e in v.items()} for k, v in baseline.items()},
                corners=[dict(shift_px=delta, all_expected_fits_better=sum(
                    separates(score(shifted)) for shifted in corners(xs, delta)), cases=2 ** len(xs))
                    for delta in (2, 5)])


def compare_rows(views, controls, sections):
    long_x = views["long"]["to_rail"]
    targets = {scene: hidden_panel(v["base_fractions"], long_x)
               for scene, v in sections[LONG]["views"].items()}
    require(set(targets) == {"C20", "C37"} and all(v["omitted"] == "H7" for v in targets.values()),
            "Reassess the long row and what is visible.")
    short = {f"{role}_{group}": short_row(views[role][group], sections, expected)
             for role, group, expected in (("split", "bakery", FIVE[0]), ("split", "middle", FIVE[1]),
                                          ("dusk", "middle", FIVE[1]))}
    sevens = {}
    for role in ("shop", "wall"):
        xs = views[role]["seven"]
        sevens[role] = {scene: dict(inward=round(fit(controls[scene]["x"], xs)[0], 3),
                                   reversed=round(fit(controls[scene]["x"], xs[::-1])[0], 3))
                        for scene in ("C27", "C28")}
    end_error, _ = fit(long_x[1:5], views["long_end"]["reverse_end"][::-1])
    return dict(long_row=targets, reverse_end_rms_px=round(end_error, 3),
                five_front_comparison=short, seven_front_rms_px=sevens)


def inspect_labels(photo):
    """Keep incomplete plates out of the exact-string comparison."""
    width, height = photo["size"]
    seen = {}
    previous_right = 0
    anchors = [x for xs in photo["rows"].values() for x in (xs[0], xs[-1])]
    if photo["role"] == "long":
        # A third label beyond the rail lies outside the nine-front fit.
        anchors.append(None)
    if photo["role"] in ("long_end", "dusk"):
        anchors = []
    for item, anchor in zip(photo["labels"], anchors, strict=True):
        left, top, right, bottom = item["box"]
        require(previous_right <= left < right <= width and 0 <= top < bottom <= height,
                "Require separate, ordered label boxes inside the image.")
        require(anchor is None or left <= anchor < right, "Label box misses the panel.")
        previous_right = right
        text = item["read"]
        if text is not None:
            require(text in ("EG-140", "EG-142"), "Unreviewed equipment text.")
            seen.setdefault(text, []).append(item["position"])
    return seen


def read_view(photo, role, counts, reviewed):
    day = datetime.fromisoformat(photo["exif_local"]).date()
    require(day.isoformat() == photo["gallery_day"] and day <= reviewed, "Check EXIF and gallery dates.")
    require(photo["role"] == role and photo["size"] == [1920, 1280], "Check photograph and viewpoint.")
    rows = photo["rows"]
    require({k: len(v) for k, v in rows.items()} == counts and
            all(ordered(v) and 0 <= v[0] and v[-1] < photo["size"][0] for v in rows.values()),
            "Check panel counts and image coordinates.")
    return day, rows


def photo_review(data, service_date):
    require(set(data["photos"]) == set(PHOTOS) and data["operator_lane_crosswalk"] is None,
            "Review the photograph inventory or a new operator record.")
    views, dates, complete, repeated = {}, {}, {}, {}
    service = date.fromisoformat(service_date)
    reviewed = date.fromisoformat(data["reviewed_on"])
    for key, (role, counts) in PHOTOS.items():
        photo = data["photos"][key]
        day, views[role] = read_view(photo, role, counts, reviewed)
        dates[key] = dict(role=role, gallery_day=day.isoformat(), days_from_service=(day - service).days)
        readings = inspect_labels(photo)
        if readings:
            complete[key] = readings
        duplicates = {code: pts for code, pts in readings.items() if len(pts) > 1}
        if duplicates:
            repeated[key] = duplicates
    require(complete == {"H111_7954": {"EG-140": ["bakery divider"]},
                         "H111_8219": {"EG-142": ["left"]},
                         "H112_8807": {"EG-142": ["left", "right"]}},
            "Recheck complete readings and their positions.")
    same_day = sum(d["days_from_service"] == 0 for d in dates.values())
    require(same_day == 0, "Review new service-day evidence.")
    return views, dict(photographs=dates, complete_readings=complete, repeated_in_one_frame=repeated,
                       service_date_photos=same_day)


def review(prior, data):
    require(prior["tactile_candidate"] == prior["sections"][LONG]["candidate"] == TARGET
            and prior["intervals"]["H10-H11"] == prior["intervals"]["M5-B1"] == "rail"
            and prior["housing_counts"] == {"H": 14, "M": 5, "B": 5}, "Check historical row anchors.")
    views, evidence = photo_review(data, prior["service_date"])
    hotspots = {k: v["tour_hotspot"] for k, v in prior["markers"][TARGET].items()}
    return dict(**evidence, **compare_rows(views, data["tour_controls"], prior["sections"]),
                tactile_candidate=TARGET, tour_hotspots=hotspots,
                archived_fence_offset_m=prior["comparisons"][0]["opening_to_fence_m"],
                observed_target_code=None, operator_crosswalk_verified=False, dated_boundary_verified=False,
                outbound_on_service_date_verified=False)
