"""リグレッションのテスト。調べる4つの操作が、0.2.0 と同じ結果を返すことを確かめる（REQ-001、REQ-602、REQ-603、REQ-911）。

確かめることは、設計書（docs/design/design.md）の 9.4 の「skills/wireshark-analysis/tests/test_regression.py」の表にある。
動かし方は、設計書の 9.5 にある。

比べる相手は、tests/regression/wireshark_analysis_0_2_0.py である。0.2.0 のスクリプト（コミット 4bf79e5 の
plugins/wireshark-analysis-kit/skills/wireshark-analysis/scripts/wireshark_analysis.py）の写しで、1バイトも変えない。
tests/regression/ には __init__.py を置かない。だから、discover -s tests は、写しを、テストとして読み込まない（実測の記録の M30）。
0.2.0 のふるまいを、わざと変えるときは、写しを直さずに、下の「違ってよいところ」（F1 の使い方の文）に足す（設計書の 9.4）。

動かし方（スキルのフォルダで）：
  python3 -B -m unittest discover -s tests -v

-B は、__pycache__ を作らせないために付ける。写しと、いまのスクリプトも、[sys.executable, "-B", スクリプト] で動かす。
tshark（4.2 以上）と、同じフォルダの dumpcap が要る。ないときは、テストは失敗する。飛ばさない。
テストの中では、git を動かさない（CI の取り出しは浅いので、4bf79e5 がないことがある。設計書の 9.4）。

root で動かすと、--lua のコマンドは、写しも、いまのスクリプトも、F18 になる。Lua を読む道まで比べるのは、
root でないユーザー（unshare -U など）で動かしたときである（設計書の 9.5）。

2回目の比べ方（test_state_file_does_not_change_results）の (3) と (4) は、テストが作った名前付きパイプから、本物の dumpcap に取らせる。
パイプに入るのは、テストが書いた pcap のデータだけである。取る権限は要らない（設計書の 9.1、実測の記録の M28）。
テストが取り始めた dumpcap は、後片付けで、スクリプトの stop で止める。止まらないときは、スクリプトの capture_is_running が
True を返したときだけ、テストが強制的に止める（設計書の 9.1）。
X の dumpcap は、--duration 30 で自分で止まるので、(3) と (4) の途中で残りが少なくなったら、新しい作業フォルダで取り直す。
パイプに書く側のスレッドで起きた思わぬ誤りは、start の失敗の文と、後片付けで見せる（テストの誤りを、ふるまいがないことと見分けるため）。
"""
import concurrent.futures
import contextlib
import datetime
import errno
import functools
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unittest
from collections import namedtuple
from unittest import mock

sys.dont_write_bytecode = True  # スクリプトとテストの部品を読み込んでも、__pycache__ を作らせない

TESTS = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(TESTS)  # スキルのフォルダ
SCRIPT = os.path.join(SKILL, "scripts", "wireshark_analysis.py")  # いまのスクリプト
FROZEN = os.path.join(TESTS, "regression", "wireshark_analysis_0_2_0.py")  # 0.2.0 のスクリプトの写し
# 写しのバイトの \r\n を \n に直したものの SHA-256（設計書の 9.4、実測の記録の M30）
FROZEN_SHA256 = "1bea1af9f9b008f0ac382175eadd895fbd9032bfbe2a3b2491eed902c37e5bb5"
CAPTURES = os.path.join(TESTS, "captures")
NORMAL = os.path.join(CAPTURES, "tcp_normal.pcap")
RETX = os.path.join(CAPTURES, "tcp_retx_rst.pcap")
CONNECT_FAIL = os.path.join(CAPTURES, "tcp_connect_fail.pcap")
TOYP = os.path.join(CAPTURES, "toyp.pcap")
INJECTION = os.path.join(CAPTURES, "injection.pcap")
TOYP_LUA = os.path.join(CAPTURES, "toyp.lua")
FIVE = (NORMAL, RETX, CONNECT_FAIL, TOYP, INJECTION)  # 5つの合成のキャプチャ（設計書の 9.2）
SKILL_MD = os.path.join(SKILL, "SKILL.md")
# 4つの手引き（test_skill_text.py の GUIDE_NAMES と同じ）
GUIDES = [os.path.join(SKILL, "reference", name)
          for name in ("device-protocols.md", "first-look.md", "proprietary-protocols.md", "tcp.md")]

# キャプチャのフォルダ、記録、ログの名前（設計書の 3.10 の CAPTURE_FOLDER、STATE_NAME、LOG_NAME）
CAPTURE_FOLDER, STATE_NAME, LOG_NAME = "wireshark-captures", ".capture.json", ".capture.log"
# ログの「最後の数の行」（設計書の 4.7 の 2）
FINAL_LINE = re.compile(r"^Packets received/dropped on interface '.*': (\d+)/(\d+) ")
JAPANESE = re.compile("[ぁ-んァ-ヶ一-龠]")  # 日本語の文字（ひらがな、カタカナ、漢字。test_capture.py と同じ）
# 作業フォルダの wireshark-captures/ に置く、5つのキャプチャの写しの名前（FIVE と同じ順）。キャプチャの名前の形にする。
# 記録の file の名前が、この形でないと、読めない記録になる（設計書の 3.10、9.4）。中身は、もとの pcap のままである
# （tshark は、中身で形式を見分ける）
COPY_NAMES = tuple("capture-20261213-15300%d.pcapng" % number for number in range(1, 6))

# root かどうかを見分けられるのは、os.getuid がある OS（Linux など）だけ（test_wireshark_analysis.py と同じ）
AS_ROOT = hasattr(os, "getuid") and (os.getuid() == 0 or os.getgid() == 0)

RUN_TIMEOUT = 150  # コマンド1回を待つ長さ（秒）。スクリプトの tshark の上限（90 秒）より長くする
MQTT = ["--decode-as", "tcp.port==12345,mqtt"]

# 取らせるときの決まり（設計書の 9.1）
CAPTURE_SECONDS = 30  # start の --duration。なるべく短く、30 秒以内
# 2回目の比べ方の (3) の1つのキャプチャ（5つのコマンド）と (4) を始めるときに、X の dumpcap に残っていてほしい時間（秒）。
# Linux の (3) の1つのキャプチャは、写しと、いまのスクリプトで 10 回、ここでは 3.3 秒ほど（1回 0.33 秒ほど。M30）。
# 遅い PC で、その数倍かかっても収まるようにする。足りなければ、取り直す（test_state_file_does_not_change_results）
X_MARGIN = 15
X_MARGIN_ONE = 5  # (4) のとき。(4) は、いまのスクリプトを1回だけ動かす（F25 は、tshark を動かさない）
PACKETS = 5  # パイプに書くパケットの数
GAP = 0.03  # パケットとパケットの間（秒）。20 ミリ秒以上空ける
OPEN_LIMIT = 30  # 書く側が、dumpcap がパイプを開くのを待つ、いちばん長い時間（秒）
WRITER_LIMIT = 120  # 書く側が、パイプを開いたままにする、いちばん長い時間（秒）

# Windows の関数の定数
GENERIC_READ, OPEN_EXISTING = 0x80000000, 3
PIPE_ACCESS_OUTBOUND, PIPE_TYPE_BYTE, PIPE_WAIT = 0x00000002, 0x00000000, 0x00000000
ERROR_PIPE_CONNECTED = 535
SYNCHRONIZE, PROCESS_TERMINATE, PROCESS_QUERY_LIMITED_INFORMATION = 0x00100000, 0x0001, 0x1000

Run = namedtuple("Run", "code stdout stderr")  # 別のプロセスで動かした結果。code が None なら、時間内に終わらなかった
# 比べるコマンド1つ。env_name は、環境変数を変えたときの名前（変えないときは空の文字列）
Case = namedtuple("Case", "args cwd env env_name")


def load(path, name):
    """Python のファイルを、場所を指して、name という名前のモジュールとして読み込む。"""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@functools.lru_cache(maxsize=None)
def script_module():
    """いまのスクリプトを読み込む（設計書の 9.1）。同じプロセスの中で動かすテストと、差し替えるテストで使う。"""
    return load(SCRIPT, "wireshark_analysis_under_regression_test")


@functools.lru_cache(maxsize=None)
def parts():
    """test_wireshark_analysis.py を、部品として読み込む（設計書の 9.4）。

    モジュールとして読み込み、テストのクラスは、名前で読み込まない。読み込むと、同じテストが、ここでも動いてしまう。
    """
    return load(os.path.join(TESTS, "test_wireshark_analysis.py"), "wireshark_analysis_test_parts")


@functools.lru_cache(maxsize=None)
def make_captures():
    """キャプチャを作る部品（tests/captures/make_captures.py）。"""
    return load(os.path.join(CAPTURES, "make_captures.py"), "wireshark_analysis_make_captures")


