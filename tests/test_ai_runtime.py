from nexora.ai.runtime import (AdapterRegistry, BoundedAgentExecutor, DriftDetector, Generation, LegacyProviderAdapter, MemoryStore, Message, MultiAgentCoordinator, PlannedStep, ProviderRouter, Route, TaskPlan, ToolPolicy, evaluate_output, fit_context, validate_model_output)
import pytest

class FakeAdapter:
    name="fake"
    def __init__(self,text="ok",fail=False): self.text,self.fail=text,fail
    def generate(self,messages,**kwargs):
        if self.fail: raise RuntimeError("offline")
        return Generation(self.name,kwargs.get("model") or "test-model",self.text)

def test_registry_router_fallback():
    registry=AdapterRegistry(); registry.register(FakeAdapter(fail=True))
    registry.register(type("Second",(),{"name":"second","generate":lambda self,messages,**kwargs:Generation("second","m2","fallback")})())
    assert ProviderRouter(registry,[Route("fake"),Route("second")]).generate([Message("user","hi")]).text=="fallback"

def test_registry_duplicate_and_invalid_name():
    registry=AdapterRegistry(); registry.register(FakeAdapter())
    with pytest.raises(ValueError): registry.register(FakeAdapter())
    with pytest.raises(ValueError): registry.register(type("Bad",(),{"name":"Bad!","generate":lambda *a,**k:None})())

def test_memory_is_owner_scoped():
    memory=MemoryStore(); memory.add("alice","NEXORA provider fallback design"); memory.add("bob","NEXORA provider fallback secrets")
    assert len(memory.retrieve("alice","provider fallback"))==1
    assert memory.retrieve("mallory","provider fallback")==[]
    assert memory.delete_owner("alice")==1

def test_context_budget_keeps_recent():
    messages=[Message("system","rules"),Message("user","x"*900),Message("assistant","y"*900)]
    result=fit_context(messages,max_tokens=600,reserve_tokens=100)
    assert result[-1].role=="assistant" and len(result)<len(messages)

def test_agent_approval_and_allowlist():
    calls=[]; executor=BoundedAgentExecutor({"write":lambda args:calls.append(args) or {"saved":True}},
        {"write":ToolPolicy(True,True,1)})
    plan=TaskPlan("save",(PlannedStep("s1","write","write",{"x":1}),))
    assert executor.execute(plan)[0]["status"]=="approval_required"
    assert executor.execute(plan,approved_steps={"s1"})[0]["status"]=="completed"
    assert len(calls)==1

def test_multi_agent_collects_failure():
    result=MultiAgentCoordinator(max_workers=2).run({"a":lambda:3,"b":lambda:(_ for _ in ()).throw(RuntimeError())})
    assert result["a"]["result"]==3 and result["b"]["status"]=="failed"

def test_output_validation_and_quality():
    assert validate_model_output('{"ok":true}',required_json=True)["json"]=={"ok":True}
    with pytest.raises(ValueError): validate_model_output("bad",required_json=True)
    assert evaluate_output("NEXORA ready",required_terms=["ready"]).passed
    assert not evaluate_output("bad",expected_exact="good").passed

def test_drift_detector():
    detector=DriftDetector(window=20,minimum_samples=10,drop_threshold=0.2)
    for _ in range(10): status=detector.add(0.95)
    for _ in range(5): status=detector.add(0.2)
    assert status["drift_detected"]

def test_legacy_adapter():
    class Provider:
        def generate(self,prompt): return type("Result",(),{"provider":"legacy","model":"echo","text":prompt})()
    result=LegacyProviderAdapter("legacy",Provider()).generate([Message("user","hello")])
    assert result.provider=="legacy" and "HELLO: hello" in result.text
