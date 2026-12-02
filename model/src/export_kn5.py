import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, json
from PIL import Image
from kn5 import write_kn5, read_kn5, dds_rgba, dds_dxt1
OUT = 'out'
meshes = list(np.load(f'{OUT}/meshes.npy', allow_pickle=True))
collider = [m for m in meshes if m['name'] == 'collider'][0]
meshes = [m for m in meshes if m['name'] != 'collider']
lay = json.load(open(f'{OUT}/layout.json'))

def solid(rgb, a=255, n=8):
    img = np.zeros((n, n, 4), np.uint8); img[:, :, :3] = rgb; img[:, :, 3] = a; return img
body = np.array(Image.open(f'{OUT}/ene1_body.png').convert('RGBA'))
TEX = {
    'ene1_body.dds': body,
    'ene1_glass_canopy.dds': solid((25, 30, 40), 115),
    'ene1_glass_window.dds': solid((200, 204, 210), 150),
    'ene1_interior.dds': solid((22, 22, 24)),
    'ene1_tyre.dds': solid((18, 18, 18)),
    'ene1_rim.dds': solid((20, 150, 225)),
    'ene1_disc.dds': solid((25, 45, 90)),
    'ene1_hub.dds': solid((170, 170, 175)),
    'ene1_collider.dds': solid((255, 0, 255)),
}
def refl(amb, dif, spec, exp, fc, fe, fm):
    return dict(ksAmbient=amb, ksDiffuse=dif, ksSpecular=spec, ksSpecularEXP=exp, ksEmissive=(0.0, 0.0, 0.0),
                ksAlphaRef=0.0, fresnelC=fc, fresnelEXP=fe, fresnelMaxLevel=fm, isAdditive=0.0)
def pp(amb, dif, spec, exp):
    return dict(ksAmbient=amb, ksDiffuse=dif, ksSpecular=spec, ksSpecularEXP=exp, ksEmissive=(0.0, 0.0, 0.0), ksAlphaRef=0.0)
MATS = [
    dict(name='ene1_paint', shader='ksPerPixelReflection', props=refl(0.45, 0.45, 0.6, 60, 0.06, 3, 0.5), tex='ene1_body.dds'),
    dict(name='ene1_glass_canopy', shader='ksPerPixelReflection', blend=1, props=refl(0.3, 0.3, 1.0, 200, 0.12, 2, 0.8), tex='ene1_glass_canopy.dds'),
    dict(name='ene1_glass_window', shader='ksPerPixelReflection', blend=1, props=refl(0.4, 0.4, 1.0, 200, 0.12, 2, 0.8), tex='ene1_glass_window.dds'),
    dict(name='ene1_interior', shader='ksPerPixel', props=pp(0.3, 0.3, 0.05, 10), tex='ene1_interior.dds'),
    dict(name='ene1_tyre', shader='ksPerPixel', props=pp(0.4, 0.4, 0.1, 15), tex='ene1_tyre.dds'),
    dict(name='ene1_rim', shader='ksPerPixelReflection', props=refl(0.45, 0.45, 0.7, 80, 0.1, 3, 0.5), tex='ene1_rim.dds'),
    dict(name='ene1_disc', shader='ksPerPixel', props=pp(0.4, 0.4, 0.3, 30), tex='ene1_disc.dds'),
    dict(name='ene1_hub', shader='ksPerPixel', props=pp(0.4, 0.4, 0.6, 60), tex='ene1_hub.dds'),
]
for m in MATS:
    m['maps'] = [('txDiffuse', 0, m.pop('tex'))]

def tangents(N):
    a = np.where(np.abs(N[:, 1:2]) < 0.9, [[0, 1, 0]], [[1, 0, 0]])
    T = np.cross(a, N); return T / np.linalg.norm(T, axis=1, keepdims=True)
def mesh_node(m, mat_names, offset=(0, 0, 0)):
    tr = m['mat'].startswith('ene1_glass')
    return dict(cls=2, name=m['name'], children=[], P=m['P'] - np.asarray(offset), N=m['N'], UV=m['UV'], T=tangents(m['N']),
                F=m['F'], mat_id=mat_names.index(m['mat']), transparent=tr, cast_shadows=not tr)
def dummy(name, pos=(0, 0, 0), children=()):
    M = np.eye(4); M[3, :3] = pos          # 平行移動は 4 行目 (DirectX の行ベクトル)
    return dict(cls=1, name=name, children=list(children), matrix=M)

names = [m['name'] for m in MATS]
body_nodes = [mesh_node(m, names) for m in meshes if m['parent'] == 'BODY']
children = [dummy('BODY', children=body_nodes)]
for wn, pos in lay['wheels'].items():
    children.append(dummy('SUSP_' + wn[-2:], pos))
    children.append(dummy(wn, pos, [mesh_node(m, names) for m in meshes if m['parent'] == wn]))
root = dummy('ene1_kv40', children=children)
textures = [(n, dds_dxt1(img) if n == 'ene1_body.dds' else dds_rgba(img)) for n, img in TEX.items() if n != 'ene1_collider.dds']
write_kn5(f'{OUT}/ene1_kv40.kn5', textures, MATS, root)

cmat = [dict(name='collider', shader='ksPerPixel', props=pp(0.5, 0.5, 0, 1), maps=[('txDiffuse', 0, 'ene1_collider.dds')])]
croot = dummy('collider_root', children=[mesh_node(collider, ['collider'])])
write_kn5(f'{OUT}/collider.kn5', [('ene1_collider.dds', dds_rgba(TEX['ene1_collider.dds']))], cmat, croot)

# 読み直して確かめる
for f in ('ene1_kv40.kn5', 'collider.kn5'):
    ver, tex, mats, r = read_kn5(f'{OUT}/{f}')
    nodes = []
    def walk(n, d=0):
        nodes.append((d, n)); [walk(c, d + 1) for c in n['children']]
    walk(r)
    tv = sum(len(n['P']) for _, n in nodes if n['cls'] == 2); tt = sum(len(n['F']) for _, n in nodes if n['cls'] == 2)
    print(f, 'ver', ver, 'textures', [t[0] for t in tex], 'materials', len(mats), 'nodes', len(nodes), 'verts', tv, 'tris', tt)
    for d, n in nodes:
        extra = ('pos %s' % np.round(n['matrix'][3, :3], 3)) if n['cls'] == 1 else ('verts %d mat %s' % (len(n['P']), mats[n['mat_id']]['name']))
        print('  ' * (d + 1) + n['name'], extra)
