"""STEP -> 三角形 (穴の円柱を取り除き、面の穴をふさぐ)。出力: npz (V: 頂点 mm, N: 法線, F: 三角形, face_id)"""
import sys, numpy as np
from OCP.STEPControl import STEPControl_Reader
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopoDS import TopoDS
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.BRepTools import BRepTools
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepLib import BRepLib_ToolTriangulatedShape
from OCP.TopLoc import TopLoc_Location

r = STEPControl_Reader(); r.ReadFile(sys.argv[1]); r.TransferRoots(); s = r.OneShape()
Vs, Ns, Fs, ids = [], [], [], []
off = 0; fid = 0
e = TopExp_Explorer(s, TopAbs_FACE)
while e.More():
    f = TopoDS.Face(e.Current()); e.Next()
    if BRepAdaptor_Surface(f).GetType() == GeomAbs_Cylinder:
        continue
    # 外側の輪郭だけで面を作り直す (16mm の穴をふさぐ)
    outer = BRepTools.OuterWire_s(f)
    srf = BRep_Tool.Surface_s(f)
    mf = BRepBuilderAPI_MakeFace(srf, outer, True)
    nf = mf.Face()
    if f.Orientation() == TopAbs_REVERSED:
        nf.Orientation(TopAbs_REVERSED)
    BRepMesh_IncrementalMesh(nf, 0.4, False, 0.12, True)
    loc = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(nf, loc)
    if tri is None:
        print('no tri', fid); continue
    BRepLib_ToolTriangulatedShape.ComputeNormals_s(nf, tri)
    n = tri.NbNodes()
    V = np.array([[tri.Node(i).X(), tri.Node(i).Y(), tri.Node(i).Z()] for i in range(1, n+1)])
    N = np.array([[tri.Normal(i).X(), tri.Normal(i).Y(), tri.Normal(i).Z()] for i in range(1, n+1)])
    F = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles()+1)]) - 1
    rev = nf.Orientation() == TopAbs_REVERSED
    if rev:
        F = F[:, [0, 2, 1]]
        N = -N   # ComputeNormals gives surface normals; flip for reversed faces
    # 三角形の向きと法線が合っているか確かめる (合わなければ法線を反転)
    fn = np.cross(V[F[:,1]]-V[F[:,0]], V[F[:,2]]-V[F[:,0]])
    dot = np.sum(fn * N[F].mean(1), 1)
    if (dot < 0).mean() > 0.5:
        N = -N
    Vs.append(V); Ns.append(N); Fs.append(F + off); ids.append(np.full(len(F), fid))
    off += n; fid += 1
V = np.vstack(Vs); N = np.vstack(Ns); F = np.vstack(Fs); ids = np.concatenate(ids)
# 外向きか確かめる: 体積 (符号付き) が正なら外向き
vol = np.sum(np.einsum('ij,ij->i', V[F[:,0]], np.cross(V[F[:,1]], V[F[:,2]]))) / 6
print('faces', fid, 'verts', len(V), 'tris', len(F), 'signed vol mm3 %.4g' % vol)
np.savez(sys.argv[2], V=V, N=N, F=F, fid=ids)
