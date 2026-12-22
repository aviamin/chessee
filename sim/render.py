"""Render frames of the simulated game with Blender (Cycles).

python render.py <view> <out_dir> --times 0,3.1        stills at those seconds
python render.py <view> <out_dir> --part 0/4           every 4th frame from 0
"""
import argparse
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # must come before bmesh
import bmesh
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

from game import FPS, HEIGHT, Game

# set, elevation above the table, compass turn (0 = behind White), distance, light
VIEWS = {
    "wood_high":  ("wood", 68, 8, 17.5, "lamp"),
    "wood_side":  ("wood", 48, 82, 18, "window"),
    "wood_low":   ("wood", 32, -14, 18, "lamp"),
    "green_high": ("green", 66, -10, 17, "window"),
    "green_corner": ("green", 47, 40, 18.5, "lamp"),
    "green_low":  ("green", 32, 80, 18, "window"),
}
# The same, then a game and the ways it goes wrong. "bump": someone knocks the phone.
# "phone": encode.py makes the brightness jump and the focus hunt around each hand.
MESSY = {
    "messy1": ("close", 45, 20, 17.5, "lamp", "gambit", ("slide", "offset")),
    "messy2": ("green", 36, -50, 18, "window", "promote", ("fast", "phone")),
    "messy3": ("wood", 55, 180, 17.5, "lamp", "trades", ("rest", "nudge")),
    "messy4": ("green", 40, 100, 18, "lamp", "trades", ("bump", "phone", "slide")),
    "test1": ("close", 34, 160, 18, "window", "promote_black", ("slide", "offset", "fast", "nudge", "rest", "bump", "phone")),
    "test2": ("green", 42, -35, 18, "lamp", "najdorf", ("slide", "offset", "fast", "nudge", "rest", "bump", "phone")),
}
VIEWS.update({name: v[:5] for name, v in MESSY.items()})
SEEDS = {name: i + 1 for i, name in enumerate(VIEWS)}

PROFILES = {  # (radius, height) from the bottom up, before the topper
    "P": [(.27, 0), (.28, .07), (.24, .13), (.2, .17), (.13, .27), (.09, .46), (.16, .51), (.16, .54), (.08, .56)],
    "R": [(.32, 0), (.33, .09), (.28, .16), (.23, .2), (.18, .32), (.16, .64), (.23, .7), (.24, .73), (.24, .98), (.16, .98), (.16, .88), (0, .88)],
    "N": [(.32, 0), (.33, .09), (.28, .16), (.24, .2), (.22, .28), (0, .3)],
    "B": [(.31, 0), (.32, .09), (.27, .16), (.21, .2), (.14, .34), (.1, .7), (.19, .76), (.19, .79), (.1, .81), (.15, .92), (.16, 1), (.12, 1.12), (.05, 1.21), (.055, 1.26), (0, 1.3)],
    "Q": [(.34, 0), (.35, .1), (.3, .18), (.23, .22), (.16, .38), (.11, .92), (.21, .98), (.21, 1.02), (.12, 1.05), (.15, 1.2), (.22, 1.4), (.17, 1.41), (.1, 1.45), (.07, 1.5), (.05, 1.55), (0, 1.56)],
    "K": [(.35, 0), (.36, .1), (.31, .18), (.24, .22), (.17, .4), (.12, 1.0), (.22, 1.07), (.22, 1.11), (.13, 1.14), (.16, 1.28), (.2, 1.46), (.12, 1.52), (0, 1.54)],
}
HORSE = [(-.2, .25), (-.24, .5), (-.2, .78), (-.1, 1.0), (.0, 1.1), (.03, 1.2), (.09, 1.1), (.2, 1.0),
         (.32, .83), (.36, .74), (.3, .67), (.22, .7), (.1, .73), (.13, .62), (.2, .46), (.2, .25)]


