"""Guard against real client identifiers or credentials leaking into the repo.

Scans tracked text files for known-bad literals and for PAN/TAN-shaped strings
that are not from the approved placeholder set. Run:

    .venv/bin/pytest test_no_real_identifiers.py
"""
import hashlib
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

REPO_ROOT = os.path.dirname(os.path.abspath(__file__))

TEXT_SUFFIXES = (
    ".py", ".md", ".json", ".html", ".txt", ".yml", ".yaml",
    ".toml", ".iss", ".wxs", ".sh", ".ps1", ".bat", ".command", ".cfg",
    ".csv", ".xml", ".log",
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
)

FORBIDDEN_HASHES = {
    "04124d823919eaf8d6fb0025fb9ffb23bd64e7a641d0f622335043b7194fde6d",
    "05a83aba4d89327fb0fd83c706012e16872a7a38d2e13a4c61a813cb0abb43cb",
    "09623c4570c7b1b562278ad9e49da566302e325e2a8e81a2b147b54f17c9f006",
    "0b06aba67a719ec69f9e05ec277902b73ef96322d08a786fa4c3ffdc06e02016",
    "1881362d3a11a032e968ab13e79f084c6a97bb7884103f058603dc38261f90d0",
    "1937b14696334b32c0d978244ba10f86cd712524337045e0eeee090aa03cb061",
    "2d68ef1c40dc66310dff8bcb85adacfe131cd4854ae536edbc7987ae7ff486de",
    "382537e0439f6495a0239d7451a0540c18a072e8483dd8b683258d999dd7c73a",
    "384ddb3a7e872c95a3d867b991ef1248f8704868593b541c6b01a028debf4f77",
    "4ad69d631b1f0b54678e09a2ad9492cff9b73674a270d2a0ef506210245666ed",
    "568a9021aa54e65c6dba910345b1959e21e3bef3c687fc0a1d7eb2335c5905e6",
    "58bbd8b331efa9d88b0e3aa6b42c590e23c728bf749b4873f6995ab7aca9c7ba",
    "595df0e2291955aa2fce90fd359214aad22dc1df3fac4ba69eff1ba33c1488e1",
    "5a16d6790f4c8512bb095746bd2ea902407efc2c5aca2186f0537c66524027f9",
    "6008404ea1716807c19f4eb2ea4ec24a25e187dca4acb00ffdd97476e96465f3",
    "633ce15f1795c641097bfedab4d0d4dfc7ec867155df7e2e2b2edd2eb8114baf",
    "7231a9a87f799c7e33b3fb09734ef68423b2f3221d044a7854eaa75c50b2aa18",
    "73f88437e906961c16780f55d79d992c1d7e28d4620189f08166e6ac434ac9f0",
    "865a146358bb2ab7224f35324764760fefd6c37d9892f8f33f40e9dcbe67292a",
    "8a3b7abe603118c752c9b77af6c2f235df05f2d36aba1c14bf102627ffe4df38",
    "8adce9ce27465c77ef6c19c3b5a3c710b30429855abc071da155aa59b619fe1b",
    "9aa3b4bca9708757307603a38a9a419451b56449a3bf76c1002d63dcfa7e9130",
    "9f5d9da75a0cbc170316f63ac14c826c3eeb7748eee5f6c21507cb2da1eb30c8",
    "a3737cadfb3c4e15a7477d5761bb999edd030f1b43b1dbeffef3dd3b4237cdbf",
    "b56e1bf0a72bf63b3f4eaa5b2168761df1c62ab82d5d6a0b2d209d83c3b33022",
    "c06702ce9b3e54d1aa951b01ba8f38d18da759a521bf333a7b01e62a9e085494",
    "c939e0d140a5c4f3b3e46287d53e4a65115eae9c967b7ae99a024bfc16e2b76f",
    "d72f06554ef90d7e06775e1c58f823e74dc7592ee25446e21b647002d1f5b6bd",
    "fbceaf9e5a845a8198b502ae3a4370b65f3df7a9acc080b801e8f272b023bfbb",
}

