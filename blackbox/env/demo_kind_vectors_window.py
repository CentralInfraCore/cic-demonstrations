# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Harness wrapper of the Relay's scripts/demo_kind_vectors.py: the synthetic signers' authorisation window ends with the validity of the synthetic
certificates (2046), as make_acceptance_vectors.WINDOW_END says, instead of the 2027-01-01 default of make_release_vectors.entry().

Why: demo_kind_vectors.py:192 writes acceptance.r.policy() with that default window, while make_acceptance_vectors.build() passes WINDOW_END. With the
default window every demonstration chain stops being accepted on 2027-01-01 (SIGNER_NOT_AUTHORIZED), although nothing about the releases changed
(finding BB-F2). This wrapper changes ONLY the default of the authorisation window of the synthetic signers for this one run; it loosens no check:
the verifier still judges the window, the certificates' own validity, the roles, the keys and the signatures. The Relay tree is not edited.

usage: demo_kind_vectors_window.py <relay-tree> <args of demo_kind_vectors.py...>
"""
import pathlib
import runpy
import sys

relay = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(relay / "pkg/materialization/testdata"))
sys.path.insert(1, str(relay / "pkg/registryrelease/testdata"))
sys.path.insert(2, str(relay / "scripts"))
sys.dont_write_bytecode = True
import make_acceptance_vectors as acceptance  # noqa: E402
import make_release_vectors as r  # noqa: E402

WINDOW_END = acceptance.WINDOW_END
assert WINDOW_END == "2046-01-01T00:00:00Z", WINDOW_END  # the synthetic certificates are valid until 2046-01-01
nb, na = r.entry.__defaults__
assert na == "2027-01-01T00:00:00Z", "the default window is no longer the known one; re-read this wrapper: %r" % (na,)
r.entry.__defaults__ = (nb, WINDOW_END)
sys.argv = [str(relay / "scripts" / "demo_kind_vectors.py")] + sys.argv[2:]
runpy.run_path(sys.argv[0], run_name="__main__")
