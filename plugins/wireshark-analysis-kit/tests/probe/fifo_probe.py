# FIFO-fed dumpcap probe (stdlib only). Usage: python3 -B fifo_probe.py <workdir>
import os, signal, struct, subprocess, sys, time, json
D = os.path.abspath(sys.argv[1]); who = f"uid={os.getuid()}"
def hdr(): return struct.pack("<IHHiIII", 0xa1b2c3d4, 2, 4, 0, 0, 65535, 1)
def rec(i, size=60):
    data = b"\x02\x00\x00\x00\x00\x01\x02\x00\x00\x00\x00\x02\x88\xb5" + (b"critic-%06d" % i).ljust(size, b".")
    t = time.time(); return struct.pack("<IIII", int(t), int((t % 1) * 1e6), len(data), len(data)) + data
def spawn(name, extra):
    fifo, out, log = f"{D}/{name}.fifo", f"{D}/{name}.pcapng", f"{D}/{name}.log"
    for p in (fifo, out, log):
        if os.path.exists(p): os.unlink(p)
    os.mkfifo(fifo, 0o600)
    lf = open(log, "wb")
    p = subprocess.Popen(["dumpcap", "-i", fifo] + extra + ["-q", "-w", out], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=lf, start_new_session=True)
    lf.close(); return p, fifo, out, log, time.monotonic()
def wait_file(p, log, limit):
    t = time.monotonic()
    while time.monotonic() - t < limit:
        b = open(log, "rb").read()
        if b"File: " in b: return round(time.monotonic() - t, 3)
        if p.poll() is not None: return f"exited rc={p.returncode}"
        time.sleep(0.002)
    return None
def stop(p, sig=signal.SIGINT):
    t = time.monotonic(); p.send_signal(sig)
    try: rc = p.wait(5)
    except subprocess.TimeoutExpired: p.kill(); rc = "killed after 5 s"
    return rc, round(time.monotonic() - t, 3)
def count(out):
    r = subprocess.run(["capinfos", "-c", "-M", out], capture_output=True, text=True)
    return r.returncode, (r.stdout.strip().splitlines() or ["?"])[-1].split(":")[-1].strip()
def tail(log): return open(log, "rb").read().decode("utf-8", "replace").replace("\r", "\\r").strip().splitlines()[2:]
R = {}
# A: readiness order
p, fifo, out, log, t0 = spawn("a", [])
R["A no writer: File: within 1.5 s"] = wait_file(p, log, 1.5)
w = os.open(fifo, os.O_WRONLY)
R["A writer open, no header: File: within 1.5 s"] = wait_file(p, log, 1.5)
os.write(w, hdr()); R["A after header: File: after (s)"] = wait_file(p, log, 5)
for i in range(5): os.write(w, rec(i))
R["A 5 records then SIGINT at once (rc, s)"] = stop(p); R["A captured of 5"] = count(out); R["A log"] = tail(log); os.close(w)
# B: idle stop
p, fifo, out, log, t0 = spawn("b", [])
w = os.open(fifo, os.O_WRONLY); os.write(w, hdr()); wait_file(p, log, 5)
for i in range(3): os.write(w, rec(i))
time.sleep(1.0); R["B idle 1 s then SIGINT (rc, s)"] = stop(p); R["B captured of 3"] = count(out); os.close(w)
# C: duration autostop with an idle pipe
p, fifo, out, log, t0 = spawn("c", ["-a", "duration:2"])
w = os.open(fifo, os.O_WRONLY); os.write(w, hdr()); ready = wait_file(p, log, 5); tr = time.monotonic()
try: rc = p.wait(10)
except subprocess.TimeoutExpired: rc = "still running"; p.kill(); p.wait()
R["C -a duration:2 idle pipe: exit after File: (s), rc"] = (round(time.monotonic() - tr, 3), rc); R["C log"] = tail(log); os.close(w)
# D: filesize autostop with a pipe
p, fifo, out, log, t0 = spawn("d", ["-a", "filesize:50"])
w = os.open(fifo, os.O_WRONLY); os.write(w, hdr()); wait_file(p, log, 5); sent = 0; err = None
try:
    for i in range(200):
        os.write(w, rec(i, 1000)); sent += 1; time.sleep(0.002)
except OSError as e: err = type(e).__name__
try: rc = p.wait(5)
except subprocess.TimeoutExpired: rc = "still running"; stop(p)
R["D -a filesize:50 pipe: rc, sent, writer error, file bytes"] = (rc, sent, err, os.path.getsize(out)); R["D captured"] = count(out); R["D log"] = tail(log)
try: os.close(w)
except OSError: pass
# E: EOF ends the capture
p, fifo, out, log, t0 = spawn("e", ["-a", "duration:30"])
w = os.open(fifo, os.O_WRONLY); os.write(w, hdr()); wait_file(p, log, 5)
for i in range(4): os.write(w, rec(i))
t = time.monotonic(); os.close(w)
try: rc = p.wait(5)
except subprocess.TimeoutExpired: rc = "still running"; stop(p)
R["E writer closed: rc, exit after close (s)"] = (rc, round(time.monotonic() - t, 3)); R["E captured of 4"] = count(out); R["E log"] = tail(log)
# F: capture filter on a pipe
p, fifo, out, log, t0 = spawn("f", ["-f", "udp port 1"])
w = os.open(fifo, os.O_WRONLY); os.write(w, hdr()); wait_file(p, log, 5)
for i in range(4): os.write(w, rec(i))
time.sleep(0.5); stop(p); R["F -f 'udp port 1' (no UDP fed): captured of 4"] = count(out); os.close(w)
print(who); [print(f"  {k}: {v}") for k, v in R.items()]
for n in "abcdef":
    for s in (".fifo",):
        try: os.unlink(f"{D}/{n}{s}")
        except FileNotFoundError: pass
