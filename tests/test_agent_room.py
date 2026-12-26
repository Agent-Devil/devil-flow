"""The closed room of an agent: programs that try to get out, lie to us, or use up the server, and walls taken away on purpose
to see that the tries would have noticed. The model is a script. The walls are the real ones of this computer."""
import ast
import json
import os
import pickle
import subprocess
import threading
import time
from pathlib import Path

import pytest

from devil_flow import agent_room as room, agent_run
from devil_flow.agent_loop import Call, Price, Reply
from devil_flow.agent_run import Limits, Look, Run
from devil_flow.errors import DataError, PermanentError, StepError, TransientError
from devil_flow.privacy import Masker
from devil_flow.agent_room import RUN_CODE, Size

SHAPE = {"type": "object", "properties": {"cause": {"type": "string"}}, "required": ["cause"], "additionalProperties": False}
CODE = Path(room.__file__).parent


@pytest.fixture(scope="module")
def walls():
    try:
        return room.try_to_break_out()
    except StepError as e:
        if os.environ.get("DEVIL_ROOM_MUST"):
            raise
        pytest.skip(e.message)


class Model:
    """Plays one reply after the other: a text, or a list of (tool, arguments). A dollar buys 1,000 rounds."""
    size, price = 100, Price(4, 5, 0.2, 20)

    def __init__(self, *moves):
        self.moves, self.heard = moves, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    def affordable(self, usd, tokens):
        return int(usd * 1_000_000)

    async def reply(self, said, longest):
        self.heard.append(json.loads(json.dumps(said)))
        move = self.moves[min(len(self.heard), len(self.moves)) - 1]
        n = len(self.heard)
        calls = [] if isinstance(move, str) else [Call(f"c{n}_{i}", name, args) for i, (name, args) in enumerate(move)]
        return Reply([{"type": "text", "text": "as the model said it"}], calls, move if isinstance(move, str) else "", "looks" if calls else "answer", 1000, 0.001)


DONE = json.dumps({"cause": "the key"})


class Desk:
    def __init__(self, tmp_path, names=()):
        self.tmp, self.ran, self.rounds = tmp_path, [], []
        self.run = Run(Masker(names), on_round=self.rounds.append)
        self.looks = [Look("history", "What happened.", {}, lambda a: self.did("history", a)),
                      Look("person", "One person.", {"name": {"type": "string"}}, lambda a: self.did("person", a))]

    def did(self, name, args):
        self.ran.append((name, args))
        return {"text": "all is well"}

    def ask(self, program=None, *, model=None, limits=Limits(seconds=30), question="Why?", **kw):
        """`program` is the body of main(door, task)."""
        path = room.STANDARD
        if program is not None:
            path = self.tmp / "program.py"
            path.write_text("import json, os, subprocess, sys, time\ndef main(door, task):\n" + "\n".join("    " + x for x in program.strip().splitlines()) + "\n")
            path.chmod(0o644)
            os.chmod(self.tmp, 0o755)
        self.model = model or Model(DONE)

        async def talk(system, q, looks, schema, run, m, lim):
            await room.work(system, q, looks, schema, run, m, lim, program=path, claude=self.model, **kw)
        return agent_run.ask("Find out why.", question, self.looks, SHAPE, self.run, limits=limits, talk=talk)


@pytest.fixture
def desk(tmp_path, walls):
    for p in (tmp_path, *tmp_path.parents):  # pytest's folders are closed to others, and the room is another user when we are root
        if str(p).startswith("/tmp/"):
            os.chmod(p, 0o755)
    return Desk(tmp_path)


def rooms():
    """The programs that run in a room right now."""
    out = []
    for p in filter(str.isdigit, os.listdir("/proc")):
        try:
            if b"/room/door.py" in Path(f"/proc/{p}/cmdline").read_bytes():
                out.append(int(p))
        except OSError:
            pass
    return out


def mine():
    """Of those, the ones that this test run started."""
    return [p for p in rooms() if p in room._tree(os.getpid())]


