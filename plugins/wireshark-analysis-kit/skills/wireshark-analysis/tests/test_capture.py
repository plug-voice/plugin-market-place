"""キャプチャを取る操作（interfaces、start、stop、status）のテスト。

確かめることは、設計書（docs/design/design.md）の 9.4 の表（test_capture.py の3つのクラス）にある。
テストのやり方（取る口、パイプ、偽の dumpcap、差し替え、後片付け、飛ばすとき）は、設計書の 9.1 にある。
テストが頼るスクリプトの作り（main、subprocess.run、subprocess.Popen、list_interfaces、find_dumpcap、
capture_is_running、now、sys.platform、CAPTURE_TIME_LIMIT などの定数）も、設計書の 9.1 の表にある。
この作りがスクリプトにないときは、差し替える所で、テストを失敗にする（seam）。

動かし方（スキルのフォルダで）：
  python3 -B -m unittest discover -s tests -v

テストが取るのは、テストが自分で書いた通信だけである（REQ-920、設計書の 6章と 9.1）。取る口は、次の2つだけにする。
  1. 名前付きパイプ。Linux では、作業フォルダの外の、テストが別に作った一時フォルダに、os.mkfifo で作る FIFO。
     Windows では、ctypes の CreateNamedPipeW で作る、書き出し用で、バイトの形の \\\\.\\pipe\\…。
     書くのは、テストの中のスレッドである（PipeWriter）。パイプは、dumpcap -D -M の一覧に出ないので、
     start を同じプロセスの中で動かし（run_main）、list_interfaces を、パイプの場所を足した一覧を返すものに差し替える。
  2. ループバックの口（LoopbackCaptureTest）。いつも、テストが開いた UDP の番号に絞る取る条件を付ける。
外のネットワークの口と、any では、取らない。実装に誤りがあっても取らないように、同じプロセスの中で動かす start では、
差し替えた subprocess.Popen が、テストの作ったパイプ（と、テストが決めたループバックの口と取る条件）のほかでは、
本物の dumpcap を動かさない。取らないはずのテストは、取る呼び出しを、どれも断る（no_capture）。
書く側は、いつも、数を決めて、20 ミリ秒以上の間を空けて書く。本物の dumpcap の start には、30 秒以内の --duration を付ける
（--duration を書かないのは、CAPTURE_TIME_LIMIT を 2 に差し替えたときと、すぐに終わる偽の dumpcap のときだけ）。
テストが取り始めた dumpcap と偽の dumpcap は、後片付けで、必ず止める。止めるのは、テストが自分で動かしたプロセスだけである。
本物の dumpcap に止める指示を送るのは、記録を、差し替える前の本物の capture_is_running で確かめたときだけである。
取る権限は、変えない（setcap などは、動かさない）。何も入れない。

LoopbackCaptureTest は、Linux で取る権限がないときは、start が F21 を返すことを確かめてから飛ばす。
Windows で Npcap がないときは、start が F20 になることを確かめる（飛ばさない）。
パイプで取るテスト（TakeCaptureTest）と、失敗のテスト（CaptureFailureTest）は、飛ばさない。
"""
import contextlib
import datetime
import errno
import functools
import gc
import hashlib
import importlib.util
import io
import json
import os
import queue
import re
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import warnings
from unittest import mock

sys.dont_write_bytecode = True  # スクリプトを読み込んでも、__pycache__ を作らせない

TESTS = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(TESTS)  # スキルのフォルダ
SCRIPT = os.path.join(SKILL, "scripts", "wireshark_analysis.py")
CAPTURES = os.path.join(TESTS, "captures")
NORMAL = os.path.join(CAPTURES, "tcp_normal.pcap")
# スクリプトが tshark と dumpcap に渡す、存在しない設定のフォルダ（設計書の 3.7）
NO_CONFIG = os.path.join(SKILL, "no-wireshark-config")

# OS は、読み込んだときの値で決める。sys.platform を darwin に差し替えるテストがあるからである（設計書の 9.1）
IS_WINDOWS = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")  # Linux の stop だけが、os.kill で送る（設計書の 4.7、9.1）
DUMPCAP_NAME = "dumpcap.exe" if IS_WINDOWS else "dumpcap"
TSHARK_NAME = "tshark.exe" if IS_WINDOWS else "tshark"
# Npcap があるかは、%SystemRoot%\System32\Npcap のフォルダがあるかで見分ける（設計書の 9.1、実測の記録の M29）
NPCAP = IS_WINDOWS and os.path.isdir(os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "Npcap"))
WINDOWS_LOOPBACK = "\\Device\\NPF_Loopback"  # Windows のループバックの口（設計書の 9.1）

# キャプチャのフォルダと、記録とログの名前（設計書の 3.10 の CAPTURE_FOLDER、STATE_NAME、LOG_NAME）
CAPTURE_FOLDER, STATE_NAME, LOG_NAME = "wireshark-captures", ".capture.json", ".capture.log"
# TakeCaptureTest の作業フォルダの名前。空白と日本語のある場所でも合うことを確かめる（設計書の 9.1、REQ-012）
WORK_NAME = "作業 フォルダ 日本語"
GAP = 0.02  # 書く側が、パケットとパケットの間に空ける秒数（20 ミリ秒以上。設計書の 9.1）
# now() の差し替えに使う日時。時差の付いた、PC の時間帯の日時にする（設計書の 9.1）
FIXED = datetime.datetime(2026, 12, 13, 15, 30, 0).astimezone()
FIXED_NAME = "capture-20261213-153000.pcapng"
ALREADY = "キャプチャは、もう止まっています。"  # stop が、記録の結果を返すときの、初めの文（設計書の 4.7）
JAPANESE = re.compile("[ぁ-んァ-ヶ一-龠]")  # 日本語の文字（ひらがな、カタカナ、漢字）
# ログの「最後の数の行」（設計書の 4.7）と、Packets captured の行
LAST_LINE = re.compile(r"Packets received/dropped on interface '.*': (\d+)/(\d+) ")
CAPTURED_LINE = re.compile(r"Packets captured: (\d+)")

# 結果の項目の並び（設計書の 3.3、3.9、4.5〜4.8）
FAILURE_KEYS = ["ok", "message", "tshark", "tshark_message", "dumpcap_message", "file"]
INTERFACES_KEYS = ["ok", "message", "tshark", "dumpcap", "omitted", "interfaces"]
INTERFACE_KEYS = ["name", "description", "addresses", "loopback"]
START_KEYS = ["ok", "message", "tshark", "dumpcap", "file", "interface", "capture_filter", "started_at", "stop_at",
              "stop_after_seconds", "size_limit_mb"]
STOP_KEYS = ["ok", "message", "capturing", "file", "interface", "capture_filter", "started_at", "stop_at",
             "stopped_at", "reason", "packets", "dropped", "cut"]
# 記録（.capture.json）の項目（設計書の 3.10）
STATE_KEYS = ["pid", "identity", "file", "interface", "capture_filter", "started_at", "started", "duration",
              "stop_after_seconds", "size_limit_kb", "dumpcap", "args", "stop_sent", "result"]

# 失敗の形。設計書の 3.9 の表から、このテストで使う番号を写した。
# 番号：(終了コード, 結果に tshark があるか, 結果に dumpcap_message があるか)。
# dumpcap_message の None は、起き方で変わる（F22 と F27）ので、ここでは見ないという意味である。
# tshark_message は、どれにもない。file は、F24 にだけある
# F16（思わぬ誤り）は、stop のときだけ使う。stop は tshark を探さないので、結果に tshark はない（設計書の 3.6、3.9）
FAILURES = {
    "F1": (2, False, False), "F2": (2, False, False), "F4": (2, False, False), "F16": (1, False, False),
    "F17": (2, False, False),
    "F19": (2, True, False), "F20": (2, True, True), "F21": (2, True, True), "F22": (2, True, None),
    "F23": (2, True, True), "F24": (2, False, False), "F25": (2, False, False), "F26": (2, False, False),
    "F27": (1, True, None), "F28": (2, False, False), "F29": (2, True, False), "F30": (2, False, False),
}
# message にあるはずの目印の言葉（設計書の 9.4 の、test_capture_messages_explain_what_to_check の表）。
# F1 は「使い方」（9.4 の test_failures_explain_what_to_check の表）、F17 は上限の数（設計書の 3.8）。
# F1、F2、F24〜F26、F28、F30 は、結果の形が同じなので、この言葉で見分ける
WORDS = {
    "F1": ["使い方"], "F17": ["8000"],
    "F19": ["dumpcap"], "F20": ["Npcap"], "F21": ["権限"], "F22": ["interfaces"], "F23": ["--capture-filter"],
    "F24": ["stop"], "F25": ["stop"], "F26": ["止めるキャプチャ"], "F27": ["dumpcap"], "F28": [".capture.json"],
    "F29": ["作業フォルダ"], "F30": ["Windows", "Linux"],
}

# 差し替えた list_interfaces が返す口（設計書の 4.5 の形）
LO = {"name": "lo", "description": "Loopback", "addresses": ["127.0.0.1"], "loopback": True}
ETH0 = {"name": "eth0", "description": "", "addresses": ["192.0.2.2"], "loopback": False}
# 偽の dumpcap -D -M の出力。4.2 の形で、lo の行がある（実測の記録の M28）
LO_LIST = ("1. eth0\t\t\t0\t192.0.2.2\tnetwork\t\n"
           "2. any\t\t\t0\t\tnetwork\t\n"
           "3. lo\t\tLoopback\t0\t127.0.0.1\tloopback\t\n")
# dumpcap の文（実測の記録の M28 と M29）
NPCAP_TEXT = ("dumpcap: Unable to load Npcap (wpcap.dll); you will not be able to\r\ncapture packets.\r\n\r\n"
              "In order to capture packets Npcap or WinPcap must be installed. See\r\n\r\n"
              "        https://npcap.com/\r\n\r\n"
              "for a downloadable version of Npcap and for instructions on how to\r\ninstall it.\r\n")
NPCAP_CAPTURE_TEXT = ("Capturing on 'lo'\n"
                      "dumpcap: The capture session could not be initiated on capture device \"lo\".\n"
                      "(unable to load Npcap (wpcap.dll); can't open lo to capture)\n")
PERMISSION_TEXT = ("Capturing on 'Loopback: lo'\n"
                   "dumpcap: You do not have permission to capture on device \"lo\".\n"
                   "(socket: Operation not permitted)\n"
                   "Please check to make sure you have sufficient permissions.\n")
FILTER_TEXT = ("Capturing on 'Loopback: lo'\n"
               "dumpcap: Invalid capture filter \"udp prt 53\" for interface 'lo'.\n\n"
               "That string isn't a valid capture filter (can't parse filter expression: syntax error).\n"
               "See the User's Guide for a description of the capture filter syntax.\n")
# 一覧を取った後に、口が消えたときの文（設計書の 4.6 の表の F22 の3つ。3つ目は、Npcap の文を含まない）
GONE_TEXTS = ("Capturing on 'eth0'\ndumpcap: There is no device named \"eth0\".\n(No such device exists)\n",
              "dumpcap: There is no interface with that adapter index\n",
              "Capturing on 'eth0'\n"
              "dumpcap: The capture session could not be initiated on capture device \"eth0\".\n"
              "(Can't create raw socket: Address family not supported by protocol)\n"
              "Please check that you have the proper interface or pipe specified.\n")

# パイプに書く、pcap の見出し（リトルエンディアン、マイクロ秒、リンクの種類はイーサネット）
PCAP_HEADER = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)

