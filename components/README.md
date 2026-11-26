# components/ — bundled copy of PySPN

This folder is a copy of the `components/` package of PySPN
(https://github.com/jo-chr/pyspn), the stochastic Petri net library that runs
the simulations. It is based on upstream commit `77d818d` (16 September 2025)
with a few changes listed below. It is included so that the repository runs
without installing PySPN separately and so that the results do not change when
PySPN changes.

PySPN is licensed under the GNU General Public License v3.0, and so is this
repository (see `../LICENSE`).

## What we changed

- `spn.py`: `add_place`, `add_transition` and the `add_*_arc` methods on the
  `SPN` class, so a net can be built with method calls (the PNML parser uses
  them). Optional "parallel timing" for transitions (one clock per token
  instead of one per transition); the example models do not use it.
- `spn_simulate.py`: the simulation loop needed for parallel timing
  (`sample_firing_delay`, `start_parallel_instances`, `fire_parallel_instance`,
  `find_next_firing`). Without parallel timing, transitions behave as in
  upstream PySPN.
- `spn_visualization.py`: `draw_spn` takes a `rankdir` argument and shows how
  many tokens are in service.

`spn_io.py` and `RNGFactory.py` are unchanged.

## Distribution parameters

`RNGFactory.get_delay` passes the parameters `a`, `b`, `c` of a transition
straight to `scipy.stats`:

| PNML type | call | meaning |
|---|---|---|
| `expon`   | `expon.rvs(a, b)`      | `a` = location (normally 0), `b` = mean |
| `triang`  | `triang.rvs(a, b, c)`  | `a` = position of the mode between 0 and 1, `b` = minimum, `c` = width (maximum = `b + c`) |
| `uniform` | `uniform.rvs(a, b)`    | `a` = minimum, `b` = width |
| `norm`    | `norm.rvs(a, b)`       | `a` = mean, `b` = standard deviation |
| `det`     | —                      | fixed delay `a` |

An exponential written as `a="48"`, `b="0"` therefore gives a fixed delay of
48, not a random one with mean 48.

## Random numbers

PySPN draws delays with `scipy.stats.<distribution>.rvs` and picks between
competing immediate transitions with `random.uniform`. Both use the global
NumPy and Python random generators. `run_single_replication` in
`dt_experiment_generator/run_pyspn_experiment.py` seeds both before every
replication, which is why a run can be repeated exactly.
