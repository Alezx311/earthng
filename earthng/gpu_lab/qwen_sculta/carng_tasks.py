"""Пише завдання для Qwen4 з parts.json: одна деталь Гольфа — один файл tasks/<id>.md.

python3 carng_tasks.py parts.json OUT_DIR
Розміри й матеріали беруться з моделі сайту, опис форми — коротка підказка нижче.
Осі моделі: X — ширина машини (вліво-вправо), Y — довжина (вперед-назад), Z — вгору.
"""
import json
import pathlib
import sys

PARTS = {
    "shape_golf1_wheel_F": "Road wheel of a 1983 VW Golf MK1: rim barrel with bead flanges on both edges, a wheel face with "
                           "4 bolt holes on a 100 mm circle and a centre bore, a chrome trim ring on the outer face. "
                           "Rotation axis is X.",
    "shape_golf1_tyre_F": "Tyre for that wheel: a ring with a flat tread band, rounded shoulders and sidewalls, and an inner "
                          "opening of about 390 mm for the rim. Shallow tread grooves around the band are a plus. Rotation axis is X.",
    "prop_golf1_steer": "Sport steering wheel: wooden rim 360 mm across, three aluminium spokes with round holes, a central "
                        "hub with a horn pad. The wheel lies flat in the XY plane; Z is its thickness.",
    "spin_FL": "Front brake disc with its hub: a disc 238 mm across with a centre hat that sticks out along X, 4 wheel studs "
               "on a 100 mm circle. Rotation axis is X.",
    "prop_golf1_shifter": "Gear lever: a leather gaiter (boot) at the bottom, a satin metal stick coming out of it and a round "
                          "knob on top. Height is Z.",
    "prop_golf1_pedal0": "Car pedal: a flat steel arm that bends down from a pivot tube at the top to a rubber pad with "
                         "ribs at the bottom. The pad faces the driver (negative Y side). Height is Z.",
    "prop_golf1_p_wip1": "Windscreen wiper arm, satin black: a pivot cap and spring housing at one end, a thin flat arm and a "
                         "hook at the far end. It lies along X, tilted, so it also spans some Y and Z.",
    "prop_golf1_stalk_light": "Steering column stalk (light switch): a round lever 147 mm long along X that tapers from about "
                              "28 mm at the mounting block to about 18 mm, with a ribbed rotating end cap.",
}


def main():
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    out = pathlib.Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    by_id = {p["id"]: p for p in data["parts"]}
    order = []
    for pid, hint in PARTS.items():
        p = by_id.get(pid)
        if not p:
            print("missing in model:", pid)
            continue
        sx, sy, sz = p["size_mm"]
        budget = max(2000, min(20000, int(p["tris"] * 1.5)))
        text = (
            f"Build one part of a car as ONE watertight solid in Sculta. Units: millimetres.\n\n"
            f"Part: {pid} ({data['meta'].get('name')}).\n{hint}\n\n"
            f"Bounding box of the original part: X {sx:.0f} mm, Y {sy:.0f} mm, Z {sz:.0f} mm. "
            f"Match it within 3 mm on each axis. Centre the part at the origin.\n"
            f"Materials of the original: {', '.join(p['materials'])} (name your mat() after them).\n"
            f"Keep it under {budget} faces.\n\n"
            f"When the eval report passes (WT=ok, one solid, sizes match), export with the export tool:\n"
            f"- {pid}.glb\n- {pid}.png (4-view render)\n- {pid}.sculta (the final script)\n"
            f"into the project root. Then answer with the final sizes from the report.\n"
        )
        (out / f"{pid}.md").write_text(text, encoding="utf-8")
        (out / f"{pid}.json").write_text(json.dumps(p), encoding="utf-8")
        order.append(pid)
    (out / "order.txt").write_text("\n".join(order) + "\n", encoding="utf-8")
    print(f"{len(order)} tasks in {out}")


main()
