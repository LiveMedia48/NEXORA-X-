"""Provider-neutral AI runtime, bounded memory, agent execution and evaluation."""
from __future__ import annotations
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from hashlib import sha256
import json, math, re, threading, time
from typing import Any, Callable, Iterable, Protocol, Sequence

@dataclass(frozen=True)
class Message:
    role: str
    content: str
    def __post_init__(self):
        if self.role not in {"system","user","assistant","tool"}: raise ValueError("unsupported message role")
        if not isinstance(self.content,str) or len(self.content)>100000: raise ValueError("invalid message content")

@dataclass(frozen=True)
class Generation:
    provider: str
    model: str
    text: str
    latency_ms: float = 0.0
    metadata: dict[str,Any] = field(default_factory=dict)

class ProviderAdapter(Protocol):
    name: str
    def generate(self, messages: Sequence[Message], *, model: str|None=None, max_tokens: int=1024, temperature: float=0.2) -> Generation: ...

class LegacyProviderAdapter:
    """Adapts existing prompt-only providers to the common runtime contract."""
    def __init__(self,name: str,provider: Any): self.name,self.provider=name,provider
    def generate(self,messages,*,model=None,max_tokens=1024,temperature=0.2):
        del model,max_tokens,temperature
        prompt="\n".join(f"{m.role.upper()}: {m.content}" for m in messages)
        started=time.monotonic(); result=self.provider.generate(prompt)
        return Generation(str(getattr(result,"provider",self.name)),str(getattr(result,"model","unknown")),str(getattr(result,"text","")),(time.monotonic()-started)*1000)

class AdapterRegistry:
    """Explicit allow-listed adapter registry; no dynamic imports from user input."""
    def __init__(self): self._adapters={}; self._lock=threading.RLock()
    def register(self,adapter: ProviderAdapter,*,replace=False):
        name=getattr(adapter,"name","")
        if not isinstance(name,str) or not re.fullmatch(r"[a-z][a-z0-9_-]{1,40}",name): raise ValueError("invalid provider adapter name")
        if not callable(getattr(adapter,"generate",None)): raise TypeError("adapter must implement generate")
        with self._lock:
            if name in self._adapters and not replace: raise ValueError(f"provider adapter already registered: {name}")
            self._adapters[name]=adapter
    def get(self,name):
        with self._lock:
            if name not in self._adapters: raise KeyError(f"provider adapter is not registered: {name}")
            return self._adapters[name]
    def names(self):
        with self._lock: return tuple(sorted(self._adapters))

@dataclass(frozen=True)
class Route:
    provider: str
    model: str|None=None
    max_tokens: int=1024
    temperature: float=0.2

class ProviderRouter:
    """Ordered, bounded provider fallback. Local echo must be explicitly selected."""
    def __init__(self,registry,routes: Sequence[Route],*,attempts_per_route=1):
        if not routes or len(routes)>12: raise ValueError("router requires 1 to 12 routes")
        if not 1<=attempts_per_route<=3: raise ValueError("attempts_per_route must be 1 to 3")
        self.registry,self.routes,self.attempts_per_route=registry,tuple(routes),attempts_per_route
    def generate(self,messages: Sequence[Message]):
        if not messages or len(messages)>128: raise ValueError("messages must contain 1 to 128 entries")
        failures=[]
        for route in self.routes:
            adapter=self.registry.get(route.provider)
            for _ in range(self.attempts_per_route):
                try:
                    result=adapter.generate(messages,model=route.model,max_tokens=route.max_tokens,temperature=route.temperature)
                    if not isinstance(result,Generation) or not result.text.strip(): raise ValueError("empty or invalid generation")
                    return result
                except Exception as exc: failures.append(f"{route.provider}:{type(exc).__name__}")
        raise RuntimeError("all configured AI routes failed ("+", ".join(failures)+")")

