"""Bragg-law geometry and exploratory XRD peak screening."""
from __future__ import annotations
import math
def bragg_d_spacing(wavelength_angstrom:float,two_theta_deg:float,order:int=1)->dict[str,float|int|str]:
 w,a=float(wavelength_angstrom),float(two_theta_deg)
 if not math.isfinite(w) or w<=0:raise ValueError("wavelength must be finite and positive")
 if not math.isfinite(a) or not 0<a<180:raise ValueError("two_theta must be in (0,180)")
 if type(order)is not int or not 1<=order<=10:raise ValueError("order must be 1..10")
 return {"wavelength_angstrom":w,"two_theta_deg":a,"order":order,"d_spacing_angstrom":order*w/(2*math.sin(math.radians(a/2))),"model":"Bragg law; ideal monochromatic geometry."}
def analyze_xrd_peaks(two_theta_deg:list[float],intensities:list[float],wavelength_angstrom:float=1.5406,*,min_relative_intensity:float=.05)->dict[str,object]:
 if not isinstance(two_theta_deg,list) or not isinstance(intensities,list) or len(two_theta_deg)!=len(intensities) or not 3<=len(intensities)<=10000:raise ValueError("arrays must have equal length 3..10000")
 a=[float(v) for v in two_theta_deg];y=[float(v) for v in intensities];rel=float(min_relative_intensity)
 if any(not math.isfinite(v) for v in a+y) or any(not 0<v<180 for v in a) or any(v<0 for v in y) or not math.isfinite(rel) or not 0<=rel<=1:raise ValueError("invalid angles, intensities, or threshold")
 peaks=[];threshold=max(y)*rel
 for i in range(1,len(y)-1):
  if y[i]>=threshold and y[i]>y[i-1] and y[i]>=y[i+1]:peaks.append({"index":i,"two_theta_deg":a[i],"intensity":y[i],"d_spacing_angstrom":bragg_d_spacing(wavelength_angstrom,a[i])["d_spacing_angstrom"]})
 return {"peak_count":len(peaks),"peaks":peaks,"method":"local maxima; no background subtraction or profile fitting","scope":"Exploratory screening only; not phase identification."}