def run_script(script, args, cwd, env=None):
    """[sys.executable, "-B", script] + args を、別のプロセスで動かす（設計書の 9.4）。Run を返す。

    標準出力と標準エラー出力は、そのままの文字として返す（Windows の改行 \\r\\n も、そのまま）。
    """
    try:
        done = subprocess.run([sys.executable, "-B", script] + list(args), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env, timeout=RUN_TIMEOUT)
    except subprocess.TimeoutExpired:
        return Run(None, "", "（%d 秒たっても終わりませんでした）" % RUN_TIMEOUT)
    return Run(done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace"))


def one_line(text):
    """標準出力の1行（最後の改行を除いたもの）を返す。改行で終わっていなければ None。"""
    if text.endswith("\r\n"):
        return text[:-2]
    if text.endswith("\n"):
        return text[:-1]
    return None


def output_problem(text):
    """標準出力が、1行の JSON で、8,000 文字以内でなければ、その訳を返す。よければ None を返す（設計書の 9.4）。"""
    line = one_line(text)
    if line is None:
        return "改行で終わっていません"
    if "\n" in line or "\r" in line:
        return "1行ではありません"
    if len(line) > 8000:
        return "%d 文字です" % len(line)
    try:
        json.loads(line)
    except ValueError:
        return "JSON ではありません"
    return None


def is_usage_error(result):
    """結果が F1（引数の書き方の誤り）かを返す。違ってよいところを直すのは、F1 の結果だけである（設計書の 9.4）。"""
    return (isinstance(result, dict) and result.get("ok") is False and "tshark" not in result
            and isinstance(result.get("message"), str) and result["message"].startswith("引数の書き方が違います（"))


def allowed(stdout):
    """違ってよいところ（設計書の 9.4）を直した、標準出力の文字列を返す。(文字列, 直したときの問題) の組である。

    直すのは、F1 の結果の message だけである。F1 でない結果は、標準出力の文字列を、そのまま返す。
    直した後の message には、「引数の書き方が違います」と「使い方」が、両方とも残っていること。
    """
    line = one_line(stdout)
    try:
        result = json.loads(line) if line is not None else None
    except ValueError:
        return stdout, None
    if not is_usage_error(result):
        return stdout, None
    m = result["message"]
    # 設計書の 9.4 の2つの置き換え（そのまま写した）
    m = re.sub(r"\(choose from [^）]*(?=）。使い方：)", "(choose from <OPERATIONS>)", m)
    m = re.sub(r"使い方：.*\Z", "使い方：<USAGE>", m, flags=re.S)
    result["message"] = m
    problem = None
    if "引数の書き方が違います" not in m or "使い方" not in m:
        problem = "直した後の F1 の message に、「引数の書き方が違います」と「使い方」の両方が残っていません：%r" % m
    return json.dumps(result, ensure_ascii=True, separators=(",", ":")), problem


def compare(frozen, current):
    """写しの結果と、いまのスクリプトの結果を比べる。違うところの説明の並びを返す（同じなら空）。

    終了コード、標準出力の文字列そのもの、標準エラー出力が、違ってよいところのほかは、1文字も違わないこと。
    どちらの標準出力も、1行の JSON で、8,000 文字以内であること（設計書の 9.4）。
    """
    found = []
    for who, got in (("0.2.0 の写し", frozen), ("いまのスクリプト", current)):
        if got.code is None:
            found.append("%s が、%d 秒たっても終わりませんでした" % (who, RUN_TIMEOUT))
        problem = output_problem(got.stdout)
        if problem:
            found.append("%s の標準出力が、1行の JSON（8,000 文字以内）ではありません（%s）：%r"
                         % (who, problem, got.stdout[:300]))
    if frozen.code != current.code:
        found.append("終了コードが違います：写し %r、いま %r" % (frozen.code, current.code))
    (old, old_problem), (new, new_problem) = allowed(frozen.stdout), allowed(current.stdout)
    found += [problem for problem in (old_problem, new_problem) if problem]
    if old != new:
        found.append("標準出力が違います：\n  写し：%s\n  いま：%s" % (old[:1500], new[:1500]))
    if frozen.stderr != current.stderr:
        found.append("標準エラー出力が違います：\n  写し：%r\n  いま：%r" % (frozen.stderr[:800], current.stderr[:800]))
    return found


def snapshot(folder):
    """フォルダの中身（ファイルの名前、大きさ、中身）を返す。フォルダ、シンボリックリンク、そのほかのものも、名前を入れる。

    中身を読むのは、ふつうのファイルだけである（名前付きパイプなどを開いて、止まらないようにする）。
    """
    found = {}
    for base, folders, files in os.walk(folder):
        for name in folders + files:
            path = os.path.join(base, name)
            info = os.lstat(path)
            key = os.path.relpath(path, folder)
            if stat.S_ISLNK(info.st_mode):
                found[key] = ("link", os.readlink(path))
            elif stat.S_ISDIR(info.st_mode):
                found[key] = ("folder",)
            elif stat.S_ISREG(info.st_mode):
                with open(path, "rb") as f:
                    found[key] = ("file", info.st_size, hashlib.sha256(f.read()).hexdigest())
            else:
                found[key] = ("other", stat.S_IFMT(info.st_mode))
    return found


def write_file(folder, name, data=b""):
    """folder に、name という名前で、中身が data のファイルを作る。その場所を返す。"""
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def tshark_path():
    """0.2.0 の写しの check が見つけた、実物の tshark の場所を返す。"""
    got = run_script(FROZEN, ["check"], TESTS)
    return json.loads(one_line(got.stdout))["tshark"]["path"]


def write_state(folder, capture, pid, identity, dumpcap, interface="lo"):
    """folder（wireshark-captures）に、capture を指す記録と、空のログを置く（設計書の 9.4、3.10）。

    記録には、設計書の 3.10 の項目を、そろえて入れる。result は null である。どの値も、3.10 の表の
    「読むときに確かめること」に合わせる（設計書の 9.1）。capture の名前の部分は、キャプチャの名前の形
    （capture-YYYYMMDD-HHMMSS.pcapng）、started_at は、時差の付いた秒までの形、duration は null、
    stop_after_seconds は 600、args は文字列の並び、stop_sent は false である。pid と identity は、呼ぶ側が、形の合う値を渡す。
    """
    now = datetime.datetime.now().astimezone()
    state = {"pid": pid, "identity": identity, "file": capture, "interface": interface, "capture_filter": None,
             "started_at": now.isoformat(timespec="seconds"), "started": now.timestamp(), "duration": None,
             "stop_after_seconds": 600, "size_limit_kb": 100000, "dumpcap": dumpcap,
             "args": ["-i", interface, "-a", "duration:600", "-a", "filesize:100000", "-q", "-w", capture],
             "stop_sent": False, "result": None}
    write_file(folder, STATE_NAME, json.dumps(state).encode("utf-8"))
    write_file(folder, LOG_NAME, b"")
    return state


def has_final_line(log):
    """ログに、最後の数の行（設計書の 4.7）があるかを返す。ログがないとき、読めないときは、ないとする。"""
    try:
        with open(log, "rb") as f:
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return False
    return any(FINAL_LINE.match(line) for line in re.split(r"[\r\n]", text))


def run_in_process(module, args, cwd):
    """module の main(args) を、このプロセスの中で、cwd に移って動かす。(終了コード, 標準出力, 標準エラー出力) を返す。

    終わったら、必ず元のフォルダに戻る（設計書の 9.1 の run_main）。
    """
    out, err, here = io.StringIO(), io.StringIO(), os.getcwd()
    os.chdir(cwd)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = module.main(list(args))
    finally:
        os.chdir(here)
    return code, out.getvalue(), err.getvalue()


def kernel32():
    """Windows の kernel32 を、使う関数の型を付けて返す（Windows だけで呼ぶ）。"""
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, dword = ctypes.c_void_p, ctypes.c_uint32
    k.CreateNamedPipeW.restype = handle
    k.CreateNamedPipeW.argtypes = [ctypes.c_wchar_p, dword, dword, dword, dword, dword, dword, ctypes.c_void_p]
    k.ConnectNamedPipe.restype = ctypes.c_int
    k.ConnectNamedPipe.argtypes = [handle, ctypes.c_void_p]
    k.WriteFile.restype = ctypes.c_int
    k.WriteFile.argtypes = [handle, ctypes.c_char_p, dword, ctypes.POINTER(dword), ctypes.c_void_p]
    k.CreateFileW.restype = handle
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, dword, dword, ctypes.c_void_p, dword, dword, handle]
    k.CloseHandle.restype = ctypes.c_int
    k.CloseHandle.argtypes = [handle]
    k.OpenProcess.restype = handle
    k.OpenProcess.argtypes = [dword, ctypes.c_int, dword]
    k.TerminateProcess.restype = ctypes.c_int
    k.TerminateProcess.argtypes = [handle, ctypes.c_uint]
    k.WaitForSingleObject.restype = dword
    k.WaitForSingleObject.argtypes = [handle, dword]
    return k


def invalid_handle(h):
    """Windows の関数が返したハンドルが、使えないもの（NULL か INVALID_HANDLE_VALUE）かを返す。"""
    import ctypes
    return h is None or h == 0 or h == ctypes.c_void_p(-1).value