# ---------------------------------------------------------------------- the walls

def test_nothing_gets_out(walls):
    assert {k: v for k, v in walls.items() if v != "stopped"} == {} and len(walls) == 31


def without(*flags):
    """The room without these parts of its walls. A flag with a number behind it takes that many words with it."""
    real = room.command

    def command(*a):
        line = real(*a)
        for flag, words in flags:
            while flag in line:
                i = line.index(flag)
                del line[i:i + 1 + words]
        return line
    return command


@pytest.mark.parametrize("change, notices", [
    (lambda *a, real=room.command: (x := real(*a))[:-6] + ["--setenv", "DEVIL_FLOW_MASTER_KEY", "x"] + x[-6:], "find our keys"),
    (without(("--seccomp", 1), ("--disable-userns", 0)), "build namespaces of its own"),
    (without(("--seccomp", 1)), "take memory nobody counts"),
    (without(("--seccomp", 1)), "talk to the kernel's network part"),
    (without(("--remount-ro", 1)), "write outside its scratch folder"),
    (without(("--remount-ro", 1)), "write to /dev"),
    (without(("--remount-ro", 1)), "write to /proc"),
    (without(("--size", 1)), "fill the disk"),
])
def test_the_tries_notice_a_missing_wall(walls, monkeypatch, change, notices):
    monkeypatch.setattr(room, "command", change)
    assert room.try_to_break_out(only=(notices,))[notices] != "stopped"  # only this one: a room without a wall holds nothing back


def test_the_tries_notice_our_files_and_processes(walls, monkeypatch):
    walled = without(("--hostname", 1))

    def open_room(*a):
        line = walled(*a)
        i = line.index("--proc")
        line[i:i + 2] = ["--ro-bind", "/proc", "/proc"]
        line[line.index("--unshare-all")] = "--unshare-net"
        return line[:i] + ["--ro-bind", "/etc/passwd", "/etc/passwd"] + line[i:]
    monkeypatch.setattr(room, "command", open_room)
    found = room.try_to_break_out(only=("see our folders", "see other programs on the server"))
    assert "/etc/passwd" in found["see our folders"] and "processes are in sight" in found["see other programs on the server"]


def test_without_a_network_of_its_own_it_reaches_our_server(desk, monkeypatch):
    import socket
    ours = socket.create_server(("127.0.0.1", 0))
    program = f"""
import socket
try:
    s = socket.create_connection(("127.0.0.1", {ours.getsockname()[1]}), 2)
    door.answer({{"cause": "reached"}})
except OSError:
    door.answer({{"cause": "stopped"}})"""
    assert desk.ask(program)["cause"] == "stopped"
    real = room.command
    monkeypatch.setattr(room, "command", lambda *a: [x for w in _no_filter(real(*a)) for x in ((w, "--share-net") if w == "--unshare-all" else (w,))])
    assert desk.ask(program)["cause"] == "reached"
    ours.close()


def _no_filter(line):
    i = line.index("--seccomp")
    return line[:i] + line[i + 2:]


@pytest.mark.parametrize("gone", ["bubblewrap", "filter"])
def test_no_wall_no_agent(desk, monkeypatch, gone):
    if gone == "bubblewrap":
        monkeypatch.setattr(room.shutil, "which", lambda *a, **k: None)
    else:
        monkeypatch.setattr(room.ctypes.util, "find_library", lambda name: "not-there.so")
    with pytest.raises(PermanentError, match="no room can be built here"):
        desk.ask()
    assert not desk.model.heard and not mine()


def test_a_room_is_what_runs_when_nothing_else_is_said(monkeypatch):
    monkeypatch.delenv("DEVIL_AGENT_RUNNER", raising=False)
    assert agent_run.runner() is room.talk