# Windows の関数と定数（パイプ、プロセスのハンドル）。ctypes で呼ぶ（設計書の 9.1）
PIPE_ACCESS_OUTBOUND, PIPE_TYPE_BYTE, PIPE_WAIT, PIPE_REJECT_REMOTE_CLIENTS = 0x2, 0x0, 0x0, 0x8
GENERIC_READ, OPEN_EXISTING = 0x80000000, 3
ERROR_BROKEN_PIPE, ERROR_NO_DATA, ERROR_PIPE_CONNECTED = 109, 232, 535
SYNCHRONIZE, PROCESS_TERMINATE, PROCESS_QUERY_LIMITED_INFORMATION = 0x00100000, 0x0001, 0x1000
WAIT_TIMEOUT = 0x102
if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)

    def _api(name, restype, *argtypes):
        function = getattr(_KERNEL32, name)
        function.restype, function.argtypes = restype, list(argtypes)
        return function

    CreateNamedPipeW = _api("CreateNamedPipeW", wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID)
    ConnectNamedPipe = _api("ConnectNamedPipe", wintypes.BOOL, wintypes.HANDLE, wintypes.LPVOID)
    WriteFile = _api("WriteFile", wintypes.BOOL, wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD,
                     ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)
    CreateFileW = _api("CreateFileW", wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    CloseHandle = _api("CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    OpenProcess = _api("OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    WaitForSingleObject = _api("WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
    TerminateProcess = _api("TerminateProcess", wintypes.BOOL, wintypes.HANDLE, wintypes.UINT)
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

# 差し替える前の、本物の subprocess.Popen と subprocess.run と os.kill
REAL_POPEN, REAL_RUN, REAL_KILL = subprocess.Popen, subprocess.run, os.kill


@functools.lru_cache(maxsize=None)
def load(path):
    """Python のファイルを、場所を指して読み込む。同じファイルは、1回だけ読み込む。"""
    spec = importlib.util.spec_from_file_location(os.path.splitext(os.path.basename(path))[0], path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mc = load(os.path.join(CAPTURES, "make_captures.py"))  # パケットを作る部品
ORIGINAL = {}  # 差し替える前の、スクリプトの関数


def script():
    """スクリプトを読み込む（1回だけ）。初めて読み込んだときに、差し替える前の本物の関数を覚える。

    スクリプトは、テストの中で、初めて使うときに読み込む。どのテストも、setUp で、差し替える前に呼ぶ。
    """
    module = load(SCRIPT)
    if not ORIGINAL:
        ORIGINAL.update({name: getattr(module, name, None)
                         for name in ("capture_is_running", "list_interfaces", "find_dumpcap")})
    return module


def real_running(state):
    """差し替える前の、本物の capture_is_running を呼ぶ（設計書の 9.1）。スクリプトにないときは False。"""
    function = ORIGINAL.get("capture_is_running")
    return bool(function and function(state))


def read(text, err):
    """標準出力の文字を確かめて、(結果, その1行) を返す。

    どのときも、ASCII だけの1行の JSON で、8,000 文字以内で、余分な空白がないことを確かめる（REQ-015、REQ-605、設計書の 3.3）。
    """
    line = text[:-1]
    if not text.endswith("\n") or "\n" in line or not line.isascii() or len(line) > 8000:
        raise AssertionError("標準出力が、ASCII だけの1行（8,000 文字以内）ではありません（%d 文字）：%r\n標準エラー出力：%s"
                             % (len(line), text[:500], err))
    result = json.loads(line)
    if line != json.dumps(result, ensure_ascii=True, separators=(",", ":")):
        raise AssertionError("標準出力の JSON が、余分な空白のない形（設計書の 3.3）ではありません：%r" % line[:500])
    return result, line


def run(*args, cwd=None, timeout=120):
    """スクリプトを、別のプロセスで動かす。(終了コード, 結果, 標準エラー出力, 標準出力の1行) を返す。

    start も、すぐに返る。dumpcap には、スクリプトの標準出力と標準エラー出力を渡さないからである（設計書の 3.5）。
    timeout 秒たっても終わらなければ、プロセスを止めて、テストを失敗にする（名前付きパイプを開いて止まるときなど）。
    """
    return finish([sys.executable, SCRIPT] + list(args), cwd, timeout)


def finish(cmd, cwd, timeout):
    """cmd を別のプロセスで動かし、標準出力を read で確かめる。run と run_driven の共通の部分。"""
    try:
        done = REAL_RUN(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
                        timeout=timeout)
    except subprocess.TimeoutExpired:
        raise AssertionError("%s 秒たっても、スクリプトが返りません（止めました）：%r" % (timeout, cmd[1:])) from None
    err = done.stderr.decode("utf-8", "replace")
    # 標準出力は、ASCII の文字として読む。Windows の改行（\r\n）は、\n に直す
    result, line = read(done.stdout.decode("ascii", "replace").replace("\r\n", "\n"), err)
    return done.returncode, result, err, line


# 別のプロセスで、取らないはずの start を動かすための、小さな Python（run_driven）。
# 同じプロセスの中で動かすテストと同じ差し替え（設計書の 9.1）を、そのプロセスの中でする。list_interfaces は lo だけを返し、
# subprocess.Popen は、キャプチャを取る呼び出し（先頭が dumpcap で、-w があるもの）を、どれも、本物を動かさずに断る。
# 時間の上限をかけて動かせるので、名前付きパイプを開いて止まる誤りがあっても、テストは止まらない。
# 実装に誤りがあっても、本物の dumpcap が lo で取り始めることはない（REQ-920）
DRIVER = '''
import importlib.util
import os
import subprocess
import sys

sys.dont_write_bytecode = True
script, work, args = sys.argv[1], sys.argv[2], sys.argv[3:]
spec = importlib.util.spec_from_file_location("wireshark_analysis_driven", script)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
real_popen = subprocess.Popen


def refuse(cmd, *rest, **kwargs):
    listed = list(cmd) if isinstance(cmd, (list, tuple)) else []
    name = os.path.splitext(os.path.basename(str(listed[0])))[0].lower() if listed else ""
    if name == "dumpcap" and "-w" in listed:
        sys.stderr.write("TEST-DRIVER: a capturing dumpcap call was refused\\n")
        raise OSError("test: this test does not let dumpcap capture (design 9.1)")
    return real_popen(cmd, *rest, **kwargs)


subprocess.Popen = refuse
module.list_interfaces = lambda dumpcap: [{"name": "lo", "description": "Loopback", "addresses": ["127.0.0.1"],
                                          "loopback": True}]
os.chdir(work)
sys.exit(module.main(args))
'''
DRIVER_REFUSED = "TEST-DRIVER: a capturing dumpcap call was refused"


def run_driven(driver, *args, cwd, timeout=10):
    """取らないはずの start などを、別のプロセスで、差し替えをして動かす（DRIVER）。返すものは、run と同じ。"""
    return finish([sys.executable, "-B", driver, SCRIPT, cwd] + list(args), None, timeout)


def run_main(*args, cwd=None):
    """スクリプトを読み込んで、main を、このプロセスの中で動かす。返すものは、run と同じ。

    cwd を渡すと、そのフォルダに os.chdir で移って動かし、終わったら、必ず元のフォルダに戻る。
    ResourceWarning（プロセスがまだ動いている、という警告）も、標準エラー出力に出るようにして受け取る（設計書の 9.1）。
    """
    out, err = io.StringIO(), io.StringIO()
    back = os.getcwd()
    gc.collect()  # 前からあるごみの警告を、ここで受け取らないように、先に片付ける
    try:
        if cwd:
            os.chdir(cwd)
        with warnings.catch_warnings():
            warnings.simplefilter("always", ResourceWarning)
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = script().main(list(args))
                gc.collect()  # 捨てられた Popen の ResourceWarning を、ここで出させる
    finally:
        os.chdir(back)
    result, line = read(out.getvalue(), err.getvalue())
    return code, result, err.getvalue(), line


def success(got):
    """run か run_main が返したものが、成功（終了コード 0、ok が true）であることを確かめて、結果を返す。"""
    code, result = got[:2]
    if code != 0 or result.get("ok") is not True:
        raise AssertionError("成功するはずが、失敗しました（終了コード %d）：%r" % (code, result))
    return result


def failure(number, got):
    """run か run_main が返したものが、その番号の失敗（設計書の 3.9）であることを確かめて、結果を返す。

    確かめるのは、終了コード、ok が false、message に日本語の文字と目印の言葉（WORDS）があること、
    tshark と dumpcap_message と file があるかどうか、tshark_message がないこと、項目の並び（設計書の 3.3）である。
    """
    code, result = got[:2]
    wanted, has_tshark, has_dumpcap = FAILURES[number]
    problems = []
    if code != wanted:
        problems.append("終了コードが %d ではない" % wanted)
    message = result.get("message")
    if result.get("ok") is not False or not isinstance(message, str):
        problems.append("ok が false で、message がある形ではない")
    else:
        if not JAPANESE.search(message):
            problems.append("message に日本語の文字がない")
        problems += ["message に「%s」がない" % word for word in WORDS.get(number, []) if word not in message]
    if ("tshark" in result) != has_tshark:
        problems.append("tshark が%s" % ("ない" if has_tshark else "ある"))
    if "tshark_message" in result:
        problems.append("tshark_message がある")
    if has_dumpcap is not None and ("dumpcap_message" in result) != has_dumpcap:
        problems.append("dumpcap_message が%s" % ("ない" if has_dumpcap else "ある"))
    if ("file" in result) != (number == "F24"):
        problems.append("file が%s" % ("ない" if number == "F24" else "ある"))
    if list(result) != [key for key in FAILURE_KEYS if key in result]:
        problems.append("項目の並びが、設計書の 3.3 の順（%s）ではない" % "、".join(FAILURE_KEYS))
    if problems:
        raise AssertionError("%s の結果ではありません（%s。終了コード %d）：%r" % (number, "、".join(problems), code, result))
    return result


def stop_keys(result):
    """stop と status の結果の、項目の並び（設計書の 4.7）。dumpcap_message は、reason が other のときだけ入る。"""
    return STOP_KEYS + (["dumpcap_message"] if result.get("reason") == "other" else [])


def without(result, *names):
    """結果から、names の項目を除いたものを返す。"""
    return {key: value for key, value in result.items() if key not in names}


def values_after(option, args):
    """引数の並びの中で、option のすぐ後ろにある値を、全部返す。"""
    return [args[i + 1] for i, arg in enumerate(args[:-1]) if arg == option]


def is_dumpcap(cmd):
    """引数の並びの先頭が、dumpcap（Windows では dumpcap.exe）の場所かを返す。"""
    return (isinstance(cmd, list) and bool(cmd)
            and os.path.splitext(os.path.basename(str(cmd[0])))[0].lower() == "dumpcap")


def cwd_of(folder):
    """folder に os.chdir で移った後の os.getcwd() を返す（設計書の 3.10 の、キャプチャの場所の作り方）。"""
    back = os.getcwd()
    try:
        os.chdir(folder)
        return os.getcwd()
    finally:
        os.chdir(back)


def write_file(folder, name, data=b""):
    """folder に、name という名前で、中身が data のファイルを作る。その場所を返す。"""
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def read_text(path):
    """ファイルを、UTF-8 として読む。ないときは、空の文字列を返す。"""
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def has_last_line(text):
    """ログに、最後の数の行（設計書の 4.7）があるかを返す。行は、\\r と \\n で分ける。"""
    return any(LAST_LINE.match(line) for line in re.split(r"[\r\n]", text))


def listing(folder):
    """フォルダの中の名前を、並べて返す。フォルダがないときは、空の並び。"""
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def captures_in(folder):
    """フォルダの中の、キャプチャのファイル（capture- で始まる名前）を返す。"""
    return [name for name in listing(folder) if name.startswith("capture-")]


def snapshot(folder):
    """フォルダの中の、ファイルとフォルダの一覧を返す。ファイルには、中身のハッシュ値を付ける。"""
    found = {}
    for base, folders, files in os.walk(folder):
        for name in folders:
            found[os.path.join(base, name)] = "folder"
        for name in files:
            path = os.path.join(base, name)
            if stat.S_ISREG(os.lstat(path).st_mode):
                with open(path, "rb") as f:
                    found[path] = hashlib.sha256(f.read()).hexdigest()
            else:
                found[path] = "not a regular file"
    return found


def state_path(folder):
    return os.path.join(folder, CAPTURE_FOLDER, STATE_NAME)


def read_state(folder):
    """作業フォルダの記録（.capture.json）を読む。ないときと、ふつうのファイルでないとき（名前付きパイプなど）は None。

    名前付きパイプの記録を置くテストがあるので、開く前に os.lstat で、ふつうのファイルかを見る（開いて止まらないため）。
    """
    path = state_path(folder)
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return None
    except FileNotFoundError:
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_raw_state(folder, data):
    """作業フォルダの wireshark-captures/ に、中身が data（バイト）の記録を置く。"""
    os.makedirs(os.path.join(folder, CAPTURE_FOLDER), exist_ok=True)
    return write_file(os.path.join(folder, CAPTURE_FOLDER), STATE_NAME, data)


def write_state(folder, state, log=""):
    """作業フォルダの wireshark-captures/ に、記録（state）とログ（log）を置く。"""
    write_raw_state(folder, json.dumps(state).encode("ascii"))
    write_file(os.path.join(folder, CAPTURE_FOLDER), LOG_NAME, log.encode("utf-8"))


def make_state(file, pid, identity=0, stop_after=30, ago=0):
    """テストが置く記録（設計書の 3.10 の項目がそろったもの。result は null）を返す。

    ago を渡すと、取り始めた時刻（started_at と started）を、いまより ago 秒前にする。
    """
    at = datetime.datetime.now().astimezone().replace(microsecond=0) - datetime.timedelta(seconds=ago)
    return {"pid": pid, "identity": identity, "file": file, "interface": "lo", "capture_filter": None,
            "started_at": at.isoformat(timespec="seconds"), "started": at.timestamp(), "duration": stop_after,
            "stop_after_seconds": stop_after, "size_limit_kb": 100000, "dumpcap": shutil.which("dumpcap") or DUMPCAP_NAME,
            "args": ["-i", "lo", "-a", "duration:%d" % stop_after, "-a", "filesize:100000", "-q", "-w", file],
            "stop_sent": False, "result": None}


def closed_log(file, packets=2):
    """dumpcap が、ファイルを閉じた後のログ（最後の数の行がある。実測の記録の M28 の形）を返す。"""
    return ("Capturing on 'lo'\nFile: " + file + "\n\rPackets captured: %d\n" % packets
            + "Packets received/dropped on interface 'lo': %d/0 (pcap:0/dumpcap:0/flushed:0/ps_ifdrop:0) (100.0%%)\n"
            % packets)


def interfaces_returning(*interfaces, events=None):
    """list_interfaces を差し替える関数を返す。interfaces の写しを返す。呼ばれたことを events に書く。"""
    def fake(dumpcap):
        if events is not None:
            events.append("list_interfaces")
        return [dict(interface, addresses=list(interface["addresses"])) for interface in interfaces]
    return fake


def pipe_interface(path):
    """パイプの場所を、一覧に足す口にする（設計書の 9.1）。"""
    return {"name": path, "description": "", "addresses": [], "loopback": False}


def frame(n, size=0):
    """UDP のフレームを1つ返す。size を渡すと、フレームの大きさをそのバイト数にする。"""
    payload = (b"wsa-test-%04d" % n).ljust(max(size - 42, 13), b".")  # 42 は、イーサネット、IPv4、UDP のヘッダーの合計
    return mc.udp(0, "10.0.0.2", 50000, "10.0.0.1", 50001, payload)[1]


def packet_record(n, size=0):
    """パイプに書く、pcap の形のパケット1個（パケットの見出しと、フレーム）を返す。"""
    data = frame(n, size)
    now = time.time()
    return struct.pack("<IIII", int(now), int(now % 1 * 1000000), len(data), len(data)) + data


# pcapng のブロック（偽の dumpcap が書くキャプチャ。設計書の 4.7 の「パケットの数え方」）
def block(kind, body, big=False):
    order = ">" if big else "<"
    body += bytes(-len(body) % 4)
    length = 12 + len(body)
    return struct.pack(order + "II", kind, length) + body + struct.pack(order + "I", length)


def shb(big=False):  # 見出しのブロック。印 0x1A2B3C4D で、バイトの並びが分かる
    return block(0x0A0D0D0A, struct.pack((">" if big else "<") + "IHHq", 0x1A2B3C4D, 1, 0, -1), big)


def idb(big=False):  # 口のブロック（リンクの種類はイーサネット）
    return block(1, struct.pack((">" if big else "<") + "HHI", 1, 0, 65535), big)


def epb(data, big=False):  # 拡張パケットのブロック（種類 6）
    return block(6, struct.pack((">" if big else "<") + "IIIII", 0, 0, 0, len(data), len(data)) + data, big)


def spb(data, big=False):  # 単純なパケットのブロック（種類 3）
    return block(3, struct.pack((">" if big else "<") + "I", len(data)) + data, big)


def opb(data, big=False):  # 古いパケットのブロック（種類 2）
    return block(2, struct.pack((">" if big else "<") + "HHIIII", 0, 0, 0, 0, len(data), len(data)) + data, big)


def isb(big=False):  # 口ごとの数のブロック（パケットではない）
    return block(5, struct.pack((">" if big else "<") + "III", 0, 0, 0), big)


EMPTY_PCAPNG = shb() + idb()  # パケットのないキャプチャ


def child_running(call):
    """覚えた呼び出しのプロセス（テストのプロセスの子）が、まだ動いているかを返す（設計書の 9.1 の見方）。

    Linux では os.waitpid(pid, os.WNOHANG) で見る。終わっていたら、そのまま片付ける。
    Windows では、覚えたときに開いたハンドルの WaitForSingleObject(ハンドル, 0) で見る。
    """
    if call.pid is None:
        return False
    if IS_WINDOWS:
        return bool(call.handle) and WaitForSingleObject(call.handle, 0) == WAIT_TIMEOUT
    if call.reaped:
        return False
    try:
        pid, status = os.waitpid(call.pid, os.WNOHANG)
    except ChildProcessError:  # もう片付けられている（スクリプトの Popen.wait などで）
        pid = call.pid
    if pid == 0:
        return True
    call.reaped = True
    return False


def stop_child(call):
    """偽の dumpcap（テストが自分で動かした子のプロセス）を止めて、片付ける（設計書の 9.1）。

    Linux では SIGKILL を送って os.waitpid で片付け、Windows では TerminateProcess を呼ぶ。
    偽物には、6章の確かめ（名前が dumpcap であること）をしない。本物の dumpcap には、使わない（reap_child）。
    """
    if call.pid is None:
        return
    if IS_WINDOWS:
        if call.handle:
            if WaitForSingleObject(call.handle, 0) == WAIT_TIMEOUT:
                TerminateProcess(call.handle, 1)
                WaitForSingleObject(call.handle, 5000)
            CloseHandle(call.handle)
            call.handle = None
        return
    if child_running(call):
        with contextlib.suppress(ProcessLookupError):
            os.kill(call.pid, signal.SIGKILL)
    deadline = time.monotonic() + 5
    while child_running(call) and time.monotonic() < deadline:
        time.sleep(0.02)


def reap_child(call, limit=5):
    """本物の dumpcap（このプロセスの子）が終わるのを、最長で limit 秒待って、片付ける。終わったら True を返す。

    何も送らない。止める指示は、記録を、本物の capture_is_running で確かめてから送る（stop_by_state。設計書の 9.1）。
    同じプロセスの中で動かした本物の dumpcap は、テストが作ったパイプから取るものだけである（PopenSpy）。
    パイプは、この前の後片付けで閉じるので、確かめが合わなかった dumpcap も、すぐに終わる（実測の記録の M28、M29）。
    Linux では os.waitpid で片付ける（終わった dumpcap は、Z の状態で残っているため）。Windows では、ハンドルを閉じる。
    """
    if call.pid is None:
        return True
    deadline = time.monotonic() + limit
    try:
        while child_running(call):
            if time.monotonic() > deadline:
                return False
            time.sleep(0.02)
        return True
    finally:
        if IS_WINDOWS and call.handle:
            CloseHandle(call.handle)
            call.handle = None


def stop_by_state(state):
    """記録（作業フォルダの .capture.json）の dumpcap を止める。run で取り始めたものも、同じプロセスの中のものも。

    止める前に、記録の pid のプロセスが、そのテストの dumpcap であることを、本物の capture_is_running で確かめる。
    True を返さないプロセスには、何も送らない（設計書の 9.1）。
    """
    if not real_running(state):
        return
    if IS_WINDOWS:
        handle = OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION, False, state["pid"])
        if not handle:
            return
        try:
            if real_running(state):  # ハンドルを開いている間は、番号が使い回されない
                TerminateProcess(handle, 1)
                WaitForSingleObject(handle, 5000)
        finally:
            CloseHandle(handle)
        return
    with contextlib.suppress(ProcessLookupError):
        os.kill(state["pid"], signal.SIGINT)
    deadline = time.monotonic() + 5
    while real_running(state) and time.monotonic() < deadline:
        time.sleep(0.05)
    if real_running(state):
        with contextlib.suppress(ProcessLookupError):
            os.kill(state["pid"], signal.SIGKILL)


def remove_tree(path):
    """一時フォルダを、中身ごと消す。Windows で、止めたばかりのプロセスがファイルを開いているときは、少し待って試し直す。"""
    deadline = time.monotonic() + 10
    while True:
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)


class Call:
    """差し替えた subprocess.Popen が覚えた、キャプチャを取る呼び出し1回（設計書の 9.1）。"""

    def __init__(self, args, kwargs):
        self.args = args          # 引数の並び（先頭は dumpcap の場所）
        self.kwargs = kwargs      # ほかの引数（stdin、stderr、creationflags など）
        self.pid = None           # 本物の subprocess.Popen が返したものの pid
        self.handle = None        # Windows で、覚えたときに開いたプロセスのハンドル
        self.reaped = False       # Linux で、os.waitpid で片付けたか
        self.error = None         # 起きた OSError
        self.stderr_stat = None   # stderr に渡されたファイルの os.fstat


def refuse_capture(call):
    """取らないはずのテストで、キャプチャを取る呼び出しを断る（PopenSpy の error に渡す）。"""
    return OSError("テスト：このテストでは、dumpcap に取らせません（設計書の 9.1。取らないはずの呼び出し）：%r" % call.args[1:])


class PopenSpy:
    """subprocess.Popen を差し替える（設計書の 9.1）。

    引数の並びの先頭が dumpcap の場所で、しかも -w があるもの（キャプチャを取る呼び出し）だけを覚える。
    ほかの呼び出し（tshark --version、dumpcap -D -M、Windows で止めるための Python）は、本物の subprocess.Popen に渡し、
    覚えない（passed に、引数の並びだけを書く）。
    形は2つある。fake を渡さないときは、覚えるだけで、本物の dumpcap を動かす。
    fake（偽の dumpcap のファイル）を渡すと、先頭を [sys.executable, fake] に置き換えて動かす。
    どちらも、本物を呼ぶ前に覚える。error を渡すと、覚えた後に error(call) を呼び、誤りが返れば、それを起こす。
    覚えるのは、プロセスの番号だけである。Popen のものは持たない（ResourceWarning が出る時を変えないため）。

    安全のため（REQ-920、設計書の 9.1）、覚えるだけの形で本物の dumpcap に渡すのは、allow(call) が真の呼び出しだけである。
    既定の allow は、-i が1つだけで、その値がテストの作ったパイプ（CaptureBase.pipe）であるときだけ真になる。
    ほかの呼び出し（実装の誤りで、any や外のネットワークの口や、絞る条件のないループバックで取ろうとしたとき）は、
    覚えた後に、本物を動かさずに OSError を起こす。取らないはずのテストは、error に refuse_capture を渡す（no_capture）。
    """

    def __init__(self, test, fake=None, error=None, events=None, allow=None):
        self.fake, self.error = fake, error
        self.allow = allow or (lambda call: len(values_after("-i", call.args)) == 1
                               and values_after("-i", call.args)[0] in test.pipe_paths)
        self.events = events if events is not None else []
        self.calls, self.passed = [], []
        self._patch = mock.patch.object(subprocess, "Popen", self)
        test.spies.append(self)  # 後片付けで、覚えたプロセスを止める

    def __enter__(self):
        self._patch.start()
        return self

    def __exit__(self, *exc):
        self._patch.stop()

    def started(self):
        """動いた（pid のある）呼び出しの、最後のものを返す。"""
        calls = [call for call in self.calls if call.pid is not None]
        if not calls:
            raise AssertionError("キャプチャを取る dumpcap が、動かされていません：%r" % [c.args for c in self.calls])
        return calls[-1]

    def __call__(self, args, *rest, **kwargs):
        cmd = list(args) if isinstance(args, (list, tuple)) else None
        if not (is_dumpcap(cmd) and "-w" in cmd):
            self.passed.append(args)
            return REAL_POPEN(args, *rest, **kwargs)
        call = Call(cmd, dict(kwargs))
        err = kwargs.get("stderr")
        number = err if isinstance(err, int) else (err.fileno() if hasattr(err, "fileno") else None)
        if isinstance(number, int) and number >= 0:
            call.stderr_stat = os.fstat(number)
        self.calls.append(call)
        self.events.append("Popen")
        if self.error is not None:
            error = self.error(call)
            if error is not None:
                call.error = error
                raise error
        if not self.fake and not self.allow(call):
            call.error = OSError("テスト：テストが作ったパイプ（または、テストが決めた口と取る条件）のほかでは、"
                                 "本物の dumpcap に取らせません（REQ-920、設計書の 9.1）：%r" % cmd[1:])
            raise call.error
        if self.fake:
            cmd = [sys.executable, self.fake] + cmd[1:]
        try:
            process = REAL_POPEN(cmd, *rest, **kwargs)
        except OSError as error:
            call.error = error
            raise
        call.pid = process.pid
        if IS_WINDOWS:
            call.handle = OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE, False, process.pid) or None
        return process


class RunSpy:
    """subprocess.run を差し替える。呼び出しを、全部覚える（(引数の並び, ほかの引数) の並び）。

    listing を渡すと、引数の並びが [dumpcap の場所, "-D", "-M"] のときだけ、決まった出力（listing、stderr）と
    終了コード（returncode）を返す（設計書の 9.1）。ほかの呼び出し（tshark）は、本物の subprocess.run に渡す。
    hook を渡すと、覚えた後、本物を呼ぶ前に、hook(引数の並び, ほかの引数) を呼ぶ（呼ばれた瞬間の記録を読むため）。
    """

    def __init__(self, listing=None, returncode=0, stderr="", events=None, hook=None):
        self.listing, self.returncode, self.stderr = listing, returncode, stderr
        self.events = events if events is not None else []
        self.hook = hook
        self.calls = []
        self._patch = mock.patch.object(subprocess, "run", self)

    def __enter__(self):
        self._patch.start()
        return self

    def __exit__(self, *exc):
        self._patch.stop()

    def dumpcap_calls(self):
        return [(cmd, options) for cmd, options in self.calls if is_dumpcap(cmd)]

    def __call__(self, cmd, *rest, **options):
        self.calls.append((list(cmd) if isinstance(cmd, (list, tuple)) else cmd, options))
        if self.hook is not None:
            self.hook(self.calls[-1][0], options)
        if self.listing is not None and is_dumpcap(list(cmd)) and list(cmd)[1:] == ["-D", "-M"]:
            self.events.append("-D -M")
            return subprocess.CompletedProcess(cmd, self.returncode, self.listing, self.stderr)
        return REAL_RUN(cmd, *rest, **options)


class KillSpy:
    """Linux で、スクリプトの os.kill を包む（設計書の 9.1 の os.kill の差し替え。CaptureBase.kill_seam で差し替える）。

    渡された番号とシグナルを、calls に覚える。最初の SIGINT の呼び出しの中で、記録（folder の .capture.json）を読み、
    その stop_sent を stop_sent_at_signal に入れる（記録を書くのが、最初の指示を送るより前かを見る。設計書の 4.7 の 3 の 2）。
    on_sigint を渡すと、最初の SIGINT のときに呼ぶ（ログに最後の数の行を書いて、dumpcap が止まったことにするため）。
    real が真なら、本物の os.kill を呼ぶ。偽なら、何も送らない（眠るだけのプロセスを、止めずに残す）。
    記録の pid（pid）のほかの番号が渡されたら、本物を呼ばずに strangers に覚える。テストは、strangers が空なことを確かめる。
    """

    def __init__(self, folder, pid, real=False, on_sigint=None):
        self.folder, self.pid, self.real, self.on_sigint = folder, pid, real, on_sigint
        self.calls, self.strangers, self.stop_sent_at_signal = [], [], []

    def __call__(self, pid, sig):
        self.calls.append((pid, sig))
        if pid != self.pid:
            self.strangers.append((pid, sig))
            return None
        if sig == signal.SIGINT and not self.stop_sent_at_signal:
            state = read_state(self.folder)
            self.stop_sent_at_signal.append(state.get("stop_sent") if isinstance(state, dict) else None)
            if self.on_sigint is not None:
                self.on_sigint()
        return REAL_KILL(pid, sig) if self.real else None


class PipeWriter:
    """テストが作るパイプと、それに書くスレッド（設計書の 9.1）。

    Linux では、folder（作業フォルダの外）に、os.mkfifo で FIFO を作る。
    Windows では、ctypes の CreateNamedPipeW で、書き出し用で、バイトの形の名前付きパイプを作る。
    スレッドは、パイプを開き（dumpcap が開くまで待つ）、header が真なら、すぐに pcap の見出しを書く。
    dumpcap は、見出しが届くまで File: の行を書かないので、start は、それまで待っている。
    パケットは、write で頼んだ数だけ、GAP 秒以上の間を空けて書く。
    dumpcap が止まってパイプが閉じると、BrokenPipeError を受け止めて、書くのをやめる。
    Windows では、ログに最後の数の行が出たら、パイプを閉じる（書く側が開いている間は、dumpcap が終わらないため）。
    後片付けでも、必ず閉じる。待つところには、どれも、時間の上限がある。
    """
    count = 0
    OPEN_LIMIT = 60  # dumpcap がパイプを開くのを待つ、最長の秒数

    def __init__(self, test, folder, header=True):
        PipeWriter.count += 1
        self.header = header
        self.log = None             # start の後に、ログの場所を入れる（Windows で、最後の数の行を見るため）
        self.written = 0            # 書けたパケットの数
        self.broken = False         # BrokenPipeError を受けたか
        self.last_write = 0.0       # 最後に書いた時刻（time.monotonic）
        self.error = None
        self.opened, self.closing, self.closed = threading.Event(), threading.Event(), threading.Event()
        self.commands = queue.Queue()
        self.fd = self.handle = None
        if IS_WINDOWS:
            self.path = "\\\\.\\pipe\\wsa-test-%d-%d" % (os.getpid(), PipeWriter.count)
            self.handle = CreateNamedPipeW(self.path, PIPE_ACCESS_OUTBOUND,
                                           PIPE_TYPE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS, 1, 65536, 0, 0, None)
            if self.handle in (None, 0, INVALID_HANDLE_VALUE):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            os.makedirs(folder, exist_ok=True)
            self.path = os.path.join(folder, "capture-%d.fifo" % PipeWriter.count)
            os.mkfifo(self.path)
        self.thread = threading.Thread(target=self._run, name="pipe-writer-%d" % PipeWriter.count, daemon=True)
        self.thread.start()
        test.addCleanup(self.close)

    def write(self, n, size=0):
        """パケットを n 個、GAP 秒以上の間を空けて書く。書けた数を返す（パイプが閉じたら、そこでやめる）。"""
        records = [packet_record(i, size) for i in range(n)]
        if self.closed.is_set():
            return 0
        before, done = self.written, threading.Event()
        self.commands.put((records, done))
        deadline = time.monotonic() + 60 + n * GAP
        while not done.wait(0.05):
            if self.closed.is_set() or time.monotonic() > deadline:
                break
        return self.written - before

    def settle(self, seconds=0.05):
        """最後に書いてから、seconds 秒（20 ミリ秒以上）たつまで待つ（設計書の 9.1）。"""
        wait = self.last_write + max(seconds, GAP) - time.monotonic()
        if wait > 0:
            time.sleep(wait)

    def close(self):
        """書く側を閉じる。何回呼んでもよい。"""
        self.closing.set()
        if IS_WINDOWS and not self.opened.is_set():
            # ConnectNamedPipe で待っているスレッドを、テストが自分でつないで起こす
            handle = CreateFileW(self.path, GENERIC_READ, 0, None, OPEN_EXISTING, 0, None)
            if handle not in (None, 0, INVALID_HANDLE_VALUE):
                CloseHandle(handle)
        self.thread.join(timeout=10)

    def _stopped_by_log(self):
        # Windows では、ログに最後の数の行が出たら、書く側を閉じる（設計書の 9.1）
        return IS_WINDOWS and bool(self.log) and has_last_line(read_text(self.log))

    def _open(self):
        if IS_WINDOWS:
            if not ConnectNamedPipe(self.handle, None) and ctypes.get_last_error() != ERROR_PIPE_CONNECTED:
                return False
            return not self.closing.is_set()
        deadline = time.monotonic() + self.OPEN_LIMIT
        while not self.closing.is_set() and time.monotonic() < deadline:
            try:
                # 読む側（dumpcap）がいないと、ENXIO になる。いれば、開ける
                self.fd = os.open(self.path, os.O_WRONLY | os.O_NONBLOCK)
            except OSError as error:
                if error.errno != errno.ENXIO:
                    raise
                time.sleep(0.01)
                continue
            os.set_blocking(self.fd, True)
            return True
        return False

    def _send(self, data):
        try:
            if IS_WINDOWS:
                done, offset = wintypes.DWORD(0), 0
                while offset < len(data):
                    if not WriteFile(self.handle, data[offset:], len(data) - offset, ctypes.byref(done), None):
                        code = ctypes.get_last_error()
                        if code in (ERROR_NO_DATA, ERROR_BROKEN_PIPE):
                            raise BrokenPipeError(code, "パイプが閉じました")
                        raise ctypes.WinError(code)
                    offset += done.value
            else:
                view = memoryview(data)
                while view:
                    view = view[os.write(self.fd, view):]
        except BrokenPipeError:  # dumpcap が止まって、パイプが閉じた
            self.broken = True
            return False
        self.last_write = time.monotonic()
        return True

    def _run(self):
        try:
            if not self._open():
                return
            self.opened.set()
            if self.header:
                self._send(PCAP_HEADER)
            while not (self.closing.is_set() or self.broken or self._stopped_by_log()):
                try:
                    records, done = self.commands.get(timeout=0.05)
                except queue.Empty:
                    continue
                for record in records:
                    if self.closing.is_set() or self.broken or self._stopped_by_log():
                        break
                    wait = self.last_write + GAP - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                    if self._send(record):
                        self.written += 1
                done.set()
        except Exception as error:  # スレッドの誤りは、標準エラー出力に書かずに、覚えておく
            self.error = error
        finally:
            if IS_WINDOWS:
                if self.handle:
                    CloseHandle(self.handle)
                    self.handle = None
            elif self.fd is not None:
                os.close(self.fd)
                self.fd = None
            self.closed.set()
            while True:  # 残った頼みを、終わらせる
                try:
                    self.commands.get_nowait()[1].set()
                except queue.Empty:
                    break


# 偽の dumpcap の本体（設計書の 9.1 の「偽の dumpcap の決まり」）。先頭に、決まりを書いた定数を足して、ファイルにする。
# 取り始めに成功する偽物は、まず File: <-w の値> と改行を、標準エラー出力（スクリプトが渡したログ）に書き、
# その後で、キャプチャのファイルを書く。取り始めに失敗する偽物は、-w のファイルを開かずに、決まった文を書いて終わる
FAKE_DUMPCAP = '''
import os
import signal
import sys
import time

args = sys.argv[1:]
target = args[args.index("-w") + 1] if "-w" in args else ""
if IGNORE_STOP:  # 止める指示を無視する（Linux では SIGINT、Windows では SIGBREAK）
    signal.signal(signal.SIGBREAK if os.name == "nt" else signal.SIGINT, signal.SIG_IGN)
if STARTS:
    os.write(2, ("File: " + target + "\\n").encode("utf-8"))
    if WRITES_CAPTURE:  # 偽なら、File: の行だけを書いて、キャプチャのファイルは開かない
        with open(target, "wb") as f:
            f.write(CAPTURE)
if MESSAGE:
    os.write(2, MESSAGE.encode("utf-8"))
deadline = time.monotonic() + 60  # 動き続ける偽物も、60 秒で終わる
while KEEP_RUNNING and time.monotonic() < deadline:
    time.sleep(0.05)
sys.exit(CODE)
'''


class CaptureBase(unittest.TestCase):
    """3つのクラスの共通の部品。テストのメソッドは持たない。

    作業フォルダは、テストが作った一時フォルダの中に作る。後片付けで、テストが動かしたプロセスを止めてから、
    一時フォルダごと消す。消すのはテストで、スクリプトではない（REQ-916）。
    """
    WORK = "work"  # 作業フォルダの名前

    def setUp(self):
        script()  # 差し替える前の本物を覚える
        self.spies, self.folders = [], []
        self.pipe_paths = set()  # テストが作ったパイプの場所（本物の dumpcap に取らせてよい口。PopenSpy）
        self.tmp = tempfile.mkdtemp(prefix="wsa-capture-")
        self.addCleanup(remove_tree, self.tmp)  # いちばん最後に動く
        self.addCleanup(self.stop_processes)
        self.work = self.folder(self.WORK)

    def folder(self, name):
        """一時フォルダの中に、作業フォルダに使うフォルダを作る。"""
        path = os.path.join(self.tmp, name)
        os.makedirs(path)
        self.folders.append(path)
        return path

    def seam(self, name, value):
        """スクリプトの作り（設計書の 9.1 の表）を差し替える。スクリプトにないときは、テストを失敗にする。"""
        module = script()
        if not hasattr(module, name):
            self.fail("スクリプトに %s がありません（設計書の 9.1 の作りが、まだありません）" % name)
        return mock.patch.object(module, name, value)

    def original(self, name):
        """差し替える前の、スクリプトの関数を返す。ないときは、テストを失敗にする。"""
        if ORIGINAL.get(name) is None:
            self.fail("スクリプトに %s がありません（設計書の 9.1 の作りが、まだありません）" % name)
        return ORIGINAL[name]

    def constant(self, name):
        """スクリプトの定数（設計書の 9.1 の表。STATE_BYTES、LOG_BYTES など）を、差し替えずに読む。ないときは、テストを失敗にする。"""
        module = script()
        if not hasattr(module, name):
            self.fail("スクリプトに %s がありません（設計書の 9.1 の作りが、まだありません）" % name)
        return getattr(module, name)

    def kill_seam(self, spy):
        """Linux の stop が送る os.kill を、spy（KillSpy）に差し替える（設計書の 9.1）。

        スクリプトは、呼ぶたびに、読み込んだ os の kill を引く。os は、テストとスクリプトで同じものなので、
        差し替えは、テストのプロセスの全体に効く。with を出たら、必ず元に戻る（mock.patch）。
        """
        if getattr(script(), "os", None) is not os:
            self.fail("スクリプトが、os を読み込んでいません（設計書の 9.1 の os.kill の差し替え）")
        return mock.patch.object(os, "kill", spy)

    def symlink(self, target, path):
        """シンボリックリンクを作る。作れたら True、作れない PC（権限のない Windows など）では False を返す。"""
        try:
            os.symlink(target, path)
        except (OSError, NotImplementedError):
            return False
        return True

    def stopped_record(self, folder, pid, capture=None, log=""):
        """作業フォルダ folder の wireshark-captures/ に、止まった記録（result は null、stop_sent は false）とログを置く。

        記録の file は、capture（渡さないときは、wireshark-captures/ の FIXED_NAME）である。記録の dumpcap は、
        動いていないとされるプロセス（眠るだけのプロセスなど。dumpcap でないので、本物の capture_is_running は False）にする。
        記録の場所を返す。
        """
        os.makedirs(os.path.join(folder, CAPTURE_FOLDER), exist_ok=True)
        write_state(folder, make_state(capture or os.path.join(folder, CAPTURE_FOLDER, FIXED_NAME), pid), log=log)
        return state_path(folder)

    def driver(self):
        """DRIVER（別のプロセスで、差し替えをして動かす小さな Python）のファイルを、作業フォルダの外に作る。その場所を返す。"""
        path = os.path.join(self.tmp, "driver.py")
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write('"""テストが作った、差し替えをしてスクリプトを動かす Python（設計書の 9.1）。"""\n' + DRIVER)
        return path

    def pipe(self, header=True):
        """パイプと、書く側を作る。パイプは、作業フォルダの外に作る（設計書の 9.1）。"""
        writer = PipeWriter(self, os.path.join(self.tmp, "pipes"), header)
        self.pipe_paths.add(writer.path)
        return writer

    def no_capture(self, events=None):
        """取らないはずのテストで使う、subprocess.Popen の差し替え（設計書の 9.1）。

        キャプチャを取る呼び出しを覚えて、本物も偽物も動かさずに OSError を起こす。
        実装に誤りがあっても、本物の dumpcap が、any や lo などで取り始めることはない（REQ-920）。
        """
        return PopenSpy(self, error=refuse_capture, events=events)

    def assert_left_running(self, process, message):
        """dumpcap でないプロセスに、止める指示が届かなかったことを確かめる。

        すぐに poll すると、送られた直後で、まだ終わっていないことがある。だから、0.5 秒待っても終わらないことを見る。
        """
        with self.assertRaises(subprocess.TimeoutExpired, msg=message):
            process.wait(timeout=0.5)

    def fake_dumpcap(self, message="", code=0, starts=True, capture=EMPTY_PCAPNG, ignore_stop=False,
                     keep_running=False, writes_capture=True):
        """偽の dumpcap（Python の小さなプログラム）のファイルを、作業フォルダの外に作る。その場所を返す。"""
        folder = os.path.join(self.tmp, "fakes")
        os.makedirs(folder, exist_ok=True)
        head = ("MESSAGE = %r\nCODE = %d\nSTARTS = %r\nCAPTURE = bytes.fromhex(%r)\nIGNORE_STOP = %r\nKEEP_RUNNING = %r\n"
                "WRITES_CAPTURE = %r\n"
                % (message, code, starts, capture.hex(), ignore_stop, keep_running, writes_capture))
        path = os.path.join(folder, "fake_dumpcap_%d.py" % len(os.listdir(folder)))
        with open(path, "w", encoding="utf-8") as f:
            f.write('"""偽の dumpcap（テストが作った。設計書の 9.1）。"""\n' + head + FAKE_DUMPCAP)
        return path

    def sleeper(self):
        """dumpcap でないプロセス（time.sleep を続ける Python）を動かす。後片付けで、テストが止める。"""
        options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
                   if IS_WINDOWS else {"start_new_session": True})
        process = REAL_POPEN([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)

        def stop():
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)

        self.addCleanup(stop)
        return process

    def start_pipe(self, writer, *args, cwd=None, events=None, extra=()):
        """パイプから取り始める。(run_main が返したもの, PopenSpy) を返す。

        start を同じプロセスの中で動かし、list_interfaces を、パイプの場所を足した一覧を返すものに差し替える（設計書の 9.1）。
        subprocess.Popen は、覚えるだけの形で差し替える。extra は、ほかに差し替えるもの（mock.patch の並び）。
        """
        cwd = cwd or self.work
        events = [] if events is None else events
        spy = PopenSpy(self, events=events)
        listing_function = interfaces_returning(LO, pipe_interface(writer.path), events=events)
        with contextlib.ExitStack() as stack:
            stack.enter_context(self.seam("list_interfaces", listing_function))
            for patch in extra:
                stack.enter_context(patch)
            stack.enter_context(spy)
            got = run_main("start", "--interface", writer.path, *args, cwd=cwd)
        writer.log = os.path.join(cwd, CAPTURE_FOLDER, LOG_NAME)
        return got, spy

    def start_fake(self, fake, *args, cwd=None, interfaces=(LO,), events=None):
        """偽の dumpcap で取り始める。(run_main が返したもの, PopenSpy) を返す（設計書の 9.1）。"""
        spy = PopenSpy(self, fake=fake, events=events)
        with self.seam("list_interfaces", interfaces_returning(*interfaces, events=events)), spy:
            got = run_main("start", *args, cwd=cwd or self.work)
        return got, spy

    def started_once(self, spy):
        """偽の dumpcap を動かした呼び出し（番号のある、覚えた呼び出し。設計書の 9.1）が1つだけで、
        覚えた呼び出しの最後のものであることを確かめて、その呼び出しを返す（設計書の 9.4）。

        覚えた呼び出しは、Linux では1回、Windows では1回か2回である。OS が CREATE_BREAKAWAY_FROM_JOB を断ると
        （CI の Windows のマシン。PermissionError、winerror 5）、断られた1回目と、このフラグを外して動いた2回目の
        2回になる（設計書の 3.7。PopenSpy は、断られた呼び出しも覚える）。
        """
        listed = [(call.args, call.pid, call.error) for call in spy.calls]
        started = [call for call in spy.calls if call.pid is not None]
        self.assertEqual(len(started), 1, listed)
        self.assertIs(started[0], spy.calls[-1], listed)
        self.assertIn(len(spy.calls), (1, 2) if IS_WINDOWS else (1,), listed)
        if len(spy.calls) == 2:  # Windows だけ：断られた1回目と、もう1回（設計書の 3.7）
            first, second = spy.calls
            breakaway = subprocess.CREATE_BREAKAWAY_FROM_JOB
            self.assertIsInstance(first.error, OSError, listed)
            self.assertTrue(first.kwargs.get("creationflags", 0) & breakaway, listed)
            self.assertIsNone(second.error, listed)
            self.assertFalse(second.kwargs.get("creationflags", 0) & breakaway, listed)
        return started[0]

    def wait_child_exit(self, call, limit=10):
        """覚えたプロセスが終わるまで、最長で limit 秒待つ。"""
        deadline = time.monotonic() + limit
        while child_running(call):
            if time.monotonic() > deadline:
                self.fail("%d 秒たっても、プロセス %d が終わりません" % (limit, call.pid))
            time.sleep(0.02)

    def wait_stopped(self, cwd=None, limit=10):
        """status を 0.5 秒ごとに、最長で limit 秒動かす。止まったら、その結果を返す。"""
        deadline = time.monotonic() + limit
        while True:
            result = success(run_main("status", cwd=cwd or self.work))
            self.assertEqual(list(result), stop_keys(result))
            if not result["capturing"]:
                return result
            if time.monotonic() > deadline:
                self.fail("%d 秒たっても、キャプチャが止まりません：%r" % (limit, result))
            time.sleep(0.5)

    def assert_same_result(self, again, first):
        """stop が、記録の結果を返したこと（設計書の 4.7）を確かめる。

        again の message は「キャプチャは、もう止まっています。」で始まり、その後ろは first の message と同じ。
        ほかの項目は、名前も並びも値も同じである。
        """
        self.assertTrue(again["message"].startswith(ALREADY), again["message"])
        self.assertEqual(again["message"][len(ALREADY):], first["message"])
        self.assertEqual(list(again), list(first))
        self.assertEqual(without(again, "message"), without(first, "message"))

    def stop_processes(self):
        """後片付け：テストが動かしたプロセスを止める（設計書の 9.1）。パイプの書く側は、この前に閉じている。

        1. 作業フォルダの記録の dumpcap（run で取り始めたものも、同じプロセスの中のものも）。
           本物の capture_is_running が True を返すときだけ止める。True を返さないプロセスには、何も送らない。
        2. 差し替えた subprocess.Popen が偽物に置き換えたプロセス（このプロセスの子）。確かめずに止めて、片付ける。
        3. 差し替えた subprocess.Popen が覚えた、本物の dumpcap（このプロセスの子）。何も送らずに、終わるのを待って片付ける。
           最長で 5 秒待っても終わらなければ、誤りにする（止める指示は、1 の確かめが合ったときだけ送る）。
        """
        errors = []
        for folder in self.folders:
            try:
                state = read_state(folder)
            except (OSError, ValueError):
                continue
            if isinstance(state, dict) and isinstance(state.get("pid"), int):
                try:
                    stop_by_state(state)
                except Exception as error:
                    errors.append(error)
        for spy in self.spies:
            for call in spy.calls:
                try:
                    if spy.fake:
                        stop_child(call)
                    elif not reap_child(call):
                        errors.append("本物の dumpcap（プロセス %d）が、後片付けの後も動いています。記録の確かめ"
                                      "（capture_is_running）が合わないので、止める指示を送りませんでした：%r"
                                      % (call.pid, call.args))
                except Exception as error:
                    errors.append(error)
        if errors:
            raise AssertionError("後片付けで、プロセスを止められませんでした：%r" % errors)