@dataclass(frozen=True)
class MemoryRecord:
    record_id: str
    owner_id: str
    text: str
    tags: tuple[str,...]
    created_at: float
    digest: str

class MemoryStore:
    """Bounded owner-scoped lexical memory. Reference backend is in-process, not durable."""
    def __init__(self,*,max_records=10000,max_text_chars=20000):
        if not 1<=max_records<=1000000 or not 1<=max_text_chars<=100000: raise ValueError("invalid memory bounds")
        self.max_records,self.max_text_chars=max_records,max_text_chars
        self._records=deque(); self._lock=threading.RLock()
    def add(self,owner_id,text,tags: Iterable[str]=()):
        if not isinstance(owner_id,str) or not owner_id.strip() or len(owner_id)>160: raise ValueError("owner_id is required")
        if not isinstance(text,str) or not text.strip() or len(text)>self.max_text_chars: raise ValueError("memory text is empty or too long")
        normalized=tuple(sorted({str(t).strip()[:64] for t in tags if str(t).strip()}))
        digest=sha256(text.strip().encode()).hexdigest()
        record=MemoryRecord(digest[:24]+"-"+str(time.time_ns()),owner_id.strip(),text.strip(),normalized,time.time(),digest)
        with self._lock:
            self._records.append(record)
            while len(self._records)>self.max_records: self._records.popleft()
        return record
    def retrieve(self,owner_id,query,*,limit=5):
        if not isinstance(owner_id,str) or not owner_id.strip(): raise ValueError("owner_id is required")
        if not isinstance(query,str) or not query.strip() or len(query)>4000: raise ValueError("invalid retrieval query")
        if not 1<=limit<=50: raise ValueError("limit must be 1 to 50")
        terms=set(re.findall(r"[\w-]{2,}",query.casefold()))
        with self._lock: snapshot=tuple(self._records)
        scored=[]
        for rec in snapshot:
            if rec.owner_id!=owner_id.strip(): continue
            overlap=len(terms & set(re.findall(r"[\w-]{2,}",rec.text.casefold())))
            if overlap: scored.append((overlap,rec.created_at,rec))
        scored.sort(key=lambda x:(x[0],x[1]),reverse=True)
        return [x[2] for x in scored[:limit]]
    def delete_owner(self,owner_id):
        if not isinstance(owner_id,str) or not owner_id.strip(): raise ValueError("owner_id is required")
        with self._lock:
            before=len(self._records); self._records=deque(x for x in self._records if x.owner_id!=owner_id.strip())
            return before-len(self._records)

class PersistentMemoryAdapter:
    """Owner-bound facade over NEXORA-X encrypted workspace memory and vector retrieval."""
    def __init__(self, owner_id: str):
        if not isinstance(owner_id, str) or not owner_id.strip() or len(owner_id) > 160:
            raise ValueError("owner_id is required")
        self.owner_id = owner_id.strip()

    def remember(self, content: str, *, title: str = "AI memory", metadata: dict[str, Any] | None = None):
        from nexora.knowledge.memory import remember
        return remember(content, owner_id=self.owner_id, title=title, metadata=metadata)

    def recall(self, query: str, *, limit: int = 10):
        from nexora.knowledge.memory import recall
        return recall(query, owner_id=self.owner_id, limit=limit)

    def vector_search(self, query_vector: list[float], *, index_name: str = "default", limit: int = 10):
        from nexora.knowledge.vector import search
        return search(query_vector, owner_id=self.owner_id, index_name=index_name, limit=limit)


def estimate_tokens(messages):
    return sum(max(1,math.ceil(len(m.content)/3.5))+4 for m in messages)

def fit_context(messages: Sequence[Message],*,max_tokens,reserve_tokens=1024):
    if max_tokens<256 or not 0<=reserve_tokens<max_tokens: raise ValueError("invalid context budget")
    budget=max_tokens-reserve_tokens; kept=[]
    for message in reversed(messages):
        candidate=[message,*kept]
        if estimate_tokens(candidate)>budget:
            if not kept and message.role=="system": raise ValueError("system message exceeds context budget")
            continue
        kept=candidate
    if not kept: raise ValueError("no messages fit context budget")
    return kept

