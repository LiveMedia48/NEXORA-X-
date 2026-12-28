"""Idealized leaky-integrate-and-fire neuron and network simulations."""
from __future__ import annotations
import math
def simulate_lif_neuron(currents:list[float],dt_ms:float=1.,tau_ms:float=20.,resistance_mohm:float=1.,threshold_mv:float=1.,reset_mv:float=0.,refractory_ms:float=0.)->dict:
 if not 1<=len(currents)<=10000:raise ValueError("currents must contain 1..10000 samples")
 dt,tau,res,thr,reset,ref=map(float,(dt_ms,tau_ms,resistance_mohm,threshold_mv,reset_mv,refractory_ms));x=[float(v) for v in currents]
 if any(not math.isfinite(v) for v in [dt,tau,res,thr,reset,ref]+x) or dt<=0 or tau<=0 or res<=0 or dt>tau or ref<0:raise ValueError("invalid neuron parameters")
 v=reset;remaining=0.;trace=[];spikes=[]
 for i,current in enumerate(x):
  if remaining>0:remaining=max(0.,remaining-dt)
  else:v+=(-(v-reset)+res*current)*dt/tau
  if remaining<=0 and v>=thr:spikes.append(i);v=reset;remaining=ref
  trace.append(round(v,8))
 return {"model":"leaky-integrate-and-fire","sample_count":len(x),"spike_indices":spikes,"voltage_trace_mv":trace,"refractory_ms":ref,"scope":"Idealized model, not a biological neuron."}
def simulate_lif_network(input_currents:list[list[float]],*,dt_ms:float=1.,tau_ms:float=20.,threshold_mv:float=1.,weights:list[list[float]]|None=None)->dict:
 if not input_currents or len(input_currents)>64:raise ValueError("network must have 1..64 neurons")
 n=len(input_currents);steps=len(input_currents[0])
 if not 1<=steps<=10000 or any(len(row)!=steps for row in input_currents):raise ValueError("input rows must have equal length")
 w=weights or [[0.]*n for _ in range(n)]
 if len(w)!=n or any(len(row)!=n for row in w):raise ValueError("weights must be NxN")
 x=[[float(v) for v in row] for row in input_currents];w=[[float(v) for v in row] for row in w];dt,tau,thr=map(float,(dt_ms,tau_ms,threshold_mv))
 if any(not math.isfinite(v) for row in x+w for v in row) or not all(math.isfinite(v) for v in (dt,tau,thr)) or dt<=0 or tau<=0:raise ValueError("all values finite; dt/tau positive")
 v=[0.]*n;spikes=[[] for _ in range(n)];trace=[]
 for t in range(steps):
  fired=[i for i,a in enumerate(v) if a>=thr]
  for i in fired:spikes[i].append(t);v[i]=0.
  current=[x[i][t]+sum(w[i][j] for j in fired) for i in range(n)];v=[a+(-a+current[i])*dt/tau for i,a in enumerate(v)];trace.append(list(v))
 return {"model":"synchronous-lif-network","neuron_count":n,"steps":steps,"spike_indices":spikes,"voltage_trace_mv":trace,"scope":"Idealized mathematical network; not biologically calibrated."}