class PipeWriter(threading.Thread):
    """名前付きパイプに、pcap の形のデータを書くスレッド（設計書の 9.1）。

    Linux では、テストが os.mkfifo で作る FIFO（作業フォルダの外の、別の一時フォルダに作る）。
    Windows では、ctypes の CreateNamedPipeW で作る、書き出し用で、バイトの形の \\\\.\\pipe\\…（ConnectNamedPipe と WriteFile で書く）。
    パイプは、作ってすぐ、dumpcap が開く前に用意する。スレッドは、dumpcap が開くのを待ち、開いたら、すぐに pcap の見出しを書く
    （dumpcap は、見出しが届くまで、File: の行を書かない。M28）。その後、決めた数のパケットを、間を空けて書く。
    書き終わったら、パイプを開いたまま待つ。ログに最後の数の行が出たら、パイプを閉じる（Windows の dumpcap は、
    書く側がパイプを開いている間、終わらなかった。M29）。close() でも、必ず閉じる。どの待ち方にも、いちばん長い時間を決めてある。
    dumpcap が止まってパイプが閉じたら（BrokenPipeError）、書くのをやめる。
    """

    def __init__(self, folder, log):
        super().__init__(daemon=True)
        self.log = log  # 見張るログ（.capture.log）
        self.finish = threading.Event()  # 閉じるように頼む印
        self.opened = False  # dumpcap が、パイプを開いた（Windows では、つないだ）
        self.broken = False  # dumpcap が止まって、パイプが閉じた（BrokenPipeError）
        self.error = None  # スレッドで起きた、思わぬ誤り（テストの誤り）
        self.error_text = ""  # その誤りの traceback
        self.handle = None
        if os.name == "nt":
            self.path = r"\\.\pipe\wireshark-analysis-regression-%d-%d" % (os.getpid(), int(time.time() * 1000))
            self.handle = kernel32().CreateNamedPipeW(self.path, PIPE_ACCESS_OUTBOUND, PIPE_TYPE_BYTE | PIPE_WAIT,
                                                      1, 65536, 65536, 0, None)
            if invalid_handle(self.handle):
                import ctypes
                raise OSError("CreateNamedPipeW が失敗しました（%d）" % ctypes.get_last_error())
        else:
            self.path = os.path.join(folder, "capture.fifo")
            os.mkfifo(self.path)
        self.start()

    def run(self):
        try:
            if os.name == "nt":
                self._run_windows()
            else:
                self._run_posix()
        except Exception as e:  # スレッドの誤りは、後でテストが見られるように残す（start の失敗の文と、後片付けで見せる）
            self.error = e
            self.error_text = traceback.format_exc()

    def describe(self):
        """書く側の様子を、start が失敗したときに見せる短い文にする。"""
        return ("書く側：dumpcap がパイプを開いた %r、パイプが閉じた %r、スレッドの誤り %r%s"
                % (self.opened, self.broken, self.error, "\n" + self.error_text if self.error_text else ""))

    def _run_posix(self):
        fd, deadline = None, time.monotonic() + OPEN_LIMIT
        while fd is None:
            if self.finish.is_set() or time.monotonic() > deadline:
                return
            try:
                # 読む側（dumpcap）がいないと、ENXIO で、すぐに返る。いるときだけ、開ける
                fd = os.open(self.path, os.O_WRONLY | os.O_NONBLOCK)
            except OSError as e:
                if e.errno != errno.ENXIO:
                    raise
                self.finish.wait(0.02)
        self.opened = True
        try:
            os.set_blocking(fd, True)

            def write(data):
                while data:
                    data = data[os.write(fd, data):]

            self._write_packets(write)
            self._wait_until_stopped()
        finally:
            os.close(fd)

    def _run_windows(self):
        import ctypes
        k = kernel32()
        try:
            if self.finish.is_set():
                return
            # dumpcap がつなぐまで待つ。close() は、テスト自身がつないで、この待ちを終わらせる
            if not k.ConnectNamedPipe(self.handle, None) and ctypes.get_last_error() != ERROR_PIPE_CONNECTED:
                return
            if self.finish.is_set():
                return
            self.opened = True

            def write(data):
                while data:
                    done = ctypes.c_uint32(0)
                    if not k.WriteFile(self.handle, data, len(data), ctypes.byref(done), None):
                        raise BrokenPipeError("WriteFile が失敗しました（%d）" % ctypes.get_last_error())
                    data = data[done.value:]

            self._write_packets(write)
            self._wait_until_stopped()
        finally:
            k.CloseHandle(self.handle)

    def _write_packets(self, write):
        mc = make_captures()
        try:
            write(mc.pcap([]))  # pcap の見出し
            for n in range(PACKETS):
                if self.finish.wait(GAP):
                    return
                packet = mc.udp(n * 30000, mc.DEVICE, 40100, mc.SERVER, 40100, b"regression %d" % n)
                write(mc.pcap([packet])[24:])  # 見出しを除いた、パケット1個
        except BrokenPipeError:
            self.broken = True  # dumpcap が止まって、パイプが閉じた

    def _wait_until_stopped(self):
        deadline = time.monotonic() + WRITER_LIMIT
        while not self.finish.wait(0.05):
            if time.monotonic() > deadline or has_final_line(self.log):
                return

    def close(self):
        """パイプを閉じるように頼み、スレッドが終わるのを待つ（いちばん長くて 10 秒）。"""
        self.finish.set()
        if os.name == "nt" and self.is_alive():
            # ConnectNamedPipe で待っているときは、テストがつないで、待つのを終わらせる。
            # dumpcap がもうつないでいるときは、つなげない（使えないハンドルが返る）。そのときは、何もしない
            k = kernel32()
            h = k.CreateFileW(self.path, GENERIC_READ, 0, None, OPEN_EXISTING, 0, None)
            if not invalid_handle(h):
                k.CloseHandle(h)
        self.join(10)


