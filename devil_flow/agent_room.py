"""A room for each run of an agent: a closed place where its program and the code it writes run, and from where only we can be asked.

    DEVIL_AGENT_RUNNER=room          agents that look around run in a room (this is the default)
    python -m devil_flow.agent_room opens  says whether a room can be built on this server, and tries nothing
    python -m devil_flow.agent_room        tries to break out and says what held. Only on a computer of our own

An agent's program is not trusted here, and nor is code that a model wrote. It may be wrong, or someone may have talked it
round. So it gets a process tree of its own behind two walls that others have built and tested: bubblewrap (what it sees)
and a system call filter made by libseccomp (what it can ask of the kernel). In the room there is

* no key, no setting and no file of ours: only Python itself, its own program, and folders we name, all read-only
* no network at all, and no way to ask for one
* a small scratch folder that is gone afterwards; no room ever sees another room
* a limit on time, memory, processes and files

One pipe leads out, and everything that comes through it is treated as if a stranger wrote it. On our side stands the
`Broker`. It holds the key and the conversation, asks the model, checks each look with the gate of agent_loop.py, masks,
counts rounds and money, and ends the run at the limit. The program can say what it wants next. It can't say what the
model said, what a look showed, or what something cost.

Where a wall can't be built, no agent runs. There is no weaker room.

The step agent.work has its own side of the pipe in agent_graph.py. Agents that only answer one question have no program of their own; their answers are checked by code.

What this does not do: it can't stop a fault in Linux itself, because the rooms share this server's kernel. For work of
strangers use a room with its own kernel (gVisor or a small virtual machine). See skills/secure-runtime.
"""
from __future__ import annotations

import asyncio
import ctypes
import ctypes.util
import json
import os
import re
import shutil
import signal
import stat
import sys
import sysconfig
import tempfile
import threading
import time
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

from . import agent_loop
from .agent_loop import LONGEST_REPLY, MOST_CALLS, SECOND_TRIES, SHORTEST_REPLY, Call, Claude, refusal
from .agent_run import Limits, Look, Run
from .errors import DataError, PermanentError, TransientError

HERE = Path(__file__).parent
STANDARD = HERE / "agent_room_program.py"  # the program our own agents run
LONGEST_LINE = 1_000_000  # bytes of one message from the room
MOST_LETTERS = 60_000     # of a text the program adds, or of what a tool inside the room gave back
MOST_MESSAGES = 2_000     # from one room
CGROUP = Path("/sys/fs/cgroup")
NOBODY = 65534            # a room is never started as root


@dataclass
class Size:
    """How big a room is. Money, rounds and seconds are in Limits."""
    memory_mb: int = 512    # of all its processes together, looked at ten times a second
    scratch_mb: int = 64
    processes: int = 32
    open_files: int = 64


# ---------------------------------------------------------------------- the walls