def material(name, color, rough, wood=0.0, dark=None, scale=1.0, coat=0.0, skin=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, link = m.node_tree.nodes, m.node_tree.links.new
    b = n["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = .22
    if skin:
        b.inputs["Subsurface Weight"].default_value = .15
        b.inputs["Subsurface Radius"].default_value = (.2, .07, .04)
    if wood:
        co, info = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeObjectInfo")
        shift, stretch = n.new("ShaderNodeVectorMath"), n.new("ShaderNodeMapping")
        shift.operation = "MULTIPLY_ADD"
        shift.inputs[1].default_value = (1, 1, 1)
        spread = n.new("ShaderNodeMath")
        spread.operation = "MULTIPLY"
        spread.inputs[1].default_value = 90
        link(info.outputs["Random"], spread.inputs[0])
        link(co.outputs["Object"], shift.inputs[0])
        link(spread.outputs[0], shift.inputs[2])
        stretch.inputs["Scale"].default_value = (scale * 9, scale * .8, scale * 2)
        link(shift.outputs[0], stretch.inputs[0])
        noise, ramp = n.new("ShaderNodeTexNoise"), n.new("ShaderNodeValToRGB")
        noise.inputs["Detail"].default_value = 7
        noise.inputs["Distortion"].default_value = .8
        link(stretch.outputs[0], noise.inputs["Vector"])
        ramp.color_ramp.elements[0].position = .5 - .25 * wood
        ramp.color_ramp.elements[1].position = .5 + .25 * wood
        ramp.color_ramp.elements[0].color = (*dark, 1)
        ramp.color_ramp.elements[1].color = (*color, 1)
        link(noise.outputs[0], ramp.inputs[0])
        hue, vary = n.new("ShaderNodeHueSaturation"), n.new("ShaderNodeMapRange")
        vary.inputs["To Min"].default_value, vary.inputs["To Max"].default_value = .8, 1.15
        link(info.outputs["Random"], vary.inputs[0])
        link(vary.outputs[0], hue.inputs["Value"])
        link(ramp.outputs[0], hue.inputs["Color"])
        link(hue.outputs[0], b.inputs["Base Color"])
    return m


def add(name, mesh, mat, at=(0, 0, 0)):
    o = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(o)
    o.location = at
    if mat:
        mesh.materials.clear()
        mesh.materials.append(mat)
    return o


def mesh_of(bm, name, smooth=True):
    me = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    return me


def box(name, size, at, mat, bevel=.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Diagonal((*size, 1)))
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=3, affect="EDGES", profile=.5)
    return add(name, mesh_of(bm, name, False), mat, at)


def fused(bm, name, voxel, passes):
    """Melt overlapping shapes into one smooth skin."""
    o = add(name, mesh_of(bm, name), None)
    r = o.modifiers.new("r", "REMESH")
    r.mode, r.voxel_size, r.use_smooth_shade = "VOXEL", voxel, True
    s = o.modifiers.new("s", "SMOOTH")
    s.iterations, s.factor = passes, .5
    me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(o)
    return me


def piece_mesh(kind):
    bm = bmesh.new()
    prof = [bm.verts.new((r, 0, z)) for r, z in PROFILES[kind]]
    edges = [bm.edges.new(e) for e in zip(prof, prof[1:])]
    bmesh.ops.spin(bm, geom=prof + edges, cent=(0, 0, 0), axis=(0, 0, 1), angle=math.tau, steps=40)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    if kind == "P":
        bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16, radius=.165, matrix=Matrix.Translation((0, 0, .69)))
    if kind == "K":
        for size, z in (((.06, .05, .24), 1.63), ((.19, .05, .06), 1.66)):
            bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Translation((0, 0, z)) @ Matrix.Diagonal((*size, 1)))
    if kind == "R":
        cut = [f for f in bm.faces if f.calc_center_median().z > .97 and int((math.atan2(*f.calc_center_median().yx) + math.pi) / math.tau * 40) % 8 < 3]
        for v in {v for f in cut for v in f.verts}:
            v.co.z -= .09
    if kind == "N":
        head = bmesh.new()
        f = head.faces.new([head.verts.new((-.13, y, z)) for y, z in HORSE])
        g = bmesh.ops.extrude_face_region(head, geom=[f])
        bmesh.ops.translate(head, verts=[v for v in g["geom"] if isinstance(v, bmesh.types.BMVert)], vec=(.26, 0, 0))
        bmesh.ops.recalc_face_normals(head, faces=head.faces)
        me = fused(head, "horse", .025, 6)
        bm.from_mesh(me)
    me = mesh_of(bm, kind)
    me.set_sharp_from_angle(angle=math.radians(38))
    return me


