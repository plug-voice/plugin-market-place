"""Windows CI probe for the wireshark-analysis-kit 0.3.0 capture design (stdlib only, non-gating).

Run on windows-latest after `choco install wireshark` (no Npcap there):  python -B win_capture_probe.py
Every section prints exact commands, exit codes and raw bytes (repr) so they can be quoted in measurements.md.
Each dumpcap this script starts is stopped before the script ends (see `finally`).
"""
import ctypes
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time

if os.name != "nt":
    sys.exit("Windows only")
from ctypes import wintypes  # noqa: E402

PF = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files"
WS = os.path.join(PF, "Wireshark")
DUMPCAP, CAPINFOS, TSHARK = (os.path.join(WS, n) for n in ("dumpcap.exe", "capinfos.exe", "tshark.exe"))
CREATE_NO_WINDOW, CREATE_NEW_PROCESS_GROUP, CREATE_BREAKAWAY_FROM_JOB = 0x08000000, 0x00000200, 0x01000000
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
H, D, B = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
for name, res, args in (
        ("CreateNamedPipeW", H, [wintypes.LPCWSTR, D, D, D, D, D, D, wintypes.LPVOID]),
        ("ConnectNamedPipe", B, [H, wintypes.LPVOID]),
        ("WriteFile", B, [H, wintypes.LPCVOID, D, ctypes.POINTER(D), wintypes.LPVOID]),
        ("CloseHandle", B, [H]),
        ("OpenProcess", H, [D, B, D]),
        ("WaitForSingleObject", D, [H, D]),
        ("QueryFullProcessImageNameW", B, [H, D, wintypes.LPWSTR, ctypes.POINTER(D)]),
        ("GetProcessTimes", B, [H] + [ctypes.POINTER(wintypes.FILETIME)] * 4),
        ("IsProcessInJob", B, [H, H, ctypes.POINTER(B)]),
        ("TerminateProcess", B, [H, wintypes.UINT]),
        ("GetCurrentProcess", H, []),
        ("GetConsoleWindow", wintypes.HWND, []),
        ("GetConsoleProcessList", D, [ctypes.POINTER(D), D])):
    f = getattr(k32, name)
    f.restype, f.argtypes = res, args

# The stop helper the brief proposes (run in its own process, created with CREATE_NO_WINDOW).
HELPER = r"""
import ctypes, sys
k = ctypes.WinDLL("kernel32", use_last_error=True)
pid = int(sys.argv[1])
k.FreeConsole()
a = k.AttachConsole(pid); ea = ctypes.get_last_error()
s = k.SetConsoleCtrlHandler(None, True)
g = k.GenerateConsoleCtrlEvent(1, pid); eg = ctypes.get_last_error()
k.FreeConsole()
print("AttachConsole=%d(err %d) SetConsoleCtrlHandler=%d GenerateConsoleCtrlEvent(CTRL_BREAK)=%d(err %d)" % (a, ea, s, g, eg))
"""

# Section 8: a short-lived starter, like the script's `start` (it spawns dumpcap, prints the pid and exits at once).
STARTER = r"""
import subprocess, sys
dumpcap, iface, out, log = sys.argv[1:5]
args = [dumpcap, "-i", iface, "-a", "duration:60", "-a", "filesize:100000", "-q", "-w", out]
lf = open(log, "wb")
try:
    p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=lf, close_fds=True,
                         creationflags=0x08000000 | 0x00000200 | 0x01000000)
except OSError:
    p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=lf, close_fds=True,
                         creationflags=0x08000000 | 0x00000200)
p.returncode = 0
print(p.pid)
"""
STARTED = []


def show(title):
    print("\n=== " + title, flush=True)


def run(args, **kw):
    t = time.monotonic()
    r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=120, **kw)
    print("$ %s\n  exit=%d in %.3fs\n  stdout=%r\n  stderr=%r" % (subprocess.list2cmdline(args), r.returncode,
          time.monotonic() - t, r.stdout[:3000], r.stderr[:3000]), flush=True)
    return r


def pcap_header():
    return struct.pack("<IHHiIII", 0xa1b2c3d4, 2, 4, 0, 0, 65535, 1)


def record(i):
    data = b"\x02\x00\x00\x00\x00\x01\x02\x00\x00\x00\x00\x02\x88\xb5" + (b"w-%06d" % i).ljust(60, b".")
    t = time.time()
    return struct.pack("<IIII", int(t), int((t % 1) * 1e6), len(data), len(data)) + data


def count_blocks(path):
    """Packet blocks in a pcapng, and whether the file ends on a block boundary (same walker as on Linux)."""
    data = open(path, "rb").read()
    i, n = 0, 0
    while i + 12 <= len(data):
        btype, blen = struct.unpack("<II", data[i:i + 8])
        if blen < 12 or i + blen > len(data):
            break
        n += btype in (2, 3, 6)
        i += blen
    return n, ("complete" if i == len(data) else "cut at byte %d of %d" % (i, len(data)))


