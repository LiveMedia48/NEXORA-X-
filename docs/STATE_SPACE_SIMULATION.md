# State-space simulation engine

Endpoint: `POST /api/v1/simulation/state-space`.

The numerical model is continuous-time linear state space:

```
dx/dt = A*x + B*u
y     = C*x + D*u
```

The engine uses explicit Euler integration with caller-supplied time step and
input signal. State, input and output dimensions are each bounded to 32;
simulation length is bounded to 5,000 steps; the returned trace is sampled to
at most approximately 2,000 records. Non-finite inputs and numerical divergence
are rejected.

This is a deterministic numerical foundation for digital-twin experiments.
It is not a validated physical model, does not estimate model parameters, does
not guarantee numerical stability, and never sends commands to connected
hardware. Safety-critical use requires domain-specific validation and a
validated solver/model.


## Digital-twin integration

A saved digital twin can be used as the initial condition through
`POST /api/v1/digital-twins/{twin_id}/simulate`. If its state object contains
a numeric `state_vector`, that vector overrides the request's
`initial_state`; otherwise the request value is used. The endpoint returns
the source snapshot timestamp and simulation trace but does not mutate the
saved twin state or send hardware commands.