def limb(bm, points):
    """A chain of balls; points are (x, y, z, radius)."""
    for a, b in zip(points, points[1:]):
        steps = max(2, int(math.dist(a[:3], b[:3]) / (min(a[3], b[3]) * .3)))
        for i in range(steps + 1):
            x, y, z, r = (p + (q - p) * i / steps for p, q in zip(a, b))
            bmesh.ops.create_icosphere(bm, subdivisions=2, radius=r, matrix=Matrix.Translation((x, y, z)))


def make_hand(name, skin, cloth):
    """Pinching right hand; the fingertips meet at the origin, the arm runs to -y."""
    bm = bmesh.new()
    limb(bm, [(.02, .13, 0, .11), (.08, .12, .42, .135), (.16, -.32, .85, .15), (.2, -1.0, .95, .18)])      # index
    limb(bm, [(.0, -.17, 0, .13), (-.12, -.42, .32, .15), (-.25, -.95, .55, .19), (-.1, -1.6, .75, .26)])     # thumb
    limb(bm, [(.27, .14, .18, .11), (.35, .1, .6, .135), (.42, -.4, 1.0, .15), (.45, -1.05, 1.0, .19)])       # middle
    limb(bm, [(.52, -.35, .25, .11), (.6, -.12, .55, .13), (.66, -.5, .95, .145), (.7, -1.1, .93, .18)])      # ring
    limb(bm, [(.74, -.7, .25, .095), (.84, -.45, .5, .11), (.88, -.75, .82, .125), (.9, -1.2, .84, .16)])     # little
    limb(bm, [(.2, -1.05, .9, .2), (.25, -1.9, .85, .3), (.42, -2.5, .85, .33)])
    limb(bm, [(.5, -1.1, .92, .2), (.45, -1.9, .87, .3), (.42, -2.5, .85, .33)])
    limb(bm, [(.86, -1.2, .82, .18), (.65, -1.9, .83, .28), (.45, -2.5, .85, .33), (.5, -4.6, 1.15, .47)])
    hand = add(name, fused(bm, name, .05, 5), skin)
    bm = bmesh.new()
    limb(bm, [(.47, -3.7, 1.03, .56), (.5, -5, 1.25, .66), (.6, -8, 1.9, .8), (.7, -13, 3.2, .95)])
    sleeve = add(name + "_sleeve", fused(bm, name + "_sleeve", .1, 3), cloth)
    sleeve.parent = hand
    return hand


