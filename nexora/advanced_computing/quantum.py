"""Bounded classical statevector quantum simulator and provider contracts."""
from __future__ import annotations
import math, random
from dataclasses import dataclass
from typing import Any, Protocol
@dataclass(frozen=True)
class Gate:
    name: str
    targets: tuple[int,...]
    controls: tuple[int,...]=()
    angle_rad: float|None=None
M={"I":((1,0),(0,1)),"X":((0,1),(1,0)),"Y":((0,-1j),(1j,0)),"Z":((1,0),(0,-1)),"H":((2**-.5,2**-.5),(2**-.5,-2**-.5)),"S":((1,0),(0,1j)),"T":((1,0),(0,complex(math.cos(math.pi/4),math.sin(math.pi/4))))}
def validate_circuit(qubits:int,gates:list[Gate],max_qubits:int=12)->dict[str,Any]:
    if type(qubits)is not int or not 1<=qubits<=max_qubits: raise ValueError(f"qubits must be 1..{max_qubits}")
    if not isinstance(gates,list) or len(gates)>1000: raise ValueError("gates must be a list of at most 1000 operations")
    for i,g in enumerate(gates):
        if not isinstance(g,Gate): raise ValueError(f"invalid gate at {i}")
        n=g.name.upper()
        if n not in set(M)|{"RX","RY","RZ","CNOT","CZ","SWAP"}: raise ValueError(f"unsupported gate at {i}")
        arity=2 if n in {"CNOT","CZ","SWAP"} else 1
        if len(g.targets)!=arity or any(type(q)is not int or not 0<=q<qubits for q in g.targets+g.controls): raise ValueError(f"invalid qubit index/arity at {i}")
        if len(set(g.targets+g.controls))!=len(g.targets+g.controls): raise ValueError(f"duplicate or overlapping qubits at {i}")
        if (n=="CNOT") != (len(g.controls)==1): raise ValueError(f"invalid control arity at {i}")
        if n in {"RX","RY","RZ"} and (g.angle_rad is None or not math.isfinite(float(g.angle_rad))): raise ValueError(f"{n} requires finite angle_rad")
    return {"valid":True,"qubits":qubits,"gate_count":len(gates),"dimension":1<<qubits}
def _apply(s:list[complex],q:int,m:tuple,n:int)->None:
    bit=1<<q
    for i in range(len(s)):
        if not i&bit:
            j=i|bit; a,b=s[i],s[j]; s[i]=m[0][0]*a+m[0][1]*b; s[j]=m[1][0]*a+m[1][1]*b
def simulate_circuit(qubits:int,gates:list[Gate],*,shots:int=0,seed:int=0,dephasing_probability:float=0.0)->dict[str,Any]:
    validate_circuit(qubits,gates)
    if type(shots)is not int or not 0<=shots<=1000000: raise ValueError("shots must be 0..1000000")
    p=float(dephasing_probability)
    if not math.isfinite(p) or not 0<=p<=1: raise ValueError("dephasing_probability must be 0..1")
    rng=random.Random(seed); s=[0j]*(1<<qubits); s[0]=1+0j
    for g in gates:
        n=g.name.upper(); t=g.targets
        if n in M: _apply(s,t[0],M[n],qubits)
        elif n in {"RX","RY","RZ"}:
            a=float(g.angle_rad)/2;c=math.cos(a);v=math.sin(a)
            mat={"RX":((c,-1j*v),(-1j*v,c)),"RY":((c,-v),(v,c)),"RZ":((complex(c,-v),0),(0,complex(c,v)))}[n];_apply(s,t[0],mat,qubits)
        elif n=="CNOT":
            cb,tb=1<<g.controls[0],1<<t[0]
            for i in range(len(s)):
                if i&cb and not i&tb: j=i|tb;s[i],s[j]=s[j],s[i]
        elif n=="CZ":
            for i in range(len(s)):
                if i&(1<<t[0]) and i&(1<<t[1]): s[i]=-s[i]
        else:
            a,b=1<<t[0],1<<t[1]
            for i in range(len(s)):
                if not i&a and i&b: j=(i|a)&~b;s[i],s[j]=s[j],s[i]
        if p:
            # Approximate phase damping: stochastic Z phase flip, not a calibrated depolarizing channel.
            for i in range(len(s)):
                if rng.random()<p and rng.random()<.5:s[i]=-s[i]
    norm=sum(abs(x)**2 for x in s)
    if not math.isfinite(norm) or norm<=0: raise ArithmeticError("invalid state norm")
    s=[x/math.sqrt(norm) for x in s]; probs=[abs(x)**2 for x in s]; counts={}
    for _ in range(shots):
        r=rng.random();acc=0
        for i,v in enumerate(probs):
            acc+=v
            if r<=acc: k=format(i,f"0{qubits}b");counts[k]=counts.get(k,0)+1;break
    return {"model":"pure-state-vector","qubits":qubits,"statevector":[[round(x.real,12),round(x.imag,12)] for x in s],"probabilities":probs,"counts":counts,"shots":shots,"seed":seed,"noise":{"model":"stochastic-phase-flip approximation","probability":p},"scope":"Classical simulation only; no hardware execution or quantum-advantage claim."}
class QuantumProvider(Protocol):
    name:str
    def execute(self,qubits:int,gates:list[Gate],**options:Any)->dict[str,Any]:...
class LocalStatevectorProvider:
    name="local-statevector"
    def execute(self,qubits:int,gates:list[Gate],**options:Any)->dict[str,Any]:return simulate_circuit(qubits,gates,**options)
class QuantumHardwareGateway(Protocol):
    """Interface contract only; real adapters require independent qualification."""
    def capabilities(self)->dict[str,Any]:...
    def submit(self,circuit:dict[str,Any],*,idempotency_key:str)->dict[str,Any]:...
    def get_result(self,job_id:str)->dict[str,Any]:...
class QuantumProviderRegistry:
    def __init__(self):self._providers={}
    def register(self,provider:QuantumProvider)->None:
        name=getattr(provider,"name","")
        if not isinstance(name,str) or not name or name in self._providers:raise ValueError("provider name must be unique and non-empty")
        self._providers[name]=provider
    def execute(self,name:str,qubits:int,gates:list[Gate],**options:Any)->dict[str,Any]:
        if name not in self._providers:raise KeyError(name)
        return self._providers[name].execute(qubits,gates,**options)