class PipeServer(threading.Thread):
    """A byte-mode outbound named pipe like Wireshark's own; writes the pcap header as soon as dumpcap connects."""

    def __init__(self, name):
        super().__init__(daemon=True)
        self.path = "\\\\.\\pipe\\" + name
        self.h = k32.CreateNamedPipeW(self.path, 0x2, 0, 1, 65536, 65536, 0, None)
        print("CreateNamedPipeW(%s) handle=%r err=%d" % (self.path, self.h, ctypes.get_last_error()), flush=True)
        self.connected = threading.Event()

    def run(self):
        ok = k32.ConnectNamedPipe(self.h, None)
        print("  ConnectNamedPipe=%d err=%d" % (ok, ctypes.get_last_error()), flush=True)
        self.write(pcap_header())
        self.connected.set()

    def write(self, data):
        n = D(0)
        ok = k32.WriteFile(self.h, data, len(data), ctypes.byref(n), None)
        return ok, n.value, ctypes.get_last_error()

    def close(self):
        k32.CloseHandle(self.h)


def spawn(iface, out, log, extra=()):
    args = [DUMPCAP, "-i", iface, *extra, "-q", "-w", out]
    lf = open(log, "wb")
    flags = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB
    try:
        p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=lf, creationflags=flags)
        how = "with CREATE_BREAKAWAY_FROM_JOB"
    except OSError as e:
        how = "CREATE_BREAKAWAY_FROM_JOB refused (%r); retried without it" % e
        p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=lf,
                             creationflags=CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP)
    lf.close()
    STARTED.append(p)
    t = time.monotonic()
    ready = None
    while time.monotonic() - t < 15:
        if b"File: " in open(log, "rb").read():
            ready = round(time.monotonic() - t, 3)
            break
        if p.poll() is not None:
            break
        time.sleep(0.005)
    print("$ %s\n  spawn %s; File: seen after %s s; exited early=%s" % (subprocess.list2cmdline(args), how, ready,
          p.poll()), flush=True)
    return p


