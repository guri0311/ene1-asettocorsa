"""kn5 を Blender に読み込んで .blend と FBX を作り、確かめの絵を描く (bpy)"""
import sys, os, io, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, bpy
from mathutils import Matrix, Vector
from kn5 import read_kn5
OUT = os.path.abspath('out')
ver, tex, mats, root = read_kn5(f'{OUT}/ene1_kv40.kn5')
bpy.ops.wm.read_factory_settings(use_empty=True)
scn = bpy.context.scene

# 絵: dds → png にして Blender に入れる
from PIL import Image
imgs = {}
for n, b in tex:
    p = f'{OUT}/tex_{n[:-4]}.png'
    Image.open(io.BytesIO(b)).save(p)
    im = bpy.data.images.load(p); im.pack(); im.name = n[:-4]; imgs[n] = im
bmats = []
for m in mats:
    bm = bpy.data.materials.new(m['name']); bm.use_nodes = True
    nt = bm.node_tree; bsdf = nt.nodes['Principled BSDF']
    t = nt.nodes.new('ShaderNodeTexImage'); t.image = imgs[m['maps'][0][2]]
    nt.links.new(t.outputs['Color'], bsdf.inputs['Base Color'])
    if m['blend'] == 1:
        nt.links.new(t.outputs['Alpha'], bsdf.inputs['Alpha'])
        bm.surface_render_method = 'BLENDED' if hasattr(bm, 'surface_render_method') else None
        bsdf.inputs['Roughness'].default_value = 0.05
    else:
        bsdf.inputs['Roughness'].default_value = 0.25 if 'Reflection' in m['shader'] else 0.6
    bm.use_backface_culling = True
    bmats.append(bm)

K2B = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))   # kn5 (Y 上, Z 前) → Blender (Z 上, -Y 前)
def build(n, parent):
    if n['cls'] == 1:
        ob = bpy.data.objects.new(n['name'], None); ob.empty_display_size = 0.05
        M = Matrix(n['matrix'].T.tolist())          # 行ベクトル → 列ベクトル
        ob.matrix_basis = (K2B @ M @ K2B.inverted()) if parent is None or True else M
    else:
        me = bpy.data.meshes.new(n['name'])
        P = n['P']; Pb = np.c_[P[:, 0], -P[:, 2], P[:, 1]]
        me.from_pydata(Pb.tolist(), [], n['F'].tolist())
        uvl = me.uv_layers.new(name='UVMap')
        uv = n['UV'][n['F'].ravel()]; uv = np.c_[uv[:, 0], 1 - uv[:, 1]]
        uvl.data.foreach_set('uv', uv.ravel())
        Nb = np.c_[n['N'][:, 0], -n['N'][:, 2], n['N'][:, 1]]
        me.normals_split_custom_set_from_vertices(Nb.tolist())
        me.materials.append(bmats[n['mat_id']])
        me.validate(); me.update()
        ob = bpy.data.objects.new(n['name'], me)
    scn.collection.objects.link(ob)
    if parent is not None:
        ob.parent = parent
        # 子は親の中の位置 (kn5 の頂点は親からの位置)
        if n['cls'] == 1:
            ob.matrix_parent_inverse = Matrix.Identity(4)
    for c in n['children']:
        build(c, ob)
    return ob
# kn5 の空のノードは親からの位置。Blender で同じにするため、ノードの位置は Blender の軸に直してから置く
def fix_empties(ob):
    for c in ob.children:
        fix_empties(c)
rootob = build(root, None)
for ob in bpy.data.objects:
    if ob.type == 'MESH':
        ob.data.shade_smooth() if hasattr(ob.data, 'shade_smooth') else None
bpy.ops.wm.save_as_mainfile(filepath=f'{OUT}/ene1_kv40.blend', compress=True)
bpy.ops.export_scene.fbx(filepath=f'{OUT}/ene1_kv40.fbx', axis_forward='-Z', axis_up='Y', apply_unit_scale=True,
                         path_mode='COPY', embed_textures=True, mesh_smooth_type='OFF', use_custom_props=False)

# ---- 確かめの絵 ----
for o in bpy.data.objects:
    if o.name.startswith('INTERIOR') and len(sys.argv) > 1 and sys.argv[-1] == 'nointerior':
        o.hide_render = True
scn.render.engine = 'CYCLES'; scn.cycles.samples = 48; scn.cycles.device = 'CPU'
scn.render.resolution_x, scn.render.resolution_y = 1400, 900
world = bpy.data.worlds.new('w'); scn.world = world; world.use_nodes = True
world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.75, 0.8, 0.85, 1); world.node_tree.nodes['Background'].inputs['Strength'].default_value = 1.0
bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, 0))
g = bpy.context.object; gm = bpy.data.materials.new('ground'); gm.use_nodes = True
gm.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.12, 0.12, 0.13, 1); g.data.materials.append(gm)
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN')); sun.data.energy = 3.5
sun.rotation_euler = (math.radians(40), math.radians(10), math.radians(-60)); scn.collection.objects.link(sun)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); scn.collection.objects.link(cam); scn.camera = cam
def shot(name, loc, target=(0, 0.1, 0.22), lens=50):
    cam.location = loc; cam.data.lens = lens
    d = Vector(target) - Vector(loc); cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
    scn.render.filepath = f'{OUT}/render_{name}.png'; bpy.ops.render.render(write_still=True)
# 写真 1 と同じ: 右の横から (右 = Blender の -X)、少し上から
shot('side_right', (-5.2, -0.6, 1.0), lens=60)
shot('front34', (-2.6, -3.4, 1.4), lens=45)
shot('close_canopy', (-1.3, -1.2, 0.8), target=(0, -0.45, 0.25), lens=50)
shot('top', (0, 0.1, 6.5), target=(0, 0.1, 0), lens=40)
g.hide_render = True
shot('under', (-1.2, -0.4, -1.6), target=(0, 0.1, 0.1), lens=35)
