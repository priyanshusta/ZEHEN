"""Her 3D toolbox, in real Blender: people and animals are one whole body in every movement, the same name again takes the old
one's place, and land, fire, smoke and a blast are built. Skipped where Blender isn't installed."""
import json
import subprocess
import tempfile
from pathlib import Path

from fake_desktop import z

CHECK = """
import json
def reach(ob):  # the longest edge in any of its poses: a body that tears has long ones
    ks = ob.data.shape_keys.key_blocks if ob.data.shape_keys else [None]
    return max(max((p[a] - p[b]).length for a, b in ((e.vertices[0], e.vertices[1]) for e in list(ob.data.edges)[::7])) for p in ([q.co for q in (k.data if k else ob.data.vertices)] for k in ks))
out = {}
for o in bpy.context.scene.objects:
    if o.type == "MESH" and o.name[:1] in "PA" and o.name[1:2] == "_":
        ks = o.data.shape_keys
        out[o.name] = [round(v, 2) for v in o.dimensions] + [len(ks.key_blocks) if ks else 1, round(min(v.co.z for v in o.data.vertices), 3), round(reach(o), 3)]
print("CHECK" + json.dumps(out))
"""


def run(script):
    exe = z.find_blender()
    if not exe:
        return print("ok   (no Blender on this PC: skipped)") or None
    tmp = Path(tempfile.mkdtemp())
    (tmp / "kit.py").write_text(z.BLENDER_KIT, encoding="utf-8")
    (tmp / "s.py").write_text("frames(60)\n" + script + CHECK, encoding="utf-8")
    r = subprocess.run([exe, "--background", "--factory-startup", "--python-expr", z.BLENDER_RUN, "--", str(tmp / "s.py"), str(tmp / "o.blend"), str(tmp / "kit.py")],
                       capture_output=True, encoding="utf-8", errors="replace", timeout=170)
    assert "ZEHEN_OK" in r.stdout, (r.stdout + r.stderr)[-1500:]
    return json.loads(next(x for x in r.stdout.splitlines() if x.startswith("CHECK"))[5:])


def test_people_are_whole():
    acts = ("stand", "walk", "run", "wave", "sit", "dance", "fight", "jump")
    got = run("for i, a in enumerate(%r): person('P_' + a, at=(0, i * 2), action=a, kind=('man', 'woman', 'boy')[i %% 3], dress=a == 'dance')\nperson('P_walk', at=(3, 0), action='run', to=(9, 0))\n" % (acts,))
    if got is None:
        return
    assert set(got) == {"P_" + a for a in acts}, got  # the second P_walk took the first one's place: nobody is there twice
    for a, (x, y, h, poses, ground, longest) in got.items():
        assert 1.0 < h < 2.4 and abs(ground) < 0.01 and longest < 0.12, (a, x, y, h, ground, longest)  # on the ground, nothing torn
        assert poses > 1 or a == "P_sit", a


def test_animals_are_whole():
    kinds = ("dog", "cat", "horse", "lion", "elephant", "deer")
    got = run("for i, k in enumerate(%r): animal('A_' + k, k, at=(0, i * 4), action='walk')\n" % (kinds,))
    if got is None:
        return
    assert got["A_cat"][2] < got["A_dog"][2] < got["A_horse"][2] and got["A_elephant"][2] > 2.4, got
    for k, (x, y, h, poses, ground, longest) in got.items():
        assert poses == 8 and abs(ground) < 0.01 and longest < 0.25 * h, (k, got[k])


def test_land_and_effects():
    run("sky('#7fb0e0'); sun(4); land('Hill', size=200, height=60, trees=40, detail=90)\nperson('P_top', at=(5, 5))\nfire('F', at=(0, 0, 60)); smoke('S', n=6); blast(at=(0, -40, 10), size=2, frame=20)\n"
        "assert top(0, 0) > 10 and abs(D.objects['P_top'].location.z - top(5, 5)) < 0.01  # they stand on the land\n"
        "camera(at=(0, -90, 30)); assert sum(o.type == 'CAMERA' for o in bpy.context.scene.objects) == 1\n")


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok  ", name[5:].replace("_", " "), flush=True)