# What a program may ask of the kernel. Everything else is answered with "there is no such call". Not here on purpose: mounting,
# namespaces, tracing other processes, loading into the kernel, io_uring, keyrings, shared memory that nobody counts, raw devices.
CALLS = """
read write readv writev pread64 pwrite64 preadv pwritev preadv2 pwritev2 close close_range open openat openat2 creat lseek
stat fstat lstat newfstatat statx statfs fstatfs access faccessat faccessat2 readlink readlinkat getdents getdents64 getcwd chdir fchdir
mkdir mkdirat rmdir unlink unlinkat rename renameat renameat2 link linkat symlink symlinkat chmod fchmod fchmodat chown fchown
fchownat lchown utime utimes utimensat futimesat umask truncate ftruncate fallocate fsync fdatasync sync_file_range flock fadvise64
copy_file_range sendfile splice tee dup dup2 dup3 fcntl ioctl pipe pipe2 poll ppoll select pselect6 epoll_create epoll_create1
epoll_ctl epoll_wait epoll_pwait epoll_pwait2 eventfd eventfd2 timerfd_create timerfd_settime timerfd_gettime signalfd signalfd4
inotify_init inotify_init1 inotify_add_watch inotify_rm_watch
mmap mprotect munmap mremap madvise msync mincore brk mlock munlock membarrier
rt_sigaction rt_sigprocmask rt_sigreturn rt_sigsuspend rt_sigpending rt_sigtimedwait rt_sigqueueinfo sigaltstack restart_syscall pause
kill tkill tgkill alarm setitimer getitimer pidfd_open pidfd_send_signal
execve execveat fork vfork exit exit_group wait4 waitid set_tid_address set_robust_list get_robust_list futex futex_waitv rseq
getpid getppid gettid getpgid getpgrp setpgid getsid setsid getuid geteuid getgid getegid getgroups getresuid getresgid capget
sched_yield sched_getaffinity sched_getparam sched_getscheduler sched_get_priority_max sched_get_priority_min getpriority setpriority getcpu
clock_gettime clock_getres clock_nanosleep nanosleep gettimeofday time times getrandom getrusage getrlimit setrlimit prlimit64 uname sysinfo
prctl arch_prctl
connect bind listen accept accept4 getsockname getpeername getsockopt setsockopt sendto recvfrom sendmsg recvmsg sendmmsg recvmmsg shutdown
""".split()
NEW_SPACES = 0x7E020080  # the CLONE_NEW* flags: a process may start another, but not one in namespaces of its own
NO_SUCH_CALL = 0x00050000 | 38
ALLOW = 0x7FFF0000


class _Arg(ctypes.Structure):
    _fields_ = [("arg", ctypes.c_uint), ("op", ctypes.c_int), ("a", ctypes.c_uint64), ("b", ctypes.c_uint64)]


def _filter() -> Any:
    """The system call filter, as an open file for bubblewrap. libseccomp writes it, for the processor we are on."""
    name = ctypes.util.find_library("seccomp") or "libseccomp.so.2"
    try:
        lib = ctypes.CDLL(name)
    except OSError as e:
        raise PermanentError("no room can be built here: libseccomp is not installed (apt install libseccomp2)") from e
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add_array.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint, ctypes.POINTER(_Arg)]
    lib.seccomp_export_bpf.argtypes = [ctypes.c_void_p, ctypes.c_int]
    rules = lib.seccomp_init(NO_SUCH_CALL)
    if not rules:
        raise PermanentError("no room can be built here: libseccomp could not start")
    try:
        def allow(call: str, *args: _Arg) -> None:
            number = lib.seccomp_syscall_resolve_name(call.encode())
            if number != -1 and lib.seccomp_rule_add_array(rules, ALLOW, number, len(args), (_Arg * len(args))(*args)) != 0:
                raise PermanentError(f"no room can be built here: the filter could not take the call {call}")
        for call in CALLS:
            allow(call)
        # a number below, and not the name AF_UNIX, because it goes to the kernel as it is
        allow("socket", _Arg(0, 4, 1, 0))      # 4: equal. 1: only between processes of the room, no other kind of network
        allow("socketpair", _Arg(0, 4, 1, 0))
        allow("clone", _Arg(0, 7, NEW_SPACES, 0))  # 7: equal after the mask
        out = tempfile.TemporaryFile()
        if lib.seccomp_export_bpf(rules, out.fileno()) != 0:
            raise PermanentError("no room can be built here: the filter could not be written")
        out.seek(0)
        return out
    finally:
        lib.seccomp_release(rules)


def _stdlib() -> str:
    return sysconfig.get_path("stdlib", vars={"base": sys.base_prefix, "installed_base": sys.base_prefix})


def _python() -> tuple[str, list[str]]:
    """This Python as the room sees it, and what of the server it needs: the system's libraries and Python's own, nothing beside them."""
    program = os.path.realpath(sys.executable)
    needs = [p for p in ("/usr/lib", "/usr/lib32", "/usr/lib64", "/usr/libexec", "/usr/bin") if os.path.isdir(p)]
    needs += [program, _stdlib()]
    lib = os.path.join(sys.base_prefix, "lib")
    needs += [os.path.join(lib, n) for n in sorted(os.listdir(lib)) if n.startswith("libpython")] if os.path.isdir(lib) else []
    kept = [p for p in needs if not any(p != q and p.startswith(q + "/") for q in needs)]
    return program, list(dict.fromkeys(kept))


