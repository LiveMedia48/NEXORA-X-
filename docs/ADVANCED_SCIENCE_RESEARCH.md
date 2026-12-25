# Advanced Science & Technology Research

## Scope and trust boundaries
These packages provide bounded classical simulations and offline descriptive analysis. They are not validated laboratory instruments, clinical software, flight software, certified engineering tools, or evidence of scientific discovery. No code here sends commands to laboratory, quantum, EEG/BCI, spacecraft, or other physical hardware. Hardware connectivity is an adapter boundary requiring separate implementation, security review, device qualification, calibration, and authorization.

## Quantum
`nexora.advanced_computing.quantum` supports bounded statevector simulation (default maximum 12 qubits), circuit validation, seeded shot sampling, basic gates, and provider registration. The `QuantumHardwareGateway` is an interface contract, not a working hardware driver. Its optional stochastic phase-flip approximation is not a calibrated depolarizing channel or hardware noise model.

## Biotechnology
DNA helpers expose base statistics, reverse complement, k-mer counts, sliding GC windows, and reading-frame translation. Ambiguous N bases are omitted from k-mer counts and GC denominators; unknown codons translate to X. No clinical variant interpretation is provided.

## BCI / EEG
The offline pipeline validates samples, optionally applies moving-average smoothing, computes time-domain features, and estimates broad band power using a Hann-windowed direct DFT. It does not connect to EEG hardware, guarantee artifact removal, infer intent, or diagnose conditions. Preprocessing can distort signal content and must be recorded.

## Photonics
Mach-Zehnder is an ideal lossless two-port analytical model, not a Maxwell/electromagnetic field solver. Coupler imbalance, propagation loss, dispersion, polarization and detector noise are excluded.

## Materials / XRD
Bragg spacing assumes known monochromatic wavelength and ideal geometry. Peak screening finds local maxima in sampled intensity; no background subtraction, profile fitting, calibration, indexing, or phase identification is performed.

## Space
Circular orbit and RK4 propagation use ideal point-mass two-body mechanics. Atmosphere, J2, third bodies, radiation pressure, thrust, attitude coupling and relativistic effects are omitted. Not suitable for operational navigation.

## Spatial and neuromorphic
Spatial transforms use right-handed coordinates and Rz*Ry*Rx Euler convention. LIF networks are idealized mathematical abstractions, not biological models.

## Reproducibility
Record source data, units, calibration, uncertainty, model parameters, random seed, software revision, preprocessing, and limitations. Use invariant checks and timestep-convergence studies. Unit tests are regression checks, not scientific validation. Report precision only to the level justified by measurement uncertainty.
