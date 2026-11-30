#!/usr/bin/env python3
"""Read-only diagnostic: compare live WebUI Auth security AST with pinned historical source.

This is NOT an auth server, a web proxy, a credentials broker or a deployment
tool.  It prints a fixed vocabulary of verdicts only; no live source, secrets,
paths, tokens, cookies, identifiers, environment values, or source hashes.
"""
import argparse
import ast
import hashlib
import pathlib
import subprocess

EXPECTED_BLOBS = {
    "main": "6fbe982409e3cf1fefc4221304817d8ae7f7762b",
    "helper": "ab7f73e765a5e1bf667f27c97dbf298d42742ff0",
}
MAX_BYTES = 180000
VERDICTS = ("MATCH", "DIFFERENT", "MISSING", "UNVERIFIED")

# These are complete ASTs of the pinned EXISTING original methods, not
# hand-reimplemented auth logic. Changing a method's control flow fails closed.
GROUPS = {
    "VOICE_AUTH_AST_WS_GATE": [
        ("Config", "__init__"),
        ("State", "active"),
        ("AuthHandler", "ws_auth"),
        ("AuthHandler", "origin_ok"),
        ("AuthHandler", "cookie"),
        ("AuthServer", "__init__"),
    ],
    "VOICE_AUTH_AST_LOGIN_LOGOUT": [
        ("State", "too_many"),
        ("State", "fail"),
        ("State", "issue"),
        ("State", "revoke"),
        ("AuthHandler", "do_POST"),
    ],
    "VOICE_AUTH_AST_REQUEST_ROUTING": [
        ("AuthHandler", "do_GET"),
        ("AuthHandler", "respond"),
        ("AuthHandler", "deny"),
    ],
}
BASELINE_CONST_NAMES = {
    "COOKIE_NAME", "MAX_BODY", "SESSION_TTL_SECONDS",
    "MAX_SESSIONS", "MAX_FAILURES", "FAILURE_WINDOW_SECONDS",
}


def read_small(path):
    data = pathlib.Path(path).read_bytes()
    if len(data) > MAX_BYTES:
        raise ValueError("oversize")
    return data


def blob_sha(data):
    return hashlib.sha1(("blob %d\0" % len(data)).encode() + data).hexdigest()


def fetch_live(container, file_name):
    # Only exact, fixed paths and argv. No shell, production write, service
    # restart, Docker copy, HTTP, env dump or source logging.
    p = subprocess.run(
        ["docker", "exec", container, "cat", "/project/tools/ai/" + file_name],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10,
        check=False,
    )
    if p.returncode or not p.stdout or len(p.stdout) > MAX_BYTES:
        raise ValueError("unreadable")
    return p.stdout


def parse(data):
    return ast.parse(data.decode("utf-8"))


def method_index(tree):
    out = {}
    for top in tree.body:
        if not isinstance(top, ast.ClassDef):
            continue
        for node in top.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out[(top.name, node.name)] = node
    return out


def canonical(node):
    return ast.dump(node, annotate_fields=True, include_attributes=False)


def compare_methods(before, after, names):
    original = method_index(before)
    current = method_index(after)
    if any(name not in original for name in names):
        return "UNVERIFIED"
    if any(name not in current for name in names):
        return "MISSING"
    return ("MATCH" if all(canonical(original[n]) == canonical(current[n]) for n in names)
            else "DIFFERENT")


