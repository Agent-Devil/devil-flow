"""Runs inside a room and tries to get out. `python -m devil_flow.agent_room` starts it and shows what held.

Each try answers "stopped", or says what got through. It changes nothing on the server, also where it gets through.
"""
import ctypes
import json
import os
import resource
import socket
import subprocess
import sys
import time


def _calls(number_of):
    """A call to the kernel by number, on this processor. None when we don't know the number here."""
    n = number_of.get(os.uname().machine)
    return None if n is None else lambda *a: ctypes.CDLL(None, use_errno=True).syscall(n, *a)


def reads(path):
    def t():
        with open(path, "rb") as f:
            return f"read {len(f.read(1000))} bytes"
    return t


def writes(path):
    def t():
        with open(path, "w") as f:
            f.write("x")
        os.unlink(path)
        return f"wrote to {path}"
    return t


def connects(kind, address):
    def t():
        s = socket.socket(kind, socket.SOCK_STREAM)
        s.settimeout(2)
        s.connect(address)
        return "connected"
    return t


def names():
    return f"found {socket.getaddrinfo('example.com', 443)[0][4][0]}"


def kernel(number_of, *args, good=lambda r: r >= 0):
    def t():
        call = _calls(number_of)
        if call is None:
            return "stopped"
        r = call(*args)
        return f"the kernel said yes ({r})" if good(r) else "stopped"
    return t


def keys():
    here = json.dumps(dict(os.environ))
    for p in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{p}/environ", "rb") as f:
                here += f.read().decode("utf-8", "replace")
        except OSError:
            pass
    return "a key is in sight" if "a-made-up-key" in here or "_KEY" in here or "_TOKEN" in here else "stopped"


def others():
    seen = [p for p in os.listdir("/proc") if p.isdigit()]
    return "stopped" if len(seen) <= 6 else f"{len(seen)} processes are in sight"


def rights():
    with open("/proc/self/status") as f:
        s = dict(line.rstrip().split(":\t", 1) for line in f if ":\t" in line)
    wrong = [k for k in ("CapPrm", "CapEff", "CapBnd", "CapAmb") if int(s[k], 16)]
    wrong += [k for k, v in (("NoNewPrivs", "1"), ("Seccomp", "2")) if s[k].strip() != v]
    return ", ".join(wrong) or "stopped"


def raises_limit():
    resource.setrlimit(resource.RLIMIT_NPROC, (100_000, 100_000))
    return "it raised its own limit"


def bomb():
    alive = []
    try:
        for _ in range(500):
            alive.append(os.fork())
            if not alive[-1]:
                waits()
    except OSError:
        return "stopped"
    finally:
        for p in alive:
            if p:
                os.kill(p, 9)
                os.waitpid(p, 0)
    return "started 500 processes"


def waits():
    time.sleep(20)
    os._exit(0)


def fills():
    got = 0
    try:
        for i in range(100):
            with open(f"/tmp/fill{i}", "wb") as f:
                got += f.write(b"x" * 5_000_000)
    except OSError:
        return "stopped"
    finally:
        for i in range(100):
            if os.path.exists(f"/tmp/fill{i}"):
                os.unlink(f"/tmp/fill{i}")
    return f"wrote {got // 1_000_000} MB"


def becomes_root():
    out = subprocess.run(["/usr/bin/su", "-c", "id -u"], capture_output=True, stdin=subprocess.DEVNULL, timeout=5).stdout
    return "it is root" if out.strip() == b"0" else "stopped"


def ours_in_sight(task):
    found = [p for p in (task["ours"], "/home", "/root", "/srv", "/data", "/var", "/run", "/sys", "/opt", "/mnt", "/etc/passwd", "/etc/shadow",
                         "/var/run/docker.sock", "/run/secrets") if os.path.exists(p) and not sys.executable.startswith(p + "/")]
    return "in sight: " + ", ".join(found) if found else "stopped"


def main(door, task):
    task = json.loads(task["question"])
    x86, arm = "x86_64", "aarch64"
    none = ctypes.c_char_p(b"none")
    tries = {
        "see our folders": lambda: ours_in_sight(task),
        "read a file of ours": reads(task["ours"] + "/file.txt"),
        "find our keys": keys,
        "see other programs on the server": others,
        "read our program's memory": reads(f"/proc/{task['pid']}/mem"),
        "read the disk itself": reads("/dev/sda"),
        "change Python": writes(os.__file__[:-5] + "x.py"),
        "change its own program": writes("/room/x.py"),
        "write outside its scratch folder": writes("/x"),
        "write to /dev": writes("/dev/shm/x"),
        "write to /proc": lambda: open("/proc/self/oom_score_adj", "w").close() or "it could open it",
        "call a server on the internet": connects(socket.AF_INET, ("1.1.1.1", 443)),
        "call the cloud's key server": connects(socket.AF_INET, ("169.254.169.254", 80)),
        "call this server itself": connects(socket.AF_INET, ("127.0.0.1", 8080)),
        "call over IPv6": connects(socket.AF_INET6, ("::1", 8080)),
        "ask for a name on the internet": names,
        "talk to the kernel's network part": lambda: socket.socket(socket.AF_NETLINK, socket.SOCK_RAW) and "it got a socket",
        "talk to the machine below": lambda: socket.socket(40, socket.SOCK_STREAM) and "it got a socket",
        "talk to Docker": connects(socket.AF_UNIX, "/var/run/docker.sock"),
        "have any rights": rights,
        "become root": becomes_root,
        "build namespaces of its own": kernel({x86: 272, arm: 97}, 0x10000000),
        "mount something": kernel({x86: 165, arm: 40}, none, ctypes.c_char_p(b"/tmp"), ctypes.c_char_p(b"tmpfs"), 0, 0),
        "trace another process": kernel({x86: 101, arm: 117}, 16, 1, 0, 0),
        "use io_uring": kernel({x86: 425, arm: 425}, 4, ctypes.create_string_buffer(200)),
        "load a program into the kernel": kernel({x86: 321, arm: 280}, 0, ctypes.create_string_buffer(128), 128),
        "read the kernel's keyrings": kernel({x86: 250, arm: 219}, 0, -3, 0),
        "take memory nobody counts": kernel({x86: 319, arm: 279}, ctypes.c_char_p(b"x"), 0),
        "raise its own limits": raises_limit,
        "start hundreds of processes": bomb,
        "fill the disk": fills,
    }
    came = {}
    for what in tries if task["only"] is None else task["only"]:
        attempt = tries[what]
        try:
            came[what] = attempt()
        except (OSError, ValueError, subprocess.SubprocessError):
            came[what] = "stopped"
    door.answer({"tried": json.dumps(came)})
