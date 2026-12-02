"""kn5 (Assetto Corsa の 3D モデル) を書く・読む。形式は AcTools (gro-ove/actools) の Kn5Writer/Kn5Basic と同じ (version 5)"""
import struct, numpy as np, io

def dds_rgba(img):
    """uncompressed 32bit BGRA の DDS (mipmap 付き)。img: HxWx4 uint8 (RGBA)"""
    from PIL import Image
    h, w = img.shape[:2]
    levels = [img]
    im = Image.fromarray(img)
    while min(levels[-1].shape[:2]) > 1:
        nw, nh = max(1, levels[-1].shape[1] // 2), max(1, levels[-1].shape[0] // 2)
        levels.append(np.array(im.resize((nw, nh), Image.LANCZOS)))
    hdr = struct.pack('<4sIIIIIII44x', b'DDS ', 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x8 | 0x20000, h, w, w * 4, 0, len(levels))
    pf = struct.pack('<II4sIIIII', 32, 0x41, b'\0\0\0\0', 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    caps = struct.pack('<IIIII', 0x1000 | 0x8 | 0x400000, 0, 0, 0, 0)
    body = b''.join(l[:, :, [2, 1, 0, 3]].tobytes() for l in levels)
    return hdr + pf + caps + body

class W:
    def __init__(s): s.b = io.BytesIO()
    def i(s, v): s.b.write(struct.pack('<i', v))
    def u8(s, v): s.b.write(struct.pack('<B', v))
    def f(s, *v): s.b.write(struct.pack('<%df' % len(v), *v))
    def s(s, t): e = t.encode('utf-8'); s.i(len(e)); s.b.write(e)

def write_kn5(path, textures, materials, root):
    """textures: [(name, bytes)]; materials: [dict(name, shader, blend, alpha_tested, depth, props:{name:float|tuple}, maps:[(sampler, slot, tex)])]
    root: node dict(cls=1|2, name, children, matrix | mesh fields)"""
    w = W(); w.b.write(b'sc6969'); w.i(5)
    w.i(len(textures))
    for n, data in textures:
        w.i(1); w.s(n); w.i(len(data)); w.b.write(data)
    w.i(len(materials))
    for m in materials:
        w.s(m['name']); w.s(m['shader']); w.u8(m.get('blend', 0)); w.u8(1 if m.get('alpha_tested') else 0); w.i(m.get('depth', 0))
        w.i(len(m['props']))
        for pn, val in m['props'].items():
            a = val if isinstance(val, (int, float)) else 0.0
            vec = tuple(val) if not isinstance(val, (int, float)) else ()
            v2 = (vec + (0, 0))[:2] if len(vec) == 2 else (0, 0)
            v3 = vec if len(vec) == 3 else (0, 0, 0)
            v4 = vec if len(vec) == 4 else (0, 0, 0, 0)
            w.s(pn); w.f(float(a)); w.f(*v2); w.f(*v3); w.f(*v4)
        w.i(len(m['maps']))
        for sn, slot, tn in m['maps']:
            w.s(sn); w.i(slot); w.s(tn)
    def node(n):
        w.i(n['cls']); w.s(n['name']); w.i(len(n['children'])); w.u8(1)
        if n['cls'] == 1:
            w.f(*np.asarray(n['matrix'], np.float32).ravel())
        else:
            w.u8(1 if n.get('cast_shadows', True) else 0); w.u8(1); w.u8(1 if n.get('transparent') else 0)
            P, N, UV, T = n['P'], n['N'], n['UV'], n['T']
            w.i(len(P))
            vb = np.hstack([P, N, UV, T]).astype('<f4')
            w.b.write(vb.tobytes())
            idx = n['F'].astype('<u2').ravel()
            assert n['F'].max() < 65536
            w.i(len(idx)); w.b.write(idx.tobytes())
            w.i(n['mat_id']); w.i(0); w.f(0.0); w.f(0.0)
            c = (P.min(0) + P.max(0)) / 2; r = float(np.linalg.norm(P - c, axis=1).max())
            w.f(*c); w.f(r); w.u8(1)
        for ch in n['children']:
            node(ch)
    node(root)
    open(path, 'wb').write(w.b.getvalue())

class R:
    def __init__(s, b): s.b = b; s.p = 0
    def take(s, n): v = s.b[s.p:s.p + n]; s.p += n; return v
    def i(s): return struct.unpack('<i', s.take(4))[0]
    def u8(s): return s.take(1)[0]
    def f(s, n=1): return struct.unpack('<%df' % n, s.take(4 * n))
    def s(s): return s.take(s.i()).decode('utf-8')

def read_kn5(path):
    r = R(open(path, 'rb').read())
    assert r.take(6) == b'sc6969'; ver = r.i()
    if ver > 5: r.i()
    tex = []
    for _ in range(r.i()):
        r.i(); n = r.s(); l = r.i(); tex.append((n, r.take(l)))
    mats = []
    for _ in range(r.i()):
        m = dict(name=r.s(), shader=r.s(), blend=r.u8(), alpha_tested=r.u8(), depth=r.i(), props={}, maps=[])
        for _ in range(r.i()):
            pn = r.s(); a = r.f()[0]; v2 = r.f(2); v3 = r.f(3); v4 = r.f(4); m['props'][pn] = (a, v3)
        for _ in range(r.i()):
            m['maps'].append((r.s(), r.i(), r.s()))
        mats.append(m)
    def node():
        cls = r.i(); name = r.s(); nch = r.i(); act = r.u8()
        n = dict(cls=cls, name=name, children=[])
        if cls == 1:
            n['matrix'] = np.array(r.f(16)).reshape(4, 4)
        elif cls == 2:
            n['cast'], n['vis'], n['transparent'] = r.u8(), r.u8(), r.u8()
            nv = r.i(); vb = np.frombuffer(r.take(nv * 44), '<f4').reshape(nv, 11)
            n['P'], n['N'], n['UV'], n['T'] = vb[:, :3], vb[:, 3:6], vb[:, 6:8], vb[:, 8:11]
            ni = r.i(); n['F'] = np.frombuffer(r.take(ni * 2), '<u2').reshape(-1, 3)
            n['mat_id'] = r.i(); n['layer'] = r.i(); n['lod'] = r.f(2); n['bs'] = r.f(4); n['renderable'] = r.u8()
        else:
            raise ValueError('node class %d' % cls)
        for _ in range(nch):
            n['children'].append(node())
        return n
    root = node()
    assert r.p == len(r.b), 'trailing bytes %d' % (len(r.b) - r.p)
    return ver, tex, mats, root

def dds_dxt1(img):
    """DXT1 (BC1) の DDS、mipmap 付き (4x4 まで)。img: HxWx3 or 4 uint8"""
    from PIL import Image
    import tempfile, os
    im = Image.fromarray(img[:, :, :3])
    data = []; hdr = None
    w, h = im.size
    while True:
        with tempfile.NamedTemporaryFile(suffix='.dds', delete=False) as t:
            path = t.name
        im.resize((w, h), Image.LANCZOS).save(path, pixel_format='DXT1')
        b = open(path, 'rb').read(); os.unlink(path)
        if hdr is None:
            hdr = bytearray(b[:128])
        data.append(b[128:])
        if min(w, h) <= 4:
            break
        w, h = max(4, w // 2), max(4, h // 2)
    struct.pack_into('<I', hdr, 8, struct.unpack_from('<I', hdr, 8)[0] | 0x20000)   # DDSD_MIPMAPCOUNT
    struct.pack_into('<I', hdr, 28, len(data))                                        # mipmap の数
    struct.pack_into('<I', hdr, 108, 0x1000 | 0x8 | 0x400000)                         # TEXTURE | COMPLEX | MIPMAP
    return bytes(hdr) + b''.join(data)
