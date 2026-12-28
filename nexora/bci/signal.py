"""Offline EEG signal processing and feature extraction; not a medical tool."""
from __future__ import annotations
import math
BANDS={"delta":(.5,4.),"theta":(4.,8.),"alpha":(8.,13.),"beta":(13.,30.),"gamma":(30.,45.)}
def _clean(samples,rate,minimum=32):
 rate=float(rate)
 if not isinstance(samples,list) or not minimum<=len(samples)<=8192:raise ValueError(f"samples must contain {minimum}..8192 values")
 if not math.isfinite(rate) or not 90<=rate<=2000:raise ValueError("sampling rate must be 90..2000 Hz")
 x=[float(v) for v in samples]
 if any(not math.isfinite(v) for v in x):raise ValueError("samples must be finite")
 return x,rate
def moving_average_filter(samples:list[float],window_size:int=5)->list[float]:
 x=[float(v) for v in samples]
 if not 1<=len(x)<=8192 or any(not math.isfinite(v) for v in x):raise ValueError("samples must be 1..8192 finite values")
 if type(window_size)is not int or not 1<=window_size<=len(x):raise ValueError("invalid window_size")
 out=[];running=0.
 for i,v in enumerate(x):
  running+=v
  if i>=window_size:running-=x[i-window_size]
  out.append(running/min(i+1,window_size))
 return out
def extract_time_features(samples:list[float])->dict[str,float]:
 x=[float(v) for v in samples]
 if not 2<=len(x)<=8192 or any(not math.isfinite(v) for v in x):raise ValueError("need 2..8192 finite samples")
 mean=sum(x)/len(x);var=sum((v-mean)**2 for v in x)/len(x)
 return {"mean":mean,"variance":var,"standard_deviation":math.sqrt(var),"rms":math.sqrt(sum(v*v for v in x)/len(x)),"peak_to_peak":max(x)-min(x),"zero_crossings_about_mean":float(sum((x[i-1]<mean)!=(x[i]<mean) for i in range(1,len(x)))),"line_length":sum(abs(x[i]-x[i-1]) for i in range(1,len(x)))}
def estimate_eeg_bandpower(samples:list[float],sampling_rate_hz:float)->dict[str,object]:
 x,rate=_clean(samples,sampling_rate_hz);n=len(x);mean=sum(x)/n
 w=[(x[i]-mean)*(.5-.5*math.cos(2*math.pi*i/(n-1))) for i in range(n)];spectrum=[]
 for k in range(n//2+1):
  re=im=0.
  for i,v in enumerate(w):
   a=2*math.pi*k*i/n;re+=v*math.cos(a);im-=v*math.sin(a)
  spectrum.append((k*rate/n,(re*re+im*im)/(n*n)))
 bp={name:sum(p for f,p in spectrum if lo<=f<hi) for name,(lo,hi) in BANDS.items()}
 return {"sample_count":n,"sampling_rate_hz":rate,"duration_seconds":n/rate,"band_power":{k:round(v,10) for k,v in bp.items()},"dominant_band":max(bp,key=bp.get),"method":"mean removal + Hann window + direct DFT","scope":"Offline signal research only; not diagnosis or live BCI connection."}
def process_eeg(samples:list[float],sampling_rate_hz:float,*,smoothing_window:int=1)->dict[str,object]:
 x,rate=_clean(samples,sampling_rate_hz);y=moving_average_filter(x,smoothing_window) if smoothing_window>1 else x
 return {"filtered_samples":y,"time_features":extract_time_features(y),"spectral":estimate_eeg_bandpower(y,rate),"scope":"Offline EEG research; no medical interpretation or device acquisition."}