def build(view, engine="CYCLES", samples=12, width=960):
    style, elev, turn, dist, light = VIEWS[view]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if style in ("wood", "close"):
        light_sq = material("maple", (.62, .4, .2), .35, 1, (.46, .27, .12), coat=.12)
        dark_sq = material("walnut", (.2, .085, .035), .35, 1, (.1, .04, .018), coat=.12)
        frame = material("frame", (.17, .07, .03), .3, 1, (.08, .03, .013), .4, coat=.3)
        white = material("boxwood", (.72, .48, .23), .3, .8, (.6, .37, .16), 1.2, coat=.3)
        black = material("rosewood", (.11, .04, .02), .28, .8, (.045, .017, .01), 1.2, coat=.3)
        table = material("desk", (.5, .5, .48), .55)
        if style == "close":     # pieces cut from nearly the same wood as the squares
            white = material("maple2", (.66, .44, .23), .35, .8, (.52, .32, .15), 1.2, coat=.15)
            black = material("walnut2", (.17, .07, .03), .35, .8, (.08, .033, .015), 1.2, coat=.15)
    else:
        light_sq = material("cream", (.76, .72, .55), .5)
        dark_sq = material("green", (.045, .2, .085), .5)
        frame = light_sq
        white = material("ivory", (.8, .74, .58), .25)
        black = material("black", (.014, .014, .016), .22)
        table = material("table", (.27, .13, .06), .4, 1, (.15, .065, .028), .15, coat=.2)
    box("table", (44, 30, 1), (0, 0, -.5 - (.06 if style == "green" else .45)), table)
    floor = box("floor", (200, 200, 1), (0, 0, -14), material("floor", (.2, .18, .16), .8))
    if style != "green":
        box("frame", (9.4, 9.4, .44), (0, 0, -.225), frame, .06)
    else:
        box("mat", (9.0, 9.0, .05), (0, 0, -.03), frame, .01)
        for i in range(8):
            for text, at in (("abcdefgh"[i], (i - 3.5, -4.25)), (str(i + 1), (-4.25, i - 3.5))):
                c = bpy.data.curves.new("t", "FONT")
                c.body, c.size, c.align_x, c.align_y = text, .3, "CENTER", "CENTER"
                c.materials.append(dark_sq)
                add_text = bpy.data.objects.new("t", c)
                add_text.location = (*at, .002)
                bpy.context.collection.objects.link(add_text)
    for f in range(8):
        for r in range(8):
            bm = bmesh.new()
            bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=.5)
            add("sq", mesh_of(bm, "sq", False), light_sq if (f + r) % 2 else dark_sq, (f - 3.5, r - 3.5, 0))

    game = Game(SEEDS[view], *MESSY.get(view, (None,) * 5 + ("main", ()))[5:])
    shapes = {(k, c): piece_mesh(k) for k in PROFILES for c in (True, False)}
    pieces = []
    for kind, color, spin in zip(game.kind, game.color, game.spin):
        o = add(kind, shapes[kind, color], white if color else black)
        o.rotation_euler.z = spin
        pieces.append(o)
    hands = {
        True: make_hand("white_hand", material("skin1", (.62, .33, .2), .5, skin=True), material("sleeve1", (.05, .08, .2), .9)),
        False: make_hand("black_hand", material("skin2", (.36, .17, .09), .5, skin=True), material("sleeve2", (.35, .35, .36), .9)),
    }

    def lamp(at, size, power, color):
        l = bpy.data.lights.new("l", "AREA")
        l.shape = "DISK"
        l.size, l.energy, l.color = size, power, color
        o = bpy.data.objects.new("l", l)
        o.location = at
        o.rotation_euler = (-Vector(at)).to_track_quat("-Z", "Y").to_euler()
        bpy.context.collection.objects.link(o)
        return l
    if light == "lamp":      # one warm ceiling lamp, off to a side: crisp shadows
        lights = [lamp((-7, 6, 17), 2.4, 5200, (1, .84, .64)), lamp((15, -10, 18), 8, 900, (.9, .95, 1))]
        ambient = .22
    else:                    # daylight window low at one side: long soft shadows
        lights = [lamp((-19, 5, 10), 8, 7000, (.86, .93, 1)), lamp((5, 5, 20), 5, 500, (1, .9, .75))]
        ambient = .3
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (.8, .87, 1, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = ambient
    scene.world = world

    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.sensor_width, cam.data.lens = 36, 30     # like a phone's main camera
    e, a = math.radians(elev), math.radians(turn)
    aim = Vector((0, 0, .1))
    cam.location = aim + dist * Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
    cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    scene.render.engine = engine
    if engine != "CYCLES":
        scene.eevee.taa_render_samples = samples
        scene.eevee.use_raytracing = True
        scene.eevee.use_shadows = True
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "HIP"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "HIP"
    c = scene.cycles
    c.device, c.samples, c.use_adaptive_sampling = "GPU", samples, True
    c.adaptive_threshold, c.denoising_use_gpu = .05, True
    c.use_denoising, c.denoiser, c.max_bounces = True, "OPENIMAGEDENOISE", 4
    c.caustics_reflective = c.caustics_refractive = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x, scene.render.resolution_y = width, width * 9 // 16
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = .3
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 95
    return scene, game, pieces, hands, lights, cam


def pose(t, view, game, pieces, hands, lights, cam, base):
    for i, o in enumerate(pieces):
        x, y, z = game.position(i, t)
        # beside the board, captured pieces stand on the table, which is lower
        drop = .06 if VIEWS[view][0] == "green" else .45
        o.location = x, y, z - drop * min(1, max(0, abs(x) - 4.2))
    for color, o in hands.items():
        tip = game.hand(color, t)
        o.hide_render = tip is None
        for child in o.children:
            child.hide_render = tip is None
        if tip:
            o.location = tip
            sx, sy = (2.5, -13) if color else (-2.5, 13)       # the shoulder
            o.rotation_euler.z = math.atan2(sy - tip[1], sx - tip[0]) + math.pi / 2
    # daylight drifts slowly; the phone stand trembles a tiny bit
    lights[0].energy = base["energy"] * (1 + .12 * math.sin(t / 9 + SEEDS[view]))
    rng = random.Random(int(t * FPS) * 7 + SEEDS[view])
    cam.location = base["cam"] + Vector([rng.gauss(0, .004) for _ in range(3)])
    cam.rotation_euler = base["turn"]
    if base["bump"] and t > base["bump"]:      # knocked about a tenth of a square, and left there
        cam.location += Vector((.12, -.08, .05))
        cam.rotation_euler = [v + d for v, d in zip(base["turn"], (.004, -.003, .008))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("view", choices=VIEWS)
    ap.add_argument("out")
    ap.add_argument("--times")
    ap.add_argument("--part", default="0/1")
    ap.add_argument("--engine", default="BLENDER_EEVEE_NEXT")
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--width", type=int, default=1280)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    scene, game, pieces, hands, lights, cam = build(args.view, args.engine, args.samples, args.width)
    base = dict(energy=lights[0].energy, cam=cam.location.copy(), turn=tuple(cam.rotation_euler), bump=None)
    quirks = MESSY[args.view][6] if args.view in MESSY else ()
    if "bump" in quirks:
        base["bump"] = game.moves[len(game.moves) // 2]["start"] + .5
    bpy.context.view_layer.update()
    w, h = scene.render.resolution_x, scene.render.resolution_y
    corners = {}
    for name, p in dict(a1=(-4, -4), h1=(4, -4), h8=(4, 4), a8=(-4, 4)).items():
        v = world_to_camera_view(scene, cam, Vector((*p, 0)))
        corners[name] = [v.x * w, (1 - v.y) * h]
    with open(os.path.join(args.out, "truth.json"), "w") as f:
        json.dump(dict(view=args.view, fps=FPS, frames=game.frames, corners=corners, moves=game.moves, quirks=quirks), f, indent=1)
    if args.times:
        frames = [int(float(t) * FPS) for t in args.times.split(",")]
    else:
        k, n = map(int, args.part.split("/"))
        frames = range(k, game.frames, n)
    for i in frames:
        path = os.path.join(args.out, f"{i:05d}.jpg")
        if os.path.exists(path):
            continue
        pose(i / FPS, args.view, game, pieces, hands, lights, cam, base)
        # write under another name first, so a stopped run never leaves half a picture
        tmp = os.path.join(args.out, f"tmp_{i:05d}.jpg")
        scene.render.filepath = tmp
        bpy.ops.render.render(write_still=True)
        os.replace(tmp, path)


if __name__ == "__main__":
    main()