def identity(pid):
    h = k32.OpenProcess(0x1000 | 0x100000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE
    if not h:
        return "OpenProcess failed err=%d" % ctypes.get_last_error()
    try:
        running = k32.WaitForSingleObject(h, 0) == 0x102
        buf, size = ctypes.create_unicode_buffer(1024), D(1024)
        k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        ft = [wintypes.FILETIME() for _ in range(4)]
        k32.GetProcessTimes(h, *[ctypes.byref(x) for x in ft])
        injob = B(0)
        k32.IsProcessInJob(h, None, ctypes.byref(injob))
        return "running=%s image=%s created=%d in_job=%d" % (running, buf.value, (ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime, injob.value)
    finally:
        k32.CloseHandle(h)


def ctrl_break(pid):
    r = subprocess.run([sys.executable, "-c", HELPER, str(pid)], stdin=subprocess.DEVNULL, capture_output=True,
                       creationflags=CREATE_NO_WINDOW, timeout=60)
    print("  stop helper: exit=%d stdout=%r stderr=%r" % (r.returncode, r.stdout.strip(), r.stderr.strip()[:500]), flush=True)


def finish(p, log, out, waited):
    t = time.monotonic()
    try:
        rc = p.wait(10)
    except subprocess.TimeoutExpired:
        rc = "still running after 10 s"
    print("  dumpcap exit=%s (%.3fs after %s)\n  log=%r" % (rc, time.monotonic() - t, waited, open(log, "rb").read()), flush=True)
    if os.path.exists(out):
        print("  blocks=%s" % (count_blocks(out),), flush=True)
        run([CAPINFOS, "-c", "-M", out])


def main():
    work = tempfile.mkdtemp(prefix="wsa-probe-")
    show("0. environment")
    print(sys.version, flush=True)
    for x in (DUMPCAP, CAPINFOS, TSHARK):
        print("%s exists=%s" % (x, os.path.exists(x)))
    run([DUMPCAP, "--version"])
    me = k32.GetCurrentProcess()
    injob = B(0)
    k32.IsProcessInJob(me, None, ctypes.byref(injob))
    plist = (D * 16)()
    print("this python: in_job=%d console_window=%r console_processes=%d" % (
        injob.value, k32.GetConsoleWindow(), k32.GetConsoleProcessList(plist, 16)), flush=True)

    show("1. Npcap missing: interface list and a capture on a would-be interface (REQ-903, REQ-917)")
    run([DUMPCAP, "-D"])
    run([DUMPCAP, "-D", "-M"])
    for iface in ("\\Device\\NPF_Loopback", "1", "Ethernet", "\\\\.\\pipe\\wsa-does-not-exist"):
        run([DUMPCAP, "-i", iface, "-a", "duration:1", "-q", "-w", os.path.join(work, "np.pcapng")])

    show("2. named-pipe capture: start, status, stop by CTRL_BREAK from a helper (REQ-906, 908, 909)")
    srv = PipeServer("wsa-probe-a")
    srv.start()
    out, log = os.path.join(work, "a.pcapng"), os.path.join(work, "a.log")
    p = spawn(srv.path, out, log, ("-a", "duration:600", "-a", "filesize:100000"))
    print("  identity while running: " + identity(p.pid), flush=True)
    for i in range(10):
        srv.write(record(i))
    print("  read while running: first 16 bytes=%r" % open(out, "rb").read(16), flush=True)
    try:
        os.remove(out)
        print("  os.remove while running: succeeded (!)")
    except OSError as e:
        print("  os.remove while running: %r" % e)
    time.sleep(0.5)
    ctrl_break(p.pid)
    finish(p, log, out, "CTRL_BREAK")
    print("  identity after exit: " + identity(p.pid), flush=True)
    srv.close()

    show("3. named pipe + -a duration:2 with an idle pipe (REQ-907)")
    srv = PipeServer("wsa-probe-b")
    srv.start()
    out, log = os.path.join(work, "b.pcapng"), os.path.join(work, "b.log")
    p = spawn(srv.path, out, log, ("-a", "duration:2"))
    finish(p, log, out, "start (duration 2 s)")
    srv.close()

    show("4. named pipe closed by the writer (EOF)")
    srv = PipeServer("wsa-probe-c")
    srv.start()
    out, log = os.path.join(work, "c.pcapng"), os.path.join(work, "c.log")
    p = spawn(srv.path, out, log, ("-a", "duration:30"))
    for i in range(4):
        srv.write(record(i))
    time.sleep(0.3)
    srv.close()
    finish(p, log, out, "pipe close")

    show("5. TerminateProcess (force) after 10 packets: is the file readable?")
    srv = PipeServer("wsa-probe-d")
    srv.start()
    out, log = os.path.join(work, "d.pcapng"), os.path.join(work, "d.log")
    p = spawn(srv.path, out, log, ("-a", "duration:30"))
    for i in range(10):
        srv.write(record(i))
    time.sleep(0.5)
    h = k32.OpenProcess(0x0001, False, p.pid)  # PROCESS_TERMINATE
    print("  TerminateProcess=%d" % k32.TerminateProcess(h, 1))
    k32.CloseHandle(h)
    finish(p, log, out, "TerminateProcess")
    run([TSHARK, "-n", "-r", out, "-q"])
    srv.close()

    show("6. state-file replace while another handle is open (brief: retry os.replace on PermissionError)")
    state, tmp = os.path.join(work, ".capture.json"), os.path.join(work, ".capture.json.tmp")
    open(state, "w").write("{}")
    open(tmp, "w").write("{\"x\":1}")
    held = open(state, "rb")
    try:
        os.replace(tmp, state)
        print("  os.replace with the target open for reading: succeeded")
    except OSError as e:
        print("  os.replace with the target open for reading: %r" % e)
    held.close()

    show("7. Japanese folder with a space in the -w path")
    jp = os.path.join(work, "キャプチャ 日本語")
    os.mkdir(jp)
    srv = PipeServer("wsa-probe-e")
    srv.start()
    out, log = os.path.join(jp, "e.pcapng"), os.path.join(work, "e.log")
    p = spawn(srv.path, out, log, ("-a", "duration:2"))
    finish(p, log, out, "duration 2 s")
    srv.close()

    show("8. started by a short-lived starter process; stopped later from another process (the script's real shape)")
    srv = PipeServer("wsa-probe-f")
    srv.start()
    out, log = os.path.join(work, "f.pcapng"), os.path.join(work, "f.log")
    t = time.monotonic()
    r = subprocess.run([sys.executable, "-c", STARTER, DUMPCAP, srv.path, out, log], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=60)
    print("  starter: exit=%d in %.3fs stdout=%r stderr=%r" % (r.returncode, time.monotonic() - t, r.stdout,
          r.stderr[:500]), flush=True)
    pid = int(r.stdout.strip() or 0)
    if pid:
        srv.connected.wait(10)
        time.sleep(0.2)
        print("  identity after the starter exited: " + identity(pid), flush=True)
        for i in range(7):
            srv.write(record(i))
            time.sleep(0.02)
        time.sleep(0.5)
        ctrl_break(pid)
        h = k32.OpenProcess(0x100000 | 0x1000, False, pid)
        w = k32.WaitForSingleObject(h, 10000) if h else "OpenProcess failed"
        print("  wait for exit after CTRL_BREAK: %r (0 = exited, 258 = timeout)" % (w,), flush=True)
        if w == 258:
            ht = k32.OpenProcess(0x0001, False, pid)
            print("  forced: TerminateProcess=%d" % k32.TerminateProcess(ht, 1))
            k32.CloseHandle(ht)
        if h:
            k32.CloseHandle(h)
        print("  log=%r" % open(log, "rb").read(), flush=True)
        if os.path.exists(out):
            print("  blocks=%s (7 sent)" % (count_blocks(out),), flush=True)
    srv.close()
    print("\nwork folder: " + work)


if __name__ == "__main__":
    try:
        main()
    finally:
        for proc in STARTED:
            if proc.poll() is None:
                proc.kill()
                print("killed leftover dumpcap pid %d" % proc.pid)
