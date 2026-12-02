# Symbolic Verification of Leads-To Properties with PyNuSMV

Assignment 1 of *Formal Methods for Cyber-Physical Systems* (2026/2027).

This project implements a **symbolic model checker for leads-to properties**, i.e. LTL
formulas of the form

```
G (f -> F g)
```

where `f` and `g` are Boolean combinations of atomic formulas (no temporal operators).
The formula states that whenever `f` holds, `g` holds in the same state or at some later
point of the same execution.

The checker works on SMV models loaded through [`pynusmv`](https://pynusmv.readthedocs.io),
represents sets of states with BDDs, and returns either `True` or, when the property is
violated, a **looping counterexample** (lasso).

## Contents

| Path | Description |
|---|---|
| `solution.py` | The model checker (`check_leadsto_spec` and its helpers) |
| `report/` | Report describing the implementation and the correctness arguments |
| `data/` | SMV models used for testing (add the assignment's models here) |

## Requirements

* Python **3.10+**
* `pynusmv`, either
  * installed from the pre-built wheels at <https://github.com/davidebreso/pynusmv/releases/latest>, e.g.

    ```bash
    pip install ./pynusmv-1.0rc8-cp312-cp312-manylinux_2_24_x86_64.whl
    ```

    (pick the wheel matching your Python version and operating system), or
  * run inside the Docker image <https://github.com/LouvainVerificationLab/pynusmv-docker>.

## Usage

```bash
python solution.py path/to/model.smv
```

The script loads the model, goes through every property in it, and for each one prints
whether it is respected, violated (with a counterexample), or skipped because it is not
an LTL property or not a leads-to property.


### Using it from Python

```python
import pynusmv
from solution import check_leadsto_spec

pynusmv.init.init_nusmv()
pynusmv.glob.load_from_file("model.smv")
pynusmv.glob.compute_model()
for prop in pynusmv.glob.prop_database():
    print(check_leadsto_spec(prop.expr))
pynusmv.init.deinit_nusmv()
```

`check_leadsto_spec(spec)` returns

| Result | Meaning |
|---|---|
| `None` | `spec` is not a leads-to formula |
| `(True, None)` | the model satisfies `spec` |
| `(False, trace)` | the model violates `spec`; `trace` is a counterexample |

### Counterexample format

`trace` is a tuple of alternating state and input dictionaries that starts and ends with a
state: `(s0, i0, s1, i1, ..., sm)`. Keys are the state / input variables of the model, values
are their values (as strings). The execution is **looping**: the last state `sm` also appears
earlier in the tuple and marks the start of the loop. For models without input variables the
input dictionaries are empty.

## How it works

The violation of `G (f -> F g)` is `F (f & G !g)`: a reachable state from which `f` holds and
`g` never holds again. The algorithm has three parts.

1. **Symbolic reachability.** Forward breadth-first exploration from the initial states that
   keeps every frontier separately (the states at distance exactly *k* from the initial states).
2. **Infinite-execution fixpoint.** For a Boolean property `phi`, compute the region of states
   with an infinite execution along which `phi` holds at every step:

   ```
   Z0 = state constraints
   Z(n+1) = Z(n) ∩ Pre(Z(n), phi)
   ```

   `phi` is passed to `pre` as a constraint on transitions, so it may also refer to input
   variables (`IVAR`). With `phi = !g` the fixpoint is `W`, the set of states from which `g`
   can be avoided forever.
3. **Verdict.** Let `trigger = [[f]] ∩ [[!g]]` (a constraint over states *and* inputs, so `f` and
   `!g` must hold on the same transition) and `bad = Pre(W, trigger)`. The property is violated
   if and only if some reachable frontier intersects `bad`.

**Counterexample.** The earliest frontier `R_k` meeting `bad` gives a shortest prefix:
a trigger state is picked in `R_k ∩ bad` and the path is rebuilt backwards through
`R_{k-1}, ..., R_0`. From the trigger state the execution is extended inside `W` (first
step constrained by `trigger`, later steps by `!g`) until a state repeats, which closes the loop.

The full correctness argument is in [`report/`](report/).

### Assumptions

* Input variables are attached to the **outgoing transition** of a state: `f` and `g` are
  evaluated on pairs `(s_j, i_j)`.
* Executions are infinite, so deadlocked states are not part of any violating execution.
* Fairness constraints (`JUSTICE`, `COMPASSION`) are not considered.
* Only the `pynusmv` modules `init`, `glob`, `fsm`, `prop`, `dd` are used by the solution
  (plus the helper functions provided with the assignment); the built-in `reachable_states`
  is deliberately not used.

## Author

Suar Alberto - *Formal Methods for Cyber-Physical Systems*, 2026/2027.