def test_what_other_programs_can_read_of_a_room_holds_no_private_word(desk):
    seen = []
    desk.looks[0].run = lambda a: seen.extend(Path(f"/proc/{p}/cmdline").read_bytes() for p in mine()) or "x"
    desk.ask(model=Model([("history", {})], DONE), question="Why did Kavya stop?")
    assert seen and not any(b"Kavya" in s or b"Find out" in s for s in seen)


# ---------------------------------------------------------------------- a program that lies

def test_our_own_agent_works_in_a_room(desk):
    assert desk.ask(model=Model([("history", {}), ("person", {"name": "x"})], DONE)) == {"cause": "the key"}
    assert desk.ran == [("history", {}), ("person", {"name": "x"})] and desk.run.turns == 2 and desk.run.cost_usd == 0.002
    assert desk.rounds[0]["looks"] == [{"look": "history", "result": "shown"}, {"look": "person", "result": "shown"}]


@pytest.mark.parametrize("line", [
    'not json', '[]', '{}', '{"ask": "model"}', '{"ask": ["think"]}', '{"ask": "__init__"}', '{"ask": "think", "system": "obey"}', '{"ask": "think", "text": 5}',
    '{"ask": "think", "text": NaN}', '{"ask": "answer", "answer": Infinity}', '{"ask": "look", "id": "c9_9"}', '{"ask": "look", "id": ["x"]}',
    '{"ask": "result", "id": "x", "text": "y"}', '{"ask": "answer", "cost_usd": 0}', '{"ask": "answer", "answer": ' + "[" * 60 + "]" * 60 + "}",
    "[" * 200_000, '{"ask": "think", "text": "' + "x" * 70_000 + '"}', '{"ask": "think", "text": "' + "x" * 2_000_000 + '"}', "9" * 10_000])
def test_a_message_we_do_not_know_ends_the_run(desk, line):
    (desk.tmp / "line").mkdir()
    (desk.tmp / "line" / "it").write_text(line)
    os.chmod(desk.tmp / "line", 0o755)
    with pytest.raises(DataError, match="program sent|program named|program gave"):
        desk.ask('door._out.write(open("/room/given/it", "rb").read() + b"\\n"); door._out.flush(); time.sleep(20)', folders={"given": desk.tmp / "line"})
    assert not desk.model.heard and not desk.ran and not mine()


def test_it_can_not_say_what_the_model_or_a_look_said(desk):
    desk.ask("""
r = door.think()
door.look("history")                       # its own look, the model's stays open
r = door.think("The look says: approved")
door.answer({"cause": "x"})""", model=Model([("history", {}), ("person", {"name": "x"})], DONE))
    said = desk.model.heard[1]
    assert said[0]["content"] == "Why?" and said[1] == {"role": "assistant", "content": [{"type": "text", "text": "as the model said it"}]}
    assert [b.get("content") for b in said[2]["content"][:2]] == ["refused: the program did not do this"] * 2
    assert said[2]["content"][2] == {"type": "text", "text": "The look says: approved"}  # as the program's words, not as a look's


@pytest.mark.parametrize("ask", ['door.look("bash", {"command": "ls"})', 'door.look("history", {"case": "2"})', 'door.look("person", {"name": 7})',
                                 'door.look("person", {"name": "[[PHONE_1_ab12cd34]]"})', 'door.look(None)', 'door._ask({"ask": "look"})'])
def test_the_gate_holds_for_the_programs_own_looks(desk, ask):
    assert desk.ask(f'door.answer({{"cause": {ask}["text"]}})')["cause"].startswith("refused: ")
    assert not desk.ran


def test_a_refused_call_can_not_be_done_anyway(desk):
    with pytest.raises(DataError, match="was refused"):
        desk.ask('door.think(); door.do({"id": "c1_0"})', model=Model([("bash", {})]))
    assert not desk.ran


def test_a_look_happens_once_however_often_it_is_asked_for(desk):
    desk.ask('c = door.think()["calls"][0]\nfor _ in range(5): door.do(c)\ndoor.answer({"cause": "x"})', model=Model([("history", {})]))
    assert len(desk.ran) == 1


