"""Parity: other engine builds give exactly the reference build's output for the same commands.

  py tests/parity.py <reference program> <cards.cdb> <CardScripts.zip> <engine> [engine...] [--games N] [--seed S]

1. Records random duels with the reference program (replay_check.record: the decks in tests/decks, every pairing,
   split + all views, a third started without a seed) and builds one command list: init, every duel's commands,
   then fixed extras (card info, name search, a test layout with dev commands, bad commands), then quit.
2. Feeds the list to the reference program twice (it must agree with itself) and to each engine: a program gets it
   on stdin and its stdout must be the same bytes; a library (mdd.dll / libmdd.so / libmdd.dylib) gets it command by
   command through mdd_send and must answer the same lines.
"""
import json
import os
import random
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import libengine
import replay_check

EXTRAS = [
    {"cmd": "cards", "codes": [89631139, 14558127, 1, 46986414], "id": "x1"},
    {"cmd": "search", "text": "ash blo", "limit": 5, "id": "x2"},
    {"cmd": "search", "text": "dragon", "limit": 40},
    {"cmd": "search", "text": ""},
    "this is not json",
    {"cmd": "nope"},
    {"cmd": "respond", "player": 0, "answer": {}},
    {"cmd": "dev", "op": "lp", "value": 100},
    {"cmd": "start", "seed": ["1", "2", "3", "4"], "dev": True, "view": "all", "setup": {
        "turn": 0,
        "players": [{"lp": 4000, "deck": [46986414, 46986414, 89631139], "hand": ["Ash Blossom & Joyous Spring"],
                     "mzone": [{"card": "Dark Magician", "pos": "atk"}]},
                    {"deck": [89631139, 89631139], "mzone": [None, {"card": 89631139, "pos": "def"}]}],
        "actions": [{"do": "draw", "player": 0, "count": 1}, {"do": "damage", "player": 1, "amount": 500}]}},
    {"cmd": "dev", "op": "spawn", "card": "Blue-Eyes White Dragon", "to": "mzone", "player": 1},
    {"cmd": "dev", "op": "lp", "value": 1234, "player": 0},
    {"cmd": "dev", "op": "remove", "card": "Dark Magician", "player": 0},
    {"cmd": "dev", "op": "spawn", "card": "dragon", "to": "hand"},
    {"cmd": "dev", "op": "act", "player": 0, "action": {"do": "summon", "card": "Dark Magician", "how": "special"}},
    {"cmd": "dev", "op": "clear"},
    {"cmd": "resync", "player": 1},
    {"cmd": "surrender", "player": 0},
    {"cmd": "surrender", "player": 0},
]


def run_program(path, data):
    p = subprocess.run([os.path.abspath(path)], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=3600)
    return p.stdout, p.returncode


def run_library(path, cmds):
    p = libengine.LibProcess(path)
    lines = []
    for c in cmds:
        p.send_line(c)
        while not p.lines.empty():
            s = p.lines.get()
            if s is not None:
                lines.append(s)
    p.close()
    return lines


def first_diff(a, b):
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else "<none>"
        y = b[i] if i < len(b) else "<none>"
        if x != y:
            return i, x, y
    return None


def main():
    args, games, seed = [], 24, 1
    it = iter(sys.argv[1:])
    for a in it:
        if a == "--games": games = int(next(it))
        elif a == "--seed": seed = int(next(it))
        else: args.append(a)
    ref, cdb, zip_, engines = args[0], args[1], args[2], args[3:]
    replay_check.configure([sys.argv[0], ref, cdb, zip_, str(games), str(seed), "both"])

    # 1. record
    t0 = time.time()
    eng = replay_check.Engine(ref)
    seeder = random.Random(seed)
    cmds = [json.dumps({"cmd": "init", "cdb": cdb, "scripts": zip_})]
    n = 0
    for g in range(games):
        a, b = replay_check.PAIRS[g % len(replay_check.PAIRS)]
        players = [replay_check.DECKS[a][1], replay_check.DECKS[b][1]]
        for view in replay_check.VIEWS:
            seed4 = None if g % 3 == 0 else [seeder.getrandbits(64) for _ in range(4)]
            c, lines, problems, _ = replay_check.record(eng, g, view, players, seed4)
            if problems:
                print(f"game {g} {view}: {problems[:3]}")
            cmds += [json.dumps(x) for x in c]
            n += 1
    eng.quit()
    for x in EXTRAS:
        cmds.append(x if isinstance(x, str) else json.dumps(x))
    cmds.append(json.dumps({"cmd": "quit"}))
    data = ("\n".join(cmds) + "\n").encode("utf-8")
    print(f"recorded {n} duels with {ref}: {len(cmds)} commands, {len(data)} bytes ({time.time() - t0:.0f}s)")

    # 2. compare
    ok = True
    t0 = time.time()
    want, rc = run_program(ref, data)
    again, _ = run_program(ref, data)
    want_lines = want.decode("utf-8").splitlines()
    print(f"reference: {len(want)} bytes, {len(want_lines)} lines, exit {rc} ({time.time() - t0:.0f}s)")
    if again != want:
        print("FAIL: the reference doesn't agree with itself on this list:", first_diff(want_lines, again.decode("utf-8").splitlines()))
        sys.exit(1)
    for e in engines:
        t0 = time.time()
        if libengine.is_library(e):
            got = run_library(e, cmds)
            same = got == want_lines
            what = f"{len(got)} lines"
            d = None if same else first_diff(want_lines, got)
        else:
            out, rc = run_program(e, data)
            same = out == want
            what = f"{len(out)} bytes, exit {rc}"
            d = None if same else first_diff(want_lines, out.decode("utf-8", "replace").splitlines())
        print(f"{'same' if same else 'DIFFERENT'}: {e}: {what} ({time.time() - t0:.0f}s)")
        if d:
            print(f"   first difference at line {d[0]}:\n   want {d[1][:300]}\n   got  {d[2][:300]}")
        ok = ok and same
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
