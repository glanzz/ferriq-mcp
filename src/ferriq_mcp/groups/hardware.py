"""Preview how a circuit fares on noisy hardware."""

from __future__ import annotations

import ferriq

from ..qasm import ToolError, load
from ..states import total_variation
from .simulate import _check_shots, counts_by_clbits

DEVICES = {
    "ibm_falcon_5q": ("IBM Falcon, 5 qubits", ferriq.HardwareNoiseModel.ibm_falcon_5q),
    "ionq_aria": ("IonQ Aria, 25 qubits", ferriq.HardwareNoiseModel.ionq_aria),
    "google_sycamore": ("Google Sycamore, 53 qubits", ferriq.HardwareNoiseModel.google_sycamore),
    "ibm_washington": ("IBM Washington, 127 qubits", ferriq.HardwareNoiseModel.ibm_washington),
}


def _sig4(value: float) -> float:
    return 0.0 if value == 0 else float(f"{value:.4g}")


def _stats(values: list[float]) -> dict[str, float]:
    return {
        "mean": _sig4(sum(values) / len(values)),
        "min": _sig4(min(values)),
        "max": _sig4(max(values)),
    }


def _summarize_noise(noise: ferriq.HardwareNoiseModel) -> dict:
    """Summarize per-qubit error rates for a HardwareNoiseModel."""
    qubits = range(noise.num_qubits())
    readout = [float(noise.readout_error(q).average_error) for q in qubits]
    depolarizing = [float(noise.depolarizing_single_gate(q).error_probability) for q in qubits]
    amplitude_damping = [float(noise.amplitude_damping_single_gate(q).gamma) for q in qubits]
    phase_damping = [float(noise.phase_damping_single_gate(q).lambda_value) for q in qubits]
    return {
        "readout_error": _stats(readout),
        "depolarizing_single_gate": _stats(depolarizing),
        "amplitude_damping_single_gate": _stats(amplitude_damping),
        "phase_damping_single_gate": _stats(phase_damping),
        "idle_noise_enabled": bool(noise.is_idle_noise_enabled()),
        "crosstalk_enabled": bool(noise.is_crosstalk_enabled()),
    }


def list_devices() -> dict:
    """Device noise presets that `run_noisy` accepts.

    The presets approximate each device's published error rates. They are
    for previews, not predictions of a specific calibration.
    """
    devices = []
    for key, (desc, make) in DEVICES.items():
        model = make()
        devices.append(
            {
                "name": key,
                "description": desc,
                "num_qubits": model.num_qubits(),
                "noise": _summarize_noise(model),
            }
        )
    generic_model = ferriq.HardwareNoiseModel(5)
    return {
        "devices": devices,
        "default": "generic",
        "generic": "Default error rates (readout 1 to 2 percent, small gate and idle errors), "
        "sized to the circuit.",
        "generic_noise": {
            "num_qubits": 5,
            "note": "Summarized for a 5-qubit model; run_noisy sizes generic to the circuit.",
            **_summarize_noise(generic_model),
        },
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
        "noise": _summarize_noise(noise),
        "ideal_counts": dict(sorted(ideal.items(), key=lambda kv: -kv[1])[:32]),
        "noisy_counts": dict(sorted(noisy.items(), key=lambda kv: -kv[1])[:32]),
        "total_variation_distance": round(tvd, 4),
    }


def register(server) -> None:
    server.tool()(list_devices)
    server.tool()(run_noisy)