PLACEHOLDER_ALLOWLIST = {
    # Synthetic client PANs used in tests/docs
    "AABCP1234F", "AABCP1235G", "AABCP1236H", "AABCP1237J",
    "AAACP3456F", "AAACT5678G", "AABCT9012H",
    "AABCP9876F", "AABCP5678F",
    "AAAAA0000A", "BBBBB0000B", "CCCCC0000C", "AAAAA9999A",
    "XXXXX0000A", "XXXXX0000B", "XXXXX0000C", "XXXXX0000D", "XXXXX0000E",
    # Synthetic deductor TANs
    "ABCD12345E", "AMRA12345D",
    # Placeholder used in the live-verification log and mockup export name
    "AAAPL1234C", "AAAPL5678F", "XXDPB9287X",
}

PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)
TAN_RE = re.compile(r"\b[A-Z]{4}[0-9]{5}[A-Z]\b", re.IGNORECASE)
HOME_PATH_RE = re.compile(r"/home/([A-Za-z0-9._-]+)")

SELF = os.path.basename(__file__)
_TOKEN_RE = re.compile(r"[A-Za-z0-9@._+-]+")
ALLOWED_HOME_USERS = {"user", "runner", "example", "test", "ubuntu"}


def _candidate_hashes(text):
    tokens = _TOKEN_RE.findall(text)
    for i, token in enumerate(tokens):
        low = token.lower()
        yield hashlib.sha256(low.encode()).hexdigest()
        yield hashlib.sha256(low.rstrip("0123456789").encode()).hexdigest()
        for n in range(2, 6):
            if i + n <= len(tokens):
                cand = " ".join(tokens[i:i + n]).lower()
                yield hashlib.sha256(cand.encode()).hexdigest()
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "build", "dist", "node_modules"}


def _tracked_files():
    try:
        out = subprocess.run(
            ["git", "-C", REPO_ROOT, "ls-files"],
            capture_output=True, text=True, check=True,
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        out = ""
        for root, dirs, files in os.walk(REPO_ROOT):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in files:
                out += os.path.relpath(os.path.join(root, name), REPO_ROOT) + "\n"
    return [line.strip() for line in out.splitlines() if line.strip()]


def _iter_text_files():
    for rel in _tracked_files():
        if not rel.lower().endswith(TEXT_SUFFIXES):
            continue
        normalized = rel.replace("\\", "/")
        # Generated assets and installed packages are not hand-written source.
        if ("/" + "node_modules" + "/") in ("/" + normalized + "/"):
            continue
        if normalized.startswith("web/dist/"):
            continue
        path = os.path.join(REPO_ROOT, rel)
        try:
            with open(path, encoding="utf-8", errors="ignore") as fh:
                yield rel, fh.read()
        except OSError:
            continue


def _is_binary_garbage_file(rel):
    return rel == SELF


def test_no_known_bad_literals():
    hits = []
    for rel, text in _iter_text_files():
        if _is_binary_garbage_file(rel):
            continue
        for digest in _candidate_hashes(text):
            if digest in FORBIDDEN_HASHES:
                hits.append(f"{rel}: contains a known forbidden identifier (digest {digest[:12]})")
                break
    assert not hits, "Real client identifiers leaked in:\n" + "\n".join(hits)


def test_pan_and_tan_values_are_placeholders():
    hits = []
    for rel, text in _iter_text_files():
        if _is_binary_garbage_file(rel):
            continue
        for match in PAN_RE.findall(text):
            if match.upper() not in PLACEHOLDER_ALLOWLIST:
                hits.append(f"{rel}: PAN-like {match!r} not in placeholder allowlist")
        for match in TAN_RE.findall(text):
            if match.upper() not in PLACEHOLDER_ALLOWLIST:
                hits.append(f"{rel}: TAN-like {match!r} not in placeholder allowlist")
        for match in HOME_PATH_RE.findall(text):
            if match not in ALLOWED_HOME_USERS:
                hits.append(f"{rel}: absolute home path for {match!r}")
    assert not hits, "Non-placeholder PAN/TAN/home-path values found:\n" + "\n".join(hits)