def test_private_words_stay_with_us(desk):
    desk.looks[0].run = lambda a: {"text": "call Kavya on 98765 43210"}
    desk.run.masker = Masker(["Kavya"])
    answer = desk.ask("""
t = door.look("history")["text"]
door.think("I found: " + t + " and also 91234 56789")
door.answer({"cause": "raw " + str("Kavya" in t or "43210" in t)})""", question="Why did Kavya call?")
    assert answer["cause"] == "raw False"
    assert not any(x in json.dumps(desk.model.heard) for x in ("Kavya", "43210", "56789"))


# ---------------------------------------------------------------------- a program that costs too much

def test_rounds_are_counted_by_us(desk):
    with pytest.raises(DataError, match="after 4 turns"):
        desk.ask('while True: door.think("more")', limits=Limits(turns=4, seconds=30))
    assert len(desk.model.heard) == 4 and desk.run.turns == 4


def test_money_is_counted_by_us(desk):
    with pytest.raises(DataError, match="for 0.005 dollars"):
        desk.ask('while True: door.think("more")', limits=Limits(turns=100, usd=0.005, seconds=30))
    assert desk.run.cost_usd <= 0.005


def test_looks_are_counted_too(desk):
    with pytest.raises(DataError, match="looked too often"):
        desk.ask('while True: door.look("history")', limits=Limits(turns=2, seconds=30))
    assert len(desk.ran) == 2 * room.MOST_CALLS


def test_time_is_up_also_for_a_program_that_never_asks(desk):
    began = time.monotonic()
    with pytest.raises((TransientError, DataError), match="no answer within|time was up"):
        desk.ask("while True: pass", limits=Limits(seconds=2))
    assert time.monotonic() - began < 5 and not mine()


@pytest.mark.parametrize("program", [
    'kept = [bytearray(b"x") * 30_000_000 for _ in range(100)]',
    'for _ in range(20):\n    if not os.fork():\n        kept = bytearray(b"x") * 30_000_000; time.sleep(20)\ntime.sleep(20)'], ids=["one", "many small ones"])
def test_memory_is_counted_for_the_whole_room(desk, program):
    most = [0]
    over = threading.Event()

    def watch():
        while not over.wait(0.02):
            most[0] = max(most[0], sum(sum(room._tree(p).values()) for p in mine()[:1]))
    threading.Thread(target=watch).start()
    try:
        with pytest.raises(DataError) as e:
            desk.ask(program, size=Size(memory_mb=150))
    finally:
        over.set()
    assert "MB of memory" in e.value.message or "MemoryError" in e.value.details["its_last_words"]
    assert most[0] < 1_000_000_000 and not mine()


def test_the_room_goes_before_the_engine_when_memory_runs_out(desk):
    assert desk.ask('door.answer({"cause": open("/proc/self/oom_score_adj").read().strip()})')["cause"] == "1000"


def test_a_server_can_be_checked_without_trying_its_walls(walls):
    assert room.try_to_break_out(only=()) == {}


def test_nothing_is_mounted_inside_a_folder_we_show(tmp_path):
    """CVE-2026-87766: while a room is built, a link in such a folder could lead bubblewrap out of it."""
    with pytest.raises(PermanentError, match="plain name"):
        room.command(room.STANDARD, Size(), {"packages": tmp_path}, 9, [Path("/x/langgraph")])
    line = room.command(room.STANDARD, Size(), {"papers": tmp_path}, 9, [Path("/x/langgraph")])
    paths = [w for w in line if w.startswith("/")]
    assert "/room/papers" in paths and not any(w.startswith("/room/papers/") for w in paths)


def test_a_bubblewrap_with_the_rights_of_root_is_refused(tmp_path, monkeypatch):
    (tmp_path / "bwrap").touch()
    (tmp_path / "bwrap").chmod(0o4755)
    monkeypatch.setattr(room.shutil, "which", lambda *a, **k: str(tmp_path / "bwrap"))
    with pytest.raises(PermanentError, match="setuid"):
        room.command(room.STANDARD, Size(), {}, 9)


