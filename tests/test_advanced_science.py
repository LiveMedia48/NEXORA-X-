import math, pytest
from nexora.advanced_computing.quantum import Gate,simulate_circuit,validate_circuit,LocalStatevectorProvider,QuantumProviderRegistry
from nexora.bci.signal import moving_average_filter,extract_time_features,process_eeg
from nexora.biotech.sequences import count_kmers,gc_windows,translate_coding_frame
from nexora.materials.xrd import analyze_xrd_peaks
from nexora.space.orbits import propagate_two_body
from nexora.spatial.transforms import compose_transform,transform_point,multiply_transforms
from nexora.advanced_computing.neuromorphic import simulate_lif_network
def test_quantum_hadamard_and_seeded_shots():
 r=simulate_circuit(1,[Gate("H",(0,))],shots=1000,seed=4);assert r["probabilities"]==pytest.approx([.5,.5]);assert sum(r["counts"].values())==1000
def test_quantum_bell_state_and_validation():
 assert simulate_circuit(2,[Gate("H",(0,)),Gate("CNOT",(1,),(0,))])["probabilities"]==pytest.approx([.5,0,0,.5])
 with pytest.raises(ValueError):validate_circuit(2,[Gate("X",(2,))])
def test_provider_registry():
 r=QuantumProviderRegistry();r.register(LocalStatevectorProvider());assert r.execute("local-statevector",1,[])["probabilities"]==[1.,0.]
def test_bci_features():
 assert moving_average_filter([1,2,3],2)==[1,1.5,2.5];assert extract_time_features([1,-1,1,-1])["rms"]==pytest.approx(1)
 assert process_eeg([math.sin(2*math.pi*10*i/128) for i in range(128)],128)["spectral"]["dominant_band"]=="alpha"
def test_biotech_analytics():
 assert count_kmers("ACGTAC",2)["AC"]==2;assert gc_windows("ACGT",4)[0]["gc_percent"]==50;assert translate_coding_frame("ATGTAA")=="M*"
def test_xrd_peaks():
 r=analyze_xrd_peaks([20,30,40,50,60],[0,2,8,2,0]);assert r["peak_count"]==1;assert r["peaks"][0]["two_theta_deg"]==40
def test_orbit_rk4_energy_drift():
 mu=3.986004418e14;r=6771000.;v=math.sqrt(mu/r);out=propagate_two_body([r,0,0],[0,v,0],60,.5);assert out["relative_energy_drift"]<1e-8
def test_spatial_transform():
 m=compose_transform([1,2,3],[0,0,0])["matrix_4x4"];assert transform_point(m,[1,1,1])==[2,3,4];assert multiply_transforms(m,[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]])==m
def test_lif_network():
 r=simulate_lif_network([[30,30,30],[0,0,0]],threshold_mv=1);assert r["spike_indices"][0];assert r["neuron_count"]==2

def test_nonideal_photonics_conserves_or_loses_power_only():
 from nexora.advanced_computing.photonics import simulate_mach_zehnder_nonideal
 r=simulate_mach_zehnder_nonideal(.2,.7,2.0,coupler_1_ratio=.6,coupler_2_ratio=.4,arm_a_loss_db=1.0)
 assert r["total_output_power_mw"] <= 2.0 + 1e-12
 assert r["insertion_loss_mw"] >= 0
def test_state_space_deterministic_and_step_refinement():
 from nexora.simulation.state_space import simulate_state_space
 kwargs=dict(A=[[-1.0]],B=[[0.0]],C=[[1.0]],D=[[0.0]],initial_state=[1.0],input_vector=[0.0])
 coarse=simulate_state_space(**kwargs,dt=.01,steps=100)
 fine=simulate_state_space(**kwargs,dt=.005,steps=200)
 exact=math.exp(-1.0)
 assert abs(fine["final_state"][0]-exact) < abs(coarse["final_state"][0]-exact)
 assert simulate_state_space(**kwargs,dt=.01,steps=100)==coarse
