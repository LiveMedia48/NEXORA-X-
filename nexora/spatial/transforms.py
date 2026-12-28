"""3D homogeneous transforms; right-handed coordinates, Rz*Ry*Rx Euler order."""
from __future__ import annotations
import math
def _vec(v,n,name):
 if not isinstance(v,list) or len(v)!=n:raise ValueError(f"{name} must contain {n} values")
 x=[float(a) for a in v]
 if any(not math.isfinite(a) for a in x):raise ValueError(f"{name} must be finite")
 return x
def compose_transform(translation:list[float],rotation_deg:list[float],scale:list[float]|None=None)->dict:
 x,y,z=_vec(translation,3,"translation");rx,ry,rz=[math.radians(v) for v in _vec(rotation_deg,3,"rotation")];sx,sy,sz=_vec(scale or [1,1,1],3,"scale")
 if 0 in (sx,sy,sz):raise ValueError("scale must be non-zero")
 cx,a=math.cos(rx),math.sin(rx);cy,b=math.cos(ry),math.sin(ry);cz,c=math.cos(rz),math.sin(rz)
 r=[[cz*cy*sx,(cz*b*a-c*cx)*sy,(cz*b*cx+c*a)*sz,x],[c*cy*sx,(c*b*a+cz*cx)*sy,(c*b*cx-cz*a)*sz,y],[-b*sx,cy*a*sy,cy*cx*sz,z],[0.,0.,0.,1.]]
 return {"convention":"right-handed; Rz*Ry*Rx; translation metres; scale local axes","matrix_4x4":[[round(v,12) for v in row] for row in r]}
def transform_point(matrix_4x4:list[list[float]],point:list[float])->list[float]:
 if len(matrix_4x4)!=4 or any(len(r)!=4 for r in matrix_4x4):raise ValueError("matrix must be 4x4")
 m=[_vec(r,4,"matrix row") for r in matrix_4x4];p=_vec(point,3,"point");w=sum(m[3][j]*p[j] for j in range(3))+m[3][3]
 if abs(w)<1e-15:raise ValueError("homogeneous coordinate is zero")
 return [(sum(m[i][j]*p[j] for j in range(3))+m[i][3])/w for i in range(3)]
def multiply_transforms(a:list[list[float]],b:list[list[float]])->list[list[float]]:
 if len(a)!=4 or len(b)!=4 or any(len(r)!=4 for r in a+b):raise ValueError("matrices must be 4x4")
 x=[_vec(r,4,"matrix row") for r in a];y=[_vec(r,4,"matrix row") for r in b]
 return [[sum(x[i][k]*y[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
