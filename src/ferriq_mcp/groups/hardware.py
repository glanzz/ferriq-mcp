"""Preview how a circuit fares on noisy hardware."""

from __future__ import annotations

import ferriq

from ..qasm import ToolError, load
from ..states import total_variation
from . import register_read_only_tool
from .simulate import _check_shots, counts_by_clbits

DEVICES = {
    "ibm_falcon_5q": ("IBM Falcon, 5 qubits", ferriq.HardwareNoiseModel.ibm_falcon_5q),
    "ionq_aria": ("IonQ Aria, 25 qubits", ferriq.HardwareNoiseModel.ionq_aria),
    "google_sycamore": ("Google Sycamore, 53 qubits", ferriq.HardwareNoiseModel.google_sycamore),
    "ibm_washington": ("IBM Washington, 127 qubits", ferriq.HardwareNoiseModel.ibm_washington),
}


def list_devices() -> dict:
    """Device noise presets that `run_noisy` accepts.

    The presets approximate each device's published error rates. They are
    for previews, not predictions of a specific calibration.
    """
    return {
        "devices": [
            {"name": key, "description": desc, "num_qubits": make().num_qubits()}
            for key, (desc, make) in DEVICES.items()
        ],
        "default": "generic",
        "generic": "Default error rates (readout 1 to 2 percent, small gate and idle errors), "
        "sized to the circuit.",
    }


def run_noisy(circuit: str, device: str = "generic", shots: int = 2000, seed: int | None = 7) -> dict:
    """Sample a circuit with and without a device noise model, and compare.

    Returns both sets of counts and the total variation distance between
    them (0 means noise changed nothing, 1 means the distributions don't
    overlap). Qubit 0 is the rightmost character.

    Noisy runs support one- and two-qubit gates only, so decompose gates
    such as `ccx` first.

    Args:
        circuit: OpenQASM 2.0.
        device: A name from `list_devices`, or "generic".
        shots: Samples for each run, 1 to 100,000.
        seed: Fixes the random draws; pass null for fresh draws each call.
    """
    _check_shots(shots)
    program = load(circuit)
    n = program.circuit.num_qubits
    if device == "generic":
        noise = ferriq.HardwareNoiseModel(n)
    elif device in DEVICES:
        noise = DEVICES[device][1]()
        if noise.num_qubits() < n:
            raise ToolError(f"{device} has {noise.num_qubits()} qubits; the circuit needs {n}.")
    else:
        raise ToolError(f"Unknown device '{device}'. Call list_devices for the names.")

    ideal = ferriq.Simulator(ferriq.SimulatorConfig(seed=seed)).run_with_shots(program.circuit, shots)
    try:
        noisy = ferriq.Simulator(ferriq.SimulatorConfig(seed=seed, noise_model=noise)).run_with_shots(
            program.circuit, shots
        )
    except NotImplementedError as e:
        raise ToolError(
            f"Noisy simulation stopped: {e}. Decompose gates on three or more qubits "
            "(such as ccx) into one- and two-qubit gates first."
        ) from None
    ideal = counts_by_clbits(ideal, program)
    noisy = counts_by_clbits(noisy, program)
    tvd = total_variation({k: v / shots for k, v in ideal.items()}, {k: v / shots for k, v in noisy.items()})
    return {
        "device": device,
        "shots": shots,
        "ideal_counts": dict(sorted(ideal.items(), key=lambda kv: -kv[1])[:32]),
        "noisy_counts": dict(sorted(noisy.items(), key=lambda kv: -kv[1])[:32]),
        "total_variation_distance": round(tvd, 4),
    }


def register(server) -> None:
    register_read_only_tool(server, list_devices, "List noise devices", idempotent=True)
    register_read_only_tool(server, run_noisy, "Run noisy simulation", idempotent=False)