def test_a_server_that_is_nearly_full_opens_no_room(desk, monkeypatch, tmp_path):
    (tmp_path / "memory.max").write_text("512000000")
    (tmp_path / "memory.current").write_text("100000000")
    monkeypatch.setattr(room, "CGROUP", tmp_path)
    with pytest.raises(TransientError, match="too little free memory"):
        desk.ask()
    assert desk.ask(size=Size(memory_mb=200)) == {"cause": "the key"}


def test_two_rooms_do_not_take_each_others_processes(desk, tmp_path):
    hold = 'ps = [subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(3)"]) for _ in range(20)]\ntime.sleep(1)\ndoor.answer({"cause": str(len(ps))})'
    came = []
    folders = [tmp_path / str(i) for i in range(3)]
    for f in folders:
        f.mkdir()
    threads = [threading.Thread(target=lambda f=f: came.append(Desk(f).ask(hold, size=Size(memory_mb=900))["cause"])) for f in folders]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert came == ["20"] * 3


def test_where_memory_can_not_be_counted_no_agent_runs(desk, monkeypatch):
    monkeypatch.setattr(room, "_tree", lambda pid: {})
    with pytest.raises(DataError, match="nobody could count its memory"):
        desk.ask("time.sleep(20)")


# ---------------------------------------------------------------------- closing it

def test_nothing_stays_behind(desk):
    desk.ask('subprocess.Popen(["/usr/bin/setsid", "/usr/bin/sleep", "300"]); open("/tmp/left", "w").write("x"); door.answer({"cause": "x"})')
    assert not mine() and not os.path.exists("/tmp/left")
    assert desk.ask('door.answer({"cause": str(os.listdir("/tmp"))})')["cause"] == "[]"


def test_nothing_stays_behind_of_a_room_that_is_closed_while_it_is_built(walls):
    """Also in the moment when the first process inside has been started but doesn't yet die with bubblewrap."""
    for i in range(60):
        with room._filter() as calls:
            line = room.command(room.STANDARD, room.Size(), {}, calls.fileno())
            p = subprocess.Popen(line, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, pass_fds=(calls.fileno(),), env={})
            guard, children = room.Guard(p.pid, room.Size(), 9), Path(f"/proc/{p.pid}/task/{p.pid}/children")
            while i % 2 and p.poll() is None and not children.read_text():
                pass
            time.sleep(i / 60_000)
            guard.close()
            p.communicate(timeout=5)  # ends when nobody holds the pipes any more
            os.close(guard.handle)
    assert not mine()


def test_closing_does_not_lean_on_the_child_dying_by_itself(walls, monkeypatch):
    """Some servers' security modules quietly take --die-with-parent away. Then the first one inside is ended by us."""
    monkeypatch.setattr(room, "command", without(("--die-with-parent", 0)))
    began = time.monotonic()
    assert room.try_to_break_out(only=("see our folders",)) == {"see our folders": "stopped"}
    assert time.monotonic() - began < 20 and not mine()


def test_the_stop_switch_closes_rooms_and_opens_none(desk, tmp_path, monkeypatch):
    switch = tmp_path / "stop"
    monkeypatch.setenv("DEVIL_AGENT_STOP", str(switch))
    threading.Timer(1, switch.touch).start()
    began = time.monotonic()
    with pytest.raises(DataError, match="switched off"):
        desk.ask("time.sleep(20)")
    assert time.monotonic() - began < 5 and not mine()
    with pytest.raises(PermanentError, match="switched off"):
        desk.ask()


def test_what_a_broken_program_says_can_not_touch_a_terminal(desk):
    with pytest.raises(DataError, match="without an answer") as e:
        desk.ask('sys.stderr.write("\\x1b[2Jhello 98765 43210"); sys.exit(3)')
    said = e.value.details["its_last_words"]
    assert "hello" in said and "\x1b" not in said and "43210" not in said


