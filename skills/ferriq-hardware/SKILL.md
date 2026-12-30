---
name: ferriq-hardware
description: Preview how a quantum circuit would behave on noisy hardware before running it on a real device. Use when the user plans to run on IBM, IonQ or Google hardware, asks how noise affects a result, or compares circuit designs by robustness. Needs the ferriq MCP server with the hardware tools (--tools hardware).
---

# Preview noisy hardware with Ferriq

Real devices make errors in gates, idle time and readout. A quick noisy
simulation shows whether a result will still be visible.

## How

1. Call `list_devices` to see the presets. `generic` uses default error
   rates sized to the circuit.
2. Call `run_noisy` with the circuit, a device and a shot count. It runs the
   circuit with and without noise, using the same seed.
3. Compare `ideal_counts` with `noisy_counts`. `total_variation_distance`
   sums it up: under 0.05 is a small change, over 0.3 means the answer is
   hard to read.
4. Quote the `noise` summary figures (readout error, single-qubit
   depolarizing, amplitude damping, phase damping, idle noise, and crosstalk)
   when reporting a noisy result, and note that `generic` is sized to the
   circuit (`list_devices` summarizes it for 5 qubits).

## Limits

- Noisy runs take one- and two-qubit gates only. Decompose `ccx` and other
  larger gates first, and check the decomposition with `check_equivalence`.
- The presets approximate published error rates. They are not a calibration
  of the device on a given day; say so when you report numbers.
- If the distance is large, suggest shorter circuits, fewer two-qubit gates,
  or error mitigation, and rerun to show the effect.
