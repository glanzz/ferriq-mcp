OPENQASM 2.0;
include "qelib1.inc";
// Three-qubit GHZ state with a linear CNOT chain.
qreg q[3];
h q[0];
cx q[0],q[1];
cx q[1],q[2];