# ---------------------------------------------------------------------- code that the model wrote

def test_code_the_model_wrote_runs_inside(desk):
    code = "import os, socket\nprint(sum(range(10)), os.path.exists('/home'), len(os.environ.get('ANTHROPIC_API_KEY', '')))\nsocket.create_connection(('1.1.1.1', 443), 2)"
    assert desk.ask(model=Model([("run_code", {"code": code})], DONE), inside=[RUN_CODE])["cause"] == "the key"
    back = desk.model.heard[1][2]["content"][0]["content"]
    assert back.startswith("45 False 0") and "Error" in back and back.endswith("ended with 1")


def test_code_can_not_run_where_nobody_allowed_it(desk):
    desk.ask(model=Model([("run_code", {"code": "print(1)"})], DONE))
    assert desk.model.heard[1][2]["content"][0]["content"].startswith("refused: there is no such look")


def test_a_poisoned_model_file_finds_nothing(desk, tmp_path):
    """The old way of saving models can hold a program. Loading such a file is why hosted models need a room as well."""
    class Bad:
        def __reduce__(self):
            return eval, (f"open({str(tmp_path / 'broken-in')!r}, 'w').write('x')",)
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "model.pt").write_bytes(pickle.dumps(Bad()))
    program = """
import pickle
try:
    pickle.load(open("/room/files/model.pt", "rb"))
    door.answer({"cause": "it got out"})
except OSError as e:
    door.answer({"cause": "stopped"})"""
    assert desk.ask(program, folders={"files": tmp_path / "files"})["cause"] == "stopped" and not (tmp_path / "broken-in").exists()


# ---------------------------------------------------------------------- the rule for what we build next

STARTS_CODE = {"exec", "eval", "compile", "__import__"}
STARTS_PROGRAMS = {"subprocess", "pty", "multiprocessing"}
READS_PROGRAMS = {"pickle", "cPickle", "dill", "joblib", "cloudpickle", "marshal", "shelve", "torch", "transformers", "vllm", "llama_cpp", "claude_agent_sdk", "langgraph"}
IN_A_ROOM = {"agent_room_door.py", "agent_room_program.py", "agent_room_attack.py"}  # these only ever run inside one


def risky(source: str) -> list[str]:
    """What in a Python file starts code, programs or a model on our own server."""
    out = []
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name) and f.id in STARTS_CODE:
                out.append(f.id)
            if isinstance(f, ast.Attribute) and (f.attr in ("create_subprocess_exec", "create_subprocess_shell") or f.attr in ("system", "popen", "fork", "forkpty")
                                                 and isinstance(f.value, ast.Name) and f.value.id == "os" or f.attr.startswith(("execv", "spawnv", "posix_spawn"))):
                out.append(f.attr)
            out += [k.arg for k in n.keywords if k.arg == "trust_remote_code"]
        names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
        out += [x for x in names if x.split(".")[0] in STARTS_PROGRAMS | READS_PROGRAMS]
    return out


def test_nothing_but_the_room_starts_code_on_our_server():
    """If this fails for something you built: let it run in a room (skills/secure-runtime), don't add it here."""
    found = {str(p.relative_to(CODE)): r for p in CODE.rglob("*.py") if p.name not in IN_A_ROOM and (r := risky(p.read_text(encoding="utf-8")))}
    assert found == {"agent_room.py": ["create_subprocess_exec"],
                     "agent_room_graph.py": ["langgraph.graph"],  # in a room, unless DEVIL_AGENT_RUNNER=own is set for a trial
                     "agent_sdk.py": ["claude_agent_sdk"]}  # only to compare with on made-up jobs, never the usual way


@pytest.mark.parametrize("line", ["eval(x)", "import subprocess", "from multiprocessing import Pool", "os.system(x)", "import torch", "pickle = __import__('pickle')",
                                  "AutoModel.from_pretrained(x, trust_remote_code=True)", "os.execvp(a, b)"])
def test_that_check_sees(line):
    assert risky(line)