@dataclass(frozen=True)
class PlannedStep:
    step_id: str
    description: str
    tool_name: str|None=None
    arguments: dict[str,Any]=field(default_factory=dict)
    requires_approval: bool=False

@dataclass(frozen=True)
class TaskPlan:
    goal: str
    steps: tuple[PlannedStep,...]
    planner: str="deterministic"

def validate_plan(plan: TaskPlan,*,max_steps=20):
    if not isinstance(plan,TaskPlan) or not plan.goal.strip() or len(plan.goal)>4000: raise ValueError("plan requires bounded goal")
    if not 1<=len(plan.steps)<=max_steps: raise ValueError("plan step count outside limit")
    ids=set()
    for step in plan.steps:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",step.step_id) or step.step_id in ids: raise ValueError("step IDs must be unique and normalized")
        ids.add(step.step_id)
        if not step.description.strip() or len(step.description)>1000: raise ValueError("invalid step description")
        if step.tool_name is not None and not re.fullmatch(r"[a-z][a-z0-9_]{1,63}",step.tool_name): raise ValueError("invalid tool name")
        if not isinstance(step.arguments,dict) or len(json.dumps(step.arguments,default=str))>16384: raise ValueError("tool arguments too large")
    return plan

@dataclass(frozen=True)
class ToolPolicy:
    allowed: bool
    requires_approval: bool=True
    max_calls: int=1
    max_argument_bytes: int=16384

class BoundedAgentExecutor:
    """Executes injected tools only after allow-list, approval and resource checks."""
    def __init__(self,tools: dict[str,Callable],policies: dict[str,ToolPolicy],*,max_total_calls=20):
        self.tools,self.policies,self.max_total_calls=dict(tools),dict(policies),max_total_calls
    def execute(self,plan,*,approved_steps=None):
        plan=validate_plan(plan); approved=approved_steps or set(); results=[]; calls={}; total_calls=0
        for step in plan.steps:
            if step.tool_name is None: results.append({"step_id":step.step_id,"status":"planned"}); continue
            if total_calls>=self.max_total_calls:
                results.append({"step_id":step.step_id,"status":"limit_exceeded"}); continue
            policy=self.policies.get(step.tool_name); tool=self.tools.get(step.tool_name)
            if policy is None or not policy.allowed or tool is None:
                results.append({"step_id":step.step_id,"status":"denied"}); continue
            if (policy.requires_approval or step.requires_approval) and step.step_id not in approved:
                results.append({"step_id":step.step_id,"status":"approval_required"}); continue
            calls[step.tool_name]=calls.get(step.tool_name,0)+1
            if calls[step.tool_name]>policy.max_calls:
                results.append({"step_id":step.step_id,"status":"tool_limit_exceeded"}); continue
            if len(json.dumps(step.arguments,allow_nan=False).encode())>policy.max_argument_bytes:
                results.append({"step_id":step.step_id,"status":"arguments_too_large"}); continue
            total_calls += 1
            try:
                value=tool(dict(step.arguments)); encoded=json.dumps(value,ensure_ascii=False,allow_nan=False,default=str)
                if len(encoded)>32768: raise ValueError("tool result too large")
                results.append({"step_id":step.step_id,"status":"completed","result":value})
            except Exception: results.append({"step_id":step.step_id,"status":"failed","error":"tool execution failed"})
        return results