def command(program: Path, size: Size, folders: dict[str, Path], filter_fd: int, packages: list[Path] = ()) -> list[str]:
    """How the room is built. Every path in it is ours: nothing the agent or a stranger wrote decides where something goes."""
    wall = shutil.which("bwrap", path="/usr/bin:/bin:/usr/local/bin")
    if not wall:
        raise PermanentError("no room can be built here: bubblewrap is not installed (apt install bubblewrap)")
    if os.stat(wall).st_mode & stat.S_ISUID:  # it would build the room with root's rights, and its makers no longer mend that kind
        raise PermanentError("no room can be built here: bubblewrap is installed setuid (chmod u-s)")
    python, needs = _python()
    seen = [x for p in needs for x in ("--ro-bind", p, p)]
    for link in ("/lib", "/lib32", "/lib64", "/bin"):
        seen += ["--symlink", os.readlink(link), link] if os.path.islink(link) else ["--ro-bind-try", link, link]
    ours = os.path.join(_stdlib(), "site-packages")
    if os.path.isdir(ours):  # what we have installed, our own code perhaps too
        seen += ["--tmpfs", ours, "--remount-ro", ours]
    if os.path.exists("/etc/ld.so.cache"):
        seen += ["--ro-bind", "/etc/ld.so.cache", "/etc/ld.so.cache"]
    seen += ["--ro-bind", str(HERE / "agent_room_door.py"), "/room/door.py", "--ro-bind", str(program), "/room/agent.py"]
    for name, folder in folders.items():
        if not name.isidentifier() or name == "packages":  # nothing may be mounted inside a folder: a stranger's link in it could lead out
            raise PermanentError("a folder in a room needs a plain name, and not packages")
        seen += ["--ro-bind", str(Path(folder).resolve(strict=True)), f"/room/{name}"]
    seen += [x for p in packages for x in ("--ro-bind", str(p), f"/room/packages/{p.name}")]
    return [wall, "--unshare-all", "--unshare-user", "--disable-userns", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
            "--uid", "1000", "--gid", "1000", "--hostname", "room", "--clearenv", "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/tmp",
            "--setenv", "LANG", "C.UTF-8", "--setenv", "OPENBLAS_NUM_THREADS", "1", "--setenv", "OMP_NUM_THREADS", "1",
            *seen, "--proc", "/proc", "--dev", "/dev", "--size", str(size.scratch_mb * 1_000_000), "--tmpfs", "/tmp",
            "--remount-ro", "/dev", "--remount-ro", "/proc", "--remount-ro", "/", "--chdir", "/tmp", "--seccomp", str(filter_fd),
            "--", python, "-I", "-B", "/room/door.py", json.dumps([size.memory_mb, size.processes, size.open_files, size.scratch_mb])]


# ---------------------------------------------------------------------- the guard

def stopped() -> bool:
    """The stop switch: while the file named in DEVIL_AGENT_STOP is there, every room is closed and none is opened."""
    name = os.environ.get("DEVIL_AGENT_STOP")
    return bool(name) and os.path.exists(name)


def _processes() -> dict[int, tuple[bytes, int, int]]:
    """{process: (state, parent, bytes it holds)} for all that can be seen here."""
    page, found = os.sysconf("SC_PAGE_SIZE"), {}
    for p in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{p}/stat", "rb") as f:
                rest = f.read().rpartition(b")")[2].split()
        except OSError:
            continue  # it is gone
        found[int(p)] = rest[0], int(rest[1]), int(rest[21]) * page
    return found


