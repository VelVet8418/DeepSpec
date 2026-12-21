"""Reproduce DeepSpec #100 / #101 together from a fixed, offline source subset."""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
FILE = "eval_datasets/convert_eval_datasets_to_jsonl.py"
DATASET = "livecodebench/code_generation_lite"
VERSIONS = ("base", "pr100", "pr101", "both")
BLOBS = ("5f63ce7c6b674ba406e4118a6d352121973b1053", "4131d6ded67ca9a8c8826371e0d300210d26a628",
         "aaddcb69b95cb2b653f3efc959ea3c145c626a5a", "44073a26418ffcf105e30c8b851922ba55fc9c08")
LIMIT_TEST = "test_eval_dataset_limit.py"
RETRY_TEST = "test_eval_dataset_output.py"
TESTS = {LIMIT_TEST: "b0a119e515f57d76a6e7c5396e742d7b1752c0fa",
         RETRY_TEST: "ce8dcb70c339dd26be8676010880527c94552b93"}
SOURCE_IDS = dict(zip(VERSIONS, BLOBS))
INPUTS = ("test.jsonl", "test2.jsonl", "test3.jsonl", "test4.jsonl", "test5.jsonl", "test6.jsonl")
RED_LIMIT = {"test_read_only_requested_rows", "test_limit_at_shard_boundary"}
RED_RETRY = {"test_retry_after_invalid_row", "test_source_failure_before_first_row"}

def require(ok, why):
    if not ok:
        raise ValueError(why)

def blob(path):
    b = path.read_bytes()
    return hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest()

def verify():
    paths = {f"{v}/{FILE}": sha for v, sha in SOURCE_IDS.items()}
    paths.update({"tests/"+name: sha for name, sha in TESTS.items()})
    for rel, expected in paths.items():
        p = HERE / rel
        require(p.resolve().is_relative_to(HERE) and blob(p) == expected, f"unexpected source {rel}")
    manifest = (HERE/"SHA256SUMS").read_text(encoding="utf8").splitlines()
    listed = set()
    for line in manifest:
        sha, rel = line.split("  ", 1)
        p = HERE/rel
        require(p.resolve().is_relative_to(HERE) and rel not in listed, "unexpected checksum entry")
        require(hashlib.sha256(p.read_bytes()).hexdigest() == sha, "checksum mismatch in "+rel)
        listed.add(rel)
    require(set(paths) | {"reproduce.py", "LICENSE", "NOTICE", "README.md"} <= listed, "missing inputs")

def offline(event, _args):
    if event in ("socket.connect","socket.bind","socket.getaddrinfo","socket.sendto"):
        raise RuntimeError("This test only uses synthetic files.")

def start():
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
            "Run python -I -B -S -X utf8 reproduce.py")
    require(sys.version_info >= (3, 10), "Python 3.10+ required")
    verify()
    run = Path(tempfile.mkdtemp(prefix="run-", dir=HERE))
    env = {}
    for k in ("SystemRoot", "WINDIR", "ComSpec", "OS", "PATHEXT", "ProgramFiles", "ProgramFiles(x86)",
              "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS"):
        if k in os.environ:
            env[k] = os.environ[k]
    for name in ("HOME", "TEMP", "TMP", "TMPDIR", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "DSH_HOME",
                 "DSH_AGENTS_HOME", "HF_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
        dest = run/name
        dest.mkdir()
        env[name] = str(dest)
    env.update(HF_HUB_OFFLINE="1", HF_DATASETS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
               OTEL_SDK_DISABLED="true", DO_NOT_TRACK="1", DSH_TELEMETRY_DISABLED="1", DSH_TELEMETRY="0",
               PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", LC_ALL="C.UTF-8")
    for name in VERSIONS:
        wd = run/name
        wd.mkdir()
        res = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(HERE/"reproduce.py"), name],
                             cwd=wd, env=env, timeout=45, stdin=subprocess.DEVNULL, capture_output=True,
                             encoding="utf8", errors="replace")
        require(res.returncode == 0, f"{name} failed\n"+res.stderr[-1400:])
        print(res.stdout.strip())
    records = {name: json.loads((run/name/"result.json").read_bytes()) for name in VERSIONS}
    summary = {"os": sys.platform, "python": sys.version.split()[0], "sources": SOURCE_IDS, "results": records}
    with (run/"summary.json").open("x", encoding="utf8") as f:
        json.dump(summary, f, indent=2)
        f.write("\n")
    print("PASS   "+run.name+"/summary.json")

def tests(name, limit, retry):
    sys.path.insert(0, str(HERE/name))
    wanted = (set() if limit else RED_LIMIT) | (set() if retry else RED_RETRY)
    suite = unittest.TestLoader().discover(str(HERE/"tests"), "test_eval_dataset_*.py")
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    # unittest can report multiple failing subcases of one test method.
    failures = {t.id().split(" ")[0].split(".")[-1] for t, _ in result.failures}
    require(result.testsRun == 5 and failures == wanted and not result.errors and not result.skipped,
            log.getvalue()[-1100:])
    converter = sys.modules["eval_datasets.convert_eval_datasets_to_jsonl"]
    require(Path(converter.__file__).samefile(HERE/name/FILE), "wrong converter imported")
    return converter, {"total": result.testsRun, "passed": result.testsRun-len(failures), "failed": sorted(failures)}

def turns(i):
    return [f"第 {i} 题", f"第 {i} 题的追问\nnext"]

