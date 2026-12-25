"""Ideal lossless Mach-Zehnder interferometer model."""
from __future__ import annotations
import math
def simulate_mach_zehnder(phase_a_rad:float,phase_b_rad:float,input_power_mw:float=1.)->dict[str,float|str]:
 a,b,p=map(float,(phase_a_rad,phase_b_rad,input_power_mw))
 if any(not math.isfinite(x) for x in (a,b,p)) or not 0<=p<=1000:raise ValueError("finite phases and power 0..1000 mW required")
 d=a-b;oa=p*(1-math.cos(d))/2;ob=p*(1+math.cos(d))/2
 return {"model":"ideal-balanced-mach-zehnder","phase_difference_rad":d,"output_a_power_mw":oa,"output_b_power_mw":ob,"total_output_power_mw":oa+ob,"input_power_mw":p,"power_conservation_error_mw":abs(p-oa-ob),"scope":"Ideal lossless 50:50 couplers; excludes dispersion, loss, polarization and detector noise; not a Maxwell solver."}