class MultiAgentCoordinator:
    """Bounded parallel fan-out for independently authorized worker callables."""
    def __init__(self,*,max_workers=4,max_tasks=16):
        if not 1<=max_workers<=8 or not 1<=max_tasks<=64: raise ValueError("invalid multi-agent limits")
        self.max_workers,self.max_tasks=max_workers,max_tasks
    def run(self,tasks: dict[str,Callable]):
        if not tasks or len(tasks)>self.max_tasks: raise ValueError("task count outside bounds")
        if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",k) or not callable(v) for k,v in tasks.items()): raise ValueError("invalid worker")
        output={}
        with ThreadPoolExecutor(max_workers=min(self.max_workers,len(tasks))) as pool:
            futures={pool.submit(fn):key for key,fn in tasks.items()}
            for future in as_completed(futures):
                key=futures[future]
                try:
                    value=future.result()
                    output[key]={"status":"completed","result":value} if len(json.dumps(value,default=str))<=32768 else {"status":"failed","error":"worker output too large"}
                except Exception: output[key]={"status":"failed","error":"worker execution failed"}
        return {key:output[key] for key in tasks}

def validate_model_output(text,*,max_chars=100000,required_json=False):
    if not isinstance(text,str) or not text.strip() or len(text)>max_chars or "\x00" in text: raise ValueError("model output is empty, invalid or too large")
    parsed=None
    if required_json:
        try: parsed=json.loads(text)
        except json.JSONDecodeError: raise ValueError("model output is not valid JSON") from None
    return {"valid":True,"length":len(text),"sha256":sha256(text.encode()).hexdigest(),"json":parsed}

@dataclass(frozen=True)
class Evaluation:
    score: float
    passed: bool
    checks: dict[str,bool]

def evaluate_output(output,*,expected_exact=None,required_terms=(),forbidden_terms=()):
    if not isinstance(output,str): raise ValueError("output must be text")
    checks={"non_empty":bool(output.strip()),"exact_match":expected_exact is None or output.strip()==expected_exact,
            "required_terms":all(x.casefold() in output.casefold() for x in required_terms),
            "forbidden_terms":all(x.casefold() not in output.casefold() for x in forbidden_terms)}
    return Evaluation(sum(checks.values())/len(checks),all(checks.values()),checks)

class DriftDetector:
    """Rolling quality signal; reports drift but never silently changes routing."""
    def __init__(self,*,window=50,minimum_samples=10,drop_threshold=0.15):
        if not 2<=window<=1000 or not 2<=minimum_samples<=window or not 0<drop_threshold<1: raise ValueError("invalid drift configuration")
        self._scores=deque(maxlen=window); self.minimum_samples=minimum_samples; self.drop_threshold=drop_threshold
    def add(self,score):
        if not isinstance(score,(int,float)) or not math.isfinite(score) or not 0<=score<=1: raise ValueError("score must be between 0 and 1")
        self._scores.append(float(score)); values=list(self._scores); split=max(1,len(values)//2)
        baseline=sum(values[:split])/split; recent=values[split:] or values[-1:]
        current=sum(recent)/len(recent); ready=len(values)>=self.minimum_samples
        return {"sample_count":len(values),"baseline_score":baseline,"recent_score":current,
                "drift_detected":bool(ready and baseline-current>=self.drop_threshold),"ready":ready}


def register_existing_provider(registry: AdapterRegistry, provider_name: str) -> ProviderAdapter:
    """Register one of the repository's existing provider implementations."""
    from nexora.ai.providers import get_provider
    aliases = {"google": "gemini", "openai_compatible": "openai-compatible"}
    canonical = aliases.get(provider_name, provider_name)
    provider = get_provider(canonical)
    adapter = LegacyProviderAdapter(canonical, provider)
    registry.register(adapter)
    return adapter


def build_provider_registry(provider_names: Sequence[str]) -> AdapterRegistry:
    """Build an explicit registry from configured provider names.

    Missing credentials or unavailable local provider configuration fail fast and
    are reported to the caller; no provider is silently represented as available.
    """
    if not provider_names or len(provider_names) > 8:
        raise ValueError("configure between 1 and 8 provider names")
    registry = AdapterRegistry()
    for name in provider_names:
        register_existing_provider(registry, name)
    return registry