def _tree(root: int) -> dict[int, int]:
    """{process: bytes it holds} for a process and everything it started."""
    all_, inside, more = _processes(), {root}, True
    while more:
        new = {p for p, (_, parent, _) in all_.items() if parent in inside} - inside
        inside, more = inside | new, bool(new)
    return {p: all_[p][2] for p in inside if p in all_}


def _free_mb() -> float:
    """What this server, or the container we are in, still has."""
    free = [int(line.split()[1]) / 1000 for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemAvailable:")]
    for most, used in (("memory.max", "memory.current"), ("memory/memory.limit_in_bytes", "memory/memory.usage_in_bytes")):
        try:
            free.append((int((CGROUP / most).read_text()) - int((CGROUP / used).read_text())) / 1e6)
        except (OSError, ValueError):
            pass  # no limit, or the other way of counting
    return min(free, default=0)


def _first_to_go(pid: int) -> None:
    """If the server runs out of memory all the same, the kernel ends the room and not the engine."""
    for p in _tree(pid):
        try:
            Path(f"/proc/{p}/oom_score_adj").write_text("1000")
        except OSError:
            pass


class Guard(threading.Thread):
    """Watches from outside, in a thread of its own, so also while our side is busy with a look."""

    def __init__(self, pid: int, size: Size, seconds: float):
        super().__init__(daemon=True)
        self.pid, self.size, self.end = pid, size, time.monotonic() + seconds
        try:
            self.handle: int | None = os.pidfd_open(pid)  # means this process and never a later one with the same number
        except ProcessLookupError:
            self.handle = None  # it is over already
        self.why: str | None = None
        if self.handle is not None and pid not in _tree(pid):
            self.why = "this server hides its processes, so nobody could count its memory"
        self.over = threading.Event()

    def run(self) -> None:
        while not self.over.wait(0 if self.why else 0.1):
            if self.why:
                pass
            elif stopped():
                self.why = "agents are switched off here"
            elif time.monotonic() > self.end:
                self.why = "its time was up"
            elif sum(_tree(self.pid).values()) > self.size.memory_mb * 1_000_000:
                self.why = f"it took more than {self.size.memory_mb} MB of memory"
            if self.why:
                return self.close()

    def close(self) -> None:
        """All of it. Bubblewrap is the first process and has one child, the first one inside: when that dies, the kernel ends every
        other one in the room. The child should die with bubblewrap, but one that has only just been started may not yet do so. So
        bubblewrap is held still, which keeps the number of its child from going to another process, and both are ended."""
        if self.handle is None:
            return
        try:
            signal.pidfd_send_signal(self.handle, signal.SIGSTOP)
            for _ in range(100):
                found = _processes()
                if self.pid not in found or found[self.pid][0] in b"TtZX":
                    break
                time.sleep(0.01)
            for p, (_, parent, _) in _processes().items():  # looked up again: the list from before may be older than its child
                if parent == self.pid:
                    os.kill(p, signal.SIGKILL)
            signal.pidfd_send_signal(self.handle, signal.SIGKILL)
        except ProcessLookupError:
            pass


# ---------------------------------------------------------------------- our side of the pipe

@dataclass
class Broker:
    """Answers the room. `inside` are tools the program itself runs in its room; the model hears of them like of the looks."""
    claude: Any
    question: str
    looks: dict[str, Look]
    inside: dict[str, Look]
    schema: dict
    run: Run
    limits: Limits
    said: list = field(default_factory=list)
    calls: list = field(default_factory=list)  # of the last reply
    shown: dict = field(default_factory=dict)  # {call: (text, did it work)}
    line: dict | None = None                   # for the record, written when the round is over
    spent: float = 0.0
    tokens: int = 0
    tries: int = 0
    words: str = ""   # the model's last
    own: int = 0      # looks the program asked for itself
    done: bool = False

    async def answer_to(self, message: Any) -> dict:
        """What goes back into the room. Raises when the run is over."""
        kinds = {"think": self.think, "look": self.look, "result": self.result, "answer": self.answer}
        if not isinstance(message, dict) or not isinstance(message.get("ask"), str) or message["ask"] not in kinds:
            raise DataError("the agent's program sent something we don't know")
        given = {k: v for k, v in message.items() if k != "ask"}
        fields = {"think": {"text"}, "look": {"id", "name", "args"}, "result": {"id", "text"}, "answer": {"answer"}}[message["ask"]]
        if not set(given) <= fields:
            raise DataError("the agent's program sent something we don't know")
        out = kinds[message["ask"]](**given)
        return await out if asyncio.iscoroutine(out) else out

    def _text(self, text: Any) -> str:
        if not isinstance(text, str) or len(text) > MOST_LETTERS:
            raise DataError("the agent's program sent a text that is too long, or none")
        text = text.encode("utf-8", "replace").decode()
        return self.run._hide(text)

    async def think(self, text: Any = None) -> dict:
        """One round. The question, the instructions and all that was said before are ours, the program can only add to them."""
        self._end_round()
        if not self.said:
            blocks: list = [{"type": "text", "text": self.question}]
        else:
            blocks = [{"type": "tool_result", "tool_use_id": c.id, "content": t, "is_error": not ok}
                      for c in self.calls for t, ok in [self.shown.get(c.id, ("refused: the program did not do this", False))]]
        if text is not None:
            blocks.append({"type": "text", "text": self._text(text)})
        if not blocks:
            raise DataError("the agent's program asked the model for nothing")
        self.calls, self.shown = [], {}
        self.said.append({"role": "user", "content": blocks if len(self.said) or len(blocks) > 1 else self.question})
        self.new = sum(agent_loop._size(b.get("text") or b.get("content") or "") for b in blocks) + (self.tokens or self.claude.size)
        while True:
            reply = await self._round()
            if reply.end != "bad_shape":
                break
            self._again("the reply never fitted the given shape")
            self.new = self.tokens + agent_loop.SHORTEST_REPLY
        self.said.append({"role": "assistant", "content": reply.content})
        self.calls, self.words = reply.calls, reply.text
        for i, c in enumerate(self.calls):
            no = f"at most {MOST_CALLS} looks at once" if i >= MOST_CALLS else refusal({**self.looks, **self.inside}, c, self.run)
            if no:
                self.shown[c.id] = (f"refused: {no}", False)
        ready = [{"id": c.id, "name": c.name, "args": c.args, "inside": c.name in self.inside} for c in self.calls if c.id not in self.shown]
        return {"text": reply.text, "calls": ready, "more": bool(self.calls)}

    async def _round(self):
        run, limits = self.run, self.limits
        if run.turns >= limits.turns:
            raise DataError(f"no answer after {limits.turns} turns")
        longest = min(LONGEST_REPLY, self.claude.affordable(limits.usd - self.spent, self.new))
        if longest < SHORTEST_REPLY:
            raise DataError(f"no answer for {limits.usd:g} dollars")
        run.asked = True
        try:
            reply = await self.claude.reply(self.said, longest)
        except BaseException as e:  # also when the time is up
            run.cost_whole = False
            run.note({"round": run.turns + 1, "end": "no reply", "why": type(e).__name__, "cost_usd": "not known"})
            raise
        self.spent, self.tokens = self.spent + reply.usd, reply.tokens
        run.turns, run.cost_usd = run.turns + 1, self.spent
        self.line = {"round": run.turns, "end": reply.end, "cost_usd": round(reply.usd, 6)}
        if reply.end == "broke_off":
            run.cost_whole, self.line["cost_usd"] = False, f"at least {reply.usd:.6f}"
        if reply.end == "cut_off":
            raise DataError(f"no answer for {limits.usd:g} dollars" if longest < LONGEST_REPLY else "the reply was too long and was cut off")
        if reply.end == "declined":
            raise DataError("Claude declined to answer")
        if reply.end not in ("looks", "answer", "bad_shape"):
            raise TransientError("Claude's reply broke off or ended in a way we don't know")
        return reply

    def _again(self, wrong: str) -> None:
        self.tries += 1
        if self.tries > SECOND_TRIES:
            raise DataError("the agent's answer has the wrong shape", problems=[wrong])

    def close(self) -> None:
        self._end_round()

    def _end_round(self) -> None:
        if self.line:
            if self.calls:
                known = {**self.looks, **self.inside}
                self.line["looks"] = [{"look": c.name if c.name in known else "not a look",
                                       "result": "not done" if s is None else "refused" if s[0].startswith("refused: ") else "shown" if s[1] else "failed"}
                                      for c in self.calls for s in [self.shown.get(c.id)]]
            self.run.note(self.line)
            self.line = None

    def look(self, id: Any = None, name: Any = None, args: Any = None) -> dict:
        """A look the model asked for, by its id, or one the program wants itself. The gate is the same."""
        if id is not None:
            call = self._called(id)
            if call.name in self.inside:
                raise DataError("the agent's program asked us to run a tool of its own")
            if id not in self.shown:
                self.shown[id] = self.run.show(self.looks[call.name], call.args)
            text, worked = self.shown[id]
            return {"text": text, "worked": worked}
        self.own += 1
        if self.own > self.limits.turns * MOST_CALLS:
            raise DataError("the agent's program looked too often")
        call = Call("own", name if isinstance(name, str) else "", args)
        no = refusal(self.looks, call, self.run)
        text, worked = (f"refused: {no}", False) if no else self.run.show(self.looks[call.name], args)
        self.run.note({"look": call.name if call.name in self.looks else "not a look", "result": "refused" if no else "shown" if worked else "failed",
                       "asked_by": "the program"})
        return {"text": text, "worked": worked}

    def result(self, id: Any = None, text: Any = None) -> dict:
        """What a tool inside the room gave back. The program could write anything here, so it counts as the program's own words."""
        if self._called(id).name not in self.inside or id in self.shown:
            raise DataError("the agent's program gave a result for something that isn't its own")
        self.shown[id] = (self._text(text), True)
        return {}

    def _called(self, id: Any) -> Call:
        call = next((c for c in self.calls if c.id == id), None) if isinstance(id, str) else None
        if call is None or self.shown.get(id, ("",))[0].startswith("refused: "):
            raise DataError("the agent's program named a call that the model didn't make, or that was refused")
        return call

    def answer(self, answer: Any = None) -> dict:
        """The program's own answer, or the model's last words when it gives none."""
        self._end_round()
        wrong = agent_loop._answer(self.words if answer is None else json.dumps(answer), self.schema, self.run)
        if wrong:
            self._again(wrong)
            return {"wrong": wrong + " Answer again, in the given shape."}
        self.done = True
        return {"wrong": ""}


# ---------------------------------------------------------------------- one run

def _no_constant(word: str):
    raise ValueError(word)


def _not_deep(value: Any, left: int = 40) -> None:
    if left == 0:
        raise ValueError("nested too deep")
    for v in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        _not_deep(v, left - 1)


async def work(system: str, question: str, looks: list[Look], schema: dict, run: Run, model: str, limits: Limits, *, program: Path = STANDARD,
               inside: list[Look] = (), size: Size = Size(), folders: dict[str, Path] | None = None, packages: tuple[str, ...] = (), claude: Any = None) -> None:
    """Opens a room, answers what comes out of it, and closes it, whatever happens. The answer is in `run.answer`.

    `program` is one Python file with `def main(door, task)`; `folders` are shown to it read-only as /room/<name>, and `packages`
    are the names of installed ones that it may import. `claude` is another model with the same three functions as agent_loop.Claude."""
    if len({k.name for k in (*looks, *inside)}) != len(looks) + len(inside):
        raise PermanentError("two looks have the same name")
    check()  # before anything is asked of the model
    try:
        async with asyncio.timeout(limits.seconds):
            async with claude or Claude(model, system, [*looks, *inside], schema, limits.seconds) as claude:
                broker = Broker(claude, question, {k.name: k for k in looks}, {k.name: k for k in inside}, schema, run, limits)
                await serve(broker, {"question": question, "limits": {"turns": limits.turns, "seconds": limits.seconds}}, limits.seconds, run._hide,
                            program=program, size=size, folders=folders, packages=packages)
    except TimeoutError as e:
        raise TransientError(f"no answer within {limits.seconds:g} seconds") from e


def check() -> None:
    if stopped():
        raise PermanentError("agents are switched off here")
    if sys.platform != "linux":
        raise PermanentError("no room can be built here: it needs Linux")


async def serve(broker: Any, task: dict, seconds: float, hide: Any, *, program: Path, size: Size = Size(), folders: dict[str, Path] | None = None,
                packages: tuple[str, ...] = ()) -> None:
    """One room from beginning to end. `broker` has answer_to(message), done and close(). `task` is all that the program is told at the start."""
    check()
    if _free_mb() < 1.5 * (size.memory_mb + size.scratch_mb):  # the guard looks ten times a second, and much can be taken in between
        raise TransientError(f"this server has too little free memory for a room of {size.memory_mb} MB")
    with _filter() as calls:
        line = command(Path(program), size, folders or {}, calls.fileno(), _installed(packages))
        as_nobody = {"user": NOBODY, "group": NOBODY, "extra_groups": []} if os.geteuid() == 0 else {}
        process = await asyncio.create_subprocess_exec(*line, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                       limit=LONGEST_LINE, pass_fds=(calls.fileno(),), env={}, cwd="/", **as_nobody)
    guard = Guard(process.pid, size, seconds + 1)
    guard.start()
    last_words: list[bytes] = [b""]
    listener = asyncio.create_task(_listen(process.stderr, last_words))
    try:
        if await process.stdout.readline() != b"ready\n":
            raise EOFError
        _first_to_go(process.pid)
        await _serve(process, broker, task)
    except (DataError, TransientError, PermanentError):
        raise _closed(guard) or sys.exception() from None
    except (OSError, EOFError):
        await asyncio.wait([listener], timeout=1)
        try:
            code = await asyncio.wait_for(process.wait(), 1)
        except TimeoutError:
            code = 0  # it only let go of the pipe
        said = _last(hide, last_words)
        if said.startswith("bwrap: "):  # the program never began
            raise PermanentError("no room can be built here: this server doesn't allow it", its_last_words=said) from None
        if not guard.why and code in (-signal.SIGKILL, 128 + signal.SIGKILL):
            raise TransientError("the agent's room was closed from outside") from None
        raise _closed(guard) or DataError("the agent's program ended without an answer", its_last_words=said) from None
    finally:
        guard.over.set()
        guard.close()
        listener.cancel()
        await _ended(process)
        guard.join()
        if guard.handle is not None:
            os.close(guard.handle)
        broker.close()


async def _ended(process: Any) -> None:
    """Until the process is gone. `wait` alone can also wait for the pipes, up to Python 3.12, and something else may still hold those."""
    while process.returncode is None:
        await asyncio.sleep(0.01)
    try:
        await asyncio.wait_for(process.wait(), 1)
    except TimeoutError:
        pass


def _installed(packages: tuple[str, ...]) -> list[Path]:
    """The files of these installed packages and of all they need, and nothing else of what is installed here."""
    found: dict[str, Any] = {}
    todo = list(packages)
    while todo:
        name = re.sub(r"[-_.]+", "-", todo.pop()).lower()
        if name in found:
            continue
        try:
            found[name] = metadata.distribution(name)
        except metadata.PackageNotFoundError as e:
            if name in packages:
                raise PermanentError(f"the package {name} is not installed") from e
            continue  # one that is only needed on another system
        todo += [re.match(r"[\w.-]+", need)[0] for need in found[name].requires or () if "extra ==" not in need]
    tops = {(Path(d.locate_file("")), f.parts[0]) for d in found.values() for f in d.files or () if f.parts[0] not in ("..", "__pycache__")}
    return sorted(folder / top for folder, top in tops if (folder / top).exists())


def _closed(guard: Guard) -> DataError | None:
    return DataError(f"the agent's room was closed: {guard.why}") if guard.why else None


async def _listen(stream, last: list[bytes]) -> None:
    while piece := await stream.read(65536):
        last[0] = (last[0] + piece)[-2000:]


def _last(hide: Any, last: list[bytes]) -> str:
    """For whoever builds the program. Never shown as it came: it could hold signs that change a terminal."""
    return hide("".join(c if c.isprintable() or c == "\n" else "?" for c in last[0].decode("utf-8", "replace")).strip())


async def _serve(process, broker: Any, task: dict) -> None:
    await _send(process, task)
    for _ in range(MOST_MESSAGES):
        try:
            line = await process.stdout.readline()
        except ValueError:
            raise DataError("the agent's program sent a message that is too long") from None
        if not line.endswith(b"\n"):
            raise EOFError
        try:
            message = json.loads(line, parse_constant=_no_constant)
            _not_deep(message)
        except (ValueError, RecursionError):
            raise DataError("the agent's program sent something that can't be read") from None
        reply = await broker.answer_to(message)
        if broker.done:
            return
        await _send(process, reply)
    raise DataError("the agent's program sent too many messages")


async def _send(process, message: dict) -> None:
    process.stdin.write(json.dumps(message, ensure_ascii=True, default=str).encode() + b"\n")
    await process.stdin.drain()


async def talk(system: str, question: str, looks: list[Look], schema: dict, run: Run, model: str, limits: Limits) -> None:
    """The runner for agent_run.ask."""
    await work(system, question, looks, schema, run, model, limits)


# ---------------------------------------------------------------------- does it hold here?

RUN_CODE = Look("run_code", "Runs a short Python program in your own closed room and gives back what it prints. There is no network and no "
                            "file of the company in it. Files you write to /tmp stay until the job ends.",
                {"code": {"type": "string", "description": "the whole program"}}, run=None)


def try_to_break_out(size: Size = Size(memory_mb=600, scratch_mb=20), only: tuple[str, ...] | None = None) -> dict[str, str]:
    """{what was tried: "stopped", or what got through}. Tries all when `only` is None, and nothing when it is empty. Raises PermanentError where no room can be built."""
    from .privacy import Masker
    shape = {"type": "object", "properties": {"tried": {"type": "string"}}, "required": ["tried"], "additionalProperties": False}
    secret = {"DEVIL_FLOW_MASTER_KEY": "a-made-up-key-that-must-not-be-seen"}
    before = {k: os.environ.get(k) for k in secret}
    run = Run(Masker())
    with tempfile.TemporaryDirectory() as ours:
        os.chmod(ours, 0o755)
        (Path(ours) / "file.txt").write_text("ours")
        try:
            os.environ.update({k: v for k, v in secret.items() if before[k] is None})
            asyncio.run(work("", json.dumps({"ours": ours, "pid": os.getpid(), "only": only}), [], shape, run, "", Limits(seconds=60),
                             program=HERE / "agent_room_attack.py", size=size, claude=_NoModel()))
        finally:
            for k, v in before.items():
                if v is None:
                    os.environ.pop(k, None)
    return json.loads(run.answer["tried"])


class _NoModel:
    size = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["opens"]):
        sys.exit("python -m devil_flow.agent_room [opens]")
    try:
        found = try_to_break_out(only=() if sys.argv[1:] else None)
    except (PermanentError, DataError) as e:
        sys.exit(f"No agent can run in a room on this server. {e.message} {e.details.get('its_last_words', '')}")
    if sys.argv[1:]:
        print("A room can be built here. Nothing was tried on its walls.")
        print("`bwrap --version` should say 0.12.0 or later where you choose the system yourself. Why: skills/secure-runtime.")
    for what, came in found.items():
        print(f"{'held   ' if came == 'stopped' else 'BROKEN '} {what}" + ("" if came == "stopped" else f": {came}"))
    sys.exit(any(v != "stopped" for v in found.values()))