class RegressionTest(unittest.TestCase):
    """0.2.0 のスクリプトの写しと、結果を比べる（設計書の 9.4）。"""

    def make_temp(self, prefix):
        """一時フォルダを作る。テストの後片付けで、フォルダごと消す（消すのはテストで、スクリプトではない）。"""
        folder = os.path.realpath(tempfile.mkdtemp(prefix=prefix))
        self.addCleanup(shutil.rmtree, folder, True)
        return folder

    # ---------------------------------------------------------------- 写し

    def test_frozen_copy_is_unchanged(self):
        """REQ-001：0.2.0 のスクリプトの写しは、1バイトも変わっていない（\\r\\n を \\n に直してから SHA-256 を比べる）。

        Windows で取り出すと、改行が \\r\\n になることがあるので、直してから比べる。git は動かさない（設計書の 9.4）。
        """
        self.assertTrue(os.path.isfile(FROZEN), "%s がありません" % FROZEN)
        with open(FROZEN, "rb") as f:
            digest = hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()
        self.assertEqual(digest, FROZEN_SHA256, "0.2.0 のスクリプトの写しが、変わっています。写しは、1バイトも変えません")
        # 写しのフォルダには、__init__.py を置かない。置くと、discover -s tests が、写しを読み込もうとする（設計書の 2章）
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(FROZEN), "__init__.py")))

    # ---------------------------------------------------------------- 1回目の比べ方

    def build_cases(self, root):
        """比べるコマンドの並びを、テストの中で組み立てる（設計書の 9.4 の「コマンドの並び」）。Case の並びを返す。

        root の下に、作業フォルダ、テストの中で作るキャプチャ、Lua のファイル、環境変数で使うフォルダを作る。
        名前付きパイプ（--lua に渡すもの）は、root の外の、別の一時フォルダに作る。
        """
        p = parts()
        mc = p.mc
        work = os.path.join(root, "work")  # ふだんの作業フォルダ。相対の場所で渡すキャプチャがある
        files = os.path.join(root, "files")  # テストの中で作るキャプチャと、Lua のファイル
        for folder in (work, files):
            os.mkdir(folder)
        shutil.copy(RETX, work)
        env = dict(os.environ)
        cases = []

        def add(args, cwd=work, case_env=None, env_name=""):
            cases.append(Case(list(args), cwd, case_env, env_name))

        # ---- Lua のファイル（いまのテストと同じもの）
        empty_lua = write_file(files, "empty.lua")
        frame_len_lua = write_file(files, "frame_len.lua", b'local frame_len = Field.new("frame.len")\n')
        broken_lua = write_file(files, "broken.lua", b"local x = (\n")
        garbage_lua = write_file(files, "garbage.lua", bytes(range(248, 256)) * 8)  # でたらめなバイト
        none_lua = os.path.join(files, "none.lua")  # ないファイル
        lua_folder = os.path.join(files, "lua 日本語")
        os.mkdir(lua_folder)
        jp_lua = shutil.copy(TOYP_LUA, lua_folder)  # 名前に空白と日本語のあるフォルダの Lua

        # ---- check と、引数の誤り（F1、F2、F3）。
        # capture を、知らない操作に使う例は残す。最初の引数が、0.3.0 で操作になった名前（interfaces、start、stop、status）の例は、
        # 入れない（0.2.0 では F1 で、0.3.0 では F1 でなくなる。わざと変えたところである。設計書の 9.4）
        add(["check"])
        for args in ([], ["capture", NORMAL], ["capture"], ["CHECK"], ["--help"], ["-h"], ["list"], ["overview"],
                     ["detail"], ["check", "x"], ["check", "--hex"], ["overview", NORMAL, NORMAL],
                     ["overview", NORMAL, "--nosuch", "x" * 9000], ["list", NORMAL, "--limit"],
                     ["detail", NORMAL, "--frames"]):
            add(args)

        # ---- 5つのキャプチャの、overview、list、detail（いまのテストと SKILL.md の引数と、その組み合わせ）
        overview = [[], MQTT, ["--decode-as", "bogus"], ["--lua", TOYP_LUA], ["--lua", TOYP_LUA, "--lua", empty_lua],
                    ["--lua", frame_len_lua], ["--lua", none_lua], ["--lua", broken_lua], MQTT + ["--lua", TOYP_LUA],
                    MQTT * 150, ["--filter", "tcp"]]
        listing = [
            [], ["--filter", "tcp.flags.syn == 1 && tcp.flags.ack == 0"], ["--filter", "tcp.analysis.retransmission"],
            ["--filter", "tcp.flags.reset == 1"], ["--filter", "http.request"], ["--filter", "tcp.port == 1"],
            ["--filter", "tcp.port =="], ["--filter", "nosuch.field"], ["--filter", "toyp.type == 3"],
            ["--filter", "frame.number == 4"], ["--filter", "frame.number == 1"], ["--filter", ""],
            ["--filter", "frame.number == 1; touch x"],
            ["--filter", 'frame.number == 4 && http.request.uri == "/status?n=01"', "--columns", "tcp.stream",
             "tcp.len", "--limit", "3"],
            ["--filter", 'frame.number == 4 && http.request.uri.path == "/status"', "--columns", "tcp.stream",
             "tcp.len", "--limit", "3"],
            ["--filter", 'http.request.uri contains "/status"'],
            ["--filter", "tcp.port == 80", "--columns", "tcp.stream"] + MQTT + ["--lua", TOYP_LUA],
            ["--filter", "frame.number == 4", "--columns", "http.response_in"],
            ["--filter", "http.request", "--columns", "http.request.uri"],
            ["--filter", "tcp.analysis.retransmission", "--columns", "tcp.stream", "tcp.len", "--start", "51"],
            ["--columns", "tcp.stream", "tcp.len"],
            ["--columns", "http.response_in", "tcp.stream", "http.request.method", "--limit", "3"],
            ["--columns", "frame.len", "tcp.len", "tcp.len", "_ws.col.Info"],
            ["--columns", "_ws.col.Source", "_ws.col.Protocol"],  # _ws.col. で始まる名前は、足さない（設計書の 4.3）
            ["--columns", "tcp.stream,tcp.len"], ["--columns", "nosuch.field"], ["--columns", "mqtt.clientid"] + MQTT,
            ["--columns", "udp.payload"], ["--columns", "syslog.msg"], ["--columns", "tcp.seq"],
            ["--columns", "toyp.seq", "toyp.temp", "--lua", jp_lua, "--lua", empty_lua],
            ["--limit", "10", "--start", "21"], ["--limit", "200"], ["--limit", "200", "--start", "51"],
            ["--limit", "200", "--start", "101"], ["--start", "127"], ["--limit", "1"], ["--limit", "4"],
            ["--limit", "0"], ["--limit", "201"], ["--limit", "500"], ["--start", "0"], ["--limit", "abc"],
            MQTT, ["--decode-as", "bogus"], MQTT * 400,
            ["--lua", TOYP_LUA], ["--filter", "toyp.type == 3", "--lua", TOYP_LUA],
            ["--filter", "toyp.temp < 0", "--lua", TOYP_LUA], ["--lua", none_lua], ["--lua", files],
            ["--lua", broken_lua], ["--lua", TOYP_LUA, "--lua", TOYP_LUA], ["--lua", TOYP_LUA, "--lua", none_lua],
            ["--lua", TOYP_LUA, "--lua", garbage_lua],
            ["-z", "io,phs"], ["--tshark-args", "x"], ["--lim", "3"], ["-h"], ["--columns"], ["--frames", "4"],
            ["--hex"]]
        details = [
            ["--frames", "4"], ["--frames", "4", "5"], ["--frames", "5", "4", "4"], ["--frames", "4", "999"],
            ["--frames", "999"], ["--frames", "1", "1", "2", "3", "4", "5", "--layers", "eth"],
            ["--frames", "1", "2", "3", "4", "5", "6"], ["--frames", "0"], ["--frames", "x"], ["--frames", "4,5"], [],
            ["--frames", "4", "--layers", "http"], ["--frames", "4", "--layers", "tcp", "http", "--hex"],
            ["--frames", "15", "4"], ["--frames", "4", "15", "--layers", "tcp", "http"], ["--frames", "1"],
            ["--frames", "1", "--hex"], ["--frames", "4", "--hex"], ["--frames", "4", "--hex", "--layers", "frame"],
            ["--frames", "4", "--hex", "--layers", "data"], ["--frames", "4", "5", "7"],
            ["--frames", "1", "2", "3", "4", "5", "--layers", "tcp"], ["--frames", "4", "5", "7", "8", "10"],
            ["--frames", "5", "--hex"], ["--frames", "1", "--layers", "toyp", "--lua", TOYP_LUA],
            ["--frames", "4"] + MQTT, ["--frames", "4"] + MQTT * 400, ["--frames", "5", "--layers", "data-text-lines"],
            ["--frames", "4", "--limit", "3"], ["--frames", "4", "--layers"], ["--frames", "1", "--lua", broken_lua],
            ["--frames", "1", "--lua", none_lua], ["--frames", "4"] + MQTT + ["--lua", TOYP_LUA]]
        for capture in FIVE:
            for operation, tails in (("overview", overview), ("list", listing), ("detail", details)):
                for tail in tails:
                    add([operation, capture] + tail)

        # 名前付きパイプの Lua。開かずに F7 になる。os.mkfifo がある OS だけで作る（もとのテストと同じ）。
        # 開いてしまう誤りがあっても止まらないように、テストが、読み書きの両方で開いておく
        if hasattr(os, "mkfifo"):
            pipe_folder = self.make_temp("wa-regression-pipe-")
            pipe_lua = os.path.join(pipe_folder, "pipe.lua")
            os.mkfifo(pipe_lua)
            holder = os.open(pipe_lua, os.O_RDWR | os.O_NONBLOCK)
            self.addCleanup(os.close, holder)
            add(["list", TOYP, "--lua", pipe_lua])

        # ---- 手引きと SKILL.md から拾う条件、列、Decode As（test_guide_conditions_are_accepted と同じ正規表現）。
        # tcp_normal.pcap でだけ動かす（設計書の 9.4）
        filters, columns, decodes = set(), set(), set()
        texts = {}
        for path in [SKILL_MD] + GUIDES:
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as f:
                    texts[path] = f.read()
        for path in GUIDES:
            text = texts.get(path, "")
            filters.update(re.findall(r"条件：`([^`]+)`", text))
            for fields in re.findall(r"列：((?:`[^`]+` ?)+)", text):
                columns.update(re.findall(r"`([^`]+)`", fields))
        for path in [SKILL_MD] + GUIDES:
            text = texts.get(path, "")
            decodes.update(re.findall(r"(?:tcp|udp)\.port==\d+,[a-z0-9_.-]+", text))
            for fields in re.findall(r"--columns((?: [a-z][a-z0-9_.]+)+)", text):
                columns.update(fields.split())
        self.assertTrue(filters and columns and decodes, "手引きと SKILL.md から、条件、列、Decode As を拾えません")
        for value in sorted(filters):
            add(["list", NORMAL, "--filter", value])
        for value in sorted(columns):
            add(["list", NORMAL, "--columns", value])
        for value in sorted(decodes):
            add(["list", NORMAL, "--decode-as", value])
            add(["overview", NORMAL, "--decode-as", value])
            add(["detail", NORMAL, "--frames", "4", "--decode-as", value])

        # ---- いまのテストが、テストの中で作るキャプチャ（test_wireshark_analysis.py の部品で作る）
        empty = write_file(files, "empty.pcap", mc.pcap([]))
        icmp = write_file(files, "icmp.pcap", p.icmp_capture())
        dupack = write_file(files, "dupack.pcap", p.duplicate_ack_capture())
        packets = []
        for k in range(1, 13):  # 12 組（test_overview_top_ten_pairs と同じ）
            for _ in range(13 - k):
                packets.append(mc.udp(1000 * len(packets), "10.0.1.%d" % k, 40100, "10.0.2.%d" % k, 40100, b"x"))
        pairs12 = write_file(files, "pairs12.pcap", mc.pcap(packets))
        ctrl = write_file(files, "ctrl.pcap", mc.pcap([mc.udp(0, mc.DEVICE, 49200, mc.SERVER, 514,
                                                             b"<134>a\nb\rc\td\\e")]))
        one = write_file(files, "one.pcap", mc.pcap([mc.udp(0, mc.DEVICE, 40100, mc.SERVER, 40100, b"A")]))
        big_packets = mc.handshake(0, 49158, 12345, 1000, 5000)
        big_packets.append(mc.tcp(20000, mc.DEVICE, 49158, mc.SERVER, 12345, mc.PSH | mc.ACK, 1001, 5001, bytes(1460)))
        big = write_file(files, "big.pcap", mc.pcap(big_packets))
        back = write_file(files, "back.pcap", mc.pcap([mc.udp(500000, mc.DEVICE, 40100, mc.SERVER, 40100, b"a"),
                                                      mc.udp(0, mc.DEVICE, 40100, mc.SERVER, 40100, b"b")]))
        with open(NORMAL, "rb") as f:
            cut = write_file(files, "cut.pcap", f.read()[:-20])  # 途中で切れたキャプチャ
        tshark = tshark_path()
        editcap = os.path.join(os.path.dirname(tshark), "editcap.exe" if os.name == "nt" else "editcap")
        commented = os.path.join(files, "commented.pcapng")  # 5番に、パケットのコメントを付けたもの
        subprocess.run([editcap, "-a", "5:NOTE-FOR-5", RETX, commented], check=True, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        japanese = os.path.join(files, "キャプチャ 日本語")
        os.mkdir(japanese)
        jp_capture = shutil.copy(NORMAL, japanese)
        for args in (["overview", empty], ["list", empty], ["detail", empty, "--frames", "1"],
                     ["overview", icmp], ["list", icmp], ["detail", icmp, "--frames", "1"],
                     ["detail", icmp, "--frames", "1", "--hex"],
                     ["overview", dupack], ["list", dupack, "--filter", "tcp.analysis.duplicate_ack"],
                     ["overview", pairs12], ["list", pairs12, "--limit", "200"],
                     ["list", ctrl, "--columns", "syslog.msg"], ["detail", ctrl, "--frames", "1"],
                     ["detail", one, "--frames", "1"], ["detail", one, "--frames", "1", "--hex"],
                     ["detail", big, "--frames", "4", "--hex", "--layers", "frame"],
                     ["detail", big, "--frames", "4", "--hex"], ["detail", big, "--frames", "4"],
                     ["list", back], ["overview", back],
                     ["list", cut], ["overview", cut], ["detail", cut, "--frames", "4"],
                     ["detail", commented, "--frames", "4", "5"], ["detail", commented, "--frames", "5", "6"],
                     ["list", commented],
                     ["overview", jp_capture], ["list", jp_capture, "--filter", "http.request"],
                     ["detail", jp_capture, "--frames", "4"],
                     ["list", os.path.join(files, "none.pcap")], ["list", os.path.join(files, "none")],
                     ["list", files], ["overview", files]):
            add(args)

        # ---- 相対の場所で渡すもの（作業フォルダの tcp_retx_rst.pcap）
        for args in (["overview", "tcp_retx_rst.pcap"], ["list", "tcp_retx_rst.pcap"] + MQTT,
                     ["detail", "tcp_retx_rst.pcap", "--frames", "4", "--hex"],
                     ["list", "tcp_retx_rst.pcap", "--filter", "tcp.port =="],
                     ["list", os.path.join(".", "tcp_retx_rst.pcap"), "--limit", "3"]):
            add(args)

        # ---- 作業フォルダの wireshark-captures/ に置いた、止まったキャプチャ（記録の result が入っているもの）
        stopped_work = os.path.join(root, "stopped")
        folder = os.path.join(stopped_work, CAPTURE_FOLDER)
        os.makedirs(folder)
        stopped = shutil.copy(NORMAL, os.path.join(folder, "capture-20261213-153000.pcapng"))
        finished = subprocess.Popen([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL)
        finished.wait(timeout=60)
        state = write_state(folder, stopped, finished.pid, 0,
                            os.path.join(os.path.dirname(tshark), "dumpcap.exe" if os.name == "nt" else "dumpcap"))
        state["result"] = {"stopped_at": state["started_at"], "reason": "stop", "packets": 126, "dropped": 0,
                           "cut": False}
        write_file(folder, STATE_NAME, json.dumps(state).encode("utf-8"))
        # ログは、本物の dumpcap（-q）が書く形にする。File: の行の後に、\r で始まる Packets captured の行と、
        # 最後の数の行が、この順に続く（実測の記録の M28 の 2、M29 の Windows のログ。設計書の 4.7 の 1 と 2）。
        # だから、\n の後の \r は、書き誤りではない
        write_file(folder, LOG_NAME, ("File: %s\n\rPackets captured: 126\nPackets received/dropped on interface "
                                      "'lo': 126/0 (pcap:0/dumpcap:0/flushed:0/ps_ifdrop:0) (100.0%%)\n"
                                      % stopped).encode("utf-8"))
        relative = os.path.join(CAPTURE_FOLDER, "capture-20261213-153000.pcapng")
        for args in (["overview", relative], ["list", relative], ["list", relative, "--filter", "http.request"],
                     ["detail", relative, "--frames", "4"], ["detail", relative, "--frames", "4", "--hex"],
                     ["overview", stopped]):
            add(args, cwd=stopped_work)

        # ---- 環境変数で作るもの：利用者の設定、利用者が入れた Lua、作業フォルダの tshark
        settings = os.path.join(root, "home-settings")
        os.makedirs(os.path.join(settings, "Wireshark" if os.name == "nt" else "wireshark"))
        write_file(os.path.join(settings, "Wireshark" if os.name == "nt" else "wireshark"), "preferences",
                   b'gui.column.format: "No.", "%m", "MyInfo", "%i"\ntcp.relative_sequence_numbers: FALSE\n')
        settings_env = dict(env, HOME=settings, XDG_CONFIG_HOME=settings, APPDATA=settings)
        for args in (["list", NORMAL, "--columns", "tcp.seq"], ["list", NORMAL], ["overview", NORMAL]):
            add(args, case_env=settings_env, env_name="利用者の設定")
        mine = os.path.join(root, "home-mine")
        os.makedirs(os.path.join(mine, *p.PERSONAL_LUA))
        write_file(os.path.join(mine, *p.PERSONAL_LUA), "mine.lua", p.MINE_LUA)
        mine_env = dict(env, HOME=mine, XDG_CONFIG_HOME=mine, APPDATA=mine)
        for args in (["list", TOYP], ["overview", TOYP], ["list", TOYP, "--lua", TOYP_LUA]):
            add(args, case_env=mine_env, env_name="利用者が入れた mine.lua")
        installed = os.path.join(root, "home-toyp")
        os.makedirs(os.path.join(installed, *p.PERSONAL_LUA))
        shutil.copy(TOYP_LUA, os.path.join(installed, *p.PERSONAL_LUA))
        installed_env = dict(env, HOME=installed, XDG_CONFIG_HOME=installed, APPDATA=installed)
        for args in (["list", TOYP, "--filter", "toyp.type == 3", "--lua", TOYP_LUA],
                     ["overview", TOYP, "--lua", TOYP_LUA], ["list", TOYP, "--lua", TOYP_LUA, "--lua", broken_lua]):
            add(args, case_env=installed_env, env_name="利用者が入れた toyp.lua")
        # 作業フォルダの tshark（動かすと、目印のファイル ran を作る）。作り方は、もとのテスト（test_fixed_places_are_searched）と同じ
        fake = os.path.join(root, "fake-tshark")
        os.mkdir(fake)
        if os.name == "nt":
            write_file(fake, "tshark.bat", b"@echo ran > ran\r\n")
        else:
            os.chmod(write_file(fake, "tshark", b"#!/bin/sh\necho ran > ran\n"), 0o755)
        add(["check"], cwd=fake, case_env=dict(env, PATH=fake + os.pathsep + env.get("PATH", "")),
            env_name="作業フォルダの tshark")
        add(["list", NORMAL, "--limit", "3"], cwd=fake, case_env=dict(env, PATH=fake + os.pathsep + env.get("PATH", "")),
            env_name="作業フォルダの tshark")
        if os.name != "nt":
            # シンボリックリンクは、作れるときだけ作る
            try:
                os.symlink(fake, os.path.join(fake, "link"))
                linked = os.path.join(root, "linked-tshark")
                other = os.path.join(root, "other")
                os.mkdir(linked)
                os.mkdir(other)
                os.chmod(write_file(other, "tshark", b"#!/bin/sh\necho ran > ran\n"), 0o755)
                os.symlink(os.path.join(other, "tshark"), os.path.join(linked, "tshark"))
            except OSError:
                pass
            else:
                add(["check"], cwd=fake,
                    case_env=dict(env, PATH=os.path.join(fake, "link") + os.pathsep + env.get("PATH", "")),
                    env_name="作業フォルダを指すリンク")
                add(["check"], cwd=linked, case_env=dict(env, PATH=linked + os.pathsep + env.get("PATH", "")),
                    env_name="ほかのフォルダの tshark を指すリンク")

        # root でだけ作る例（F18）は、もとのテスト（test_lua_as_root_is_refused の最後）と同じである。
        # この例は、上の並びにもある（root では、--lua のどの例も F18 になる）
        if AS_ROOT and sys.platform == "linux":
            add(["list", TOYP, "--lua", TOYP_LUA])

        # 同じコマンドを、2回動かさない
        unique, seen = [], set()
        for case in cases:
            key = (tuple(case.args), case.cwd, case.env_name)
            if key not in seen:
                seen.add(key)
                unique.append(case)
        return unique

    def label(self, case, root):
        """違ったときに見せる、コマンドの短い書き方を返す。"""
        shown = []
        for arg in case.args:
            arg = arg.replace(root, "{T}").replace(SKILL, "{SKILL}")
            shown.append(arg if len(arg) <= 60 else arg[:40] + "…（%d 文字）" % len(arg))
        text = " ".join(shown)
        if len(text) > 300:
            text = text[:300] + "…（引数 %d 個）" % len(case.args)
        text += "（作業フォルダ：%s）" % case.cwd.replace(root, "{T}")
        return text + ("（環境変数：%s）" % case.env_name if case.env_name else "")

    def test_existing_operations_unchanged(self):
        """REQ-001、REQ-602、REQ-603：調べる4つの操作が、0.2.0 の写しと同じ結果を返す。作業フォルダとスキルのフォルダに、何も作らない。

        コマンドの1つ1つを、写しと、いまのスクリプトで、続けて動かす（同じ作業フォルダ、同じ環境変数、同じ引数）。
        並び全体は、ThreadPoolExecutor（max_workers は os.cpu_count() or 2）で、いくつか同時に動かす。
        終了コード、標準出力の文字列そのもの、標準エラー出力が、違ってよいところ（F1 の使い方の文と、操作の名前の並び）の
        ほかは、1文字も違わない（設計書の 9.4）。
        最後に、ctypes を読み込めない Python の形（_ctypes のない Python。設計書の 3.1、実測の記録の M31）でも、
        check と overview tcp_normal.pcap が、写しと1文字も違わないことを確かめる（no_ctypes_is_the_same）。
        """
        root = self.make_temp("wa-regression-")
        cases = self.build_cases(root)
        self.assertGreater(len(cases), 500, "コマンドの並びが、短すぎます（設計書の 9.4 は、650 個ほど）")
        before = snapshot(root), snapshot(SKILL)

        def both(case):  # 1つの仕事の中で、写しを動かし、続けて、いまのスクリプトを動かす
            return (run_script(FROZEN, case.args, case.cwd, case.env),
                    run_script(SCRIPT, case.args, case.cwd, case.env))

        with concurrent.futures.ThreadPoolExecutor(max_workers=os.cpu_count() or 2) as pool:
            results = list(pool.map(both, cases))
        after = snapshot(root), snapshot(SKILL)

        differing = []
        for case, (frozen, current) in zip(cases, results):
            found = compare(frozen, current)
            if found:
                differing.append("・%s\n  %s" % (self.label(case, root), "\n  ".join(found)))
        with self.subTest("ctypes を読み込めない Python"):
            self.no_ctypes_is_the_same(os.path.join(root, "work"))
        if differing:
            self.fail("%d 個のコマンドのうち %d 個で、0.2.0 の写しと結果が違いました（初めの 15 個を示す）：\n%s"
                      % (len(cases), len(differing), "\n".join(differing[:15])))
        # 動かす前と後で、作業フォルダとスキルのフォルダの中身が同じである（新しいファイルも、wireshark-captures/ も、できない）
        self.assertEqual(after[0], before[0], "作業フォルダの中身が、変わりました")
        self.assertEqual(after[1], before[1], "スキルのフォルダの中身が、変わりました")
        self.assertFalse(os.path.exists(os.path.join(root, "work", CAPTURE_FOLDER)))

    def no_ctypes_is_the_same(self, work):
        """ctypes を読み込めない Python の形で、check と overview tcp_normal.pcap を、写しと、いまのスクリプトで動かして比べる。

        一時フォルダに、読み込むと ModuleNotFoundError("No module named '_ctypes'") を起こす ctypes/__init__.py を置き、
        そのフォルダを、環境変数 PYTHONPATH の先頭に入れる（設計書の 9.4、3.1、実測の記録の M31）。
        どちらも成功で、終了コード、標準出力、標準エラー出力が、1文字も違わない（違ってよいところも、ない）。
        """
        shadow = self.make_temp("wa-regression-no-ctypes-")
        os.mkdir(os.path.join(shadow, "ctypes"))
        write_file(os.path.join(shadow, "ctypes"), "__init__.py",
                   b"raise ModuleNotFoundError(\"No module named '_ctypes'\")\n")
        env = dict(os.environ)
        env["PYTHONPATH"] = shadow + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        # この形で、ctypes が、本当に読み込めないことを、先に確かめる（テストの作り方の誤りで、黙って合格にしない）
        probe = subprocess.run([sys.executable, "-B", "-c", "import ctypes"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=RUN_TIMEOUT)
        self.assertNotEqual(probe.returncode, 0, "PYTHONPATH の ctypes が、読み込まれていません")
        self.assertIn("No module named '_ctypes'", probe.stderr.decode("utf-8", "replace"))
        for args in (["check"], ["overview", NORMAL]):
            frozen, current = run_script(FROZEN, args, work, env), run_script(SCRIPT, args, work, env)
            for who, got in (("0.2.0 の写し", frozen), ("いまのスクリプト", current)):
                self.assertEqual(got.code, 0, "%s %s：%r %r" % (who, args, got.stdout[:300], got.stderr[-800:]))
                self.assertIsNone(output_problem(got.stdout), (who, args, got.stdout[:300]))
                self.assertIs(json.loads(one_line(got.stdout)).get("ok"), True, (who, args, got.stdout[:300]))
            self.assertEqual((current.code, current.stdout, current.stderr), (frozen.code, frozen.stdout, frozen.stderr),
                             args)

    # ---------------------------------------------------------------- 2回目の比べ方

    def start_pipe_capture(self, x):
        """作業フォルダ x で、名前付きパイプから取る start を、同じプロセスの中で動かす（設計書の 9.1、9.4 の (3)）。

        list_interfaces を、パイプの場所を足した一覧を返すものに差し替える（パイプは、dumpcap -D -M の一覧に出ない）。
        後片付け（x で stop を動かす）を登録してから、取り始める。x の記録を返す。
        """
        wa = script_module()
        self.assertTrue(hasattr(wa, "list_interfaces"), "スクリプトに、list_interfaces（設計書の 9.1）がありません")
        self.assertTrue(hasattr(wa, "capture_is_running"), "スクリプトに、capture_is_running（設計書の 9.1）がありません")
        real_running = wa.capture_is_running  # 差し替える前の本物（後片付けの確かめに使う）
        writer = PipeWriter(self.make_temp("wa-regression-fifo-"), os.path.join(x, CAPTURE_FOLDER, LOG_NAME))
        self.addCleanup(self.stop_pipe_capture, x, writer, real_running)
        entry = {"name": writer.path, "description": "", "addresses": [], "loopback": False}  # 設計書の 4.5 の形
        with mock.patch.object(wa, "list_interfaces", lambda *args, **kwargs: [dict(entry)]):
            code, out, err = run_in_process(wa, ["start", "--interface", writer.path,
                                                 "--duration", str(CAPTURE_SECONDS)], x)
        # 失敗したときは、書く側の様子も見せる。書く側（テスト）の誤りを、スクリプトのふるまいがないことと見分けるため
        self.assertIsNone(output_problem(out), "%r（%s）" % (out[:500], writer.describe()))
        result = json.loads(one_line(out))
        self.assertEqual((code, result.get("ok")), (0, True),
                         "パイプから取る start が、成功しませんでした：%r（%s）" % (result, writer.describe()))
        self.assertEqual(err, "")  # ResourceWarning などを、標準エラー出力に書かない（設計書の 9.1）
        with open(os.path.join(x, CAPTURE_FOLDER, STATE_NAME), encoding="utf-8") as f:
            state = json.load(f)
        self.assertEqual(state["file"], result["file"])
        self.assertIs(type(state["identity"]), int)
        # 本物の dumpcap が、いま取っている。そうでなければ、(3) と (4) は、何も確かめないことになる
        self.assertTrue(real_running(state), "取り始めた dumpcap を、capture_is_running が、動いていると見ません（%s）"
                        % writer.describe())
        return state, real_running

    def stop_pipe_capture(self, x, writer, real_running):
        """後片付け：x で stop を動かし、パイプを閉じる。dumpcap が残っていれば止め、Linux では片付ける（設計書の 9.1）。

        書く側のスレッドで、思わぬ誤りが起きていたら、最後に、テストの誤りとして知らせる。
        知らせるのは、dumpcap を止めて片付けた後である（知らせるために、後片付けを飛ばさない）。
        """
        self.stop_pipe_dumpcap(x, writer, real_running)
        self.assertIsNone(writer.error, "パイプに書く側のスレッドで、思わぬ誤りが起きました。テストの誤りです：\n%s"
                          % writer.error_text)

    def stop_pipe_dumpcap(self, x, writer, real_running):
        """stop_pipe_capture の、止めて片付けるところ。"""
        path = os.path.join(x, CAPTURE_FOLDER, STATE_NAME)
        state = None
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as f:
                    state = json.load(f)
            except ValueError:
                state = None
        if state is not None:
            run_script(SCRIPT, ["stop"], x)
        writer.close()
        if not isinstance(state, dict) or not isinstance(state.get("pid"), int):
            return
        pid = state["pid"]
        # stop で止まらなかったときだけ、テストが止める。止めるのは、本物の capture_is_running が True を返したときだけである
        if os.name == "nt":
            k = kernel32()
            h = k.OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not invalid_handle(h):
                try:
                    if real_running(state):
                        k.TerminateProcess(h, 1)
                        k.WaitForSingleObject(h, 5000)
                finally:
                    k.CloseHandle(h)
        else:
            import signal
            if real_running(state):
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)
            # 同じプロセスの中で取り始めた dumpcap は、このテストのプロセスの子である。終わったものを、os.waitpid で片付ける
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                try:
                    done, _ = os.waitpid(pid, os.WNOHANG)
                except ChildProcessError:
                    break
                if done:
                    break
                time.sleep(0.05)

    @staticmethod
    def f25_problems(got):
        """got が、F25（取っている途中のキャプチャ。設計書の 3.9）でなければ、その訳の並びを返す（F25 なら空）。

        終了コード 2、ok が false で、tshark、tshark_message、dumpcap_message、file の項目がない（3.3、3.9 の表）。
        message は、文の全体ではなく、目印の言葉だけを見る（設計書の 3.9、9.1）。F25 の目印は `stop` だけである
        （設計書の 9.4 の test_capture_messages_explain_what_to_check の表。test_capture.py と同じ）。日本語の文字があることも見る。
        """
        problem = output_problem(got.stdout)
        if problem:
            return ["標準出力が、1行の JSON（8,000 文字以内）ではありません（%s）：%r" % (problem, got.stdout[:300])]
        result = json.loads(one_line(got.stdout))
        found = []
        if got.code != 2:
            found.append("終了コードが 2 ではありません（%r）" % got.code)
        if not isinstance(result, dict):
            return found + ["結果が、JSON のオブジェクトではありません：%r" % (result,)]
        if result.get("ok") is not False:
            found.append("ok が false ではありません")
        found += ["%s の項目があります" % name for name in ("tshark", "tshark_message", "dumpcap_message", "file")
                  if name in result]
        message = result.get("message")
        if not isinstance(message, str):
            found.append("message が、文字列ではありません")
        else:
            if not JAPANESE.search(message):
                found.append("message に、日本語の文字がありません")
            if "stop" not in message:
                found.append("message に、目印の言葉 stop がありません")
        if found:
            found.append("結果：%s" % one_line(got.stdout)[:500])
        return found

    def assert_f25(self, got, what):
        """got が、F25 であることを確かめる（f25_problems）。"""
        found = self.f25_problems(got)
        if found:
            self.fail("%s が、F25 になりませんでした：\n  %s" % (what, "\n  ".join(found)))

    def test_state_file_does_not_change_results(self):
        """REQ-911：キャプチャのフォルダに、取っていない dumpcap を指す記録があっても、調べる操作の結果は、0.2.0 と同じである。

        2回目の比べ方（設計書の 9.4）。作業フォルダの wireshark-captures/ に置いた5つのキャプチャの写しで、
        overview、list（引数なしと、条件を1つ）、detail --frames 4（--hex なしと、あり）を動かす（25 個）。同時に動かさず、順に動かす。
        写しの名前は、キャプチャの名前の形（capture-20261213-153001.pcapng から capture-20261213-153005.pcapng）にする。
        記録の file の名前が、この形でないと、読めない記録になり（設計書の 3.10）、(3) と (4) の F25 を、確かめられないからである。
        中身は、もとの pcap のままである。記録のほかの値も、3.10 の形に合わせる（write_state）。
        記録の pid と identity は、(1) 終わったプロセス、(2) 動いている dumpcap でないプロセス、
        (3) 別の作業フォルダ X で、パイプから取っている本物の dumpcap の3通りにする。
        (1) と (2) は、どの OS でも、写しと1文字も違わない。(3) は、Linux では写しと比べ（記録の file が dumpcap の -w と違う）、
        Windows では 25 個とも F25 になる（記録の file を確かめない。設計書の 6章）。どの場合も、記録とログは、書き換わっていない。
        最後に、(4) X で、X のキャプチャに overview を動かすと、F25 になる（0.3.0 で、わざと変えたところなので、写しとは比べない）。

        X の dumpcap は、--duration（30 秒以内。設計書の 9.1）で、自分で止まる。(3) と (4) が、かかる時間によらず、
        いつも取っている dumpcap を指す記録で動くように、1つのキャプチャの5つのコマンドと (4) を、次のように動かす。
        動かす前に、X が取っていて、残りが X_MARGIN 秒（(4) は X_MARGIN_ONE 秒）以上あることを確かめる。足りなければ、X で stop を動かし、
        新しい作業フォルダ（x-2、x-3、…）で、取り直す。動かし終えたときに、X が、もう取っていなければ（途中で止まったので、
        後のコマンドは、取っていない dumpcap を指す記録で動いたかもしれない）、その結果は使わずに、取り直して、1回だけやり直す。
        """
        root = self.make_temp("wa-regression-state-")
        work = os.path.join(root, "work")
        folder = os.path.join(work, CAPTURE_FOLDER)
        os.makedirs(folder)
        for capture, name in zip(FIVE, COPY_NAMES):
            shutil.copy(capture, os.path.join(folder, name))
        dumpcap = os.path.join(os.path.dirname(tshark_path()), "dumpcap.exe" if os.name == "nt" else "dumpcap")
        # (1) テストが動かして、終わるのを待ったプロセス
        finished = subprocess.Popen([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL)
        finished.wait(timeout=60)
        # (2) テストが動かしている、dumpcap でないプロセス（time.sleep を続ける Python）。後片付けで止める
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(sleeper.wait, 30)
        self.addCleanup(sleeper.kill)

        def commands(name):  # 1つのキャプチャで動かす、5つのコマンド
            capture = os.path.join(CAPTURE_FOLDER, name)
            return (["overview", capture], ["list", capture], ["list", capture, "--filter", "frame.number == 4"],
                    ["detail", capture, "--frames", "4"], ["detail", capture, "--frames", "4", "--hex"])

        def one_capture(name, pid, identity, interface, check):
            """記録を、name のキャプチャを指すものに書き直し、空のログを置いて、5つのコマンドを順に動かす。

            check(args) は、1つのコマンドを動かして、違うところの説明の並びを返す。違ったコマンドの説明の並びを返す。
            """
            write_state(folder, os.path.join(work, CAPTURE_FOLDER, name), pid, identity, dumpcap, interface)
            before = snapshot(work)
            differing = []
            for args in commands(name):
                found = check(args)
                if snapshot(work) != before:
                    found.append("記録かログか、作業フォルダの中身が、書き換わりました")
                if found:
                    differing.append("・%s\n  %s" % (" ".join(args), "\n  ".join(found)))
            return differing

        def same_as_frozen(args):  # 写しと、いまのスクリプトを、続けて動かして比べる
            return compare(run_script(FROZEN, args, work), run_script(SCRIPT, args, work))

        def is_f25(args):  # いまのスクリプトだけを動かし、F25 になることを確かめる
            return self.f25_problems(run_script(SCRIPT, args, work))

        def report(mode, differing):
            if differing:
                self.fail("%s：25 個のうち %d 個で、結果が違いました：\n%s" % (mode, len(differing), "\n".join(differing[:10])))

        with self.subTest("(1) 終わったプロセスを指す記録"):
            report("(1) 0.2.0 の写しと比べて", sum((one_capture(name, finished.pid, 0, "lo", same_as_frozen)
                                                for name in COPY_NAMES), []))
        with self.subTest("(2) 動いている、dumpcap でないプロセスを指す記録"):
            report("(2) 0.2.0 の写しと比べて", sum((one_capture(name, sleeper.pid, 0, "lo", same_as_frozen)
                                                for name in COPY_NAMES), []))
        with self.subTest("(3) と (4) 本物の dumpcap が、別の作業フォルダで取っている"):
            if sys.platform not in ("linux", "win32"):
                self.skipTest("Linux と Windows のほかの OS では、start が F30 になるので、取らせられません（設計書の 4.6）")
            x = {}  # いまの X：folder（作業フォルダ）、state（記録）、began（取り始めた時刻）、real（本物の capture_is_running）

            def new_x():
                """新しい作業フォルダ X で、パイプから取り始める。後片付け（X で stop）は、start_pipe_capture が登録する。"""
                x["count"] = x.get("count", 0) + 1
                x["folder"] = os.path.join(root, "x" if x["count"] == 1 else "x-%d" % x["count"])
                os.mkdir(x["folder"])
                x["began"] = time.monotonic()  # start を動かす前の時刻。残りの時間を、短めに見積もる
                x["state"], x["real"] = self.start_pipe_capture(x["folder"])

            def x_capturing():
                """X が「取っている」かを返す（設計書の 6章）。X の記録の result は、X で stop を動かすまで null である。"""
                return (x["real"](x["state"])
                        and not has_final_line(os.path.join(x["folder"], CAPTURE_FOLDER, LOG_NAME)))

            def ensure_x(margin):
                """X が取っていて、残りが margin 秒以上あるようにする。そうでなければ、取り直す。"""
                started = "state" in x  # 取り始めに成功した X があるか
                if started and x_capturing() and CAPTURE_SECONDS - (time.monotonic() - x["began"]) >= margin:
                    return
                if started:
                    run_script(SCRIPT, ["stop"], x["folder"])  # まだ取っていれば、止める。片付けは、登録した後片付けが行う
                    del x["state"]
                new_x()

            def while_x_captures(what, body, margin):
                """X が取っている間に、body(X の作業フォルダ, X の記録) を動かして、その値を返す（上の説明の取り直し）。"""
                for _ in range(2):
                    ensure_x(margin)
                    value = body(x["folder"], x["state"])
                    if x_capturing():  # 動かし終えたときにも、取っている。だから、body の間、ずっと取っていた
                        return value
                self.fail("%s を動かしている間に、X の dumpcap が、2回とも止まりました（--duration %d 秒、残りが %d 秒以上で始めた）"
                          % (what, CAPTURE_SECONDS, margin))

            # (3) Linux では、記録の file が、dumpcap の -w と違うので、capture_is_running が False になり、F25 にしない。
            # Windows では、記録の file を確かめないので（設計書の 6章、12章の30番）、25 個とも F25 になる
            check = same_as_frozen if sys.platform == "linux" else is_f25
            differing = []
            for name in COPY_NAMES:
                differing += while_x_captures(
                    "(3) %s の5つのコマンド" % name,
                    lambda _, state, name=name: one_capture(name, state["pid"], state["identity"], state["interface"],
                                                            check),
                    X_MARGIN)
            report("(3) " + ("0.2.0 の写しと比べて" if sys.platform == "linux" else "F25 になるかを見て"), differing)

            # (4) X で、X のキャプチャのファイル（X の記録の file）に overview を動かす
            def overview_in_x(x_folder, state):
                record = os.path.join(CAPTURE_FOLDER, STATE_NAME)
                before = snapshot(x_folder)[record]
                got = run_script(SCRIPT, ["overview", state["file"]], x_folder)
                return got, before, snapshot(x_folder)[record]

            got, record_before, record_after = while_x_captures("(4) の overview", overview_in_x, X_MARGIN_ONE)
            self.assert_f25(got, "(4) overview")
            self.assertEqual(record_after, record_before, "(4) で、X の記録が書き換わりました")

    # ---------------------------------------------------------------- 記録があっても、何も作らない

    def test_analysis_creates_nothing_with_state(self):
        """REQ-603、REQ-911：記録があっても、調べる操作が動かすのは、tshark --version と、キャプチャを読む tshark の2つだけである。

        いまのスクリプトを読み込み、subprocess.run を、本物を呼んで引数を記録するものに差し替える（設計書の 9.4）。
        (1)、(2) と、壊れた記録（{）のそれぞれで、overview、list、detail を動かす。引数は、記録がないときと同じで、dumpcap は呼ばれない。
        JSON として読めて、値の形が違う記録でも、同じである。値の形が違う記録は、項目のそろった、3.10 の形に合う記録の、
        1つの値だけを変えた5つである（file の後ろに NUL の文字、file の後ろに、対になっていないサロゲート、file が整数の 123、
        pid が true、identity が文字列の "x"）。どれも、3.10 の「読めない記録」である。
        壊れた記録と、値の形が違う記録では、結果が 0.2.0 の写しと同じであることも確かめる
        （調べる操作は、記録がないときと同じに動く。設計書の 3.10）。
        調べるキャプチャ（tcp_normal.pcap の写し）の名前は、キャプチャの名前の形にする。(1) と (2) と、値を変える前の記録が、
        3.10 の形に合う記録（読める記録）になるようにするためである（設計書の 9.1）。
        空の作業フォルダで動かした check と、ほかの3つの操作の後も、作業フォルダは空のままである。
        find_dumpcap を、None を返すものに差し替えても、4つの操作の結果は変わらない。
        """
        wa = script_module()
        root = self.make_temp("wa-regression-nothing-")
        work = os.path.join(root, "work")
        folder = os.path.join(work, CAPTURE_FOLDER)
        os.makedirs(folder)
        capture = shutil.copy(NORMAL, os.path.join(folder, COPY_NAMES[0]))
        relative = os.path.join(CAPTURE_FOLDER, os.path.basename(capture))
        operations = (["overview", relative], ["list", relative], ["detail", relative, "--frames", "4"])
        tshark = tshark_path()
        dumpcap = os.path.join(os.path.dirname(tshark), "dumpcap.exe" if os.name == "nt" else "dumpcap")
        real_run, real_popen = subprocess.run, subprocess.Popen

        def calls_of(args, cwd):
            """args を、このプロセスの中で動かし、(subprocess.run の呼び出し, subprocess.Popen の呼び出し, 標準出力) を返す。"""
            runs, popens = [], []

            def spy_run(cmd, *rest, **options):
                runs.append(list(cmd))
                return real_run(cmd, *rest, **options)

            def spy_popen(cmd, *rest, **options):
                popens.append(list(cmd) if isinstance(cmd, (list, tuple)) else [cmd])
                return real_popen(cmd, *rest, **options)

            with mock.patch.object(wa.subprocess, "run", spy_run), mock.patch.object(wa.subprocess, "Popen", spy_popen):
                code, out, err = run_in_process(wa, args, cwd)
            return runs, popens, out

        # 記録がないとき（subprocess.run の呼び出しと、標準出力）
        baseline = {tuple(args): calls_of(args, work) for args in operations}
        for args, (runs, popens, out) in baseline.items():
            self.assertEqual([cmd[1:] for cmd in runs][:1], [["--version"]], args)
            self.assertEqual(len(runs), 2, args)

        finished = subprocess.Popen([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL)
        finished.wait(timeout=60)
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(sleeper.wait, 30)
        self.addCleanup(sleeper.kill)

        def broken():
            write_file(folder, STATE_NAME, b"{")
            write_file(folder, LOG_NAME, b"")

        def bad_values(**changes):
            """JSON のオブジェクトとして読めて、項目もそろっているが、1つの値だけ、形が違う記録を置く。
            3.10 の表の「読むときに確かめること」に合わないので、読めない記録である。
            調べる操作は、記録がないときと同じに、0.2.0 と同じに動く（設計書の 3.10 の 2 と、その表）。
            """
            state = write_state(folder, capture, finished.pid, 0, dumpcap)
            state.update(changes)
            write_file(folder, STATE_NAME, json.dumps(state, ensure_ascii=True).encode("ascii"))

        # (名前, 記録を置く関数, 0.2.0 の写しとも比べるか)。(1) と (2) は、test_state_file_does_not_change_results で比べる
        modes = (("(1) 終わったプロセス", lambda: write_state(folder, capture, finished.pid, 0, dumpcap), False),
                 ("(2) 動いている、dumpcap でないプロセス", lambda: write_state(folder, capture, sleeper.pid, 0, dumpcap),
                  False),
                 ("壊れた記録", broken, True),
                 ("file に NUL の文字", lambda: bad_values(file=capture + "\u0000x"), True),
                 ("file に、対になっていないサロゲート", lambda: bad_values(file=capture + "\ud800"), True),
                 ("file が数", lambda: bad_values(file=123), True),
                 ("pid が真偽値", lambda: bad_values(pid=True), True),
                 ("identity が文字列", lambda: bad_values(identity="x"), True))
        for mode, place, against_frozen in modes:
            with self.subTest(mode):
                place()
                before = snapshot(work)
                for args in operations:
                    runs, popens, out = calls_of(args, work)
                    # 呼ばれたのは、tshark --version と、キャプチャを読む tshark の2回だけで、引数は、記録がないときと同じ
                    self.assertEqual(runs, baseline[tuple(args)][0], args)
                    # dumpcap は呼ばれない。subprocess.Popen で動いたのも、tshark だけである
                    for cmd in popens:
                        self.assertEqual(cmd[0], tshark, (args, cmd))
                    # 結果も、記録がないときと同じ
                    self.assertEqual(out, baseline[tuple(args)][2], args)
                    if against_frozen:  # 別のプロセスで、0.2.0 の写しと、いまのスクリプトを、続けて動かして比べる
                        differing = compare(run_script(FROZEN, args, work), run_script(SCRIPT, args, work))
                        self.assertEqual(differing, [], args)
                self.assertEqual(snapshot(work), before, "記録かログか、作業フォルダの中身が、書き換わりました")

        # 空の作業フォルダで、check と、ほかの3つの操作を動かす。作業フォルダは空のままで、wireshark-captures/ もできない
        empty = os.path.join(root, "empty")
        os.mkdir(empty)
        four = (["check"], ["overview", NORMAL], ["list", NORMAL], ["detail", NORMAL, "--frames", "4"])
        outputs = {}
        for args in four:
            runs, popens, out = calls_of(args, empty)
            outputs[tuple(args)] = out
            self.assertIsNone(output_problem(out), (args, out[:300]))
            self.assertIs(json.loads(one_line(out)).get("ok"), True, (args, out[:300]))
        self.assertEqual(os.listdir(empty), [])

        # 調べる操作は、dumpcap に頼らない。find_dumpcap が None を返しても、4つの操作の結果は変わらない
        with self.subTest("find_dumpcap が None を返す"):
            self.assertTrue(hasattr(wa, "find_dumpcap"), "スクリプトに、find_dumpcap（設計書の 9.1）がありません")
            with mock.patch.object(wa, "find_dumpcap", lambda *args, **kwargs: None):
                for args in four:
                    self.assertEqual(run_in_process(wa, args, empty)[1], outputs[tuple(args)], args)
            self.assertEqual(os.listdir(empty), [])


if __name__ == "__main__":
    unittest.main()
