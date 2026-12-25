"""Ideal circular orbit estimates and two-body RK4 propagation."""
from __future__ import annotations
import math
EARTH_MU_M3_S2=3.986004418e14
EARTH_MEAN_RADIUS_M=6371000.
def circular_orbit(altitude_km:float)->dict[str,float|str]:
 h=float(altitude_km)
 if not math.isfinite(h) or not 100<=h<=100000:raise ValueError("altitude_km must be 100..100000")
 r=EARTH_MEAN_RADIUS_M+h*1000;v=math.sqrt(EARTH_MU_M3_S2/r);p=2*math.pi*math.sqrt(r**3/EARTH_MU_M3_S2)
 return {"altitude_km":h,"orbital_radius_km":r/1000,"circular_velocity_km_s":v/1000,"orbital_period_minutes":p/60,"model":"ideal two-body circular orbit; excludes atmosphere and perturbations"}
def _deriv(s,mu):
 x,y,z,vx,vy,vz=s;r=math.sqrt(x*x+y*y+z*z)
 if r<1:raise ValueError("singular position")
 f=-mu/r**3;return [vx,vy,vz,f*x,f*y,f*z]
def propagate_two_body(position_m:list[float],velocity_m_s:list[float],duration_s:float,step_s:float=1.,mu_m3_s2:float=EARTH_MU_M3_S2)->dict[str,object]:
 if len(position_m)!=3 or len(velocity_m_s)!=3:raise ValueError("position and velocity must be 3-vectors")
 s=[float(x) for x in position_m+velocity_m_s];duration,step,mu=map(float,(duration_s,step_s,mu_m3_s2))
 if any(not math.isfinite(x) for x in s+[duration,step,mu]) or duration<=0 or duration>2592000 or step<=0 or step>duration or mu<=0:raise ValueError("invalid propagation parameters")
 if math.ceil(duration/step)>100000:raise ValueError("integration exceeds 100000 steps")
 e0=.5*sum(v*v for v in s[3:])-mu/math.sqrt(sum(x*x for x in s[:3]));t=0.
 while t<duration:
  h=min(step,duration-t);k1=_deriv(s,mu);k2=_deriv([s[i]+h*k1[i]/2 for i in range(6)],mu);k3=_deriv([s[i]+h*k2[i]/2 for i in range(6)],mu);k4=_deriv([s[i]+h*k3[i] for i in range(6)],mu)
  s=[s[i]+h*(k1[i]+2*k2[i]+2*k3[i]+k4[i])/6 for i in range(6)];t+=h
 r=math.sqrt(sum(x*x for x in s[:3]));e=.5*sum(v*v for v in s[3:])-mu/r
 return {"position_m":s[:3],"velocity_m_s":s[3:],"elapsed_s":t,"radius_m":r,"specific_energy_j_kg":e,"relative_energy_drift":abs(e-e0)/max(abs(e0),1e-30),"integrator":"classical RK4","scope":"Point-mass two-body research simulation; not flight-certified or operational navigation."}
