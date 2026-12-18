OPENQASM 2.0;
include "qelib1.inc";
// The same QFT with each controlled phase written as cp, and the final swap as three CNOTs.
qreg q[3];
h q[2];
cp(pi/2) q[1],q[2];
cp(pi/4) q[0],q[2];
h q[1];
cp(pi/2) q[0],q[1];
h q[0];
cx q[0],q[2];
cx q[2],q[0];
cx q[0],q[2];
