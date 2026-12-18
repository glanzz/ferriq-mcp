OPENQASM 2.0;
include "qelib1.inc";
// One Grover iteration on two qubits, marking 11. One iteration is exact for N = 4.
qreg q[2];
h q[0];
h q[1];
cz q[0],q[1];
h q[0];
h q[1];
x q[0];
x q[1];
cz q[0],q[1];
x q[0];
x q[1];
h q[0];
h q[1];