def input_line(i):
    a, b = turns(i)
    row = {"messages":[{"role":"user","content":a}, {"role":"assistant","content":"ignored"},
                       {"role":"user","content":b}]}
    return (json.dumps(row,ensure_ascii=False)+"\n").encode("utf8")

def expected_output(n):
    return b"".join((json.dumps({"turns":turns(i)},ensure_ascii=False)+os.linesep).encode("utf8") for i in range(1,n+1))

def run_case(m, folder, limit, kind, automatic_stop, cleanup):
    """The livecodebench parser, iterator, formatter, argument parser and main() are real."""
    folder.mkdir()
    files = [folder/f for f in INPUTS]
    for i, p in enumerate(files, 1):
        p.write_bytes(input_line(i))
    if kind == "invalid":
        files[1].write_bytes(b"{\n")
    target = folder/"out.jsonl"
    hub = ModuleType("huggingface_hub")
    records = []
    def attempt(step, expected, labels, count, broken=False, bad_split=False):
        lookups = []
        def get(name,filename,repo_type):
            require(name == DATASET and repo_type == "dataset" and filename in INPUTS, "wrong download call")
            lookups.append(filename)
            if broken and filename == INPUTS[1]:
                raise OSError("synthetic source unavailable")
            return str(folder/filename)
        hub.hf_hub_download = get
        cmd = ["converter",DATASET,"--output-path",str(target)]
        if limit is not None:
            cmd += ["--max-rows",str(limit)]
        if bad_split:
            cmd += ["--split","train"]
        out = io.StringIO()
        error = None
        with patch.dict(sys.modules, {"huggingface_hub":hub}), patch.object(sys, "argv", cmd), contextlib.redirect_stdout(out):
            try:
                m.main()
            except SystemExit as e:
                require(str(e) == f"Output JSONL already exists: {target}", "wrong refusal")
                error = "existing"
            except json.JSONDecodeError:
                error = "JSONDecodeError"
            except OSError as e:
                require(str(e) == "synthetic source unavailable", "unexpected OS error")
                error = "OSError"
            except ValueError as e:
                require("only supports split=" in str(e), "unexpected validation error")
                error = "split"
        actual = target.read_bytes() if target.exists() else None
        desired = None if count is None else expected_output(count)
        require(actual == desired, (folder.name,step,"output",None if actual is None else len(actual),count))
        require(error == expected and lookups == list(INPUTS[:labels]), (folder.name,step,error,lookups,expected,labels))
        require(out.getvalue() == (f"wrote {DATASET}: {count} rows -> {target}\n" if error is None else ""),
                (folder.name,step,"CLI output"))
        records.append(dict(step=step,error=error,requested=lookups,rows=count,
             sha256=None if actual is None else hashlib.sha256(actual).hexdigest()))
    if kind == "invalid_split":
        attempt("invalid_split","split",0,None if cleanup else 0,bad_split=True)
        attempt("corrected",None if cleanup else "existing",1 if cleanup else 0,0)
        return records
    if kind == "nonpositive":
        attempt("valid",None,1,0)
        attempt("repeat","existing",0,0)
        return records
    if limit == 1 and automatic_stop:
        attempt("within_limit",None,1,1,broken=kind=="missing")
        attempt("repeat","existing",0,1)
        return records
    first_error = "JSONDecodeError" if kind == "invalid" else "OSError"
    attempt("failure",first_error,2,None if cleanup else 1,broken=kind=="missing")
    files[1].write_bytes(input_line(2))
    n = 6 if limit is None else limit
    reads = min(6,n+int(not automatic_stop))
    if cleanup:
        attempt("retry",None,reads,n)
    else:
        attempt("retry","existing",0,1)
        target = folder/"alternate.jsonl"
        attempt("alternate",None,reads,n)
    attempt("repeat","existing",0,n)
    return records

def worker(name):
    cwd = Path.cwd().resolve()
    require(name in VERSIONS and cwd.name == name and cwd.parent.parent == HERE and cwd.parent.name.startswith("run-"),
            "use the main entry point")
    for v in ("HOME","TEMP","LOCALAPPDATA","USERPROFILE","DSH_HOME","DSH_AGENTS_HOME"):
        require(Path(os.environ[v]).resolve().is_relative_to(cwd.parent), "isolation")
    sys.addaudithook(offline)
    limit = name in ("pr100","both")
    cleanup = name in ("pr101","both")
    m, scored = tests(name, limit, cleanup)
    cases = {}
    for kind in ("invalid", "missing"):
        for n in (1,2,None):
            key = kind+"_"+str(n if n is not None else "all")
            cases[key] = run_case(m,cwd/key,n,kind,limit,cleanup)
    for n in (0,-1):
        for form in ("nonpositive","invalid_split"):
            key = form+"_"+str(n)
            cases[key] = run_case(m,cwd/key,n,form,limit,cleanup)
    data = {"tests":scored,"cases":cases,"cli_calls":sum(len(a) for a in cases.values())}
    with (cwd/"result.json").open("x",encoding="utf8") as f:
        json.dump(data,f,indent=2)
    print(f'{name:6} {scored["passed"]}/5 tests, {len(cases)} scenarios, {data["cli_calls"]} CLI calls matched the expected behavior')

if __name__ == "__main__":
    if len(sys.argv) == 1:
        start()
    elif sys.argv[1] in VERSIONS and len(sys.argv)==2:
        worker(sys.argv[1])
    else:
        raise SystemExit("Usage: python -I -B -S -X utf8 reproduce.py")
