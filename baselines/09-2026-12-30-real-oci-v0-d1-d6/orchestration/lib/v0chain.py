# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chained signatures for the append-only IaC branches (state and intent): the manifest v5-chain.

The developer commit hook (cic-tree-manifest/v4) binds the tree, the author, the committer, the message and the signer's public key. It does
NOT bind the parents, on purpose: the hook runs before the commit exists, `--amend` changes the parent, and `git rebase` does not run the hook
again (measured in the hook's own notes). Neither applies to the IaC branches of a run: they are made by plumbing (`commit_on_branch`), the parent is
known when the commit is made, and a branch is only ever extended. So here the signature binds the parent too. The tip's signature then covers
the whole history through the parent hashes, and no commit can be changed, dropped or spliced without a signature that no longer verifies.

Manifest (text, then sha256, then ECDSA over that prehashed digest, as the hook and the Vault transit key do):

    cic-tree-manifest/v5-chain
    object-format: sha1|sha256
    signer-public-key: <base64 DER SubjectPublicKeyInfo>
    author: <ident without timestamp>
    committer: <ident without timestamp>
    branch: <branch>
    parents: <oid>|-            (the one parent of the commit, or - for the root)
    message-sha256: <base64 sha256 of the message above the signing block>
    tree: <oid>
    <git ls-tree -r -t of the tree, sorted>

The tree id and the sorted listing each imply the other (the id is a hash of the listing), so the mutation of either alone is an equivalent mutant; the tests
kill the removal of both. This binds the key; it does not make the key trusted. `verify_chain` takes the trusted public keys as its trust anchor, and an optional expected head
(a recorded tip) because a chain cut back to an older tip is still a valid chain.

The signer is a small interface. `LocalTestSigner` (a throwaway key, openssl) is the synthetic one. The Vault signer (V0_CHAIN_SIGN=vault, owner GO 2026-12-30) signs with the developer\ntransit key of the 18200 Vault and checks every signature against the key's certificate.
"""
import base64
import hashlib
import os
import subprocess
import tempfile

MANIFEST = "cic-tree-manifest/v5-chain"
MARK = "\n---\n[chain-signing]\n"


class ChainRefusal(Exception):
    """A signing or verification step the module refuses; it names what is wrong."""


def _b64(b):
    return base64.b64encode(b).decode()


def _openssl(args, data=None):
    r = subprocess.run(["openssl", *args], input=data, capture_output=True)
    if r.returncode != 0:
        raise ChainRefusal("openssl %s failed: %s" % (args[0], r.stderr.decode().strip()))
    return r.stdout


class LocalTestSigner:
    """A synthetic signer: an ECDSA P-256 key in a local file. For tests and synthetic runs only; never a Vault key."""

    def __init__(self, keyfile):
        if not os.path.isfile(keyfile):
            raise ChainRefusal("no test key at %s" % keyfile)
        self.keyfile = keyfile
        self._pub = _openssl(["pkey", "-in", keyfile, "-pubout", "-outform", "DER"])

    @staticmethod
    def generate(path):
        """Make a throwaway key file (mode 600) and return a signer for it."""
        pem = _openssl(["ecparam", "-name", "prime256v1", "-genkey", "-noout"])
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(pem)
        return LocalTestSigner(path)

    def public_key(self):
        return _b64(self._pub)

    def sign_digest(self, digest):
        """The ECDSA signature (DER) of a sha256 digest, base64."""
        with tempfile.TemporaryDirectory() as td:
            dp = os.path.join(td, "d")
            with open(dp, "wb") as f:
                f.write(digest)
            return _b64(_openssl(["pkeyutl", "-sign", "-inkey", self.keyfile, "-in", dp]))


class VaultSigner:
    """The real signer: the developer transit key of the 18200 Vault (cic-my-sign-key), the same key and certificate the commit hook uses.

    The token is read from its file and only ever sent in a request header; it is never printed, logged or put on a command line. The public key
    comes from the certificate Vault stores for the key, and every signature is checked against it before it is used (a drifted key is refused).
    """

    def __init__(self):
        import json
        import ssl
        import urllib.request
        rt = os.environ.get("XDG_RUNTIME_DIR", "")
        self.addr = os.environ.get("VAULT_ADDR", "https://127.0.0.1:18200")
        if not self.addr.startswith("https://"):
            raise ChainRefusal("VAULT_ADDR is not https; the token is not sent over a clear channel")
        self.key = "cic-my-sign-key"
        tokf = os.environ.get("CIC_VAULT_TOKEN_FILE", rt + "/vault/sign-token")
        cafile = os.environ.get("CIC_VAULT_CA_FILE", rt + "/vault/server.crt")
        if not (os.path.isfile(tokf) and os.path.isfile(cafile)):
            raise ChainRefusal("the Vault token file or CA file is missing")
        self._tok = open(tokf).read().strip()
        self._ctx = ssl.create_default_context(cafile=cafile)
        self._json, self._req = json, urllib.request
        cert = self._call("/v1/%s/data/crt" % self.key)["data"]["data"]["bar"]
        pem = _openssl(["x509", "-noout", "-pubkey"], cert.encode()).decode()
        self._pub = _openssl(["pkey", "-pubin", "-outform", "DER"], pem.encode())
        self.cert_pem = cert

    def _call(self, path, body=None):
        rq = self._req.Request(self.addr + path, data=None if body is None else self._json.dumps(body).encode(), method="GET" if body is None else "POST",
                               headers={"X-Vault-Token": self._tok})
        try:
            with self._req.urlopen(rq, timeout=20, context=self._ctx) as r:
                return self._json.loads(r.read())
        except Exception as e:   # the message names the failure, never the request
            raise ChainRefusal("the Vault call %s failed: %s" % (path.split("/")[2], type(e).__name__))

    def public_key(self):
        return _b64(self._pub)

    def sign_digest(self, digest):
        out = self._call("/v1/transit/sign/" + self.key, {"input": _b64(digest), "prehashed": True, "hash_algorithm": "sha2-256"})
        sig = out.get("data", {}).get("signature", "")
        if not sig.startswith("vault:v"):
            raise ChainRefusal("Vault returned no signature")
        raw = base64.b64decode(sig.split(":", 2)[2])
        with tempfile.TemporaryDirectory() as td:
            for n, data in (("pub", self._pub), ("dig", digest), ("sig", raw)):
                with open(os.path.join(td, n), "wb") as f:
                    f.write(data)
            r = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-keyform", "DER", "-inkey", td + "/pub", "-in", td + "/dig", "-sigfile", td + "/sig"],
                               capture_output=True)
        if r.returncode != 0:
            raise ChainRefusal("the Vault signature does not verify against the certificate's key: the transit key and the certificate have drifted apart")
        return _b64(raw)


def public_key_of_certificate(pem):
    """The base64 DER public key of a certificate (PEM text): the trusted key derived from the issuer's certificate."""
    return _b64(_openssl(["pkey", "-pubin", "-outform", "DER"], _openssl(["x509", "-noout", "-pubkey"], pem.encode())))


def signer_from_env():
    """The signer the environment asks for, or None (commits stay unsigned, as before)."""
    mode = os.environ.get("V0_CHAIN_SIGN", "")
    if not mode:
        return None
    if mode == "vault":
        return VaultSigner()
    if mode == "test":
        return LocalTestSigner(os.environ.get("V0_CHAIN_SIGNER_KEY", ""))
    raise ChainRefusal("V0_CHAIN_SIGN must be empty, test or vault")


def _git(iac, *args, data=None):
    r = subprocess.run(["git", "-C", iac, "-c", "core.hooksPath=/dev/null", *args], input=data, capture_output=True,
                       env=dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null"))
    if r.returncode != 0:
        raise ChainRefusal("git %s failed: %s" % (" ".join(args), r.stderr.decode().strip()))
    return r.stdout


def manifest_digest(iac, tree, parents, branch, author, committer, body, signer_public_key):
    """The sha256 digest (bytes) of the v5-chain manifest of a commit that is, or will be, made."""
    if len(parents) > 1:
        raise ChainRefusal("a chained commit has at most one parent")
    fmt = _git(iac, "rev-parse", "--show-object-format").decode().strip() or "sha1"
    listing = "\n".join(sorted(_git(iac, "ls-tree", "-r", "-t", tree).decode().splitlines()))
    text = "\n".join([MANIFEST, "object-format: " + fmt, "signer-public-key: " + signer_public_key, "author: " + author, "committer: " + committer,
                      "branch: " + branch, "parents: " + (parents[0] if parents else "-"),
                      "message-sha256: " + _b64(hashlib.sha256(body.encode()).digest()), "tree: " + tree, listing]) + "\n"
    return hashlib.sha256(text.encode()).digest()


def signed_message(iac, tree, parents, branch, author, committer, body, signer):
    """The message of a chained commit: the body, then the signing block."""
    if MARK.strip() in body:
        raise ChainRefusal("the message already carries a signing block")
    pub = signer.public_key()
    sig = signer.sign_digest(manifest_digest(iac, tree, parents, branch, author, committer, body, pub))
    return "%s%smanifest = %s\nsigner-public-key = %s\nsignature = %s" % (body, MARK, MANIFEST, pub, sig)


def _commit(iac, oid):
    """The parts of a commit object: tree, parents, author and committer idents without timestamps, the message."""
    raw = _git(iac, "cat-file", "commit", oid).decode()
    head, _, msg = raw.partition("\n\n")
    tree, parents, author, committer = "", [], "", ""
    for ln in head.splitlines():
        k, _, v = ln.partition(" ")
        if k == "tree":
            tree = v
        elif k == "parent":
            parents.append(v)
        elif k in ("author", "committer"):
            ident = v.rsplit(" ", 2)[0]   # drop "<timestamp> <tz>"
            if k == "author":
                author = ident
            else:
                committer = ident
    return tree, parents, author, committer, msg


def verify_commit(iac, oid, branch, trusted_keys=None):
    """The problems of one commit (empty list: it verifies)."""
    tree, parents, author, committer, msg = _commit(iac, oid)
    msg = msg[:-1] if msg.endswith("\n") else msg
    if MARK not in msg:
        return ["%s: no chain-signing block" % oid[:12]]
    body, _, block = msg.partition(MARK)
    fields = dict(ln.split(" = ", 1) for ln in block.splitlines() if " = " in ln)
    if fields.get("manifest") != MANIFEST:
        return ["%s: not a %s signature" % (oid[:12], MANIFEST)]
    pub, sig = fields.get("signer-public-key", ""), fields.get("signature", "")
    if not pub or not sig:
        return ["%s: the signing block is incomplete" % oid[:12]]
    if trusted_keys is not None and pub not in trusted_keys:
        return ["%s: the signer's key is not a trusted key" % oid[:12]]
    try:
        digest = manifest_digest(iac, tree, parents, branch, author, committer, body, pub)
        with tempfile.TemporaryDirectory() as td:
            for n, data in (("pub", base64.b64decode(pub)), ("dig", digest), ("sig", base64.b64decode(sig))):
                with open(os.path.join(td, n), "wb") as f:
                    f.write(data)
            r = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-keyform", "DER", "-inkey", td + "/pub", "-in", td + "/dig", "-sigfile", td + "/sig"],
                               capture_output=True)
        if r.returncode != 0:
            return ["%s: the signature does not verify (the commit, its parent, its branch or its key differs from what was signed)" % oid[:12]]
    except (ChainRefusal, ValueError) as e:
        return ["%s: %s" % (oid[:12], e)]
    return []


def verify_chain(iac, branch, trusted_keys=None, expect_head=None):
    """Verify every commit of a branch back to its root. Returns {"ok", "count", "head", "problems"}."""
    try:
        head = _git(iac, "rev-parse", "--verify", "refs/heads/" + branch).decode().strip()
    except ChainRefusal:
        return {"ok": False, "count": 0, "head": None, "problems": ["the branch %s does not exist" % branch]}
    problems = []
    if expect_head and head != expect_head:
        problems.append("the head is %s, the recorded head is %s (the chain was cut back, extended or replaced)" % (head[:12], expect_head[:12]))
    oids = _git(iac, "rev-list", "--topo-order", head).decode().split()
    for oid in oids:
        problems += verify_commit(iac, oid, branch, trusted_keys)
    root = [o for o in oids if not _commit(iac, o)[1]]
    if len(root) != 1:
        problems.append("the branch has %d roots, one is expected" % len(root))
    return {"ok": not problems, "count": len(oids), "head": head, "problems": problems}