class TakeCaptureTest(CaptureBase):
    """取るテストと、取る口の一覧のテスト（設計書の 9.4）。飛ばさない。

    多くは、本物の dumpcap で、名前付きパイプから取る。パケットの数え方と、強制的に止めたときは、偽の dumpcap で確かめる。
    作業フォルダは、名前に空白と日本語のあるフォルダ（作業 フォルダ 日本語）である（設計書の 9.1、REQ-012）。
    """
    WORK = WORK_NAME

    def test_interfaces_lists_names_and_hints(self):
        """REQ-903、REQ-603、REQ-608：interfaces は、取る口の名前と、見分ける手がかりを返す。何も作らない。"""
        before = snapshot(self.work), snapshot(SKILL)
        got = run("interfaces", cwd=self.work)
        if IS_WINDOWS and not NPCAP:
            failure("F20", got)  # Npcap がないときは、一覧を読めない。dumpcap_message がある（failure が確かめる）
        else:
            result = success(got)
            self.assertEqual(list(result), INTERFACES_KEYS)
            self.assertEqual(list(result["tshark"]), ["path", "version", "args"])  # REQ-608
            self.assertEqual(list(result["dumpcap"]), ["path", "args"])
            self.assertEqual(result["dumpcap"]["args"], ["-D", "-M"])  # -Q はない
            for interface in result["interfaces"]:
                self.assertEqual(list(interface), INTERFACE_KEYS)
                self.assertNotEqual(interface["name"], "any")  # any は、一覧から外す（設計書の 4.5）
            if not IS_WINDOWS:
                loopback = [interface for interface in result["interfaces"] if interface["name"] == "lo"]
                self.assertEqual(len(loopback), 1, result["interfaces"])
                self.assertIs(loopback[0]["loopback"], True)
                self.assertIn("127.0.0.1", loopback[0]["addresses"])
        # 作業フォルダとスキルのフォルダに、何もできない（wireshark-captures/ もできない）
        self.assertEqual((snapshot(self.work), snapshot(SKILL)), before)

    def test_interfaces_reads_both_list_forms(self):
        """REQ-903、REQ-905：dumpcap -D -M の、4.2 の形（タブで区切った行）と、4.4 からの JSON の形の、両方を読む。"""
        long_text = "V" * 150
        tab_form = ("1. eth0\t\t\t0\t192.0.2.2\tnetwork\t\n"
                    "2. any\t\t\t0\t\tnetwork\t\n"
                    "3. lo\tSoftware Loopback Interface\tLoopback\t0\t127.0.0.1,::1\tloopback\t\n"
                    "4. eth1\t" + long_text + "\t\t0\t\tnetwork\t\n")
        entries = [("eth0", None, None, ["192.0.2.2"], False), ("any", None, None, [], False),
                   ("lo", "Loopback", "Software Loopback Interface", ["127.0.0.1", "::1"], True),
                   ("eth1", None, long_text, [], False)]
        json_form = json.dumps([{name: {"friendly_name": friendly, "vendor_description": vendor, "type": 0,
                                        "addrs": addrs, "loopback": loopback, "extcap": ""}}
                                for name, friendly, vendor, addrs, loopback in entries], separators=(",", ":")) + "\n"
        # list_interfaces が返す、切る前の口（設計書の 4.5 の形）。description は、別名、機器の説明、空の文字列の順に選ぶ。
        # JSON の null の別名と説明は、ないものとして読む。any は入らない
        listed = [{"name": "eth0", "description": "", "addresses": ["192.0.2.2"], "loopback": False},
                  {"name": "lo", "description": "Loopback", "addresses": ["127.0.0.1", "::1"], "loopback": True},
                  {"name": "eth1", "description": long_text, "addresses": [], "loopback": False}]
        # interfaces の結果では、150 文字の説明は、120 文字の後ろに ...[cut 30 chars] が付く（設計書の 3.8）
        wanted = [dict(interface) for interface in listed]
        wanted[2]["description"] = "V" * 120 + "...[cut 30 chars]"
        forms = {"4.2": tab_form, "4.2（行の終わりが \\r\\n）": tab_form.replace("\n", "\r\n"), "4.4（JSON）": json_form}
        for name, output in forms.items():
            with self.subTest(form=name):
                with RunSpy(listing=output):
                    result = success(run_main("interfaces", cwd=self.work))
                self.assertEqual(result["interfaces"], wanted)
                for interface in result["interfaces"]:
                    self.assertEqual(list(interface), INTERFACE_KEYS)
                # list_interfaces を直接呼ぶと、切る前の同じ口を返す
                with RunSpy(listing=output):
                    found = self.original("list_interfaces")(result["dumpcap"]["path"])
                self.assertEqual(found, listed)
                for interface in found:
                    self.assertEqual(list(interface), INTERFACE_KEYS)
        # 口が1つもないときは、成功で、interfaces は空の並び
        for output in ("[]\n", ""):
            with self.subTest(output=output):
                with RunSpy(listing=output):
                    result = success(run_main("interfaces", cwd=self.work))
                self.assertEqual((result["interfaces"], result["omitted"]), ([], 0))
        # 形の合わない行が1つあると、F27。dumpcap の標準エラー出力は空なので、dumpcap_message はない（設計書の 3.3）
        with RunSpy(listing=tab_form + "5. bad\tline\n"):
            result = failure("F27", run_main("interfaces", cwd=self.work))
        self.assertNotIn("dumpcap_message", result)
        self.assertEqual(os.listdir(self.work), [])

    def test_interfaces_fit_in_8000(self):
        """REQ-903、REQ-605：取る口の一覧も、8,000 文字に収める。省くのは、後ろの口から。"""
        output = "".join("%d. eth%d\tVendor %03d %s\t\t0\t10.%d.%d.1\tnetwork\t\n"
                         % (n + 1, n, n, "x" * 100, n // 256, n % 256) for n in range(200))
        with RunSpy(listing=output):
            result = success(run_main("interfaces", cwd=self.work))  # 8,000 文字以内は、read が確かめる
        returned = len(result["interfaces"])
        self.assertGreaterEqual(result["omitted"], 1)
        self.assertGreaterEqual(returned, 1)
        self.assertEqual(returned + result["omitted"], 200)
        self.assertEqual([interface["name"] for interface in result["interfaces"]],
                         ["eth%d" % n for n in range(returned)])

    def test_start_returns_while_capturing(self):
        """REQ-906、REQ-915、REQ-012：start は、取り始めたら、止まるのを待たずに返る。ファイルの場所と、止まる時刻を返す。"""
        skill_before = snapshot(SKILL)
        self.assertEqual(os.listdir(self.work), [])
        writer = self.pipe()
        events = []
        began = time.monotonic()
        got, spy = self.start_pipe(writer, "--duration", "30", events=events, extra=[self.seam("now", lambda: FIXED)])
        elapsed = time.monotonic() - began
        result = success(got)
        self.assertLessEqual(elapsed, 5)
        self.assertEqual(list(result), START_KEYS)
        # list_interfaces は、subprocess.Popen より前に、1回だけ呼ばれる
        self.assertEqual(events[:2], ["list_interfaces", "Popen"])
        self.assertEqual(events.count("list_interfaces"), 1)
        # file は、os.chdir で移った後の os.getcwd() と、wireshark-captures と、決めた日時の名前をつないだもの。
        # os.path.realpath は通さない（設計書の 3.10）
        self.assertEqual(result["file"], os.path.join(cwd_of(self.work), CAPTURE_FOLDER, FIXED_NAME))
        self.assertEqual(result["started_at"], FIXED.isoformat(timespec="seconds"))
        started = datetime.datetime.fromisoformat(result["started_at"])
        self.assertEqual(result["stop_at"], (started + datetime.timedelta(seconds=30)).isoformat(timespec="seconds"))
        self.assertEqual((result["stop_after_seconds"], result["size_limit_mb"]), (30, 100))
        self.assertEqual((result["interface"], result["capture_filter"]), (writer.path, None))
        call = spy.started()
        self.assertEqual(result["dumpcap"], {"path": call.args[0], "args": call.args[1:]})
        # 返った後も、dumpcap は動いている
        state = read_state(self.work)
        self.assertIsNotNone(state)
        self.assertTrue(real_running(state))
        # 記録には、設計書の 3.10 の項目がそろっている
        self.assertEqual([key for key in STATE_KEYS if key not in state], [])
        self.assertEqual(state["pid"], call.pid)
        self.assertIsInstance(state["identity"], int)
        self.assertNotIsInstance(state["identity"], bool)
        self.assertEqual((state["file"], state["interface"], state["capture_filter"], state["started_at"]),
                         (result["file"], writer.path, None, result["started_at"]))
        self.assertAlmostEqual(state["started"], FIXED.timestamp(), places=3)
        self.assertEqual((state["duration"], state["stop_after_seconds"], state["size_limit_kb"]), (30, 30, 100000))
        self.assertEqual((state["dumpcap"], state["args"]), (result["dumpcap"]["path"], result["dumpcap"]["args"]))
        self.assertIsNot(state["stop_sent"], True)
        self.assertIsNone(state["result"])
        # 標準エラー出力は空である（ResourceWarning が出ない。設計書の 9.1）
        self.assertEqual(got[2], "")
        if not IS_WINDOWS:  # キャプチャのファイルの権限は 0600（設計書の 3.10）
            self.assertEqual(stat.S_IMODE(os.stat(result["file"]).st_mode), 0o600)
        # 新しくできたのは wireshark-captures/ だけで、中は、キャプチャのファイルと記録とログの3つだけ（*.tmp は残らない）
        self.assertEqual(os.listdir(self.work), [CAPTURE_FOLDER])
        self.assertEqual(listing(os.path.join(self.work, CAPTURE_FOLDER)), sorted([FIXED_NAME, STATE_NAME, LOG_NAME]))
        self.assertEqual(snapshot(SKILL), skill_before)

    def test_status_while_capturing(self):
        """REQ-909：status は、取っているか、止まったか、止まった理由を返す。キャプチャの中身は、返さない。"""
        # 記録がないとき
        empty = success(run_main("status", cwd=self.work))
        self.assertEqual(list(empty), STOP_KEYS)
        self.assertIs(empty["capturing"], False)
        self.assertEqual([empty[key] for key in STOP_KEYS[3:]], [None] * len(STOP_KEYS[3:]))
        self.assertIn("まだ", empty["message"])
        # 取っている間
        writer = self.pipe()
        start = success(self.start_pipe(writer, "--duration", "30")[0])
        self.assertEqual(writer.write(3), 3)
        during = success(run_main("status", cwd=self.work))
        self.assertEqual(list(during), STOP_KEYS)
        self.assertIs(during["capturing"], True)
        for name in ("stopped_at", "reason", "packets", "dropped", "cut"):
            self.assertIsNone(during[name], name)
        for name in ("rows", "frames", "text"):  # パケットの中身の項目はない
            self.assertNotIn(name, during)
        for name in ("file", "interface", "capture_filter", "started_at", "stop_at"):
            self.assertEqual(during[name], start[name], name)
        # 止めた後の status は、stop と同じ項目と値（message のほか）を返す。初めの文は、付けない（設計書の 4.8）
        writer.settle()
        stopped = success(run_main("stop", cwd=self.work))
        after = success(run_main("status", cwd=self.work))
        self.assertEqual(list(after), list(stopped))
        self.assertEqual(without(after, "message"), without(stopped, "message"))
        self.assertFalse(after["message"].startswith(ALREADY), after["message"])
        # capture_is_running が True でも、ログに最後の数の行がある記録は、止まったとして返す。止める指示は送らない
        # （設計書の 6章の「取っている」。Windows で、ファイルを閉じた後も dumpcap が残るとき）。
        # 記録の pid は、dumpcap でないプロセスにする。止める指示が届けば、このプロセスが終わるので分かる
        sleeper = self.sleeper()
        with self.seam("capture_is_running", lambda state: True):
            for operation in ("status", "stop"):
                with self.subTest(operation=operation):
                    folder = self.folder("closed-" + operation)
                    os.makedirs(os.path.join(folder, CAPTURE_FOLDER))
                    capture = write_file(os.path.join(folder, CAPTURE_FOLDER), "capture-closed.pcapng",
                                         EMPTY_PCAPNG + epb(frame(1)) + epb(frame(2)))
                    write_state(folder, make_state(capture, sleeper.pid), log=closed_log(capture))
                    result = success(run_main(operation, cwd=folder))
                    self.assertIs(result["capturing"], False)
                    self.assert_left_running(sleeper, "止める指示が送られました")
            # start も、この記録を「取っている」としない。F24 で断らずに、先へ進む（設計書の 6章の「取っている」、4.6 の 2）。
            # 取る呼び出しは断る（no_capture）ので、F27 になる。前のキャプチャの結果は、start が、取り始める前に記録に入れる。
            # 取り始めに失敗したので、記録は、新しいキャプチャのものに書き換わらない（設計書の 3.10、4.6）
            with self.subTest(operation="start"):
                folder = self.folder("closed-start")
                os.makedirs(os.path.join(folder, CAPTURE_FOLDER))
                capture = write_file(os.path.join(folder, CAPTURE_FOLDER), "capture-closed.pcapng",
                                     EMPTY_PCAPNG + epb(frame(1)) + epb(frame(2)))
                write_state(folder, make_state(capture, sleeper.pid), log=closed_log(capture))
                popen = self.no_capture()
                with self.seam("list_interfaces", interfaces_returning(LO)), popen:
                    got = run_main("start", "--interface", "lo", "--duration", "30", cwd=folder)
                failure("F27", got)
                self.assertTrue(popen.calls, "取り始めようとしていません（F24 で断ったときと同じです）")
                # 取る subprocess.Popen は1回呼ばれて、断られる。Windows では、OSError の後に、
                # CREATE_BREAKAWAY_FROM_JOB を外して、もう1回だけ呼ぶ（設計書の 3.7。test_unexpected_dumpcap_failure と同じ）
                self.assertEqual(len(popen.calls), 2 if IS_WINDOWS else 1, [call.args for call in popen.calls])
                state = read_state(folder)
                self.assertEqual(state["file"], capture)
                self.assertIsInstance(state["result"], dict, "前のキャプチャの結果が、記録に入っていません")
                # 止める指示を送っておらず、長さも大きさも上限に届いていないので、reason は other（設計書の 4.7 の表）
                self.assertEqual((state["result"]["reason"], state["result"]["packets"]), ("other", 2))
                self.assert_left_running(sleeper, "止める指示が送られました")

    def capture_and_stop(self, packets):
        """パイプで取り始め、packets 個を書いて、20 ミリ秒以上待ってから stop。(start の結果, stop の結果, かかった秒) を返す。"""
        writer = self.pipe()
        start = success(self.start_pipe(writer, "--duration", "30")[0])
        self.assertEqual(writer.write(packets), packets)
        writer.settle()
        began = time.monotonic()
        result = success(run_main("stop", cwd=self.work))
        return start, result, time.monotonic() - began

    def test_stop_returns_count_and_reason(self):
        """REQ-908、REQ-915、REQ-012：stop は、取るのを止めて、ファイルの場所、パケットの数、止まった理由を返す。

        止める指示を送る前に、記録の stop_sent を書く（設計書の 4.7 の 3 の 2）。Linux では、スクリプトの os.kill を包んで
        （設計書の 9.1）、最初の SIGINT の瞬間の記録を読む。Windows では、止める指示を送る小さな Python の subprocess.run の
        瞬間の記録を読む。Windows の小さな Python は、-I を付けて、スクリプトのフォルダで動かす（作業フォルダの ctypes.py を
        読み込まない。設計書の 4.7）。最後に、0.5 秒待つ間に止まった2つの形を、Linux だけで確かめる（stop_during_grace）。
        """
        skill_before = snapshot(SKILL)
        placed = []  # 取り始める前に、作業フォルダに置いたもの
        if IS_WINDOWS:  # 読み込まれたら、終了コード 7 で終わる ctypes.py（設計書の 9.4）
            write_file(self.work, "ctypes.py", b"import sys\nsys.exit(7)\n")
            placed.append("ctypes.py")
        writer = self.pipe()
        start = success(self.start_pipe(writer, "--duration", "30")[0])
        self.assertEqual(writer.write(25), 25)
        writer.settle()
        pid = read_state(self.work)["pid"]
        seen = []  # Windows：止める指示を送る呼び出しの瞬間の、記録の stop_sent

        def helper_called(cmd, options):
            if isinstance(cmd, list) and "-c" in cmd:
                seen.append(read_state(self.work).get("stop_sent"))

        runs, kills = RunSpy(hook=helper_called), KillSpy(self.work, pid, real=True)
        began = time.monotonic()
        with runs, (self.kill_seam(kills) if IS_LINUX else contextlib.nullcontext()):
            result = success(run_main("stop", cwd=self.work))
        elapsed = time.monotonic() - began
        if IS_LINUX:
            # 最初の呼び出しは、(記録の pid, SIGINT) で、その瞬間に、記録の stop_sent は、もう true である。SIGKILL は送らない
            self.assertEqual(kills.strangers, [], "記録の pid のほかのプロセスに、os.kill を呼びました")
            self.assertEqual(kills.calls[:1], [(pid, signal.SIGINT)], kills.calls)
            self.assertEqual(kills.stop_sent_at_signal, [True], "止める指示を送る前に、記録の stop_sent を書いていません")
            self.assertNotIn(signal.SIGKILL, [sig for number, sig in kills.calls])
        if IS_WINDOWS:
            helpers = [(cmd, options) for cmd, options in runs.calls if isinstance(cmd, list) and "-c" in cmd]
            self.assertTrue(helpers, "止める指示を送る小さな Python が、subprocess.run で動かされていません")
            here = os.path.normcase(os.path.dirname(os.path.abspath(SCRIPT)))
            for cmd, options in helpers:
                # [sys.executable, "-I", "-c", …, str(dumpcap の番号)] の形で、cwd は、スクリプトのフォルダ
                self.assertEqual((cmd[0], cmd[1], cmd[2], cmd[-1]), (sys.executable, "-I", "-c", str(pid)), cmd)
                self.assertEqual(os.path.normcase(str(options.get("cwd"))), here, options.get("cwd"))
            self.assertEqual(seen[:1], [True], "止める指示を送る前に、記録の stop_sent を書いていません")
        self.assertEqual(list(result), STOP_KEYS)  # dumpcap_message はない
        self.assertEqual((result["capturing"], result["reason"], result["packets"], result["cut"], result["dropped"]),
                         (False, "stop", 25, False, 0))
        self.assertIsNotNone(result["stopped_at"])
        self.assertEqual(result["file"], start["file"])
        # packets は、ログの Packets captured の数とも同じ
        log = read_text(os.path.join(self.work, CAPTURE_FOLDER, LOG_NAME))
        self.assertEqual([int(n) for n in CAPTURED_LINE.findall(log)], [25])
        # 止めた後のファイルは、調べる操作で読める
        self.assertEqual(success(run_main("overview", result["file"], cwd=self.work))["packets"], 25)
        # 止める指示を送る前に、0.5 秒（STOP_GRACE）待つ（設計書の 4.7）
        self.assertGreaterEqual(elapsed, 0.5)
        # 作業フォルダで新しいのは wireshark-captures/ だけ（Windows の ctypes.py は、取り始める前に置いたもの）
        self.assertEqual(sorted(os.listdir(self.work)), sorted([CAPTURE_FOLDER] + placed))
        self.assertEqual(listing(os.path.join(self.work, CAPTURE_FOLDER)),
                         sorted([os.path.basename(start["file"]), STATE_NAME, LOG_NAME]))
        self.assertEqual(snapshot(SKILL), skill_before)
        # 次の2つは、Linux だけで確かめる。Windows の stop は、0.5 秒待った後の確かめに capture_is_running を使わないので、
        # この差し替えでは作れない（設計書の 4.7）
        if IS_LINUX:
            with self.subTest(grace="(a) 0.5 秒待つ間に、長さで止まった"):
                self.stop_during_grace("a", other_stop_sent=False)
            with self.subTest(grace="(b) 0.5 秒待つ間に、ほかの stop が送って止まった"):
                self.stop_during_grace("b", other_stop_sent=True)

    def stop_during_grace(self, name, other_stop_sent):
        """0.5 秒（STOP_GRACE）待つ間に止まったときの stop を確かめる（設計書の 9.4 の test_stop_returns_count_and_reason）。

        記録の pid は、眠るだけのプロセスにする（止める指示が届けば、このプロセスが終わるので分かる）。
        STOP_GRACE を 0.05 にし、os.kill を、覚えるだけで本物を呼ばない包み（KillSpy）にする。
        capture_is_running は、1回目（取っているかを見たとき）だけ True を返す。2回目は、ログに最後の数の行を書いてから
        False を返す（3回目からも False）。
        (a) other_stop_sent が偽：長さが過ぎて、自分で止まった形。止める指示は送らず、stop_sent は false のまま、
            理由は表の長さの行で決まる（設計書の 4.7 の 3 の 1〜2 と、その表）。
        (b) other_stop_sent が真：2回目の呼び出しで、記録の stop_sent も true に書き換える（ほかの stop が、その間に送った形。
            3.10 の書き方で、一時のファイルから置き換える）。結果は、読み直した記録から作るので、理由は stop（設計書の 3.10）。
        """
        sleeper = self.sleeper()
        folder = self.folder("stopped-during-grace-" + name)
        captures = os.path.join(folder, CAPTURE_FOLDER)
        os.makedirs(captures)
        capture = write_file(captures, "capture-grace.pcapng", EMPTY_PCAPNG + epb(frame(1)))
        # 取り始めたのは 30 秒前（--duration 30）。止まったときのログの更新時刻は、started + 30 − 2 秒より後になる。ログは空
        write_state(folder, make_state(capture, sleeper.pid, identity=1, stop_after=30, ago=30), log="")
        calls = []

        def running(state):
            calls.append(state.get("pid"))
            if len(calls) == 1:
                return True
            if len(calls) == 2:
                write_file(captures, LOG_NAME, closed_log(capture, 1).encode("utf-8"))
                if other_stop_sent:
                    current = read_state(folder)
                    current["stop_sent"] = True
                    temporary = write_file(captures, STATE_NAME + ".other-stop.tmp",
                                           json.dumps(current).encode("ascii"))
                    os.replace(temporary, state_path(folder))
            return False

        kills = KillSpy(folder, sleeper.pid, real=False)
        with self.seam("capture_is_running", running), self.seam("STOP_GRACE", 0.05), self.kill_seam(kills):
            result = success(run_main("stop", cwd=folder))
        self.assertGreaterEqual(len(calls), 2, "0.5 秒待った後に、まだ取っているかを確かめていません")
        self.assertEqual(kills.calls, [], "0.5 秒待つ間に止まったのに、止める指示が送られました")
        wanted = "stop" if other_stop_sent else "duration"
        self.assertEqual((result["capturing"], result["reason"], result["packets"]), (False, wanted, 1))
        state = read_state(folder)
        self.assertIs(state["stop_sent"], other_stop_sent)
        self.assertIsInstance(state["result"], dict, "結果が、記録に入っていません")
        self.assertEqual(state["result"].get("reason"), wanted)
        self.assert_left_running(sleeper, "0.5 秒待つ間に止まったのに、止める指示が送られました")

    def test_stop_twice_returns_the_same_result(self):
        """REQ-908：止めた後に、もう一度 stop を動かしても、誤りにせず、同じ結果を返す。"""
        start, first, elapsed = self.capture_and_stop(3)
        again = success(run_main("stop", cwd=self.work))
        self.assert_same_result(again, first)
        # 自動で止まった後の stop も、誤りにならない（test_status_wait_returns_when_stopped、
        # test_stops_by_itself_after_the_duration で確かめる）

    def test_status_wait_returns_when_stopped(self):
        """REQ-912、REQ-909、REQ-901：status --wait は、止まるまで待って返す。待つのは、最長で WAIT_LIMIT 秒。止めない。"""
        writer = self.pipe()
        start = success(self.start_pipe(writer, "--duration", "2")[0])
        result = success(run_main("status", "--wait", cwd=self.work))
        returned = time.time()
        self.assertEqual(list(result), stop_keys(result))
        self.assertEqual((result["capturing"], result["reason"]), (False, "duration"))
        # 止まった後（dumpcap が最後の数の行をログに書いた時刻）から、2 秒以内に返る
        self.assertLessEqual(returned - os.path.getmtime(writer.log), 2.0)
        self.assert_same_result(success(run_main("stop", cwd=self.work)), result)
        # WAIT_LIMIT を 1 に差し替える。1 秒以上、3 秒以内に、取っているとして返る。dumpcap は、動き続けている
        writer = self.pipe()
        success(self.start_pipe(writer, "--duration", "30")[0])
        began = time.monotonic()
        with self.seam("WAIT_LIMIT", 1):
            result = success(run_main("status", "--wait", cwd=self.work))
        elapsed = time.monotonic() - began
        self.assertTrue(1 <= elapsed <= 3, "%.2f 秒で返りました" % elapsed)
        self.assertIs(result["capturing"], True)
        self.assertTrue(real_running(read_state(self.work)))
        # 記録がないときは、待たずに、すぐ返る
        began = time.monotonic()
        result = success(run_main("status", "--wait", cwd=self.folder("empty")))
        self.assertLess(time.monotonic() - began, 1)
        self.assertIs(result["capturing"], False)

    def test_packets_are_counted_from_the_file(self):
        """REQ-908、REQ-603：取れたパケットの数は、キャプチャのファイルのブロックをたどって数える。ファイルは書き換えない。"""
        f = [frame(n) for n in range(1, 6)]
        cases = [  # (名前, 偽の dumpcap が書くファイル, packets, cut)
            ("小さい方から", shb() + idb() + epb(f[0]) + spb(f[1]) + opb(f[2]) + epb(f[3]) + isb(), 4, False),
            ("大きい方から", shb(True) + idb(True) + epb(f[0], True) + spb(f[1], True) + opb(f[2], True)
             + epb(f[3], True) + isb(True), 4, False),
            # 見出しのブロックが、また出たら、バイトの並びを決め直す（設計書の 4.7）
            ("途中で並びが変わる", shb() + idb() + epb(f[0]) + spb(f[1]) + shb(True) + idb(True) + opb(f[2], True)
             + epb(f[3], True) + epb(f[4], True), 5, False),
            ("最後が切れている", shb() + idb() + epb(f[0]) + spb(f[1]) + epb(f[2])[:-10], 2, True),
            # 切れているとする、ほかの決まり（設計書の 4.7 の「パケットの数え方」）。packets は、そこまでに数えた数。
            # 残りが 12 バイトより短い
            ("終わりに 1 バイト", shb() + idb() + epb(f[0]) + bytes(1), 1, True),
            ("終わりに 11 バイト", shb() + idb() + epb(f[0]) + bytes(11), 1, True),
            # 長さが 12 より小さい（8）。残りは 16 バイトあるので、残りの短さでは決まらない
            ("長さが 8", shb() + idb() + epb(f[0]) + struct.pack("<II", 6, 8) + bytes(8), 1, True),
            # 長さが 4 の倍数でない（30）。残りは 36 バイトあり、長さは残りより長くない
            ("長さが 30", shb() + idb() + epb(f[0]) + struct.pack("<II", 6, 30) + bytes(28), 1, True),
            # 最初のブロックが、見出しのブロックでない
            ("最初が拡張パケット", epb(f[0]) + epb(f[1]), 0, True),
        ]
        for name, data, packets, cut in cases:
            with self.subTest(file=name):
                folder = self.folder("count-%d" % len(self.folders))
                # 偽の dumpcap は、決めたファイルを書き、数の行を書かずに、終了コード 0 で終わる
                got, spy = self.start_fake(self.fake_dumpcap(capture=data), "--interface", "lo", "--duration", "30",
                                           cwd=folder)
                start = success(got)
                self.wait_child_exit(spy.started())
                self.assertEqual(read_bytes(start["file"]), data)
                result = success(run_main("status", cwd=folder))
                self.assertEqual(list(result), STOP_KEYS + ["dumpcap_message"])
                self.assertIs(result["capturing"], False)
                # 数の行がなく、止める指示も送っていないので、reason は other（設計書の 4.7）
                self.assertEqual((result["packets"], result["cut"], result["dropped"], result["reason"]),
                                 (packets, cut, None, "other"))
                self.assertIsNone(result["stopped_at"])
                # dumpcap_message は、偽物が書いた File: の行（前後の空白と改行を取った形）
                self.assertEqual(result["dumpcap_message"], "File: " + start["file"])
                if cut:
                    self.assertIn("切れて", result["message"])
                self.assertEqual(read_bytes(start["file"]), data)  # スクリプトは、ファイルを書き換えない

    def test_forced_stop_is_reported(self):
        """REQ-908、REQ-912：止める指示で止まらない dumpcap は、強制的に止める。理由は stop で、最後が切れていれば知らせる。"""
        data = shb() + idb() + epb(frame(1)) + epb(frame(2)) + epb(frame(3))
        data += epb(frame(4))[:len(epb(frame(4))) // 2]  # パケットを3個と半分
        fake = self.fake_dumpcap(capture=data, ignore_stop=True, keep_running=True)
        got, spy = self.start_fake(fake, "--interface", "lo", "--duration", "30")
        success(got)
        call = spy.started()
        path = success(got)["file"]
        deadline = time.monotonic() + 10
        while os.path.getsize(path) < len(data):  # 偽物が、ファイルを書き終えるまで待つ
            self.assertLess(time.monotonic(), deadline, "偽の dumpcap が、ファイルを書きません")
            time.sleep(0.02)
        # 偽物は、名前が dumpcap でないので、本物の確かめでは、動いていないとされる。
        # そこで、覚えた番号の偽物が終わっていなければ True を返すものに差し替える（設計書の 9.1 の見方）
        def running(state):
            return state.get("pid") == call.pid and child_running(call)

        with self.seam("STOP_WAIT", 0.2), self.seam("capture_is_running", running):
            result = success(run_main("stop", cwd=self.work))
        self.assertEqual(list(result), STOP_KEYS)
        self.assertEqual((result["capturing"], result["reason"], result["packets"], result["cut"]),
                         (False, "stop", 3, True))
        self.assertIn("切れて", result["message"])
        self.assertIsNone(result["stopped_at"])  # 最後の数の行がない
        self.assertNotIn("dumpcap_message", result)
        self.assertFalse(child_running(call), "偽の dumpcap が、まだ動いています")

    def test_stops_by_itself_after_the_duration(self):
        """REQ-901、REQ-907：--duration の秒数が過ぎたら、自動で止まる。その後の stop も、同じ結果を返す。"""
        writer = self.pipe()
        success(self.start_pipe(writer, "--duration", "2")[0])
        written = writer.write(3)  # 3個を書いた後は、パイプを開いたまま、何も書き足さない
        result = self.wait_stopped()
        self.assertEqual((result["reason"], result["packets"]), ("duration", written))
        self.assert_same_result(success(run_main("stop", cwd=self.work)), result)

    def test_stops_by_itself_at_the_time_limit(self):
        """REQ-907：--duration を書かなくても、上限の時間（CAPTURE_TIME_LIMIT）で、自動で止まる。"""
        writer = self.pipe()
        got, spy = self.start_pipe(writer, extra=[self.seam("CAPTURE_TIME_LIMIT", 2)])
        start = success(got)
        self.assertIn("duration:2", values_after("-a", start["dumpcap"]["args"]))
        self.assertIn("duration:2", values_after("-a", spy.started().args))
        result = self.wait_stopped()
        self.assertEqual(result["reason"], "time_limit")
        self.assert_same_result(success(run_main("stop", cwd=self.work)), result)

    def test_stops_by_itself_at_the_size_limit(self):
        """REQ-907：ファイルが上限の大きさ（CAPTURE_SIZE_LIMIT_KB）になったら、自動で止まる。"""
        writer = self.pipe()
        got, spy = self.start_pipe(writer, "--duration", "30", extra=[self.seam("CAPTURE_SIZE_LIMIT_KB", 50)])
        start = success(got)
        self.assertIn("filesize:50", values_after("-a", start["dumpcap"]["args"]))
        self.assertIn("filesize:50", values_after("-a", spy.started().args))  # dumpcap に、実際に渡された引数
        # 合わせて 100 kB ほど（1,000 バイトを 100 個）を書く。dumpcap が止まって、書けなくなったら、やめる
        writer.write(100, size=1000)
        result = self.wait_stopped()
        self.assertEqual(result["reason"], "size_limit")
        self.assertGreaterEqual(os.path.getsize(start["file"]), 50000)
        self.assert_same_result(success(run_main("stop", cwd=self.work)), result)
        # 理由の表は、上から順に見る（設計書の 4.7）。テストが書いた記録で確かめる（設計書の 9.1）。
        # ファイルは size_limit_kb（1）× 1,000 バイト以上で、ログの更新時刻も started + stop_after_seconds − 2 秒より後
        # （大きさの行と、長さの行の、両方に当たる）。最後の数の行があれば size_limit、なければ other、
        # 止める指示を送っていれば（stop_sent が true）stop である。記録の pid は、dumpcap でないプロセスにする
        sleeper = self.sleeper()
        for name, stop_sent, log_has_last_line, reason in (("大きさと長さ", False, True, "size_limit"),
                                                           ("最後の数の行がない", False, False, "other"),
                                                           ("止める指示を送った", True, True, "stop")):
            with self.subTest(case=name):
                folder = self.folder("limits-%d" % len(self.folders))
                os.makedirs(os.path.join(folder, CAPTURE_FOLDER))
                capture = write_file(os.path.join(folder, CAPTURE_FOLDER), "capture-limits.pcapng",
                                     EMPTY_PCAPNG + epb(frame(1, 1300)))
                self.assertGreaterEqual(os.path.getsize(capture), 1000)
                state = dict(make_state(capture, sleeper.pid, stop_after=30, ago=30), size_limit_kb=1,
                             stop_sent=stop_sent)
                log = closed_log(capture, 1) if log_has_last_line else "Capturing on 'lo'\nFile: " + capture + "\n"
                write_state(folder, state, log=log)
                result = success(run_main("status", cwd=folder))
                self.assertEqual((result["capturing"], result["reason"], result["packets"]), (False, reason, 1))

    def test_early_end_is_reported_as_other(self):
        """REQ-908：止める指示より前に、ほかの理由で止まったときは、成功で、reason は other。dumpcap のメッセージを添える。"""
        writer = self.pipe()
        success(self.start_pipe(writer, "--duration", "30")[0])
        self.assertEqual(writer.write(5), 5)
        writer.settle(0.3)
        writer.close()  # 書く側が閉じると、dumpcap は、終了コード 0 で止まる（実測の記録の M28）
        result = self.wait_stopped()
        # 止める指示を送っていないので stop ではない。長さも大きさも、上限に届いていない
        self.assertEqual((result["ok"], result["reason"], result["packets"], result["cut"]), (True, "other", 5, False))
        self.assertIn("dumpcap_message", result)

    def test_start_gives_up_when_capture_does_not_begin(self):
        """REQ-906：取り始めるのを READY_TIME_LIMIT 秒待っても始まらないときは、dumpcap を止めて、F27 を返す。"""
        writer = self.pipe(header=False)  # 書く側が開いたまま、見出しを書かない。dumpcap は、File: の行を書かない
        began = time.monotonic()
        got, spy = self.start_pipe(writer, "--duration", "30", extra=[self.seam("READY_TIME_LIMIT", 1)])
        elapsed = time.monotonic() - began
        result = failure("F27", got)
        self.assertLessEqual(elapsed, 3)
        self.assertIn("取り始めませんでした", result["message"])
        self.assertTrue(spy.calls, "dumpcap が、動かされていません")
        for call in spy.calls:  # 動かした dumpcap は、もう動いていない
            self.assertFalse(child_running(call))
        folder = os.path.join(self.work, CAPTURE_FOLDER)
        self.assertEqual(captures_in(folder), [])  # 押さえたファイルは、消えている
        self.assertFalse(os.path.exists(state_path(self.work)))  # 記録は、書かれていない

    def test_one_capture_at_a_time(self):
        """REQ-910、REQ-905：取っている間に、もう一度 start を頼まれたら、取り始めずに、F24 を返す。"""
        writer = self.pipe()
        first = success(self.start_pipe(writer, "--duration", "30")[0])
        folder = os.path.join(self.work, CAPTURE_FOLDER)
        before = listing(folder)
        runs, popen = RunSpy(), self.no_capture()
        with runs, popen:
            result = failure("F24", run_main("start", "--interface", writer.path, "--duration", "30", cwd=self.work))
        self.assertEqual(result["file"], first["file"])  # いま取っているキャプチャの場所
        # subprocess.run も subprocess.Popen も、呼ばれない（dumpcap -D -M も動かない）
        self.assertEqual(runs.calls, [])
        self.assertEqual((popen.calls, popen.passed), ([], []))
        self.assertEqual(listing(folder), before)  # 新しいファイルはできない
        self.assertTrue(real_running(read_state(self.work)))  # 前の dumpcap は、動き続けている

    def test_capture_in_progress_is_not_analysed(self):
        """REQ-911：取っている途中のキャプチャは、調べない。概観・絞り込み・詳細は、読まずに F25 を返す。"""
        folder = os.path.join(self.work, CAPTURE_FOLDER)
        os.makedirs(folder)
        other = shutil.copy(NORMAL, os.path.join(folder, "tcp_normal.pcap"))  # 同じフォルダに置いた、別のキャプチャ

        def analyses(path):
            return [["overview", path], ["list", path], ["detail", path, "--frames", "1"]]

        baseline = [run_main(*args, cwd=self.work)[3] for args in analyses(other)]  # 取る前の結果
        writer = self.pipe()
        start = success(self.start_pipe(writer, "--duration", "30")[0])
        self.assertEqual(writer.write(3), 3)
        paths = [start["file"], os.path.join(CAPTURE_FOLDER, os.path.basename(start["file"]))]  # 絶対と、相対の場所
        if not IS_WINDOWS:  # シンボリックリンクを通して渡す
            link = os.path.join(self.tmp, "link.pcapng")
            os.symlink(start["file"], link)
            paths.append(link)
        for path in paths:
            for args in analyses(path):
                with self.subTest(args=args):
                    runs = RunSpy()
                    with runs:
                        failure("F25", run_main(*args, cwd=self.work))  # 結果に tshark はない
                    self.assertEqual(runs.calls, [])  # subprocess.run は、呼ばれない
        # 別のキャプチャは、取っている間でも、ふつうに調べられ、結果は、取る前と同じ
        for args, line in zip(analyses(other), baseline):
            with self.subTest(args=args):
                self.assertEqual(run_main(*args, cwd=self.work)[3], line)
        # 記録の dumpcap が動いていないときは、F25 にならない
        with self.seam("capture_is_running", lambda state: False):
            got = run_main("overview", start["file"], cwd=self.work)
        self.assertIn("tshark", got[1], got[1])
        # 止めた後は、取ったファイルも、ふつうに調べられる
        writer.settle()
        success(run_main("stop", cwd=self.work))
        success(run_main("overview", start["file"], cwd=self.work))
        # 記録の file の書き方が違っても、F25 である。比べるのは、記録のあるフォルダ（渡したキャプチャのフォルダ）と、
        # 記録の file の名前の部分だけで、記録の file のフォルダの部分は見ない。記録の file の場所そのものは、たどらない
        # （設計書の 3.10 の F25 の確かめの 3）。記録は、テストが書く（設計書の 9.1）。capture_is_running は、True を返すものに
        # 差し替える。(1) .. を含む場所（どの OS でも）。(2) シンボリックリンクのフォルダを通した場所（Windows でない OS）。
        # (3) ほかのフォルダの、同じ名前の場所（どの OS でも。そこには、何もない）。
        # (4) Windows では、名前の部分の、大文字と小文字だけを変えたもの（Windows では、大文字と小文字を区別しない）
        alias = self.folder("alias")
        captures = os.path.join(alias, CAPTURE_FOLDER)
        os.makedirs(captures)
        target = shutil.copy(NORMAL, os.path.join(captures, "capture-alias.pcapng"))
        spellings = [os.path.join(alias, CAPTURE_FOLDER, os.pardir, CAPTURE_FOLDER, "capture-alias.pcapng")]
        if not IS_WINDOWS:
            linked = os.path.join(self.tmp, "linked-folder")
            os.symlink(captures, linked)
            spellings.append(os.path.join(linked, "capture-alias.pcapng"))
        spellings.append(os.path.join(self.tmp, "ほか", "capture-alias.pcapng"))
        if IS_WINDOWS:
            spellings.append(os.path.join(captures, "CAPTURE-ALIAS.PCAPNG"))
        sleeper = self.sleeper()  # 記録の pid は、dumpcap でないプロセスにする
        with self.seam("capture_is_running", lambda state: True):
            for spelling in spellings:
                write_state(alias, make_state(spelling, sleeper.pid), log="")
                for args in analyses(target):
                    with self.subTest(record=spelling, args=args):
                        runs = RunSpy()
                        with runs:
                            failure("F25", run_main(*args, cwd=alias))
                        self.assertEqual(runs.calls, [])

    def test_capture_filter_is_passed(self):
        """REQ-913：取る条件は、-f のすぐ後ろに、そのまま dumpcap に渡す。書かないときと空のときは、渡さない。"""
        cases = [(["--capture-filter", "udp port 9"], "udp port 9"), (["--capture-filter", ""], None), ([], None)]
        for extra, wanted in cases:
            with self.subTest(args=extra):
                folder = self.folder("filter-%d" % len(self.folders))
                got, spy = self.start_fake(self.fake_dumpcap(), "--interface", "lo", "--duration", "30", *extra,
                                           cwd=folder)
                result = success(got)
                args = spy.started().args
                if wanted is None:
                    self.assertNotIn("-f", args)
                else:
                    self.assertEqual(values_after("-f", args), [wanted])
                self.assertEqual(result["capture_filter"], wanted)
                self.assertEqual(read_state(folder)["capture_filter"], wanted)

    def test_dumpcap_arguments_are_fixed(self):
        """REQ-602、REQ-601、REQ-907、REQ-604、REQ-608、REQ-918：dumpcap の引数は、スクリプトが、決まった並びで組み立てる。"""
        cases = [  # (start の引数, dumpcap の引数のうち、-i lo の後ろ、-a filesize の前)
            (["--duration", "30", "--capture-filter", "udp port 50001"], ["-f", "udp port 50001", "-a", "duration:30"]),
            (["--duration", "30"], ["-a", "duration:30"]),
            (["--capture-filter", "udp port 50001"], ["-f", "udp port 50001", "-a", "duration:600"]),
            ([], ["-a", "duration:600"]),  # --duration がないときは、上限の 600
        ]
        for extra, middle in cases:
            with self.subTest(args=extra):
                folder = self.folder("arguments-%d" % len(self.folders))
                events = []
                runs = RunSpy(listing=LO_LIST, events=events)
                popen = PopenSpy(self, fake=self.fake_dumpcap(), events=events)
                with runs, popen:
                    result = success(run_main("start", "--interface", "lo", *extra, cwd=folder))
                dumpcap = os.path.join(os.path.dirname(result["tshark"]["path"]), DUMPCAP_NAME)  # REQ-918
                wanted = ["-i", "lo"] + middle + ["-a", "filesize:100000", "-q", "-w", result["file"]]
                # subprocess.run で動かした dumpcap は、[dumpcap の場所, "-D", "-M"] の1回だけで、subprocess.Popen より前
                listed = runs.dumpcap_calls()
                self.assertEqual([cmd for cmd, options in listed], [[dumpcap, "-D", "-M"]])
                self.assertEqual(listed[0][1].get("timeout"), 90)  # TIME_LIMIT（REQ-604）
                self.assertEqual(events[:2], ["-D -M", "Popen"])
                self.assertEqual(events.count("-D -M"), 1)
                self.assertTrue(popen.calls)
                for call in popen.calls:  # Windows で、もう1回呼んだときも、同じ並び
                    self.assertEqual(call.args, [dumpcap] + wanted)
                # -Q は、どの呼び出しにもない（File: の行が出なくなる。実測の記録の M28）
                for cmd in [cmd for cmd, options in runs.calls] + [call.args for call in popen.calls]:
                    self.assertNotIn("-Q", cmd)
                options = popen.calls[0].kwargs
                self.assertFalse(options.get("shell"))
                self.assertEqual((options.get("stdin"), options.get("stdout")), (subprocess.DEVNULL, subprocess.DEVNULL))
                # stderr は、wireshark-captures/.capture.log を開いたファイルで、subprocess.PIPE ではない
                self.assertNotEqual(options.get("stderr"), subprocess.PIPE)
                self.assertIsNotNone(popen.calls[0].stderr_stat, "stderr に、ファイルが渡されていません")
                self.assertTrue(os.path.samestat(popen.calls[0].stderr_stat,
                                                 os.stat(os.path.join(folder, CAPTURE_FOLDER, LOG_NAME))))
                self.assertIs(options.get("close_fds"), True)
                if IS_WINDOWS:
                    flags = popen.calls[0].kwargs.get("creationflags", 0)
                    for flag in (subprocess.CREATE_NO_WINDOW, subprocess.CREATE_NEW_PROCESS_GROUP,
                                 subprocess.CREATE_BREAKAWAY_FROM_JOB):
                        self.assertTrue(flags & flag, hex(flag))
                    if len(popen.calls) > 1:  # OSError の後の、もう1回（設計書の 3.7）
                        flags = popen.calls[1].kwargs.get("creationflags", 0)
                        self.assertFalse(flags & subprocess.CREATE_BREAKAWAY_FROM_JOB)
                        self.assertTrue(flags & subprocess.CREATE_NO_WINDOW)
                        self.assertTrue(flags & subprocess.CREATE_NEW_PROCESS_GROUP)
                else:
                    self.assertIs(options.get("start_new_session"), True)
                # 結果に tshark と dumpcap がある。dumpcap.args は、渡された並びから、先頭の dumpcap の場所を除いたもの
                self.assertIn("tshark", result)
                self.assertEqual(list(result["dumpcap"]), ["path", "args"])
                self.assertEqual(result["dumpcap"], {"path": dumpcap, "args": wanted})

    def test_dumpcap_settings_are_ignored(self):
        """REQ-606：dumpcap にも、存在しない設定のフォルダを渡す。利用者の Wireshark の設定を使わない。"""
        runs = RunSpy(listing=LO_LIST)
        popen = PopenSpy(self, fake=self.fake_dumpcap())
        with runs, popen:
            success(run_main("start", "--interface", "lo", "--duration", "30", cwd=self.work))
        listed = runs.dumpcap_calls()
        self.assertEqual(len(listed), 1)
        self.assertTrue(popen.calls)
        for env in [options.get("env") for cmd, options in listed] + [call.kwargs.get("env") for call in popen.calls]:
            self.assertIsNotNone(env, "環境変数が渡されていません")
            for name in ("WIRESHARK_CONFIG_DIR", "HOME"):
                self.assertEqual(env[name], NO_CONFIG, name)
            self.assertEqual(env.get("PATH"), os.environ.get("PATH"))  # ほかの環境変数は、変えない
        self.assertFalse(os.path.exists(NO_CONFIG))  # このフォルダは、作らない

    def test_file_names_never_overwrite(self):
        """REQ-915：同じ名前のファイルがあれば、名前に -2、-3、… を付ける。既にあるファイルは、上書きしない。"""
        folder = os.path.join(self.work, CAPTURE_FOLDER)
        os.makedirs(folder)
        kept = write_file(folder, FIXED_NAME, b"keep")
        spy = PopenSpy(self, fake=self.fake_dumpcap())
        with self.seam("now", lambda: FIXED), self.seam("list_interfaces", interfaces_returning(LO)), spy:
            result = success(run_main("start", "--interface", "lo", "--duration", "30", cwd=self.work))
        self.assertEqual(result["file"], os.path.join(cwd_of(self.work), CAPTURE_FOLDER,
                                                      "capture-20261213-153000-2.pcapng"))
        self.assertEqual(read_bytes(kept), b"keep")

    def test_captures_are_never_deleted(self):
        """REQ-916：取ったキャプチャは、消さない。消すのは、取り始めに失敗したときに押さえた 0 バイトのファイルだけ。"""
        folder = os.path.join(self.work, CAPTURE_FOLDER)
        first = self.capture_and_stop(2)[0]
        second = self.capture_and_stop(2)[0]
        self.assertNotEqual(first["file"], second["file"])
        self.assertTrue(os.path.exists(first["file"]))  # 1回目のファイルは、残っている
        before = listing(folder)
        self.assertEqual(before, sorted([os.path.basename(first["file"]), os.path.basename(second["file"]),
                                         STATE_NAME, LOG_NAME]))
        # 偽の dumpcap（取る条件の誤りの文を書いて終わる）で、start を失敗させる
        got, spy = self.start_fake(self.fake_dumpcap(message=FILTER_TEXT, code=1, starts=False),
                                   "--interface", "lo", "--duration", "30")
        failure("F23", got)
        self.assertTrue(spy.calls)
        # 前の2つのファイルと、記録とログは、残っている。なくなったのは、失敗した start が押さえた 0 バイトのファイルだけ
        self.assertEqual(listing(folder), before)
        self.assertEqual(read_state(self.work)["file"], second["file"])

    def test_only_our_own_dumpcap_is_stopped(self):
        """REQ-908、REQ-909：記録の番号が、自分の動かした dumpcap でないときは、止まったとみなす。止める指示は送らない。"""
        other = self.folder("other")  # 別の作業フォルダで、パイプから取る
        writer = self.pipe()
        success(self.start_pipe(writer, "--duration", "30", cwd=other)[0])
        taken = read_state(other)  # 取ったときの記録（result は null）
        self.assertTrue(real_running(taken))
        sleeper = self.sleeper()  # dumpcap でないプロセス
        for operation in ("status", "stop"):
            with self.subTest(process="sleep", operation=operation):
                folder = self.folder("sleeper-" + operation)
                write_state(folder, dict(taken, pid=sleeper.pid, result=None), log="")  # 空のログ
                result = success(run_main(operation, cwd=folder))
                self.assertEqual((result["capturing"], result["reason"]), (False, "other"))
                self.assert_left_running(sleeper, "dumpcap でないプロセスが、止められました")
        if IS_WINDOWS:  # Windows では、記録の file を確かめないので（設計書の 6章）、2つ目は確かめない
            self.cannot_open_to_stop()
            return
        # 別の作業フォルダで取っている dumpcap の番号を書いた記録（file は、この作業フォルダのもの）
        for operation in ("status", "stop"):
            with self.subTest(process="dumpcap", operation=operation):
                folder = self.folder("dumpcap-" + operation)
                file = os.path.join(folder, CAPTURE_FOLDER, os.path.basename(taken["file"]))
                write_state(folder, dict(taken, file=file, result=None), log="")
                result = success(run_main(operation, cwd=folder))
                self.assertEqual((result["capturing"], result["reason"]), (False, "other"))
                self.assertTrue(real_running(taken), "別の作業フォルダの dumpcap が、止められました")

    def cannot_open_to_stop(self):
        """Windows で、止める権限で開けないのに、まだ取っているときは、F16 にして、何も送らず、何も書かない（設計書の 4.7）。

        capture_is_running を、True を返すものに差し替え、記録の pid を、プロセスとしてない番号 4294967292
        （OpenProcess が開けない）にして、stop。F16（終了コード 1）で、message に RuntimeError と pid 4294967292 がある。
        引数の並びに -c がある subprocess.run は、呼ばれない。記録は、前と後で、同じバイトである。
        その後の status は、capturing が true。capture_is_running を False を返すものにすると、stop は成功で、
        reason は other で、結果が記録に入る。
        """
        folder = self.folder("cannot-open")
        path = self.stopped_record(folder, 4294967292)  # result は null。ログは空（最後の数の行がない）
        before = read_bytes(path)
        runs = RunSpy()
        with self.seam("capture_is_running", lambda state: True), runs:
            result = failure("F16", run_main("stop", cwd=folder))
        self.assertIn("RuntimeError", result["message"])
        self.assertIn("pid 4294967292", result["message"])
        self.assertEqual([cmd for cmd, options in runs.calls if isinstance(cmd, list) and "-c" in cmd], [],
                         "止める指示を送る小さな Python が、動かされました")
        self.assertEqual(read_bytes(path), before, "記録が、書き換わりました（stop_sent も result も、書きません）")
        with self.seam("capture_is_running", lambda state: True):
            self.assertIs(success(run_main("status", cwd=folder))["capturing"], True)
        with self.seam("capture_is_running", lambda state: False):
            result = success(run_main("stop", cwd=folder))
        self.assertEqual((result["capturing"], result["reason"]), (False, "other"))
        self.assertIsInstance(read_state(folder)["result"], dict, "結果が、記録に入っていません")

    def test_capture_is_running_checks_identity(self):
        """REQ-910、REQ-911：capture_is_running は、記録の dumpcap が動いていて、同じプロセスであるときだけ True を返す。"""
        writer = self.pipe()
        success(self.start_pipe(writer, "--duration", "30")[0])
        state = read_state(self.work)
        running = self.original("capture_is_running")
        self.assertIsInstance(state["identity"], int)  # 記録の identity は、整数（設計書の 3.10）
        self.assertNotIsInstance(state["identity"], bool)
        # 記録の番号のプロセスがないとき（動かして、終わるのを待ったプロセスの番号）
        probe = REAL_POPEN([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL)
        probe.wait(timeout=30)
        self.assertFalse(running(dict(state, pid=probe.pid)))
        self.assertFalse(running(dict(state, pid=self.sleeper().pid)))  # dumpcap でないプロセス
        self.assertFalse(running(dict(state, identity=state["identity"] + 1)))  # identity が違う
        # identity が 0。動いているプロセスの、起動した時刻（Linux の 22 番目の値。Windows の FILETIME）は 0 にならない。
        # 違う値を読むと（たとえば、いつも 0 になる、21 番目の値）、記録も確かめも 0 になって、True になる（設計書の 3.10）
        self.assertFalse(running(dict(state, identity=0)))
        self.assertFalse(running(dict(state, identity=str(state["identity"]))))  # 文字列の identity は、誤りにしない
        if not IS_WINDOWS:  # Windows では、file を確かめない（設計書の 6章）
            self.assertFalse(running(dict(state, file=os.path.join(self.work, CAPTURE_FOLDER, "other.pcapng"))))
        self.assertTrue(running(state))  # 両方が合うときだけ True
        if IS_WINDOWS:
            return
        # 終わって Z の状態の dumpcap（このプロセスの子で、os.waitpid で片付ける前）も False。
        # 書く側を閉じると、dumpcap は終わる。os.waitid の WNOWAIT で、片付けずに、終わったのを待つ
        writer.close()
        deadline = time.monotonic() + 10
        while os.waitid(os.P_PID, state["pid"], os.WEXITED | os.WNOWAIT | os.WNOHANG) is None:
            self.assertLess(time.monotonic(), deadline, "dumpcap が終わりません")
            time.sleep(0.02)
        with open("/proc/%d/stat" % state["pid"], encoding="ascii", errors="replace") as f:
            self.assertEqual(f.read().rsplit(")", 1)[1].split()[0], "Z")  # 確かに Z の状態である
        self.assertFalse(running(state))  # 片付けは、後片付け（os.waitpid）で行う

    def test_capture_results_are_one_line_json(self):
        """REQ-015、REQ-605：キャプチャを取る4つの操作の結果も、ASCII だけの1行の JSON で、8,000 文字以内。"""
        # ASCII だけの1行の JSON で、8,000 文字以内で、余分な空白がないことは、run と run_main が確かめる。
        # 失敗の項目の並び（設計書の 3.3）は、failure が確かめる。ここでは、どの結果も集めて、標準エラー出力が空なことを見る
        got = {}
        got["interfaces"] = run("interfaces", cwd=self.work)
        if IS_WINDOWS and not NPCAP:
            failure("F20", got["interfaces"])
        else:
            success(got["interfaces"])
        with self.seam("find_dumpcap", lambda tshark: None):
            got["interfaces F19"] = run_main("interfaces", cwd=self.work)
        failure("F19", got["interfaces F19"])
        writer = self.pipe()
        got["start"] = self.start_pipe(writer, "--duration", "30")[0]  # 同じプロセスの中でも、ResourceWarning が出ない
        success(got["start"])
        with self.no_capture():  # 取らないはずの start（設計書の 9.1 の安全）
            got["start F24"] = run_main("start", "--interface", writer.path, "--duration", "30", cwd=self.work)
        failure("F24", got["start F24"])
        with self.seam("list_interfaces", interfaces_returning(LO)), self.no_capture():
            got["start F22"] = run_main("start", "--interface", "nosuch0", "--duration", "30", cwd=self.folder("f22"))
        failure("F22", got["start F22"])
        got["status"] = run("status", cwd=self.work)
        got["status（同じプロセス）"] = run_main("status", cwd=self.work)
        writer.write(2)
        writer.settle()
        got["stop"] = run_main("stop", cwd=self.work)
        got["status（止めた後）"] = run("status", cwd=self.work)
        got["status --wait"] = run("status", "--wait", cwd=self.work)
        got["status --wait（同じプロセス）"] = run_main("status", "--wait", cwd=self.work)
        for name in ("status", "status（同じプロセス）", "stop", "status（止めた後）", "status --wait",
                     "status --wait（同じプロセス）"):
            success(got[name])
        got["stop F26"] = run("stop", cwd=self.folder("nothing"))
        failure("F26", got["stop F26"])
        broken = self.folder("broken")
        write_raw_state(broken, b"{")
        got["status F28"] = run("status", cwd=broken)
        got["status --wait F28"] = run_main("status", "--wait", cwd=broken)
        failure("F28", got["status F28"])
        failure("F28", got["status --wait F28"])
        for name, (code, result, err, line) in got.items():
            with self.subTest(name=name):
                self.assertEqual(err, "")


class CaptureFailureTest(CaptureBase):
    """キャプチャを取る操作の失敗のテスト（設計書の 9.4）。飛ばさない。多くは、偽の dumpcap か、差し替えで起こす。"""

    def test_capture_argument_errors(self):
        """REQ-905、REQ-907、REQ-602、REQ-904：引数の誤り（F1、F2）は、プロセスを1つも動かさずに断る。"""
        errors = [["start"],                                         # --interface がない
                  ["start", "--interface", "a", "--interface", "b"],  # --interface を2回
                  ["start", "--interface", "lo", "--duration", "abc"],
                  ["start", "--interface", "lo", "--wait"],
                  ["interfaces", "x"], ["stop", "x"], ["stop", "--wait"], ["status", "--all"], ["status", "--wait", "5"]]
        runs, popen = RunSpy(), self.no_capture()
        with runs, popen:
            for args in errors:
                with self.subTest(args=args):
                    result = failure("F1", run_main(*args, cwd=self.work))  # message の「使い方」も、failure が見る
                    if args.count("--interface") == 2:
                        self.assertIn("--interface", result["message"])
            for seconds in ("0", "601"):
                with self.subTest(duration=seconds):
                    result = failure("F2", run_main("start", "--interface", "lo", "--duration", seconds, cwd=self.work))
                    self.assertIn("--duration", result["message"])
        # F1 と F2 では、subprocess.run も subprocess.Popen も呼ばれず、作業フォルダに何もできない
        self.assertEqual(runs.calls, [])
        self.assertEqual((popen.calls, popen.passed), ([], []))
        self.assertEqual(os.listdir(self.work), [])
        # --duration 1 と 600 は、引数の誤りにならない。引数の後で確かめる F19 になることで分かる
        with self.seam("find_dumpcap", lambda tshark: None), self.no_capture():
            for seconds in ("1", "600"):
                with self.subTest(duration=seconds):
                    failure("F19", run_main("start", "--interface", "lo", "--duration", seconds, cwd=self.work))

    def test_dumpcap_missing(self):
        """REQ-917、REQ-918：dumpcap は、tshark と同じフォルダだけで探す。ないときは F19 で、確かめることを伝える。"""
        with self.seam("find_dumpcap", lambda tshark: None), self.no_capture():
            for args in (["interfaces"], ["start", "--interface", "lo", "--duration", "30"]):
                with self.subTest(args=args):
                    result = failure("F19", run_main(*args, cwd=self.work))
                    self.assertIn(os.path.dirname(result["tshark"]["path"]), result["message"])
                    self.assertIn("インストーラー" if IS_WINDOWS else "wireshark-common", result["message"])
        self.assertEqual(os.listdir(self.work), [])
        find = self.original("find_dumpcap")
        tools = self.folder("tools")
        tshark = write_file(tools, TSHARK_NAME)
        self.assertIsNone(find(tshark))  # tshark だけのとき
        dumpcap = write_file(tools, DUMPCAP_NAME)
        found = find(tshark)
        self.assertIsNotNone(found)
        self.assertEqual(os.path.normcase(os.path.abspath(found)), os.path.normcase(dumpcap))
        other = self.folder("tools-with-folder")
        tshark = write_file(other, TSHARK_NAME)
        os.mkdir(os.path.join(other, DUMPCAP_NAME))  # dumpcap という名前のフォルダ
        self.assertIsNone(find(tshark))

    def test_npcap_missing(self):
        """REQ-917：Npcap がないときは、取り始めずに F20 を返す。"""
        popen = self.no_capture()
        with RunSpy(listing="", returncode=2, stderr=NPCAP_TEXT), popen:
            failure("F20", run_main("interfaces", cwd=self.work))  # dumpcap_message がある（failure が見る）
            failure("F20", run_main("start", "--interface", "lo", "--duration", "30", cwd=self.work))
        self.assertEqual(popen.calls, [])
        self.assertEqual(os.listdir(self.work), [])  # ファイルも記録もできない
        # 一覧には名前があり、取り始めの偽物が、could not be initiated と wpcap.dll の両方を書いて終わるときも、F20（F22 ではない）
        folder = self.folder("npcap")
        popen = PopenSpy(self, fake=self.fake_dumpcap(message=NPCAP_CAPTURE_TEXT, code=1, starts=False))
        with RunSpy(listing=LO_LIST), popen:
            failure("F20", run_main("start", "--interface", "lo", "--duration", "30", cwd=folder))
        self.assertTrue(popen.calls)
        self.assertEqual(captures_in(os.path.join(folder, CAPTURE_FOLDER)), [])  # 押さえたファイルは消える
        self.assertFalse(os.path.exists(state_path(folder)))  # 記録は書かれない

    def test_no_permission(self):
        """REQ-917：取る権限がないときは、F21 で、確かめることを伝える。権限を変えるコマンドは、動かさない。"""
        runs = RunSpy(listing=LO_LIST)
        with runs, PopenSpy(self, fake=self.fake_dumpcap(message=PERMISSION_TEXT, code=1, starts=False)):
            result = failure("F21", run_main("start", "--interface", "lo", "--duration", "30", cwd=self.work))
        if IS_WINDOWS:
            self.assertIn("Npcap", result["message"])
        else:
            self.assertIn("wireshark", result["message"])
            self.assertTrue("setcap" in result["message"] or "getcap" in result["message"], result["message"])
        # subprocess.run に渡されたのは、tshark --version と dumpcap -D -M だけ（権限を変えるコマンドは、動かさない）
        names = {(os.path.splitext(os.path.basename(str(cmd[0])))[0].lower(), tuple(cmd[1:])) for cmd, options in runs.calls}
        self.assertEqual(names, {("tshark", ("--version",)), ("dumpcap", ("-D", "-M"))})

    def test_no_such_interface(self):
        """REQ-917、REQ-904、REQ-905：一覧の名前と1文字も違わないときだけ取る。違えば、何も作らずに F22 を返す。"""
        fifo = self.pipe()  # テストが作った FIFO（Windows では、名前付きパイプ）
        names = ["any", "TCP@127.0.0.1:9", "rpcap://h/eth0", "-", fifo.path, "LO", "lo "]
        popen = self.no_capture()  # 実装に誤りがあっても、本物の dumpcap に、any などで取らせない（設計書の 9.1）
        with self.seam("list_interfaces", interfaces_returning(LO, ETH0)), popen:
            for name in names:
                with self.subTest(interface=name):
                    result = failure("F22", run_main("start", "--interface", name, "--duration", "30", cwd=self.work))
                    self.assertNotIn("dumpcap_message", result)
        self.assertEqual(popen.calls, [])
        self.assertEqual(os.listdir(self.work), [])  # ファイルも記録もできない
        # 一覧にある名前で、dumpcap が、口がないという文を書いて終わる（一覧を取った後に、口が消えたとき）
        for text in GONE_TEXTS:
            with self.subTest(message=text):
                folder = self.folder("gone-%d" % len(self.folders))
                got, spy = self.start_fake(self.fake_dumpcap(message=text, code=1, starts=False),
                                           "--interface", "eth0", "--duration", "30", cwd=folder,
                                           interfaces=(LO, ETH0))
                self.assertIn("dumpcap_message", failure("F22", got))

    def test_bad_capture_filter_is_refused(self):
        """REQ-914：取る条件の書き方が誤っているときは、取り始めずに、F23 を返す。"""
        got, spy = self.start_fake(self.fake_dumpcap(message=FILTER_TEXT, code=1, starts=False),
                                   "--interface", "lo", "--capture-filter", "udp prt 53", "--duration", "30")
        failure("F23", got)  # dumpcap_message がある（failure が見る）
        self.assertTrue(spy.calls)
        self.assertFalse(os.path.exists(state_path(self.work)))  # 記録は書かれない
        self.assertEqual(captures_in(os.path.join(self.work, CAPTURE_FOLDER)), [])  # 押さえたファイルは消える

    def test_unexpected_dumpcap_failure(self):
        """REQ-016、REQ-017：dumpcap の思わぬ誤りは、F27（終了コード 1）で、dumpcap のメッセージを添える。"""
        got, spy = self.start_fake(self.fake_dumpcap(message="boom\n", code=1, starts=False),
                                   "--interface", "lo", "--duration", "30", cwd=self.folder("boom"))
        self.assertEqual(failure("F27", got)["dumpcap_message"], "boom")
        # dumpcap を動かせない（OSError）。文字列1つだけで作った OSError なので、種類は OSError そのもの
        spy = PopenSpy(self, error=lambda call: OSError("dumpcap を動かせません（テストの偽物）"))
        with self.seam("list_interfaces", interfaces_returning(LO)), spy:
            result = failure("F27", run_main("start", "--interface", "lo", "--duration", "30",
                                             cwd=self.folder("oserror")))
        self.assertNotIn("dumpcap_message", result)
        self.assertIn("OSError", result["message"])
        # 覚えた呼び出しは、Linux では1回、Windows では2回（CREATE_BREAKAWAY_FROM_JOB を外して、もう1回。設計書の 3.7）
        self.assertEqual(len(spy.calls), 2 if IS_WINDOWS else 1)
        if IS_WINDOWS:
            # Windows：CREATE_BREAKAWAY_FROM_JOB を付けたときだけ PermissionError（winerror 5）を起こす。2回目で取り始める
            def refuse(call):
                if call.kwargs.get("creationflags", 0) & subprocess.CREATE_BREAKAWAY_FROM_JOB:
                    return PermissionError(13, "アクセスが拒否されました。", None, 5)
                return None

            spy = PopenSpy(self, fake=self.fake_dumpcap(), error=refuse)
            with self.seam("list_interfaces", interfaces_returning(LO)), spy:
                success(run_main("start", "--interface", "lo", "--duration", "30", cwd=self.folder("breakaway")))
            self.assertEqual(len(spy.calls), 2)
            flags = spy.calls[1].kwargs.get("creationflags", 0)
            self.assertFalse(flags & subprocess.CREATE_BREAKAWAY_FROM_JOB)
            self.assertTrue(flags & subprocess.CREATE_NO_WINDOW)
            self.assertTrue(flags & subprocess.CREATE_NEW_PROCESS_GROUP)
        # 動かした dumpcap の見分ける値（identity）を読めないとき（process_identity が None を返す。設計書の 4.6 の 9、9.1）。
        # 偽の dumpcap は、File: の行を書いた後、キャプチャのファイルを書かずに待ち続ける。スクリプトが止めないと、終わらない。
        # F27 で、dumpcap_message はない（3.9）。偽の dumpcap は、スクリプトが Popen.kill と Popen.wait で片付ける（4.6）。
        # 押さえた 0 バイトのファイルは消え、記録は書かれない
        folder = self.folder("no-identity")
        fake = self.fake_dumpcap(keep_running=True, writes_capture=False)
        with self.seam("process_identity", lambda pid: None):
            got, spy = self.start_fake(fake, "--interface", "lo", "--duration", "30", cwd=folder)
        result = failure("F27", got)  # 結果に tshark がある（failure が見る）
        self.assertNotIn("dumpcap_message", result)
        self.assertIn("確かめられません", result["message"])
        # 偽の dumpcap を動かした呼び出しは1つだけで、覚えた呼び出しの最後のもの。覚えた呼び出しは、Linux では1回、
        # Windows では1回か2回（OS が CREATE_BREAKAWAY_FROM_JOB を断ると、断られた1回目と、もう1回。設計書の 3.7）
        self.assertFalse(child_running(self.started_once(spy)), "偽の dumpcap が、まだ動いています")
        self.assertEqual(captures_in(os.path.join(folder, CAPTURE_FOLDER)), [])  # 押さえたファイルは、消えている
        self.assertFalse(os.path.exists(state_path(folder)))  # 記録は、書かれていない

    def test_broken_state_file(self):
        """REQ-910、REQ-911：記録が読めないときは、start、stop、status は F28。調べる操作は、記録の誤りを無視する。

        読めない記録は、{ とだけ書いたもの、項目が欠けたもの、JSON の配列、STATE_BYTES より大きいもの（設計書の 3.8、3.10）。
        ちょうど STATE_BYTES バイトの記録は、読める記録である（STATE_BYTES バイトより長いときだけ、読めない）。
        項目はそろっているが、値の形が違う記録は、読める記録である。file が文字列でなければ、キャプチャのファイルはないものとし、
        result が null でなければ（{} でも、[] や 5 でも）、結果が入っているとする（設計書の 3.10、4.7 の 2）。
        """
        folder = os.path.join(self.work, CAPTURE_FOLDER)
        os.makedirs(folder)
        capture = shutil.copy(NORMAL, os.path.join(folder, "tcp_normal.pcap"))
        analyses = [["overview", capture], ["list", capture], ["detail", capture, "--frames", "1"]]
        baseline = [run(*args, cwd=self.work)[3] for args in analyses]  # 記録がないときの結果
        missing = without(make_state(capture, 0), "pid")  # 項目が欠けた記録（pid がない）
        # STATE_BYTES より大きい記録：項目のそろった記録の後ろに、空白を足して、STATE_BYTES + 1 バイトにしたもの
        whole = json.dumps(make_state(capture, 0)).encode("ascii")
        too_big = whole + b" " * (self.constant("STATE_BYTES") + 1 - len(whole))
        for content in (b"{", json.dumps(missing).encode("ascii"), b"[]", too_big):
            with self.subTest(record=content[:30], size=len(content)):
                path = write_raw_state(self.work, content)
                # start は、同じプロセスの中で、取る呼び出しを断る差し替えをして動かす。
                # 実装に誤りがあっても、本物の dumpcap が lo で取り始めることはない（設計書の 9.1 の安全）
                with self.no_capture() as popen:
                    failure("F28", run_main("start", "--interface", "lo", "--duration", "30", cwd=self.work))
                self.assertEqual(popen.calls, [])
                for args in (["stop"], ["status"]):
                    failure("F28", run(*args, cwd=self.work))  # 結果に tshark はない
                for args, line in zip(analyses, baseline):
                    got = run(*args, cwd=self.work)
                    success(got)
                    self.assertEqual(got[3], line)
                self.assertEqual(read_bytes(path), content)  # 記録は、書き換わっていない
        # 値の形が違う、止まった記録（result は null。記録の dumpcap は、動いていない）。file が整数の 1 と、true。
        # スクリプトの標準入出力を、開いているファイルの番号として扱わない（file を、開く関数に渡さない）。
        # 標準出力が閉じても分かるように、別のプロセスで動かす。記録は、動かすたびに置き直す
        sleeper = self.sleeper()  # dumpcap でないので、本物の capture_is_running は False
        for value in (1, True):
            for operation in ("status", "stop"):
                with self.subTest(file=value, operation=operation):
                    write_state(self.work, dict(make_state(capture, sleeper.pid), file=value), log="")
                    result = success(run(operation, cwd=self.work))
                    self.assertEqual((result["capturing"], result["reason"], result["packets"], result["cut"]),
                                     (False, "other", 0, False))
        self.assert_left_running(sleeper, "dumpcap でないプロセスが、止められました")
        # ちょうど STATE_BYTES バイトの記録（項目のそろった、止まった記録の後ろに、空白を足したもの）は、読める記録である。
        # STATE_BYTES バイトより長いときだけ、読めない（設計書の 3.10）。status と stop は、F28 でなく、成功する。
        # status は結果を記録に入れるので、動かすたびに、記録を置き直す
        padded = json.dumps(make_state(capture, sleeper.pid)).encode("ascii")
        exact = padded + b" " * (self.constant("STATE_BYTES") - len(padded))
        self.assertEqual(len(exact), self.constant("STATE_BYTES"))
        for operation in ("status", "stop"):
            with self.subTest(record="ちょうど STATE_BYTES バイト", operation=operation):
                write_raw_state(self.work, exact)
                write_file(os.path.join(self.work, CAPTURE_FOLDER), LOG_NAME)  # 空のログ
                result = success(run(operation, cwd=self.work))
                self.assertIs(result["capturing"], False)
        self.assert_left_running(sleeper, "dumpcap でないプロセスが、止められました")
        # result が {} の記録は、結果が入っているとする。ない項目は null で、reason が5つのどれでもないときの文になる。
        # stop は、初めに「キャプチャは、もう止まっています。」を付ける（設計書の 4.7 の 2、4.8 の 4）
        stopped = "キャプチャは、止まっています。"
        write_state(self.work, dict(make_state(capture, sleeper.pid), result={}), log="")
        result = success(run_main("status", cwd=self.work))
        self.assertIs(result["capturing"], False)
        self.assertEqual(result["message"], stopped)
        self.assertEqual([result[name] for name in ("stopped_at", "reason", "packets", "dropped", "cut")], [None] * 5)
        result = success(run_main("stop", cwd=self.work))
        self.assertIs(result["capturing"], False)
        self.assertTrue(result["message"].startswith(ALREADY), result["message"])
        self.assertEqual(result["message"], ALREADY + stopped)
        # result が、オブジェクトでないもの（[] と 5）と、reason が文字列でなく、cut が JSON の true でないもの。
        # どれも、結果が入っているとする（null でない）。reason が5つのどれでもないので、文は「キャプチャは、止まっています。」で、
        # cut が true でないので、切れている文は足さない。オブジェクトでなければ、どの項目もないので、null である
        # （設計書の 3.10、4.7 の 2、4.8 の 4）
        names = ("stopped_at", "reason", "packets", "dropped", "cut")
        for value in ([], 5, {"reason": ["x"], "cut": "yes"}):
            with self.subTest(result=value):
                write_state(self.work, dict(make_state(capture, sleeper.pid), result=value), log="")
                result = success(run_main("status", cwd=self.work))
                self.assertIs(result["capturing"], False)
                self.assertEqual(result["message"], stopped)
                if not isinstance(value, dict):
                    self.assertEqual([result[name] for name in names], [None] * 5)
                result = success(run_main("stop", cwd=self.work))
                self.assertIs(result["capturing"], False)
                self.assertEqual(result["message"], ALREADY + stopped)
                if not isinstance(value, dict):
                    self.assertEqual([result[name] for name in names], [None] * 5)
        self.assert_left_running(sleeper, "dumpcap でないプロセスが、止められました")

    def test_capture_folder_cannot_be_created(self):
        """REQ-915：作業フォルダに、キャプチャのフォルダを作れないときは、F29 を返す。番号を変えて試し続けない。"""
        blocker = write_file(self.work, CAPTURE_FOLDER, b"not a folder\n")  # wireshark-captures という名前のふつうのファイル
        popen = self.no_capture()
        with self.seam("list_interfaces", interfaces_returning(LO)), popen:
            began = time.monotonic()
            failure("F29", run_main("start", "--interface", "lo", "--duration", "30", cwd=self.work))
            self.assertLess(time.monotonic() - began, 5)  # すぐに返る
        self.assertEqual(popen.calls, [])
        # 記録の場所が os.path.exists でないので、記録はないとする（設計書の 3.10）
        failure("F26", run_main("stop", cwd=self.work))
        self.assertIs(success(run_main("status", cwd=self.work))["capturing"], False)
        self.assertEqual(read_bytes(blocker), b"not a folder\n")
        self.assertEqual(os.listdir(self.work), [CAPTURE_FOLDER])

    def test_nothing_to_stop(self):
        """REQ-908：この作業フォルダで、まだ取っていないときの stop は、F26。何も作らない。"""
        failure("F26", run("stop", cwd=self.work))  # 結果に tshark はない
        self.assertEqual(os.listdir(self.work), [])

    def test_record_paths_are_not_followed(self):
        """REQ-603、REQ-909、REQ-911：記録の file の場所そのものは開かない。ログは、最後の LOG_BYTES バイトだけを読む。

        読むために開くのは、記録のあるフォルダ（wireshark-captures/）と、記録の file の名前の部分をつないだ場所だけで、
        大きさは、開いたものから決める（設計書の 3.10 の、読むために開くときの決まり）。記録は、テストが書く（設計書の 9.1）。
        記録の dumpcap は、眠るだけのプロセスにする（dumpcap でないので、本物の capture_is_running は False。6章）。
        status は結果を記録に入れるので、status のたびに、result が null の記録を置き直す。
        名前付きパイプの場合は、別のプロセスで、時間の上限を 10 秒にして動かす。開くところで止まる誤りがあっても、
        テストは止まらず、時間切れのときは、そのプロセスを止めて、失敗にする（run）。
        """
        sleeper = self.sleeper()
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        # 作業フォルダの外の、パケットのブロックが3つの pcapng。名前は、後で wireshark-captures/ に置くものと同じ
        three = write_file(outside, FIXED_NAME, EMPTY_PCAPNG + b"".join(epb(frame(n)) for n in range(3)))
        three_bytes = read_bytes(three)
        captures = os.path.join(self.work, CAPTURE_FOLDER)
        with self.subTest(case="記録の file が、作業フォルダの外の pcapng"):
            self.stopped_record(self.work, sleeper.pid, capture=three)  # ログは空
            result = success(run_main("status", cwd=self.work))
            self.assertEqual((result["capturing"], result["reason"], result["packets"], result["cut"]),
                             (False, "other", 0, False))
            self.assertEqual(read_bytes(three), three_bytes)  # 外の pcapng は、変わっていない
        with self.subTest(case="記録の file が、作業フォルダの外の 1,000 バイト以上の pcapng（大きさの決まりまで進む）"):
            # ログに最後の数の行があり、size_limit_kb は 1、stop_sent は false。新しい作業フォルダの wireshark-captures/ には、
            # 同じ名前のものを置かない。大きさは、記録のあるフォルダの場所で開いたものから決め、開くものがなければ 0 なので
            # （設計書の 3.10、4.7）、大きさの決まり（size_limit）には当たらない。長さの決まりにも当たらない（取り始めは今）
            big_outside = os.path.join(self.tmp, "outside-big")
            os.makedirs(big_outside)
            big = write_file(big_outside, FIXED_NAME, EMPTY_PCAPNG + epb(frame(1, 1300)))
            self.assertGreaterEqual(os.path.getsize(big), 1000)
            big_bytes = read_bytes(big)
            folder = self.folder("outside-big-record")
            os.makedirs(os.path.join(folder, CAPTURE_FOLDER))
            write_state(folder, dict(make_state(big, sleeper.pid), size_limit_kb=1), log=closed_log(big, 1))
            result = success(run_main("status", cwd=folder))
            self.assertEqual((result["capturing"], result["reason"], result["packets"], result["cut"]),
                             (False, "other", 0, False))
            self.assertEqual(read_bytes(big), big_bytes)  # 外の pcapng は、変わっていない
        with self.subTest(case="wireshark-captures/ に、同じ名前の pcapng（パケットのブロックが2つ）"):
            self.stopped_record(self.work, sleeper.pid, capture=three)
            write_file(captures, FIXED_NAME, EMPTY_PCAPNG + epb(frame(0)) + epb(frame(1)))
            result = success(run_main("status", cwd=self.work))
            self.assertEqual((result["capturing"], result["packets"]), (False, 2))
            self.assertEqual(read_bytes(three), three_bytes)
        with self.subTest(case="LOG_BYTES より大きいログ"):
            # 初めに、LOG_BYTES バイトより多い、ほかの行を書き、終わりに、取りこぼしの数が 3 の、最後の数の行を書く
            size = self.constant("LOG_BYTES")
            log = (("x" * 99 + "\n") * (size // 100 + 1) + "Packets captured: 2\n"
                   + "Packets received/dropped on interface 'lo': 2/3 (pcap:3/dumpcap:0/flushed:0/ps_ifdrop:0) (40.0%)\n")
            self.assertGreater(len(log.encode("utf-8")), size)
            self.stopped_record(self.work, sleeper.pid, capture=three, log=log)
            result = success(run_main("status", cwd=self.work))
            self.assertIs(result["capturing"], False)
            self.assertEqual(result["dropped"], 3)
        if not hasattr(os, "mkfifo"):  # 名前付きパイプを作れない OS（Windows）では、ここまで
            self.assert_left_running(sleeper, "dumpcap でないプロセスが、止められました")
            return
        # 作業フォルダの外の名前付きパイプ。名前は FIXED_NAME（wireshark-captures/ には、この名前のものを置かない）
        fifo_folder = os.path.join(self.tmp, "outside-fifo")
        os.makedirs(fifo_folder)
        outside_fifo = os.path.join(fifo_folder, FIXED_NAME)
        os.mkfifo(outside_fifo)
        # 調べる操作の確かめ（設計書の 3.10 の 1〜4）のための、作業フォルダの外の名前付きパイプ。名前は、調べる写し
        # （tcp_normal.pcap）と同じにする。名前の部分が同じなので、記録は、名前の比べで先へ進まず、確かめの全部を通る
        analysed_fifo = os.path.join(fifo_folder, "tcp_normal.pcap")
        os.mkfifo(analysed_fifo)

        def place(case, folder):
            """場合ごとに、新しい作業フォルダに、記録とログを置く。"""
            here = os.path.join(folder, CAPTURE_FOLDER)
            if case == "a":  # 記録の file が、作業フォルダの外の名前付きパイプ
                self.stopped_record(folder, sleeper.pid, capture=outside_fifo)
            elif case == "b":  # 記録の file の名前の部分と同じ名前の、名前付きパイプ（記録のあるフォルダ）
                self.stopped_record(folder, sleeper.pid)
                os.mkfifo(os.path.join(here, FIXED_NAME))
            elif case == "c":  # .capture.log が、名前付きパイプ
                self.stopped_record(folder, sleeper.pid)
                os.remove(os.path.join(here, LOG_NAME))
                os.mkfifo(os.path.join(here, LOG_NAME))
            else:  # (d) .capture.json そのものが、名前付きパイプ。ログは空
                os.makedirs(here)
                os.mkfifo(state_path(folder))
                write_file(here, LOG_NAME)

        for case in ("a", "b", "c", "d"):
            for operation in ("status", "stop"):
                with self.subTest(fifo=case, operation=operation):
                    folder = self.folder("fifo-%s-%s" % (case, operation))
                    place(case, folder)
                    got = run(operation, cwd=folder, timeout=10)
                    if case == "d":
                        failure("F28", got)  # 結果に tshark はない
                        continue
                    result = success(got)
                    self.assertIs(result["capturing"], False)
                    if case in ("a", "b"):
                        self.assertEqual(result["packets"], 0)
        with self.subTest(fifo="d", operation="start"):
            # 記録を読む所で断る（設計書の 4.6 の 2）。別のプロセスで、取る呼び出しを、どれも断る差し替えをして動かす（DRIVER）
            folder = self.folder("fifo-d-start")
            place("d", folder)
            got = run_driven(self.driver(), "start", "--interface", "lo", "--duration", "30", cwd=folder)
            failure("F28", got)
            self.assertNotIn(DRIVER_REFUSED, got[2])  # 取る呼び出しは、されていない
        # 調べる操作も、時間切れにならず、記録がないときと同じ結果である。
        # (a) の記録の file は、調べる写しと同じ名前の、外の名前付きパイプ（analysed_fifo）
        for case, name in (("d", ".capture.json が名前付きパイプ"),
                           ("a", "記録の file が、調べる写しと同じ名前の、外の名前付きパイプ")):
            with self.subTest(case=name, operation="overview"):
                folder = self.folder("fifo-overview-" + case)
                os.makedirs(os.path.join(folder, CAPTURE_FOLDER))
                copy = shutil.copy(NORMAL, os.path.join(folder, CAPTURE_FOLDER, "tcp_normal.pcap"))
                first = run("overview", copy, cwd=folder, timeout=10)  # 記録がないときの結果
                success(first)
                baseline = first[3]
                if case == "d":
                    os.mkfifo(state_path(folder))
                else:
                    self.assertEqual(os.path.basename(analysed_fifo), os.path.basename(copy))
                    self.stopped_record(folder, sleeper.pid, capture=analysed_fifo)
                got = run("overview", copy, cwd=folder, timeout=10)
                success(got)
                self.assertEqual(got[3], baseline)
        self.assert_left_running(sleeper, "dumpcap でないプロセスが、止められました")

    def test_log_and_temporary_record_links_are_not_followed(self):
        """REQ-603、REQ-915：ログの場所に、ふつうのファイルでないものがあれば、start は開かずに F29。一時の記録のリンクもたどらない。

        ログと、記録の一時のファイルは、シンボリックリンクをたどらずに開く（設計書の 3.10）。start は、同じプロセスの中で、
        list_interfaces を lo を返すものに差し替え、取る subprocess.Popen を、どの呼び出しも断る形（no_capture）にして動かす。
        名前付きパイプのログは、テストが、読み書きの両方で開いたままにしておく（ふつうに開くスクリプトでも、止まらないため）。
        """
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        keep = write_file(outside, "keep.txt", b"keep")  # 作業フォルダの外のファイル
        cases = []  # (名前, 作業フォルダ, ログの場所のものが変わっていないかを返す関数)

        def prepare(name):
            folder = self.folder(name)
            os.makedirs(os.path.join(folder, CAPTURE_FOLDER))
            return folder, os.path.join(folder, CAPTURE_FOLDER, LOG_NAME)

        link_folder, link_log = prepare("log-link")
        linked = self.symlink(keep, link_log)  # (1) 外のファイルへのシンボリックリンク（作れるときだけ）

        def link_unchanged():
            """(1) のリンクが、リンクのまま、外のファイルを指しているか。

            リンクの文字（os.readlink）では比べない。Windows の os.readlink は、絶対の場所のリンクに、\\\\?\\ を付けて返す。
            """
            try:
                return os.path.islink(link_log) and os.path.samefile(link_log, keep)
            except OSError:
                return False

        if linked:
            cases.append(("(1) シンボリックリンク", link_folder, link_unchanged))
        if hasattr(os, "mkfifo"):  # (2) 名前付きパイプ（作れる OS だけ）
            fifo_folder, fifo_log = prepare("log-fifo")
            os.mkfifo(fifo_log)
            held = os.open(fifo_log, os.O_RDWR)
            self.addCleanup(os.close, held)
            cases.append(("(2) 名前付きパイプ", fifo_folder, lambda: stat.S_ISFIFO(os.lstat(fifo_log).st_mode)))
        folder_folder, folder_log = prepare("log-folder")  # (3) フォルダ（どの OS でも）
        os.makedirs(folder_log)
        cases.append(("(3) フォルダ", folder_folder,
                      lambda: os.path.isdir(folder_log) and not os.path.islink(folder_log)))
        for name, folder, unchanged in cases:
            with self.subTest(log=name):
                # 外のファイルは、場合ごとに、元の中身に戻す（前の場合の誤りで、この場合が失敗に見えないように）
                write_file(outside, "keep.txt", b"keep")
                popen = self.no_capture()
                with self.seam("list_interfaces", interfaces_returning(LO)), popen:
                    failure("F29", run_main("start", "--interface", "lo", "--duration", "30", cwd=folder))
                self.assertEqual(popen.calls, [], "subprocess.Popen で、dumpcap を動かそうとしました")
                self.assertTrue(unchanged(), "ログの場所のものが、変わりました")
                self.assertEqual(read_bytes(keep), b"keep", "作業フォルダの外のファイルが、書き換わりました")
                captures = os.path.join(folder, CAPTURE_FOLDER)
                self.assertEqual(captures_in(captures), [])  # 押さえた 0 バイトのファイルは、消えている
                self.assertFalse(os.path.lexists(state_path(folder)), "記録ができました")
        if not linked:
            return
        with self.subTest(case="記録の一時のファイルの名前に、外のファイルへのシンボリックリンク"):
            write_file(outside, "keep.txt", b"keep")  # 上の確かめが失敗していても、ここは、元の中身から確かめる
            os.remove(link_log)
            sleeper = self.sleeper()
            path = self.stopped_record(link_folder, sleeper.pid)  # 止まった記録と、空のログ
            temporary = os.path.join(link_folder, CAPTURE_FOLDER, "%s.%d.tmp" % (STATE_NAME, os.getpid()))
            self.assertTrue(self.symlink(keep, temporary))
            result = success(run_main("status", cwd=link_folder))
            self.assertIs(result["capturing"], False)
            self.assertEqual(read_bytes(keep), b"keep", "一時のファイルの名前のリンクを、たどって書きました")
            self.assertFalse(os.path.islink(path), ".capture.json が、シンボリックリンクに置き換わりました")
            self.assertTrue(stat.S_ISREG(os.lstat(path).st_mode))
            self.assertIsInstance(read_state(link_folder)["result"], dict, "結果が、記録に入っていません")
            self.assertFalse(os.path.lexists(temporary), "一時のファイル（またはリンク）が残っています")
            self.assert_left_running(sleeper, "dumpcap でないプロセスが、止められました")

    def test_record_that_cannot_be_rewritten(self):
        """REQ-908、REQ-909：記録を書けなくても、status と stop は結果を返し、start は F29 にする（設計書の 3.10）。

        記録を書き換えられない作業フォルダは、一時の記録の名前（.capture.json.<os.getpid()>.tmp）に、中にファイルのある
        フォルダを置いて作る（設計書の 9.1。権限では作らない）。どの場合も、同じプロセスの中で動かす（os.getpid() が同じ）。
        初めに、止まった記録（result は null、stop_sent は false、pid は眠るだけのプロセス）と、空のログと、
        記録の file の名前の、パケットのブロックが2つの pcapng を置く。
        """
        sleeper = self.sleeper()
        cases = ["(1) status", "(2) stop"] + (["(3) 止める指示を送る stop"] if IS_LINUX else []) + ["(4) start"]
        for number, case in enumerate(cases):
            with self.subTest(case=case):
                folder = self.folder("unwritable-%d" % number)
                captures = os.path.join(folder, CAPTURE_FOLDER)
                path = self.stopped_record(folder, sleeper.pid)
                capture = write_file(captures, FIXED_NAME, EMPTY_PCAPNG + epb(frame(0)) + epb(frame(1)))
                blocker = os.path.join(captures, "%s.%d.tmp" % (STATE_NAME, os.getpid()))
                os.makedirs(blocker)
                write_file(blocker, "inside.txt", b"x")  # フォルダの中のファイル（os.remove でも、消せない）
                before = read_bytes(path)
                if case.startswith(("(1)", "(2)")):
                    operation = "status" if case.startswith("(1)") else "stop"
                    code, result, err, line = run_main(operation, cwd=folder)
                    result = success((code, result))
                    self.assertEqual((result["capturing"], result["reason"], result["packets"]), (False, "other", 2))
                    if operation == "stop":  # 結果が記録に入らなかったので、作って返した
                        self.assertFalse(result["message"].startswith(ALREADY), result["message"])
                    self.assertEqual(err, "")  # F16 にならず、何も書かない
                elif case.startswith("(3)"):
                    def closed():  # 止める指示が届いて、dumpcap が止まったことにする
                        write_file(captures, LOG_NAME, closed_log(capture, 2).encode("utf-8"))

                    kills = KillSpy(folder, sleeper.pid, real=False, on_sigint=closed)
                    with self.seam("capture_is_running", lambda state: True), self.seam("STOP_GRACE", 0.05), \
                            self.kill_seam(kills):
                        result = success(run_main("stop", cwd=folder))
                    # 記録に書けなくても、この stop が送ったので、理由は stop
                    self.assertEqual((result["capturing"], result["reason"]), (False, "stop"))
                    self.assertEqual(kills.calls, [(sleeper.pid, signal.SIGINT)])
                else:
                    got, spy = self.start_fake(self.fake_dumpcap(keep_running=True),
                                               "--interface", "lo", "--duration", "30", cwd=folder)
                    failure("F29", got)  # 新しいキャプチャの記録を書けない（4.6 の 11）。結果に tshark がある
                    # 偽の dumpcap を動かした呼び出しは1つだけ。覚えた呼び出しは、Linux では1回、Windows では1回か2回
                    # （test_unexpected_dumpcap_failure と同じ。設計書の 3.7）
                    self.assertFalse(child_running(self.started_once(spy)), "偽の dumpcap が、まだ動いています")
                self.assertEqual(read_bytes(path), before, "記録が、書き換わりました")
                self.assert_left_running(sleeper, "dumpcap でないプロセスが、止められました")

    def test_capture_only_on_windows_and_linux(self):
        """REQ-012、REQ-908：Linux と Windows のほかの OS では、start は、何も読まず、何も作らずに F30 で断る。"""
        # 先に、別の作業フォルダで、パイプから本物の dumpcap に取らせる（差し替える前は、True を返す記録）
        other = self.folder("other")
        writer = self.pipe()
        success(self.start_pipe(writer, "--duration", "30", cwd=other)[0])
        taken = read_state(other)
        self.assertTrue(real_running(taken))
        broken = self.folder("broken")
        broken_path = write_raw_state(broken, b"{")
        sleeper = self.sleeper()
        sleeping = self.folder("sleeping")
        write_state(sleeping, make_state(os.path.join(sleeping, CAPTURE_FOLDER, FIXED_NAME), sleeper.pid), log="")
        listed, found = [], []
        runs, popen = RunSpy(), self.no_capture()
        with mock.patch.object(sys, "platform", "darwin"):
            with runs, popen, self.seam("list_interfaces", lambda dumpcap: listed.append(dumpcap) or []), \
                    self.seam("find_dumpcap", lambda tshark: found.append(tshark)):
                result = failure("F30", run_main("start", "--interface", "lo", "--duration", "30", cwd=self.work))
                self.assertIn("darwin", result["message"])  # かっこの中は、sys.platform の値
                self.assertNotIn("dumpcap_message", result)
                # 記録を読む前に断る。壊れた記録を置いても F30 で、記録は書き換わらない
                failure("F30", run_main("start", "--interface", "lo", "--duration", "30", cwd=broken))
            self.assertEqual(runs.calls, [])
            self.assertEqual((popen.calls, popen.passed), ([], []))
            self.assertEqual((listed, found), ([], []))
            self.assertEqual(os.listdir(self.work), [])  # wireshark-captures/ もできない
            self.assertEqual(read_bytes(broken_path), b"{")
            # capture_is_running は、いつも False（取らせた記録でも）
            self.assertFalse(real_running(taken))
            # 記録のない作業フォルダでは、stop は F26、status は成功で、capturing は false
            failure("F26", run_main("stop", cwd=self.work))
            self.assertIs(success(run_main("status", cwd=self.work))["capturing"], False)
            # dumpcap でないプロセスの番号を書いた記録の stop は、成功で、何も送らない。
            # 止める指示を送っておらず（stop_sent は false）、ログが空で最後の数の行がないので、reason は other（設計書の 4.7）
            result = success(run_main("stop", cwd=sleeping))
            self.assertEqual((result["capturing"], result["reason"]), (False, "other"))
            self.assert_left_running(sleeper, "dumpcap でないプロセスが、止められました")
        # 後片付け：sys.platform を戻した（with を出た）後に、本物の dumpcap を、取らせた作業フォルダの stop で止める。
        # time.sleep のプロセスは、テストの後片付けが止める
        writer.settle()
        success(run_main("stop", cwd=other))

    def test_too_long_start_is_refused_before_capturing(self):
        """REQ-605、REQ-906：成功の結果が 8,000 文字を超えるときは、dumpcap を動かす前に、何も作らずに F17 を返す。"""
        condition = ("udp port 9 or " * 300)[:4000]  # 4,000 文字の取る条件
        before = snapshot(self.work)
        got, spy = self.start_fake(self.fake_dumpcap(), "--interface", "lo", "--duration", "30",
                                   "--capture-filter", condition)
        result = failure("F17", got)
        self.assertEqual(list(result), ["ok", "message"])  # 設計書の 3.8 の短い失敗の結果
        self.assertEqual(spy.calls, [])
        self.assertEqual(snapshot(self.work), before)  # wireshark-captures/ もできない

    def test_capture_messages_explain_what_to_check(self):
        """REQ-017、REQ-917：キャプチャを取る操作の失敗（F19〜F30）は、起きたことと確かめることを、日本語の文で伝える。"""
        start = ["start", "--interface", "lo", "--duration", "30"]
        sleeper = self.sleeper()

        def f19():
            with self.seam("find_dumpcap", lambda tshark: None):
                return run_main("interfaces", cwd=self.folder("f19"))

        def f20():
            with RunSpy(listing="", returncode=2, stderr=NPCAP_TEXT):
                return run_main("interfaces", cwd=self.folder("f20"))

        def by_fake(text):
            return lambda: self.start_fake(self.fake_dumpcap(message=text, code=1, starts=False), *start[1:],
                                           cwd=self.folder("fake-%d" % len(self.folders)))[0]

        # 取らないはずの start は、どれも、取る呼び出しを断る差し替え（no_capture）の中で動かす。
        # 実装に誤りがあっても、本物の dumpcap が lo などで取り始めることはない（設計書の 9.1 の安全）
        def f22():
            with self.seam("list_interfaces", interfaces_returning(LO)), self.no_capture():
                return run_main("start", "--interface", "nosuch0", "--duration", "30", cwd=self.folder("f22"))

        def capturing(*args):  # 「取っている」記録（result が null で、ログに最後の数の行がない）を置いて動かす
            folder = self.folder("capturing-%d" % len(self.folders))
            os.makedirs(os.path.join(folder, CAPTURE_FOLDER))
            capture = shutil.copy(NORMAL, os.path.join(folder, CAPTURE_FOLDER, FIXED_NAME))
            write_state(folder, make_state(capture, sleeper.pid), log="File: %s\n" % capture)
            with self.seam("capture_is_running", lambda state: True), self.no_capture():
                return run_main(*[capture if arg == "<capture>" else arg for arg in args], cwd=folder)

        def f28():
            folder = self.folder("f28")
            write_raw_state(folder, b"{")
            return run("status", cwd=folder)

        def f29():
            folder = self.folder("f29")
            write_file(folder, CAPTURE_FOLDER, b"x")
            with self.seam("list_interfaces", interfaces_returning(LO)), self.no_capture():
                return run_main(*start, cwd=folder)

        def f30():
            with mock.patch.object(sys, "platform", "darwin"), \
                    self.seam("list_interfaces", interfaces_returning(LO)), self.no_capture():
                return run_main(*start, cwd=self.folder("f30"))

        cases = [("F19", f19), ("F20", f20), ("F21", by_fake(PERMISSION_TEXT)), ("F22", f22),
                 ("F23", by_fake(FILTER_TEXT)), ("F24", lambda: capturing(*start)),
                 ("F25", lambda: capturing("overview", "<capture>")), ("F26", lambda: run("stop", cwd=self.folder("f26"))),
                 ("F27", by_fake("boom\n")), ("F28", f28), ("F29", f29), ("F30", f30)]
        for number, produce in cases:
            with self.subTest(number=number):
                result = failure(number, produce())  # ok が false で、日本語の文字と目印の言葉があることも、failure が見る
                self.assertRegex(result["message"], JAPANESE)
                for word in WORDS[number]:
                    self.assertIn(word, result["message"])


class LoopbackCaptureTest(CaptureBase):
    """本物の dumpcap で、ループバックの口から取るテスト（設計書の 9.4、REQ-920）。

    テストが取るのは、テストが自分で送った UDP だけである。いつも、テストが開いた受け手の番号に絞る取る条件を付ける。
    Windows で Npcap がないときは、どのテストも、start が F20 になることを確かめる（飛ばさない）。
    Linux で取る権限がないときは、start が F21 を返したら、F21 の形を確かめてから飛ばす。
    CI は、このクラスを別の手順でも動かし、飛ばされたら失敗にする（設計書の 9.6）。
    """
    SKIPPED_WITHOUT_PERMISSION = ("取る権限がないので、F21 を確かめてから飛ばしました。root で動かすか、"
                                  "dumpcap に取る権限のある PC で動かしてください（設計書の 9.1、9.5）。"
                                  "テストは、取る権限を変えません")

    def npcap_is_missing(self, *args):
        """Windows で Npcap がないときは、start が F20 になることを確かめて、True を返す。"""
        if not (IS_WINDOWS and not NPCAP):
            return False
        failure("F20", run("start", "--interface", WINDOWS_LOOPBACK, *args, cwd=self.work))
        return True

    def skip_without_permission(self, got):
        """Linux で、取る権限がないとき（start が F21 を返したとき）は、F21 の形を確かめてから、飛ばす。"""
        result = got[1]
        if IS_WINDOWS or result.get("ok") is not False:
            return
        if "権限" in result.get("message", "") or "permission" in result.get("dumpcap_message", ""):
            failure("F21", got)
            self.skipTest(self.SKIPPED_WITHOUT_PERMISSION)

    def loopback(self):
        """interfaces の結果で、loopback が true の口の名前を返す。"""
        result = success(run("interfaces", cwd=self.work))
        names = [interface["name"] for interface in result["interfaces"] if interface["loopback"]]
        self.assertTrue(names, "ループバックの口が、一覧にありません：%r" % result["interfaces"])
        return names[0]

    def test_capture_own_traffic_on_loopback(self):
        """REQ-920、REQ-913、REQ-908：テストが自分で送った UDP を、ループバックの口で、取る条件で絞って取る。"""
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(receiver.close)
        receiver.bind(("127.0.0.1", 0))  # 番号は、OS に選ばせる
        port = receiver.getsockname()[1]
        options = ["--capture-filter", "udp port %d" % port, "--duration", "30"]
        if self.npcap_is_missing(*options):
            return
        got = run("start", "--interface", self.loopback(), *options, cwd=self.work)
        self.skip_without_permission(got)
        start = success(got)
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(sender.close)
        for n in range(20):  # 20 ミリ秒ごとに1個、20 個
            if n:
                time.sleep(GAP)
            sender.sendto(b"wsa-test %02d" % n, ("127.0.0.1", port))
        time.sleep(0.3)  # 最後に送ってから 0.3 秒待つ
        result = success(run("stop", cwd=self.work))
        self.assertEqual((result["reason"], result["packets"], result["cut"]), ("stop", 20, False))
        overview = success(run("overview", start["file"], cwd=self.work))
        self.assertEqual(overview["packets"], 20)
        # 送り手と受け手のアドレスが同じなので、組は1つで、b_to_a は 0（実測の記録の M28 の 10）
        self.assertEqual([(pair["a"], pair["b"], pair["packets"], pair["b_to_a"]) for pair in overview["pairs"]],
                         [("127.0.0.1", "127.0.0.1", 20, 0)])

    def test_bad_capture_filter_on_loopback(self):
        """REQ-914：本物の dumpcap が受け付けない取る条件は、取り始めずに、F23 を返す。"""
        options = ["--capture-filter", "udp prt 53", "--duration", "30"]
        if self.npcap_is_missing(*options):
            return
        name = self.loopback()
        # start は、同じプロセスの中で動かす。本物の dumpcap に渡すのは、-i がループバックの口で、-f が、この取る条件の
        # 呼び出しだけである。実装が取る条件を落としても、絞らずに取り始めることはない（REQ-920、設計書の 9.1）
        popen = PopenSpy(self, allow=lambda call: (values_after("-i", call.args) == [name]
                                                   and values_after("-f", call.args) == ["udp prt 53"]))
        with popen:
            got = run_main("start", "--interface", name, *options, cwd=self.work)
        self.skip_without_permission(got)
        result = failure("F23", got)
        self.assertTrue(popen.calls, "dumpcap が、動かされていません")
        self.assertIn("Invalid capture filter", result["dumpcap_message"])
        self.assertEqual(captures_in(os.path.join(self.work, CAPTURE_FOLDER)), [])  # キャプチャのファイルは残らない
        self.assertFalse(os.path.exists(state_path(self.work)))  # 記録は書かれない

    def test_unknown_interface_is_refused(self):
        """REQ-917、REQ-904：取る口の一覧にない名前（nosuch0、any）は、dumpcap で取らずに、F22 で断る。"""
        for name in ("nosuch0", "any"):
            with self.subTest(interface=name):
                # 一覧は、本物の dumpcap -D -M で取る。取る呼び出しだけを断る（実装に誤りがあっても、any で取らない。設計書の 9.1）
                popen = self.no_capture()
                with popen:
                    got = run_main("start", "--interface", name, "--duration", "30", cwd=self.work)
                if IS_WINDOWS and not NPCAP:  # 一覧を取る dumpcap -D -M で分かる
                    failure("F20", got)
                    continue
                self.skip_without_permission(got)
                result = failure("F22", got)
                self.assertNotIn("dumpcap_message", result)
                self.assertEqual(popen.calls, [])  # dumpcap は、取るためには動かされない
                self.assertFalse(os.path.exists(os.path.join(self.work, CAPTURE_FOLDER)))  # ファイルも記録もできない


if __name__ == "__main__":
    unittest.main()