def constant_index(tree):
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for name in node.targets:
                if isinstance(name, ast.Name) and name.id in BASELINE_CONST_NAMES:
                    out[name.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id in BASELINE_CONST_NAMES:
                out[node.target.id] = node.value
    return out


def compare_constants(before, after):
    a, b = constant_index(before), constant_index(after)
    if any(k not in a for k in BASELINE_CONST_NAMES):
        return "UNVERIFIED"
    if any(k not in b for k in BASELINE_CONST_NAMES):
        return "MISSING"
    return ("MATCH" if all(canonical(a[k]) == canonical(b[k]) for k in BASELINE_CONST_NAMES)
            else "DIFFERENT")


def declared_methods(tree):
    return sorted(method_index(tree).keys())


def module_statement_index(tree):
    # Detect top-level executable/import/assignment differences independent of
    # harmless whitespace, comments and line numbers.
    return [canonical(n) for n in tree.body
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reference-main", required=True)
    ap.add_argument("--reference-helper", required=True)
    ap.add_argument("--container", default="s3-voice-webui-auth")
    ap.add_argument("--test-current-main")
    ap.add_argument("--test-current-helper")
    args = ap.parse_args()
    test_mode = args.test_current_main is not None
    if test_mode != (args.test_current_helper is not None):
        ap.error("test files must be supplied together")

    try:
        refs = {
            "main": read_small(args.reference_main),
            "helper": read_small(args.reference_helper),
        }
        if any(blob_sha(data) != EXPECTED_BLOBS[key] for key, data in refs.items()):
            print("VOICE_AUTH_REFERENCE=PIN_MISMATCH")
            return 2
        old = {key: parse(data) for key, data in refs.items()}
        print("VOICE_AUTH_REFERENCE=PINNED")
    except (OSError, ValueError, SyntaxError, UnicodeError):
        print("VOICE_AUTH_REFERENCE=UNVERIFIED")
        return 2

    try:
        live = {
            "main": read_small(args.test_current_main) if test_mode
                    else fetch_live(args.container, "webui_auth.py"),
            "helper": read_small(args.test_current_helper) if test_mode
                      else fetch_live(args.container, "webui_text.py"),
        }
        new = {key: parse(data) for key, data in live.items()}
    except (OSError, ValueError, SyntaxError, UnicodeError,
            subprocess.TimeoutExpired):
        for key in GROUPS:
            print(key + "=UNVERIFIED")
        print("VOICE_AUTH_AST_SESSION_CONSTANTS=UNVERIFIED")
        print("VOICE_AUTH_AST_METHOD_SET=UNVERIFIED")
        print("VOICE_AUTH_AST_TOPLEVEL=UNVERIFIED")
        print("VOICE_AUTH_AST_HELPER=UNVERIFIED")
        print("VOICE_AUTH_AST_REUSE_DECISION=BLOCKED")
        print("VOICE_AUTH_AST_ONLY_NOT_RUNTIME_ATTESTATION")
        return 0

    values = {}
    for name, methods in GROUPS.items():
        values[name] = compare_methods(old["main"], new["main"], methods)
    values["VOICE_AUTH_AST_SESSION_CONSTANTS"] = compare_constants(
        old["main"], new["main"])
    values["VOICE_AUTH_AST_METHOD_SET"] = (
        "MATCH" if declared_methods(old["main"]) == declared_methods(new["main"])
        else "DIFFERENT"
    )
    values["VOICE_AUTH_AST_TOPLEVEL"] = (
        "MATCH" if module_statement_index(old["main"]) ==
        module_statement_index(new["main"]) else "DIFFERENT"
    )
    values["VOICE_AUTH_AST_HELPER"] = (
        "MATCH" if canonical(old["helper"]) == canonical(new["helper"])
        else "DIFFERENT"
    )
    for name, verdict in values.items():
        assert verdict in VERDICTS
        print(name + "=" + verdict)
    gate_keys = list(GROUPS) + [
        "VOICE_AUTH_AST_SESSION_CONSTANTS", "VOICE_AUTH_AST_METHOD_SET",
        "VOICE_AUTH_AST_TOPLEVEL", "VOICE_AUTH_AST_HELPER"]
    print("VOICE_AUTH_AST_REUSE_DECISION=" +
          ("STATIC_EQUIVALENCE_CANDIDATE"
           if all(values[k] == "MATCH" for k in gate_keys)
           else "BLOCKED"))
    # Even STATIC_EQUIVALENCE_CANDIDATE does NOT establish live process
    # attestation, browser login integration, Cloudflare coverage or 101/403.
    print("VOICE_AUTH_AST_ONLY_NOT_RUNTIME_ATTESTATION")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
