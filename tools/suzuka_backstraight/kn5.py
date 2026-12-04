"""Minimal KN5 reader: yields mesh vertex position locations (byte offset of vertex array) with world matrices."""
import struct, numpy as np

class R:
    def __init__(s, b): s.b = b; s.p = 0
    def i(s): v = struct.unpack_from('<i', s.b, s.p)[0]; s.p += 4; return v
    def u8(s): v = s.b[s.p]; s.p += 1; return v
    def f(s, n=1):
        v = struct.unpack_from('<%df' % n, s.b, s.p); s.p += 4 * n; return v
    def s_(s):
        n = s.i(); v = bytes(s.b[s.p:s.p + n]).decode('utf-8', 'replace'); s.p += n; return v

def parse(b):
    r = R(b)
    assert bytes(b[:6]) == b'sc6969', 'not kn5'
    r.p = 6
    ver = r.i()
    if ver > 5: r.i()
    for _ in range(r.i()):           # textures
        r.i(); r.s_(); n = r.i(); r.p += n
    for _ in range(r.i()):           # materials
        r.s_(); r.s_(); r.u8(); r.u8(); r.i()
        for _ in range(r.i()):
            r.s_(); r.p += 4 * 10
        for _ in range(r.i()):
            r.s_(); r.i(); r.s_()
    meshes = []
    def node(parent):
        t = r.i(); name = r.s_(); nch = r.i(); r.u8()
        M = parent
        if t == 1:
            m = np.array(r.f(16)).reshape(4, 4)
            M = m @ parent
        elif t == 2:
            r.p += 3
            nv = r.i(); off = r.p; r.p += 44 * nv
            ni = r.i(); ioff = r.p; r.p += 2 * ni
            r.i(); r.i(); r.f(2); r.f(3); r.f(1); r.u8()
            meshes.append(dict(name=name, off=off, nv=nv, stride=44, M=parent, ioff=ioff, ni=ni))
        elif t == 3:
            r.p += 3
            for _ in range(r.i()):
                r.s_(); r.p += 64
            nv = r.i(); off = r.p; r.p += 76 * nv
            ni = r.i(); ioff = r.p; r.p += 2 * ni
            r.i(); r.i(); r.f(2)
            meshes.append(dict(name=name, off=off, nv=nv, stride=76, M=parent, skinned=True, ioff=ioff, ni=ni))
        else:
            raise ValueError('node type %d at %d' % (t, r.p))
        for _ in range(nch):
            node(M)
    node(np.eye(4))
    return ver, meshes, r.p

def positions(b, m):
    a = np.frombuffer(b, dtype=np.float32, count=m['nv'] * m['stride'] // 4, offset=m['off']).reshape(m['nv'], m['stride'] // 4)
    return a[:, :3]


def indices(b, m):
    return np.frombuffer(b, dtype=np.uint16, count=m['ni'], offset=m['ioff']).reshape(-1, 3)
