"""Ideal lossless Mach-Zehnder interferometer model."""
from __future__ import annotations
import math
def simulate_mach_zehnder(phase_a_rad:float,phase_b_rad:float,input_power_mw:float=1.)->dict[str,float|str]:
 a,b,p=map(float,(phase_a_rad,phase_b_rad,input_power_mw))
 if any(not math.isfinite(x) for x in (a,b,p)) or not 0<=p<=1000:raise ValueError("finite phases and power 0..1000 mW required")
 d=a-b;oa=p*(1-math.cos(d))/2;ob=p*(1+math.cos(d))/2
 return {"model":"ideal-balanced-mach-zehnder","phase_difference_rad":d,"output_a_power_mw":oa,"output_b_power_mw":ob,"total_output_power_mw":oa+ob,"input_power_mw":p,"power_conservation_error_mw":abs(p-oa-ob),"scope":"Ideal lossless 50:50 couplers; excludes dispersion, loss, polarization and detector noise; not a Maxwell solver."}

def simulate_mach_zehnder_nonideal(phase_a_rad:float,phase_b_rad:float,input_power_mw:float=1.0,
                                  coupler_1_ratio:float=0.5,coupler_2_ratio:float=0.5,
                                  arm_a_loss_db:float=0.0,arm_b_loss_db:float=0.0)->dict[str,float|str]:
    """Two-coupler complex-amplitude model with arm insertion losses (research approximation)."""
    values=[float(v) for v in (phase_a_rad,phase_b_rad,input_power_mw,coupler_1_ratio,coupler_2_ratio,arm_a_loss_db,arm_b_loss_db)]
    a,b,p,r1,r2,loss_a,loss_b=values
    if any(not math.isfinite(v) for v in values) or not 0<=p<=1000 or not 0<=r1<=1 or not 0<=r2<=1 or min(loss_a,loss_b)<0 or max(loss_a,loss_b)>100:
        raise ValueError("invalid finite MZI parameters")
    amp_a=math.sqrt(p*r1)*10**(-loss_a/20)*complex(math.cos(a),math.sin(a))
    amp_b=math.sqrt(p*(1-r1))*10**(-loss_b/20)*complex(math.cos(b),math.sin(b))
    out_a=math.sqrt(r2)*amp_a+1j*math.sqrt(1-r2)*amp_b
    out_b=1j*math.sqrt(1-r2)*amp_a+math.sqrt(r2)*amp_b
    power_a=abs(out_a)**2;power_b=abs(out_b)**2
    return {"model":"nonideal-two-coupler-mzi","output_a_power_mw":power_a,"output_b_power_mw":power_b,
      "total_output_power_mw":power_a+power_b,"input_power_mw":p,"insertion_loss_mw":max(0.0,p-power_a-power_b),
      "coupler_1_ratio":r1,"coupler_2_ratio":r2,"arm_a_loss_db":loss_a,"arm_b_loss_db":loss_b,
      "scope":"Coupled-mode approximation with user-specified coupler ratios and arm losses; excludes dispersion, polarization, back-reflection, fabrication physics and detector noise."}
