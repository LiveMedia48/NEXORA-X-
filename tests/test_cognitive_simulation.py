import pytest
from nexora.research.cognitive_simulation import CognitiveArchitectureSimulation, CognitiveObservation

def test_cognitive_cycle_is_bounded():
    sim=CognitiveArchitectureSimulation(working_memory_capacity=2)
    state=sim.cycle([CognitiveObservation("low",0.1,0.2),CognitiveObservation("high",0.9,0.8),CognitiveObservation("medium",0.5,0.5)],["evaluate evidence"])
    assert state.working_memory==("high","medium") and state.cycle==1
    assert 0<=state.confidence<=1

def test_report_disclaims_agi():
    report=CognitiveArchitectureSimulation().report()
    assert report["research_only"] is True and report["agi_claim"] is False and report["limitations"]

def test_invalid_observation():
    with pytest.raises(ValueError): CognitiveArchitectureSimulation().cycle([CognitiveObservation("",0.5,0.5)])
