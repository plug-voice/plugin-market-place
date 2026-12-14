"""Wireshark のキャプチャファイルを tshark で調べ、結果を JSON 1つで返す。キャプチャを取ることもできる。

  wireshark_analysis.py check
  wireshark_analysis.py overview キャプチャ [--decode-as 指定]... [--lua ファイル]...
  wireshark_analysis.py list キャプチャ [--filter 条件] [--columns フィールド...] [--limit 行数] [--start 行]
                             [--decode-as 指定]... [--lua ファイル]...
  wireshark_analysis.py detail キャプチャ --frames 番号... [--layers 層...] [--hex]
                               [--decode-as 指定]... [--lua ファイル]...
  wireshark_analysis.py interfaces
  wireshark_analysis.py start --interface 口 [--duration 秒] [--capture-filter 条件]
  wireshark_analysis.py stop
  wireshark_analysis.py status [--wait]

check は、tshark の場所と版を確かめる。overview は、キャプチャ全体の統計（概観）を返す。
list は、条件に合うパケットを、1パケット1行で返す。detail は、少数のパケットの、層ごとの中身を返す。
interfaces は、取る口の一覧を返す。start は、dumpcap を裏で動かして、キャプチャを取り始め、すぐに返る。
stop は、取っているキャプチャを止める。status は、取っているか、止まったか、止まった理由を返す。
標準出力には、結果の JSON を1つだけ、1行で、ASCII の文字で書く。
終了コード：0 成功、2 利用者が直せる失敗（入力や環境の誤り）、1 それ以外の失敗。
uv run --no-project --no-config で動かす。使うのは、Python の標準ライブラリだけである。
ファイルを作るのは、キャプチャを取る操作だけで、作る場所は、作業フォルダの wireshark-captures/ の中だけである。
調べる操作は、何も作らない。キャプチャは、読むだけである。tshark と dumpcap の引数は、このスクリプトが組み立てる。

決まりは、設計書（docs/design/design.md）の3章〜6章にある。コメントの F1〜F30 は、その 3.9 の、失敗の番号である。
"""

import argparse
try:
    # ctypes は、Windows でだけ使う（設計書の 3.1）。_ctypes のない Python（libffi なしで作ったもの）もある。
    # 読めなくても止めない。Linux の操作と、調べる操作は、0.2.0 と同じく、ctypes なしで動く
    import ctypes
except ImportError:
    ctypes = None
import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import traceback

# tshark と dumpcap に、設定のフォルダとホームとして渡す場所。スキルのフォルダの中を指すが、このフォルダは作らない。
# 存在しないので、利用者の Wireshark の設定も、利用者が Wireshark に入れた Lua も、読まれない（REQ-606、REQ-512）
NO_CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "no-wireshark-config")

# tshark が PATH にないときに探す、OS ごとの決まった場所（REQ-102）
if os.name == "nt":
    # ProgramW6432 を先に見る。32 ビットの Python から見ると、ProgramFiles は「Program Files (x86)」を指すからである
    TSHARK_PLACES = [os.path.join(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles")
                                  or r"C:\Program Files", "Wireshark", "tshark.exe")]
    INSTALL_HINT = ("Windows では、Wireshark の公式サイト（https://www.wireshark.org/download.html）の"
                    "インストーラーで入れます（TShark は、初めから選ばれています）。")
    DUMPCAP_HINT = "dumpcap は、Wireshark のインストーラーで、tshark と同じフォルダに入ります。Wireshark を入れ直してください。"
else:
    TSHARK_PLACES = ["/usr/bin/tshark", "/usr/local/bin/tshark"]
    INSTALL_HINT = ("Ubuntu や Debian では、sudo apt install tshark で入れます。"
                    "ほかの Linux では、ディストリビューションのパッケージ（wireshark や tshark）で入れます。")
    DUMPCAP_HINT = ("Ubuntu や Debian では、dumpcap は wireshark-common のパッケージに入っていて、tshark と一緒に入ります。"
                    "ほかの Linux では、tshark と同じフォルダに dumpcap があるかを確かめてください。")

MIN_VERSION = (4, 2)   # これより古い tshark では、キャプチャを読まない（REQ-020）
TIME_LIMIT = 90        # tshark の呼び出し1回を待つ秒数（REQ-604）。dumpcap -D -M と、Windows で止めるための Python も同じ
RESULT_CHARS = 8000    # 1回の結果の文字数の上限（REQ-605）
OVERVIEW_CHARS = 4000  # 概観の結果の文字数の上限（REQ-202）
VALUE_CHARS = 120      # 文字列の値1つの文字数の上限（REQ-306）
MESSAGE_CHARS = 500    # 結果に添える、tshark と dumpcap のメッセージの文字数の上限
LIMIT_DEFAULT = 50     # 一覧で返す行数の、既定の値（REQ-304）
LIMIT_MAX = 200        # 一覧で返す行数の、指定できる上限（REQ-304）
FRAMES_MAX = 5         # 詳細で、一度に指定できるフレームの数（REQ-401）
PAIRS_MAX = 10         # 概観で返す、通信相手の組の数（REQ-201）

# キャプチャを取る操作の場所と上限（設計書の 3.8、3.10）
CAPTURE_FOLDER = "wireshark-captures"  # 作業フォルダの中の、キャプチャと記録とログを置くフォルダ（REQ-915）
STATE_NAME = ".capture.json"           # いちばん新しいキャプチャの記録（dumpcap のプロセスの番号など）
LOG_NAME = ".capture.log"              # いちばん新しいキャプチャの、dumpcap の標準エラー出力
LOCK_NAME = ".capture.lock"            # start のロック。空のファイルで、start が取り始めている間にある（途中で止められた start のものは、残ることがある）
STATE_BYTES = 1000000        # 記録を読む大きさの上限（バイト）。スクリプトが書く記録は、この 100 分の 1 にも届かない
LOG_BYTES = 1000000          # ログを読む大きさの上限（バイト）。超えたら、最後の分だけを読む（最後の数の行は、終わりにある）
CAPTURE_TIME_LIMIT = 600     # 取る時間の上限の秒数。--duration の上限でもある（REQ-907）
CAPTURE_SIZE_LIMIT_KB = 100000  # キャプチャのファイルの大きさの上限。dumpcap の 1 kB は 1,000 バイトである（REQ-907）
READY_TIME_LIMIT = 10        # dumpcap が取り始めるのを待つ秒数
STOP_WAIT = 5                # 止める指示を送った後に、止まるのを待つ秒数。強制的に止めた後も、同じだけ待つ
STOP_GRACE = 0.5             # 止める指示を送る前に待つ秒数。直前に届いたパケットを、失わないためである
WAIT_LIMIT = 60              # status --wait が、止まるのを待つ秒数（REQ-912）
LOCK_STALE_SECONDS = 60      # start のロックを、古いとみなすまでの秒数。古いロックは、1回だけ、消して取り直す
REASON_MARGIN = 0.5          # 止まった理由（長さ、上限の時間）を決めるときの、時刻の余裕の秒数
COARSE_TIME_STEP = 2         # ログの更新時刻に、秒より細かい部分がないときに、余裕に足す秒数（FAT32 は 2 秒きざみ）

# 記録（.capture.json）に、そろっていなければならない項目（設計書の 3.10）
STATE_KEYS = ("pid", "identity", "file", "interface", "capture_filter", "started_at", "started", "duration",
              "stop_after_seconds", "size_limit_kb", "dumpcap", "args", "stop_sent", "result")
# キャプチャのファイルの名前の形（capture-YYYYMMDD-HHMMSS.pcapng。同じ名前があるときは、-2、-3、… が付く）。
# 記録の file の名前の部分を、re.fullmatch で、この形と比べる
CAPTURE_FILE_PATTERN = r"capture-[0-9]{8}-[0-9]{6}(-[0-9]+)?\.pcapng"
# 記録の時刻（started_at と、結果の stopped_at）の形。PC の時間帯の ISO 8601 で、秒まで、時差を付ける。
# 時差は、±HH:MM か、秒まである ±HH:MM:SS である。秒まである形は、時差に秒の端数がある時間帯で、isoformat が書く
TIME_PATTERN = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}(:[0-9]{2})?"
# 止まった理由（記録の結果の reason）は、この5つのどれかである
REASONS = ("stop", "duration", "time_limit", "size_limit", "other")

# Windows の、プロセスを開くときの権限と、待つ関数の答え（ctypes で呼ぶ。Windows でだけ使う）
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
WAIT_TIMEOUT = 0x102

# Windows で、dumpcap に止める指示（Ctrl+Break）を送る、小さな Python のプログラム。別のプロセスで動かす（設計書の 4.7）。
# 自分のコンソールから離れて、dumpcap のコンソールにつながり、自分は Ctrl+C を無視して、dumpcap のプロセスグループに送る
CTRL_BREAK_PROGRAM = (
    "import ctypes, sys\n"
    "kernel = ctypes.WinDLL('kernel32')\n"
    "pid = int(sys.argv[1])\n"
    "kernel.FreeConsole()\n"
    "attached = kernel.AttachConsole(pid)\n"
    "kernel.SetConsoleCtrlHandler(None, True)\n"
    "sent = kernel.GenerateConsoleCtrlEvent(1, pid) if attached else 0\n"
    "kernel.FreeConsole()\n"
    "sys.exit(0 if sent else 1)\n"
)

# 一覧の決まった列（REQ-301）。結果での列の名前と、その値を取る tshark のフィールド
LIST_COLUMNS = {"number": "frame.number", "time": "frame.time_relative", "source": "_ws.col.def_src",
                "destination": "_ws.col.def_dst", "protocol": "_ws.col.protocol", "length": "frame.len",
                "info": "_ws.col.info"}

# キャプチャを読む tshark が、終了コード 1〜4 で終わったときに伝える文（F10〜F13）。
# どれも、利用者が直せる失敗である。誤りは tshark が見つけるので、tshark のメッセージを添えて返す
TSHARK_FAILED = {
    1: "tshark が、列のフィールドの名前か、Decode As の指定を受け付けませんでした。"
       "tshark のメッセージを見て、--columns と --decode-as の書き方を確かめてください。",
    2: "キャプチャを最後まで読めませんでした。途中で切れているか、壊れています。結果は返しません。"
       "キャプチャを取り直すか、Wireshark で開いて保存し直してください。",
    3: "キャプチャを開けませんでした。場所と、.pcap か .pcapng のファイルであることを確かめてください。",
    4: "tshark が、条件（表示フィルタ）を受け付けませんでした。書き方の誤りか、tshark にないフィールドの名前です。"
       "tshark のメッセージを見て、条件を直してください。独自のプロトコルのフィールドは、その Lua ディセクタが Wireshark に入っているか、--lua で渡したときだけ使えます。",
}
TSHARK_FAILED[14] = TSHARK_FAILED[2]  # tshark 4.6 は、キャプチャを最後まで読めなかったときの終了コードを、2 から 14 に変えた

USAGE = ("使い方：check ｜ overview キャプチャ ｜ list キャプチャ [--filter 条件] ｜ detail キャプチャ --frames 番号"
         " ｜ interfaces ｜ start --interface 口 [--duration 秒] [--capture-filter 条件] ｜ stop ｜ status [--wait]")

# キャプチャを取る操作の失敗で、利用者に伝える文（F20、F22、F23）
NO_NPCAP = ("Npcap が入っていないので、キャプチャを取れません。Npcap（https://npcap.com/）を入れてから、もう一度試してください。"
            "Wireshark のインストーラーでも、Npcap を選んで入れられます。")
PICK_FROM_LIST = "interfaces で取る口の一覧を見て、その name を、そのまま --interface に書いてください。"
BAD_CAPTURE_FILTER = ("dumpcap が、取る条件（キャプチャフィルタ）を受け付けませんでした。"
                      "取る条件は、表示フィルタとは書き方が違います（例：host 10.0.0.1 and port 80）。"
                      "dumpcap のメッセージを見て、--capture-filter を直してください。")
# ほかの start のロックがあるときの文（F24）。stop は勧めない。ほかの start が、まだ記録を書き終えていないことがある。
# 前の start が、強制的に止められて、ロックだけが残ったときにも出る。終わりの2つの文は、そのときのためである。
# 「1分」は、LOCK_STALE_SECONDS のことである（残ったロックは、60 秒たてば、次の start が取り直す）
START_IN_PROGRESS = ("この作業フォルダでは、ほかの start が、いま、キャプチャを取り始めているところです。"
                     "一度に取れるのは、1つだけです。少し待ってから、status で確かめてください。"
                     "前の start が途中で止められたときも、こうなります。そのときは、1分ほど待つと、取り始められます。")
# 取り始めに失敗した start の message の中の文。0 バイトでないファイルが残ったときは、残ったファイルの文に置き換える
NOT_CAPTURED = "キャプチャは取っていません。"
# stop が、記録に入っていた結果を返すときに、message の初めに付ける文
ALREADY_STOPPED = "キャプチャは、もう止まっています。"

# Windows の kernel32 を、使う関数の型を決めてから覚えておく（windows_kernel）
_kernel32 = None


class Stop(Exception):
    """失敗して終わるときに起こす。main が受け取り、失敗の結果にして返す。

    code は終了コード、message は利用者に伝える文。
    tshark_message は、tshark が失敗したときだけ渡す。tshark が標準エラー出力に書いたものである。
    dumpcap_message は、dumpcap が失敗したときだけ渡す。dumpcap が標準エラー出力（ログ）に書いたものである。
    file は、もう取っているときだけ渡す。いま取っているキャプチャの場所である。
    bare は、tshark を見つけた後でも、結果に tshark を入れないときに真にする（取り始める前の、長さの確かめ。
    start が、tshark を見つけた後に確かめ直して出す F24、F28、リンクの F29 と、ロックで断った F24）。
    message は、start の片づけが、残ったファイルの文に書き換えることがある（設計書の 4.6 の「取りかけのファイル」）。
    """

    def __init__(self, code, message, tshark_message=None, dumpcap_message=None, file=None, bare=False):
        super().__init__(message)
        self.code, self.message, self.tshark_message = code, message, tshark_message
        self.dumpcap_message, self.file, self.bare = dumpcap_message, file, bare


def cut(value, limit=VALUE_CHARS):
    """長い文字列を、先頭の limit 文字で切る。切ったことが分かるように、切った文字数を後ろに付ける（REQ-306）。"""
    if len(value) <= limit:
        return value
    return f"{value[:limit]}...[cut {len(value) - limit} chars]"


def dump(result):
    """結果を、1行の JSON にする。

    ASCII の文字だけで書く。日本語は、JSON の決まりの、16進の番号で書いた形になる。
    こうすると、PowerShell と bash のどちらで受けても、文字が化けない（REQ-015）。
    """
    return json.dumps(result, ensure_ascii=True, separators=(",", ":"))


def fit(text, room):
    """text の先頭から、JSON にしたときに room 文字に収まるところまでを返す。

    長さは、JSON にした後の文字数で数える。結果の上限が、その文字数で決まっているからである。
    改行は2文字に、日本語の文字は6文字になるので、text の文字数とは合わない。
    """
    keep = 0  # 残す文字数
    for char in text:
        room -= len(dump(char)) - 2  # この1文字の、JSON での文字数。前後の " は数えない
        if room < 0:
            break
        keep += 1
    return text[:keep]


def failure(message, tshark=None, tshark_message=None, dumpcap_message=None, file=None):
    """失敗の結果を作る。項目は、ok、message、tshark、tshark_message、dumpcap_message、file の順に並べる。

    tshark は、見つけた後の失敗にだけ入れる。tshark_message は、tshark が失敗したときにだけ入れる。
    dumpcap_message は、dumpcap が失敗して、何か書いたときにだけ入れる。file は、もう取っているときにだけ入れる。
    """
    result = {"ok": False, "message": message}
    if tshark:
        result["tshark"] = tshark
    if tshark_message is not None:
        # tshark のメッセージは、とても長いことがある。そのまま返すと、大きさの上限を守れない
        result["tshark_message"] = cut(tshark_message.strip(), MESSAGE_CHARS)
    if dumpcap_message and dumpcap_message.strip():
        result["dumpcap_message"] = cut(dumpcap_message.strip(), MESSAGE_CHARS)
    if file is not None:
        result["file"] = file
    return result


def too_long(limit):
    """結果が上限に収まらないときの文（F17）。文の中の数は、その操作の上限である。"""
    return (f"結果が、上限の {limit} 文字に収まりませんでした。引数を短くして、もう一度試してください"
            "（キャプチャの場所を短くする、--columns の列を減らす、など）。")


def tool_environment():
    """tshark と dumpcap に渡す環境変数。利用者の Wireshark の設定を読ませない（REQ-606）。ほかの環境変数は、変えない。"""
    return dict(os.environ, WIRESHARK_CONFIG_DIR=NO_CONFIG, HOME=NO_CONFIG)


def find_tshark():
    """tshark の場所を返す。PATH から探し、なければ、OS ごとの決まった場所から探す（REQ-102）。"""
    path = shutil.which("tshark")
    # 作業フォルダにある tshark は、使わない。Windows の shutil.which は、PATH より先に、今いるフォルダを探す。
    # そこには、人から受け取ったキャプチャと一緒に、ほかのファイルが置かれることがある。
    # フォルダは、シンボリックリンクをたどった後の場所で比べる。見つかったファイルそのものは、たどらない
    if path and os.path.realpath(os.path.dirname(path)) != os.path.realpath(os.getcwd()):
        return path
    for path in TSHARK_PLACES:
        if os.path.isfile(path):
            return path
    raise Stop(2, "tshark が見つかりません。Wireshark（tshark）を入れてから、もう一度試してください。" + INSTALL_HINT)  # F4


def run_program(command):
    """プログラムを動かして、終わるのを待つ。終了コードと、標準出力と、標準エラー出力を返す。

    tshark と、dumpcap -D -M は、ここで動かす。シェルを通さずに、引数の並びで渡す（REQ-601）。
    標準入力は、つながない。入力を待って止まらないようにするためである。
    出力は、UTF-8 として読む。読めないバイトは、置き換えの文字にする。
    キャプチャの中にどんなバイトがあっても、スクリプトが落ちないようにするためである。
    時間を超えたら、Python が止めて、subprocess.TimeoutExpired を起こす（REQ-604）。
    """
    return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          encoding="utf-8", errors="replace", timeout=TIME_LIMIT, env=tool_environment())


def run_tshark(tshark, args):
    """tshark を動かして、終わるのを待つ。tshark を動かすのは、ここだけである。"""
    tshark["args"] = args  # 結果には、最後に動かした引数を入れる。利用者が、同じことを自分で確かめられる（REQ-608）
    try:
        return run_program([tshark["path"]] + args)
    except subprocess.TimeoutExpired:  # F8。tshark は、Python が止めている。途中までの出力は、使わない
        raise Stop(1, f"tshark が {TIME_LIMIT} 秒で終わらなかったので、止めました。結果は返しません。"
                      "キャプチャが大きすぎるようです。調べたいところだけを取り出した、小さいキャプチャで試してください。")


def check_version(tshark):
    """tshark の版を確かめて、tshark["version"] に入れる。古すぎるときは、キャプチャを読まずに止める（REQ-020）。"""
    done = run_tshark(tshark, ["--version"])
    # 版は、出力の1行目から読む。re.match は、出力の先頭からしか探さない。終了コードは、見ない
    found = re.match(r"TShark \(Wireshark\) (\d+)\.(\d+)\.(\d+)", done.stdout)
    if not found:  # F5
        raise Stop(1, "tshark の版を読めませんでした。tshark --version が動くかを確かめてください。", done.stderr)
    tshark["version"] = ".".join(found.groups())
    # 版は、数として比べる。文字として比べると、4.10 が 4.2 より古いことになる
    if (int(found.group(1)), int(found.group(2))) < MIN_VERSION:  # F6
        raise Stop(2, f"tshark の版が {tshark['version']} で、古すぎます。"
                      f"{MIN_VERSION[0]}.{MIN_VERSION[1]} 以上が要ります。Wireshark を更新してください。")


def runs_as_linux_root():
    """Linux で、root のユーザーか root のグループとして動かされているかを返す。

    ユーザーとグループの、実際の番号と実効の番号の、4つを見る。1つでも 0 なら、tshark は Lua ディセクタを読み込まない。
    先に OS を見る。Windows には、この4つの関数がないからである。
    """
    return sys.platform == "linux" and 0 in (os.getuid(), os.geteuid(), os.getgid(), os.getegid())


def installed_lua(folder=None):
    """利用者が Wireshark に入れてある Lua（利用者の Lua のフォルダの中の .lua）の場所を、tshark が読む順に返す（REQ-516）。

    tshark には、利用者の設定を読ませない（run_program）。そうすると、tshark は、このフォルダの Lua も読まなくなる。
    だから、スクリプトが、tshark と同じ選び方で探して、渡す。下のフォルダが先で、名前は文字の番号の順である。
    . で始まるファイルと、いちばん上の init.lua は、tshark も読まない。
    """
    top = folder is None
    if top and os.name == "nt":
        if not os.environ.get("APPDATA"):
            return []
        folder = os.path.join(os.environ["APPDATA"], "Wireshark", "plugins")
    elif top:
        folder = os.path.join(os.path.expanduser("~"), ".local", "lib", "wireshark", "plugins")
    try:
        names = sorted(os.listdir(folder))
    except OSError:  # フォルダがない、読めない
        return []
    found = []
    for name in names:
        if os.path.isdir(os.path.join(folder, name)):
            found += installed_lua(os.path.join(folder, name))
    for name in names:
        if (name.lower().endswith(".lua") and not name.startswith(".") and not (top and name == "init.lua")
                and os.path.isfile(os.path.join(folder, name))):
            found.append(os.path.join(folder, name))
    return found


def read_capture(tshark, options, operation_args):
    """キャプチャを読む tshark を動かして、標準出力を返す。失敗したときは、Stop を起こす。

    operation_args は、操作ごとの引数である。どの操作にも共通の引数は、ここで前に付ける。
    利用者の値は、どれも、値を取るオプションのすぐ後ろに置く。値が - で始まっていても、オプションにならない（REQ-602）。
    """
    args = ["-n", "-r", options.capture]  # -n は、名前解決を切る（REQ-606）
    for spec in options.decode_as:
        args += ["-d", spec]
    for path in installed_lua():  # 利用者が Wireshark に入れてある Lua は、指定がなくても使う（REQ-516）
        args += ["-X", "lua_script:" + path]
    for path in options.lua:
        # tshark は、Lua ディセクタのファイルを開けなくても、失敗にしない。独自のプロトコルを読めていない結果が、
        # 成功として返ってしまう。だから、開けることを、先に確かめる。中身は、読まない（REQ-513）。
        # 開くのは、ふつうのファイルだけである。名前付きパイプは、開くだけで、書き手が現れるまで止まり、結果が返らない
        try:
            if not os.path.isfile(path):
                raise OSError("not a regular file")
            open(path, "rb").close()
        except OSError:  # F7
            raise Stop(2, f"Lua ディセクタ {path} を開けません。場所と、読めるファイルであることを確かめてください。")
        # lua_script: は、ここで前に付ける。こうすると、利用者の値で、-X のほかの働きを選べない
        args += ["-X", "lua_script:" + path]
    # root で動かした tshark は、何も知らせずに、Lua ディセクタを読み込まない。これも、先に断る（REQ-515）
    if options.lua and runs_as_linux_root():  # F18
        raise Stop(2, "Linux の管理者（root）として動かしているので、tshark が Lua ディセクタを読み込みません。"
                      "結果は返しません。管理者でないユーザーで、もう一度動かしてください。")
    # -2 は、キャプチャを2回読む指定である。あとのパケットを見ないと決まらない値も出る（REQ-308）
    done = run_tshark(tshark, args + ["-2"] + operation_args)
    # Lua ディセクタの書き方が誤っていても、tshark は成功で終わることがある。終了コードより先に、メッセージで見分ける
    if options.lua and re.search(r"(?m)^tshark: Lua: ", done.stderr):
        # 同じプロトコルの Lua ディセクタが、すでに読み込まれているときは、失敗にしない（REQ-517）。
        # tshark は、後のものを読まずに、先に読み込んだもので、キャプチャを読んでいる
        repeated = re.findall(r"(?m)^(.+?):\d+: .*there cannot be two protocols with the same", done.stderr)
        if len(repeated) < len(re.findall(r"(?m)^tshark: Lua: ", done.stderr)):  # F9
            raise Stop(2, "tshark が、Lua ディセクタを読み込めませんでした。"
                          "tshark のメッセージを、Lua ディセクタを用意した人に伝えてください。", done.stderr)
        tshark["note"] = (f"Lua ディセクタ {'、'.join(repeated)} は、読み込んでいません。"
                          "同じプロトコルの Lua ディセクタが、すでに読み込まれているからです（Wireshark に入れてあるもの、など）。"
                          "先に読み込まれたものを使いました。")
    # 失敗の終了コードのときは、標準出力を使わない。途中で切れたキャプチャでは、途中までの結果が出ているからである
    if done.returncode in TSHARK_FAILED:  # F10〜F13
        raise Stop(2, TSHARK_FAILED[done.returncode], done.stderr)
    if done.returncode != 0:  # F14
        raise Stop(1, f"tshark が、思わぬ終わり方をしました（終了コード {done.returncode}）。"
                      "tshark のメッセージを見てください。", done.stderr)
    return done.stdout


def do_check(tshark, options):
    """check：tshark の場所と版を返す。版は、main が、どの操作でも先に確かめている。"""
    return {"ok": True, "message": "tshark を使えます。", "tshark": tshark}


def do_overview(tshark, options):
    """overview：キャプチャ全体の統計を返す。tshark を1回だけ動かし、統計をまとめて取る。"""
    out = read_capture(tshark, options, ["-q", "-z", "io,stat,0", "-z", "io,phs", "-z", "conv,ip", "-z", "conv,ipv6",
                                         "-z", "expert,note"])
    # tshark の出力は、決まった見出しの行で、統計ごとに分かれている。上から読み、形の合う行だけを拾う
    tables = {"Protocol Hierarchy Statistics": [], "IPv4 Conversations": [], "IPv6 Conversations": []}
    counts = {}     # 警告の (重さ, 文) から、件数への対応。初めに出た順に並ぶ
    duration = 0.0  # 期間の行が見つからなければ、0.0 のまま返す
    section = None  # いま読んでいる統計
    for line in out.split("\n"):
        level = re.fullmatch(r"(Errors|Warns|Notes) \(\d+\)", line)
        if level:
            section = level.group(1)
        elif line in tables:
            section = line
            # 警告の文には、キャプチャの中の文字が、改行ごと入ることがある。見出しと同じ行も、作れる。
            # tshark は、本物の表を、警告より後ろに出す。見出しが出るたびに拾い直せば、本物の表だけが残る
            tables[section] = []
        elif "IO Statistics" in line:
            section = "IO Statistics"
        elif section == "Protocol Hierarchy Statistics":
            row = re.fullmatch(r"( *)(\S+) +frames:(\d+) bytes:\d+", line)
            if row:  # 階層は、空白2個の字下げで表される
                tables[section].append({"depth": len(row.group(1)) // 2, "name": row.group(2),
                                        "packets": int(row.group(3))})
        elif section in tables:  # IPv4 か IPv6 の、通信相手の組
            cells = line.split()
            # 数のところが数字でない行は、組の行ではない。読み飛ばす
            if len(cells) == 14 and cells[1] == "<->" and all(re.fullmatch(r"[0-9]+", cells[i]) for i in (3, 6, 9)):
                tables[section].append({"a": cells[0], "b": cells[2], "packets": int(cells[9]),
                                        "a_to_b": int(cells[6]), "b_to_a": int(cells[3])})
        elif section == "IO Statistics":
            row = re.search(r"Duration: *([0-9]+(\.[0-9]+)?) *secs", line)
            if row:
                duration = float(row.group(1))
        elif section:  # 警告
            row = re.match(r" *(\d+) +(.*\S)", line)
            if row:
                # tshark は、文がまったく同じ警告ごとに数える。Duplicate ACK (#1)、(#2) … は、別の行になる。
                # 単独の数字を N に置き換えて、数字だけが違う警告を、1件にまとめる
                key = (section, cut(re.sub(r"\b\d+\b", "N", " ".join(row.group(2).split()))))
                counts[key] = counts.get(key, 0) + int(row.group(1))
    protocols = tables["Protocol Hierarchy Statistics"]
    # tshark 4.6 は、いちばん外に、どのパケットにもある frame の層を、いつも出す。4.2 は、ふつうは出さないが、
    # frame のフィールドを読む Lua ディセクタを渡したときは、出す（実測の記録の M20）。
    # 版や Lua ディセクタで結果が変わらないように、いちばん外が frame の1つだけのときは、それを外して、深さを1つずつ浅くする
    if [protocol["name"] for protocol in protocols if protocol["depth"] == 0] == ["frame"]:
        protocols = [dict(protocol, depth=protocol["depth"] - 1) for protocol in protocols[1:]]
    outermost = [protocol for protocol in protocols if protocol["depth"] == 0]
    pairs = sorted(tables["IPv4 Conversations"] + tables["IPv6 Conversations"],
                   key=lambda pair: pair["packets"], reverse=True)
    result = {
        "ok": True, "message": "概観です。", "tshark": tshark,
        # パケットの数は、いちばん外の層の数の合計にする。期間の統計は、パケットが1個のとき、数の行を出さない
        "packets": sum(protocol["packets"] for protocol in outermost),
        "duration_seconds": duration,
        "link_types": [protocol["name"] for protocol in outermost],
        "protocols": protocols, "protocols_omitted": 0,
        "pairs": pairs[:PAIRS_MAX], "pairs_omitted": len(pairs[PAIRS_MAX:]),
        "warnings": [{"level": level, "count": count, "summary": summary}
                     for (level, summary), count in counts.items()],
        "warnings_omitted": 0,
        "truncated": len(pairs) > PAIRS_MAX,
    }
    # 下のループは、1件を省くたびに、結果を JSON にし直す。警告が何万種類もあるキャプチャでは、それだけで何十秒もかかる。
    # そこで、先に、入りうる件数までに減らす。1件は、JSON で 30 文字より長い。これより多くは、どのみち入らない
    most = OVERVIEW_CHARS // 30
    for name in ("warnings", "protocols"):
        if len(result[name]) > most:
            result[name + "_omitted"] = len(result[name]) - most
            del result[name][most:]
            result["truncated"] = True
    while len(dump(result)) > OVERVIEW_CHARS:
        # いちばん件数の多いものの、最後の1件を省く。件数が同じなら、この並びで先のものを選ぶ（max は、初めのものを返す）
        name = max(("warnings", "protocols", "pairs"), key=lambda item: len(result[item]))
        if not result[name]:
            break  # 3つとも空にしても、収まらない。main が、収まらないという失敗（F17）にする
        result[name].pop()
        result[name + "_omitted"] += 1
        result["truncated"] = True
    return result


def list_row(cells):
    """一覧の1行を、結果の形にする。フレーム番号と長さは整数に、時刻は小数にする。ほかは文字列のままで、長ければ切る。"""
    row = [cut(cell) for cell in cells]
    row[0], row[1], row[5] = int(cells[0]), float(cells[1]), int(cells[5])
    return row


def do_list(tshark, options):
    """list：条件に合うパケットを、1パケット1行で返す。

    tshark には、合うパケットを全部出させる。総数を数えるのは、このスクリプトである。AI には数えさせない。
    """
    fields = list(LIST_COLUMNS.values())
    extra = []
    for field in options.columns:
        # 決まった列と同じもの、2回目のもの、画面の列を指す名前（_ws.col.…）は、足さない。
        # 足すと、tshark は、後ろの列にだけ値を出し、決まった列を空にする
        if field not in fields + extra and not field.startswith("_ws.col."):
            extra.append(field)
    fields += extra
    args = ["-Y", options.filter] if options.filter else []  # 空の条件は、書かなかったものとして扱う
    args += ["-T", "fields"]
    for field in fields:
        args += ["-e", field]
    # splitlines() は使わない。値の中の制御文字でも、行が分かれてしまう
    lines = read_capture(tshark, options, args).split("\n")
    if lines[-1] == "":
        lines.pop()  # 捨ててよい空の行は、最後の1つだけ
    # 行やセルの前後の空白は、取り除かない。値のないセルは、空の文字列になる
    table = [line.split("\t") for line in lines]
    # Lua ディセクタは、print で標準出力に書ける。その行をパケットとして数えると、総数が狂う。
    # 数にするセル（フレーム番号、時刻、長さ）は、形も確かめる。Python は、nan や 1_0 のような文字も、数として読むからである。
    # 時刻が前に戻るキャプチャでは、時刻が負になる
    shapes = {0: r"[0-9]+", 1: r"-?[0-9]+\.[0-9]+", 5: r"[0-9]+"}
    if any(len(cells) != len(fields) or not all(re.fullmatch(shape, cells[i]) for i, shape in shapes.items())
           for cells in table):  # F15
        raise Stop(2, "tshark の出力に、パケットの行でないものが混ざっています。結果は返しません。"
                      "Lua ディセクタが print で標準出力に書いていないかを確かめてください。")
    total, start = len(table), options.start
    rows = [list_row(cells) for cells in table[start - 1:start - 1 + options.limit]]
    message = "条件に合うパケットの一覧です。"
    if total == 0:
        message = ("条件に合うパケットは、ありませんでした。これだけでは、調べたいことが「起きていない」とは言えません。"
                   "条件の書き方が正しいかと、その通信がこのキャプチャに入っているかを確かめてください。")
    # 件数と、打ち切ったかどうかは、行より前に置く（REQ-303）。下の3つの値は、すぐ後ろのループで決める
    result = {"ok": True, "message": message, "tshark": tshark, "total": total, "start": start,
              "returned": None, "truncated": None, "next_start": None, "columns": list(LIST_COLUMNS) + extra,
              "rows": rows}
    while True:
        more = start - 1 + len(rows) < total  # 返した行より後ろに、まだ行があるか
        result.update(returned=len(rows), truncated=more, next_start=start + len(rows) if more else None)
        # 上限に収まるまで、後ろの行から取り除く。ただし、最後の1行は残す。行を1つも返さずに「続きがある」と答えると、
        # AI は、同じ --start を繰り返すことになる。その1行でも収まらないときは、main が失敗（F17）にする
        if len(rows) <= 1 or len(dump(result)) <= RESULT_CHARS:
            return result
        rows.pop()


def do_detail(tshark, options):
    """detail：指定されたフレームの、層ごとの中身を返す。tshark の文字の出力（-V か -O）を、フレームごとに分ける。"""
    # 条件は、ここで組み立てる。入るのは整数だけで、利用者の文字は入らない
    args = ["-Y", "frame.number in {" + ",".join(str(number) for number in options.frames) + "}"]
    args += ["-O", ",".join(options.layers)] if options.layers else ["-V"]
    if options.hex:
        args.append("-x")
    out = read_capture(tshark, options, args)
    found = []     # 見つかったフレームごとの、(フレーム番号, 残した行の並び)
    lines = None   # いま読んでいるフレームの、残した行の並び
    comment = []   # 次に出る Frame の行の前に入れる、パケットのコメントの行
    hidden = None  # この字下げより深い行を、捨てている。None のときは、捨てていない
    for line in out.split("\n"):
        indent = len(line) - len(line.lstrip(" "))
        head = re.match(r"Frame (\d+): ", line)
        if head:  # ここから、その番号のフレーム
            lines = comment + [line]
            found.append((int(head.group(1)), lines))
            comment = []
            hidden = 0  # Frame の層の中身は、返さない。PC の時間帯での時刻が出るからである（REQ-606）
        elif line == "Packet comments" or (comment and indent):
            # tshark は、パケットのコメントを、そのパケットの Frame の行より前に出す。
            # そのまま読むと、1つ前のフレームのコメントに見える。だから、次のフレームに回す
            comment.append(line)
        elif lines is None:
            pass  # 最初の Frame の行より前の行は、捨てる
        elif re.match(r"[0-9a-f]{4,}  [0-9a-f]{2}( |$)", line):
            if options.hex:  # 16進の表示の行は、--hex のときだけ返す（REQ-403）
                lines.append(line)
        elif not line:
            lines.append(line)  # 空の行は残す。空の行が出ても、捨てている間は終わらない
        elif hidden is None or indent <= hidden:
            # 読み解けなかった中身（Data (N bytes)）の見出しは残す。その下の行は、--hex のときだけ返す（REQ-403）。
            # tshark は、この中身を、-x がなくても16進で出すからである
            data = re.fullmatch(r" *Data \(\d+ bytes?\)", line)
            hidden = indent if data and not options.hex else None
            lines.append(line)
    # 残した行をつなぎ、前後の空の行を取り除いたものが、そのフレームの text である
    frames = [{"number": number, "truncated": False, "text": "\n".join(kept).strip("\n")} for number, kept in found]
    numbers = [frame["number"] for frame in frames]
    result = {"ok": True, "message": "パケットの詳細です。", "tshark": tshark, "returned": len(frames),
              "truncated": False, "omitted": [],
              "not_found": [number for number in options.frames if number not in numbers], "frames": frames}
    while frames:
        over = len(dump(result)) - RESULT_CHARS  # 上限を超えた文字数
        if over <= 0:
            break
        last = frames[-1]
        result["truncated"] = True
        # 最後のフレームの text を、収まる長さまで切る。
        # text に使える文字数は、いまの text の JSON での長さ（前後の " を除く）から、超えた分を引いたものである
        text = fit(last["text"], len(dump(last["text"])) - 2 - over)
        if text:
            last["text"], last["truncated"] = text, True
        elif len(frames) > 1:  # 1文字も残せないので、最後のフレームを外す
            result["omitted"].insert(0, frames.pop()["number"])
            result["returned"] = len(frames)
        else:
            break  # フレームを1つも返せない。収まらないまま返すと、main が失敗（F17）にする
    return result


# ---- 取っている途中のキャプチャを、調べない（REQ-911。設計書の 3.10） ----

def refuse_capture_in_progress(capture):
    """調べる操作に渡されたキャプチャが、取っている途中のものなら、失敗（F25）にする。tshark を探す前に呼ぶ。

    記録は、キャプチャと同じフォルダだけで探す。記録が読めないとき（値の形が合わないときも）は、確かめずに先へ進む
    （0.2.0 と同じ動きになる）。
    記録の file と、渡されたキャプチャは、名前の部分（os.path.basename）だけで比べる。Windows では、大文字と小文字を
    区別しない（normcase）。記録は、渡されたキャプチャのフォルダで見つけたものなので、名前の部分が同じなら、同じファイルである。
    記録の file の場所そのものは、たどらず、開かない。file は、だれでも書き換えられる値である。Windows の realpath は、
    場所を開くので、ほかのホストの共有フォルダ（UNC）の形だと、そのホストにつなぎにいってしまう（設計書の 3.10）。
    ファイルは作らない。プロセスも動かさない。読むのは、記録とログだけである。
    """
    try:
        real = os.path.realpath(capture)
        folder = os.path.dirname(real)
        state = read_state(folder, strict=False)
        same = (state is not None
                and os.path.normcase(os.path.basename(state["file"])) == os.path.normcase(os.path.basename(real)))
    except (OSError, ValueError):
        return
    if same and capturing(state, folder):  # F25
        raise Stop(2, "このキャプチャは、まだ取っている途中です。取っている途中のキャプチャは、調べません。"
                      "stop で止めてから、調べてください。")


# ---- キャプチャのフォルダと、記録とログ（設計書の 3.10） ----

def now():
    """いまの日時を、PC の時間帯の、時差の付いた形で返す。キャプチャの名前と、取り始めた時刻は、この値から作る。"""
    return datetime.datetime.now().astimezone()


def capture_folder():
    """作業フォルダ（スクリプトの今いるフォルダ）の中の、キャプチャのフォルダの場所。シンボリックリンクは、たどらない。"""
    return os.path.join(os.getcwd(), CAPTURE_FOLDER)


def capture_place(folder, file):
    """記録の file が指すキャプチャの場所。記録のフォルダと、file の名前の部分をつないだ場所である（設計書の 3.10）。

    記録の file の場所そのものは、たどらず、開かず、結果にも返さない。file は、だれでも書き換えられる値である。
    記録とキャプチャは、いつも同じフォルダに作るので、名前の部分で足りる。キャプチャを数えるときも、
    stop と status と F24 が file を返すときも、この場所を使う。ふつうの記録では、記録の file と、同じ文字になる。
    file は、記録を読むときに、文字列で、名前の部分がキャプチャの名前の形であることを、確かめてある（valid_state）。
    """
    return os.path.join(folder, os.path.basename(file))


def capture_folder_is_linked(folder):
    """キャプチャのフォルダが、ほかの場所を指すリンクなら True を返す（設計書の 3.10 の「リンクの確かめ」）。

    リンクとするのは、次のどれかである。シンボリックリンク（先がないときも）。Windows のジャンクション
    （os.path.isjunction は、Python 3.12 からある）。フォルダの場所に何かがあって、たどった後の場所が、
    作業フォルダをたどった場所の下の CAPTURE_FOLDER と違う（古い Python でのジャンクションなど）。
    確かめの途中で OSError か ValueError が起きたときも、リンクとする。
    ないとき、ふつうのフォルダのとき、ふつうのファイルのときは、リンクではない。作業フォルダそのものが、
    リンクを通った場所でも、かまわない（比べる両方を、os.path.realpath でたどる）。
    """
    try:
        if os.path.islink(folder):
            return True
        if hasattr(os.path, "isjunction") and os.path.isjunction(folder):
            return True
        if not os.path.lexists(folder):
            return False
        expected = os.path.join(os.path.realpath(os.getcwd()), CAPTURE_FOLDER)
        return os.path.normcase(os.path.realpath(folder)) != os.path.normcase(expected)
    except (OSError, ValueError):
        return True


def refuse_linked_folder(folder):
    """キャプチャのフォルダがリンクなら、何も読まず、何も作らず、何も変えずに、失敗（F29）にする。

    start、stop、status が、初めに呼ぶ。start は、フォルダを作った後にも、もう一度呼ぶ。
    リンクの先（作業フォルダの外）には、キャプチャも記録もログも書かない（REQ-915）。結果に tshark は入れない。
    """
    if capture_folder_is_linked(folder):  # F29
        raise Stop(2, f"作業フォルダの {CAPTURE_FOLDER} が、ほかの場所を指すリンク（シンボリックリンクやジャンクション）です。"
                      "リンクの先には、キャプチャも記録も書かないので、何もしませんでした。"
                      "リンクをやめて、ふつうのフォルダにしてから、もう一度試してください。"
                      f"リンクの先で取っていたキャプチャがあれば、上限の時間（{CAPTURE_TIME_LIMIT // 60} 分）で止まります。",
                   bare=True)


def open_regular(path):
    """path が、ふつうのファイル（シンボリックリンクなら、その先）のときだけ、読むだけで開いて返す。ほかは None を返す。

    名前付きパイプは、開くだけで、書き手が現れるまで止まり、結果が返らない。/dev/zero などは、読み終わらない。
    だから、開く前に、ふつうのファイルかを見る（--lua のファイルと同じ。設計書の 3.7）。見た後で入れ替えられても
    止まらないように、待たない形（O_NONBLOCK。Windows にはない）で開く。読む大きさは、呼ぶ側が限る。
    文字列でない path（手で書き換えた記録の file など）も、開かない。整数は、開いているファイルの番号として開かれ、
    閉じると、スクリプトの標準出力などが閉じてしまう。開けないときは、OSError を起こす。
    """
    if not isinstance(path, str) or not os.path.isfile(path):
        return None
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    return open(os.open(path, flags), "rb")


def read_text(path):
    """ログを、UTF-8 の文字として読む。読めないバイトは、置き換えの文字にする。

    ないとき、読めないとき、ふつうのファイルでないときは、空とする。LOG_BYTES より大きいときは、最後の LOG_BYTES バイトを読む。
    """
    try:
        file = open_regular(path)
        if file is None:
            return ""
        with file:
            size = os.fstat(file.fileno()).st_size
            file.seek(max(0, size - LOG_BYTES))
            # 入れ替えられた名前付きパイプでは、read が None を返すことがある。空として読む
            return (file.read(LOG_BYTES) or b"").decode("utf-8", errors="replace")
    except OSError:
        return ""


def final_lines(log):
    """ログの「最後の数の行」の並び。dumpcap は、ファイルを閉じた後に、取る口ごとに、この行を書く（設計書の 4.7）。

    dumpcap は、Packets captured の行の前に、\\r を書く。だから、\\r と \\n で、行に分ける。
    """
    found = (re.match(r"Packets received/dropped on interface '.*': (\d+)/(\d+) ", line)
             for line in re.split(r"[\r\n]", log))
    return [line for line in found if line]


def whole_number(value):
    """value が、整数（bool でない int）かを返す。JSON の true と false は、整数としない。"""
    return isinstance(value, int) and not isinstance(value, bool)


def valid_time(value):
    """value が、記録の時刻の形（2026-12-13T15:30:00+09:00）の文字列で、日時として読めるかを返す。"""
    if not isinstance(value, str) or not re.fullmatch(TIME_PATTERN, value):
        return False
    try:
        datetime.datetime.fromisoformat(value)
    except ValueError:  # 形は合うが、日時として読めない（13 月、99 時、など）
        return False
    return True


def valid_result(result):
    """記録の result（止まった後の結果）の形が合っているかを返す（設計書の 3.10 の表）。

    null か、stopped_at、reason、packets、dropped、cut のそろったオブジェクトである。reason が other のときは、
    dumpcap_message も要る。スクリプトが書くのは、MESSAGE_CHARS 文字で切ったもので、切った印を足しても、
    MESSAGE_CHARS + 30 文字より短い。reason が other でないときの dumpcap_message と、ほかの項目は、見ない（返さない）。
    """
    if result is None:
        return True
    if not isinstance(result, dict) or not all(key in result for key in ("stopped_at", "reason", "packets", "dropped",
                                                                         "cut")):
        return False
    reason, packets, dropped = result["reason"], result["packets"], result["dropped"]
    if not (result["stopped_at"] is None or valid_time(result["stopped_at"])):
        return False
    if not isinstance(reason, str) or reason not in REASONS:
        return False
    if not (whole_number(packets) and packets >= 0):
        return False
    if not (dropped is None or (whole_number(dropped) and dropped >= 0)):
        return False
    if not isinstance(result["cut"], bool):
        return False
    if reason == "other":
        message = result.get("dumpcap_message")
        return isinstance(message, str) and len(message) <= MESSAGE_CHARS + 30
    return True


def valid_state(state):
    """記録が、JSON のオブジェクトで、項目がそろっていて、どの値も形が合っているかを返す（設計書の 3.10 の表）。

    read_state が、JSON として読んだ後に呼ぶ。合わない値が1つでもあれば、読めない記録である。
    記録は、作業フォルダの中のファイルで、だれでも書き換えられる。ここで確かめるので、記録を使う所（場所をつなぐ、
    プロセスを調べる、時刻を足す、結果を返す）には、形の合った値だけが届く。STATE_KEYS のほかの項目は、見ない。
    file は、名前の部分が、キャプチャの名前の形であることだけを見る。フォルダの部分は、場所としては使わず、
    結果にも返さないので、確かめない。どんな値でも、例外を外に出さない（F16 にしない）。
    """
    if not isinstance(state, dict) or not all(key in state for key in STATE_KEYS):
        return False
    identity, file, started = state["identity"], state["file"], state["started"]
    seconds, size_limit = state["stop_after_seconds"], state["size_limit_kb"]
    if not valid_pid(state["pid"]):
        return False
    if not (whole_number(identity) and 0 <= identity < 2 ** 64):
        return False
    if not isinstance(file, str) or not re.fullmatch(CAPTURE_FILE_PATTERN, os.path.basename(file)):
        return False
    if not isinstance(state["interface"], str) or not isinstance(state["dumpcap"], str):
        return False
    if not (state["capture_filter"] is None or isinstance(state["capture_filter"], str)):
        return False
    # JSON の NaN と Infinity は、この比べ方で外れる
    if not (isinstance(started, (int, float)) and not isinstance(started, bool) and 0 <= started < 2 ** 40):
        return False
    if not (whole_number(seconds) and seconds >= 1) or not (whole_number(size_limit) and size_limit >= 1):
        return False
    if not (state["duration"] is None or (whole_number(state["duration"]) and state["duration"] == seconds)):
        return False
    if not valid_time(state["started_at"]):
        return False
    try:
        stop_time(state["started_at"], seconds)  # 自動で止まる時刻（stop_at）を、作れること
    except (ValueError, OverflowError):
        return False
    if not isinstance(state["args"], list) or not all(isinstance(word, str) for word in state["args"]):
        return False
    return isinstance(state["stop_sent"], bool) and valid_result(state["result"])


def unreadable_state():
    """記録を読めないときの失敗（F28）。スクリプトは、記録を消さない。消すのは、利用者だけである。結果に tshark は入れない。"""
    return Stop(2, f"キャプチャの記録（{CAPTURE_FOLDER}/{STATE_NAME}）を読めません。"
                   f"キャプチャを取っていたなら、上限の時間（{CAPTURE_TIME_LIMIT // 60} 分）で止まります。"
                   "止まってから、このファイルを消して、もう一度試してください。キャプチャのファイルは、消さなくてかまいません。",
                bare=True)


def read_state_bytes(folder):
    """folder の記録のファイルの中身を、バイトのまま返す。記録がないときは None を返す。

    記録が「ない」のは、os.path.exists が偽のときだけである。キャプチャのフォルダがない、ふつうのファイルである、も入る。
    ふつうのファイルでないもの（フォルダ、名前付きパイプ、装置）と、STATE_BYTES より大きいものは、読めないものとして、
    OSError を起こす。開けないときも、OSError である。
    """
    path = os.path.join(folder, STATE_NAME)
    if not os.path.exists(path):
        return None
    file = open_regular(path)
    if file is None:
        raise OSError(f"{CAPTURE_FOLDER}/{STATE_NAME} is not a regular file")
    with file:
        data = file.read(STATE_BYTES + 1) or b""  # 入れ替えられた名前付きパイプでは、None が返ることがある
    if len(data) > STATE_BYTES:
        raise OSError(f"{CAPTURE_FOLDER}/{STATE_NAME} is larger than {STATE_BYTES} bytes")
    return data


def read_state(folder, strict=True):
    """folder の記録を読んで返す。記録がないときは None を返す。

    あるのに読めない、UTF-8 でない、JSON でない、JSON のオブジェクトでない、項目が欠けている、値の形が1つでも
    合わない（valid_state）ときは、「読めない記録」である。strict なら失敗（F28）にする。
    strict でなければ（調べる操作が確かめるときと、書く直前に読み直すとき）、None を返す。
    だから、返した記録の値は、どれも、設計書の 3.10 の表の形に合っている。
    """
    try:
        data = read_state_bytes(folder)
        if data is None:
            return None
        state = json.loads(data.decode("utf-8"))
        if valid_state(state):
            return state
    except (OSError, ValueError, RecursionError):
        pass
    if strict:  # F28
        raise unreadable_state()
    return None


def write_state_bytes(folder, data):
    """記録のファイルを、data（バイト）にする。一時のファイルに書いてから置き換えるので、途中で止まっても、壊れた記録が残らない。

    一時のファイルの名前に、プロセスの番号を入れる。stop と status が同時に動いても、同じ一時のファイルに書き込まない。
    一時のファイルは、シンボリックリンクをたどらずに作る（設計書の 3.10）。前に残った同じ名前のもの（リンクなら、
    リンクそのもの）を消してから、O_CREAT と O_EXCL で作る。名前が既にあれば、リンクでも、たどらずに断る。
    だから、一時のファイルの名前に置かれたリンクの先（wireshark-captures/ の外のファイルなど）に、記録を書くことはない。
    Windows では、ほかのプロセスが記録を開いている間は、置き換えられない。50 ミリ秒ずつ待って、20 回まで試し直す。
    消せない（その名前がフォルダなど）、作れない、書けない、置き換えられないときは、OSError のまま、呼んだ所に返す。
    呼んだ所は、F16 にしない（設計書の 3.10 の「記録を書けないとき」）。一時のファイルを作った後に失敗したら、消す。
    """
    path = os.path.join(folder, STATE_NAME)
    temporary = f"{path}.{os.getpid()}.tmp"
    try:
        os.remove(temporary)
    except FileNotFoundError:
        pass  # ないときだけ、無視する。ほかの OSError（フォルダである、など）は、呼んだ所に返す
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    descriptor = os.open(temporary, flags, 0o600)
    try:
        try:
            file = os.fdopen(descriptor, "wb")
        except BaseException:
            os.close(descriptor)
            raise
        with file:
            file.write(data)
        for attempt in range(21):
            try:
                os.replace(temporary, path)
                return
            except PermissionError:
                if sys.platform != "win32" or attempt == 20:
                    raise
                time.sleep(0.05)
    except BaseException:
        try:
            os.remove(temporary)  # 一時のファイルを残さない
        except OSError:
            pass
        raise


def write_state(folder, state):
    """記録を書く。書き方は、write_state_bytes のとおりである。"""
    write_state_bytes(folder, dump(state).encode("ascii"))


def keep_result(folder, state):
    """止まったキャプチャの結果を作って、記録に入れる。記録に入った結果を返す（設計書の 3.10、4.7）。

    書く直前に、記録を読み直す。もう結果が入っていれば、書かずに、その結果を使う。
    結果は、読み直した記録から作る。初めに読んだ後で、ほかの stop が stop_sent を書いていることがある
    （2つの stop が同時に動いたとき）。初めに読んだ記録から作ると、止める指示で止めたのに、理由が other になる。
    この stop が自分で送ったとき（state の stop_sent が真）も、止める指示で止めたとする。
    記録の file が、初めに読んだものと違えば（ほかの start が書き換えた）、初めに読んだ記録から作って、書かない。
    記録を書けないとき（書き込めない作業フォルダなど）は、作った結果を、記録に入れずに返す。
    stop と status は、それでも答えられる。start は先へ進み、作業フォルダに書けなければ、ファイルを押さえる所か、
    ログを開く所で F29 になる。
    """
    current = read_state(folder, strict=False)
    if current is None or current["file"] != state["file"]:
        return stopped_facts(folder, state)
    if current["result"] is not None:
        return current["result"]
    current["stop_sent"] = current["stop_sent"] is True or state["stop_sent"] is True
    facts = stopped_facts(folder, current)
    current["result"] = facts
    try:
        write_state(folder, current)
    except OSError:
        pass
    return facts


def mark_stop_sent(folder, state):
    """止める指示を送る前に、記録の stop_sent を真にする。止まった理由を「止める指示」と決めるためである。

    記録を書けなくても（書き込めない作業フォルダ、Windows でほかのプロセスが記録を開いている、など）、止める。
    書けないからと止めずに返すと、dumpcap は上限まで取り続ける。この stop の結果は、state の stop_sent で、止める指示になる。
    """
    state["stop_sent"] = True
    current = read_state(folder, strict=False)  # 書く直前に読み直し、読み直した記録に足して書く
    if current is not None and current["file"] == state["file"]:
        current["stop_sent"] = True
        try:
            write_state(folder, current)
        except OSError:
            pass


def cannot_create(error):
    """作業フォルダに、キャプチャのフォルダやファイルを作れないときの失敗（F29）。"""
    return Stop(2, f"作業フォルダに、キャプチャのフォルダかファイルを作れませんでした（{type(error).__name__}: {cut(str(error))}）。"
                   "作業フォルダに書き込めるかを確かめてください。")


def open_log(path):
    """ログ（dumpcap の標準エラー出力）を、書くために開いて返す（4.6 の 7。設計書の 3.10）。開けないときは F29 にする。

    開く前に、場所を確かめる。シンボリックリンク（先がないときも）か、ふつうのファイルでないもの（名前付きパイプ、
    フォルダ、装置など）があれば、開かずに F29 にする。そのものは、開かず、消さず、変えない。
    リンクをたどって開くと、wireshark-captures/ の外のファイルを空にして、書き換えてしまう。名前付きパイプをふつうに開くと、
    読み手が現れるまで止まり、start が返らない。open(場所, "wb") は使わない。
    開くときも、O_NOFOLLOW（リンクをたどらない）と O_NONBLOCK（開くところで待たない）を付ける。確かめた後で
    置き換えられたリンクと名前付きパイプも、Linux では、ここで断る。2つとも、Windows にはない。
    """
    if os.path.islink(path) or (os.path.lexists(path) and not os.path.isfile(path)):  # F29
        raise cannot_create(OSError(f"{CAPTURE_FOLDER}/{LOG_NAME} is a symbolic link or not a regular file; "
                                    "it was left as it is"))
    flags = (os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_BINARY", 0))
    try:
        descriptor = os.open(path, flags, 0o600)
    except OSError as error:  # F29
        raise cannot_create(error)
    try:
        return os.fdopen(descriptor, "wb")
    except BaseException:
        os.close(descriptor)
        raise


def take_lock(folder):
    """start のロック（空のファイル）を作る。作れたら、ロックの場所を返す（設計書の 3.10）。

    同じ作業フォルダで、同じ瞬間に動いた2つの start が、2つとも取り始めないようにする（REQ-910）。
    O_CREAT と O_EXCL で作るので、作れるのは、1つの start だけである。シンボリックリンクは、たどらない。
    もうあるロックが、LOCK_STALE_SECONDS 秒以下の新しさなら、ほかの start が、いま取り始めているところである。
    F24 にして、そのロックは消さない。それより古いロックは、強制的に止められた start が残したものなので、
    1回だけ、消して作り直す。見ている間に、ほかの start が消したときも、1回だけ作り直す。
    ほかの OSError（作るとき、見るとき、消すとき）は、F29 にする。
    """
    path = os.path.join(folder, LOCK_NAME)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    for last in (False, True):
        try:
            os.close(os.open(path, flags, 0o600))
            return path
        except FileExistsError:
            if last:  # F24。取り直すのは、1回だけである
                raise Stop(2, START_IN_PROGRESS, bare=True)
            try:
                age = abs(time.time() - os.lstat(path).st_mtime)  # リンクは、たどらない
                if age <= LOCK_STALE_SECONDS:  # F24。file も tshark も入れない
                    raise Stop(2, START_IN_PROGRESS, bare=True)
                os.remove(path)
            except FileNotFoundError:
                pass  # 見ている間に、ほかの start が消した。もう1回だけ、作る
            except OSError as error:  # F29
                raise cannot_create(error)
        except OSError as error:  # F29
            raise cannot_create(error)


def reserve_file(folder, started):
    """キャプチャのファイルの名前を決めて、空のまま作って押さえる。その場所を返す。

    dumpcap は、あるファイルを、何も言わずに上書きする。だから、O_EXCL で押さえてから渡す（REQ-915）。
    同じ名前のファイルがあれば、-2、-3、… を付ける。権限は、持ち主だけが読み書きできる 0600 にする。
    """
    stem = "capture-" + started.strftime("%Y%m%d-%H%M%S")
    number = 1
    while True:
        path = os.path.join(folder, f"{stem}.pcapng" if number == 1 else f"{stem}-{number}.pcapng")
        try:
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600))
            return path
        except FileExistsError:
            number += 1
        except OSError as error:  # F29
            raise cannot_create(error)


# ---- dumpcap を探し、取る口の一覧を読み、動いているかを見分ける（設計書の 3.6、4.5、6章） ----

def find_dumpcap(tshark_path):
    """dumpcap の場所を返す。見るのは、見つけた tshark と同じフォルダだけである。ないときは None を返す（REQ-918）。"""
    path = os.path.join(os.path.dirname(tshark_path), "dumpcap.exe" if sys.platform == "win32" else "dumpcap")
    return path if os.path.isfile(path) else None


def need_dumpcap(tshark):
    """dumpcap の場所を返す。ないときは、確かめることを伝えて止める（F19。REQ-917）。自動では入れない。"""
    dumpcap = find_dumpcap(tshark["path"])
    if dumpcap is None:  # F19
        raise Stop(2, "dumpcap が見つかりません。dumpcap は、Wireshark に付いてくる、キャプチャを取る道具です。"
                      f"tshark と同じフォルダ（{os.path.dirname(tshark['path'])}）にあるかを確かめてください。" + DUMPCAP_HINT)
    return dumpcap


def read_interface_list(text):
    """dumpcap -D -M の出力を、口ごとの dict の並びにする。読めないときは None を返す。

    dumpcap 4.4 以上は、JSON の1行で出す。4.2 は、1行に1つの口を、タブで区切った7つの項目で出す。
    説明は、別名、機器の説明、空の文字列の順に選ぶ。値は、ここでは切らない。
    """
    if text.strip().startswith("["):
        try:
            items = json.loads(text.strip())
        except (ValueError, RecursionError):
            return None
        if not isinstance(items, list):
            return None
        found = []
        for item in items:
            if not isinstance(item, dict) or len(item) != 1:
                return None
            (name, info), = item.items()
            if not isinstance(info, dict):
                return None
            friendly, vendor = info.get("friendly_name"), info.get("vendor_description")
            addresses, loopback = info.get("addrs") or [], info.get("loopback") or False
            if (not all(value is None or isinstance(value, str) for value in (friendly, vendor))
                    or not isinstance(addresses, list) or not all(isinstance(value, str) for value in addresses)
                    or not isinstance(loopback, bool)):
                return None
            found.append({"name": name, "description": friendly or vendor or "", "addresses": addresses,
                          "loopback": loopback})
        return found
    found = []
    # 行の前後の空白とタブは、取り除かない。最後の項目（extcap の場所）は、空のことが多いからである
    for line in re.split(r"[\r\n]", text):
        if not line:
            continue
        row = re.match(r"\d+\. (.*)", line)
        cells = row.group(1).split("\t") if row else []
        if len(cells) != 7:
            return None
        name, vendor, friendly, _, addresses, kind, _ = cells
        found.append({"name": name, "description": friendly or vendor or "",
                      "addresses": [address for address in addresses.split(",") if address],
                      "loopback": kind == "loopback"})
    return found


def list_interfaces(dumpcap):
    """dumpcap -D -M を動かし、取る口の一覧を返す。interfaces と start の両方が使う（設計書の 4.5）。

    口ごとに、name、description、addresses、loopback の dict を、dumpcap が出した順に返す。
    any（全部の口を同時に取る、Linux の口）は除く。一度に取る口は、1つだからである（REQ-905）。
    失敗（F20、F27）は、Stop で知らせる。
    """
    unreadable = "dumpcap の、取る口の一覧を読めませんでした。"
    try:
        done = run_program([dumpcap, "-D", "-M"])
    except subprocess.TimeoutExpired:  # F27
        raise Stop(1, unreadable + f"dumpcap が {TIME_LIMIT} 秒で終わらなかったので、止めました。")
    except OSError as error:  # F27
        raise Stop(1, unreadable + f"dumpcap を動かせませんでした（{type(error).__name__}: {cut(str(error))}）。"
                                   "dumpcap を動かせるかを確かめてください。")
    if done.returncode == 2 and ("wpcap.dll" in done.stderr or "npcap.com" in done.stderr):  # F20
        raise Stop(2, NO_NPCAP, dumpcap_message=done.stderr)
    if done.returncode != 0:  # F27
        raise Stop(1, unreadable + f"dumpcap が、思わぬ終わり方をしました（終了コード {done.returncode}）。"
                                   "dumpcap のメッセージを見てください。", dumpcap_message=done.stderr)
    found = read_interface_list(done.stdout)
    if found is None:  # F27
        raise Stop(1, unreadable + "一覧の形が、このスクリプトの知っている形ではありません。Wireshark の版を確かめてください。",
                   dumpcap_message=done.stderr)
    return [interface for interface in found if interface["name"] != "any"]


def do_interfaces(tshark, options):
    """interfaces：取る口の一覧を返す（REQ-903）。何も作らない。どの口で取るかは、利用者が決める（REQ-904）。"""
    dumpcap = need_dumpcap(tshark)  # F19
    found = list_interfaces(dumpcap)  # F20、F27
    result = {"ok": True, "message": "取る口の一覧です。", "tshark": tshark,
              "dumpcap": {"path": dumpcap, "args": ["-D", "-M"]}, "omitted": 0,
              "interfaces": [{"name": cut(interface["name"]), "description": cut(interface["description"]),
                              "addresses": [cut(address) for address in interface["addresses"]],
                              "loopback": interface["loopback"]} for interface in found]}
    # 上限に収まるまで、後ろの口から省く。口が1つもなくなっても収まらないときは、main が失敗（F17）にする
    while result["interfaces"] and len(dump(result)) > RESULT_CHARS:
        result["interfaces"].pop()
        result["omitted"] += 1
    return result


def windows_kernel():
    """Windows の kernel32 を、使う関数の引数と答えの型を決めてから返す。Windows でだけ呼ぶ。

    use_last_error=True で読み込む。OpenProcess が失敗したときの誤りの番号を、ctypes.get_last_error() で読むためである。
    ctypes を読み込めなかった Python では、思わぬ誤り（F16）にする（設計書の 3.1）。
    """
    global _kernel32
    if ctypes is None:
        raise RuntimeError("ctypes is not available in this Python (no _ctypes)")
    if _kernel32 is None:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        handle, number, flag = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int
        filetime = ctypes.POINTER(ctypes.c_uint32 * 2)  # FILETIME は、下位と上位の、32 ビットの数の2つである
        for name, arguments, answer in (
                ("OpenProcess", [number, flag, number], handle),
                ("CloseHandle", [handle], flag),
                ("WaitForSingleObject", [handle, number], number),
                ("QueryFullProcessImageNameW", [handle, number, ctypes.c_wchar_p, ctypes.POINTER(number)], flag),
                ("GetProcessTimes", [handle, filetime, filetime, filetime, filetime], flag),
                ("TerminateProcess", [handle, number], flag)):
            function = getattr(kernel, name)
            function.argtypes, function.restype = arguments, answer
        _kernel32 = kernel
    return _kernel32


def windows_created(kernel, handle):
    """Windows のプロセスを作った時刻（FILETIME）を、1つの 64 ビットの整数にして返す。読めないときは None。"""
    times = [(ctypes.c_uint32 * 2)() for _ in range(4)]
    if not kernel.GetProcessTimes(handle, *[ctypes.byref(value) for value in times]):
        return None
    return (times[0][1] << 32) + times[0][0]


def linux_process(pid):
    """Linux の /proc/<pid>/stat から、(状態, かっこで囲んだ名前, 起動した時刻, プロセスグループの番号, セッションの番号) を返す。

    読めないときは None を返す。
    名前は、空白やかっこを含むことがある。だから、最後の ) より後ろを空白で分け、その先頭を 3 番目の値として数える。
    起動した時刻は 22 番目の値で、分けた並びの添字 19 である。同じ数え方で、プロセスグループの番号は 5 番目の値（添字 2）、
    セッションの番号は 6 番目の値（添字 3）である（設計書の 3.10）。
    """
    try:
        with open(f"/proc/{pid}/stat", "rb") as file:
            stat = file.read()
        close = stat.rindex(b")")
        rest = stat[close + 1:].split()
        return rest[0], stat[stat.index(b"("):close + 1], int(rest[19]), int(rest[2]), int(rest[3])
    except (OSError, ValueError, IndexError):
        return None


def process_identity(pid):
    """動かした dumpcap を、ほかのプロセスと見分ける値（整数）を返す。読めないときは None（設計書の 3.10）。

    Linux では、起動した時刻。Windows では、プロセスを作った時刻である。プロセスの番号は、使い回されるからである。
    """
    if sys.platform == "win32":
        kernel = windows_kernel()
        handle = kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            return windows_created(kernel, handle)
        finally:
            kernel.CloseHandle(handle)
    found = linux_process(pid)
    return found[2] if found else None


def valid_pid(pid):
    """記録のプロセスの番号が、記録の pid として使える整数（2 以上で、2 ** 32 より小さい）かを返す（設計書の 3.10）。

    0 と 1 は、合わない。Linux の stop は、止める指示を、os.killpg(記録の pid, …) で送る。os.killpg(1, …) は、
    番号 1 のプロセスグループではなく、そのユーザーがシグナルを送れる、どのプロセスにも送る、という意味になる。
    start が動かす dumpcap は、start の子なので、番号 1 のプロセスにはならない。start は、1 を書かない。
    """
    return isinstance(pid, int) and not isinstance(pid, bool) and 2 <= pid < 2 ** 32


def capture_is_running(state):
    """記録の dumpcap が動いていて、しかも、記録のものと同じプロセスなら True を返す（設計書の 6章）。

    プロセスの番号だけでは決めない。番号は使い回されるので、名前と、起動した時刻（Linux では、-w の場所も）を確かめる。
    Linux では、自分のセッションと、自分のプロセスグループの先頭であること（プロセスグループの番号も、セッションの番号も、
    pid と同じ）も確かめる。start は、dumpcap を、新しいセッションで動かすので、いつも、この形である。Linux の stop は、
    止める指示を、記録の pid のプロセスグループの全体に送る。この形なら、そのグループにいるのは、start が動かしたものと、
    その子だけである。この形でないプロセスのグループには、関係のないプロセスがいることがあるので、送らない。
    合わないプロセスは、止まったとみなす。ほかのプロセスに、止める指示を送らないためである。
    Linux と Windows のほかの OS では、確かめる手段がないので、いつも False を返す。OS は、呼ばれるたびに見る。
    """
    platform = sys.platform
    if platform not in ("linux", "win32"):
        return False
    pid, identity = state.get("pid"), state.get("identity")
    if not valid_pid(pid) or not isinstance(identity, int) or isinstance(identity, bool):
        return False  # 番号が記録の pid の形（2 以上）でないときや、見分ける値が整数でないときは、合わないとする。誤りにはしない
    if platform == "linux":
        found = linux_process(pid)
        # Z は、終わって、親に片付けられるのを待っている状態である。os.kill(pid, 0) は、この状態でも成功するので使わない
        if found is None or found[0] == b"Z" or found[1] != b"(dumpcap)" or found[2] != identity:
            return False
        if found[3] != pid or found[4] != pid:
            return False  # 自分のプロセスグループと、自分のセッションの先頭でない。start が動かした形ではない
        if not isinstance(state.get("file"), str):
            return False  # 記録の file が文字列でなければ、-w の値と合わない。文字列でない値は、場所の関数に渡さない
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as file:
                words = file.read().split(b"\0")
            target = os.fsencode(state["file"])  # 文字に直さずに、バイトのまま比べる
        except (OSError, TypeError, ValueError):
            return False
        return any(words[i] == b"-w" and words[i + 1] == target for i in range(len(words) - 1))
    # Windows。os.kill(pid, 0) は使わない。Python 3.13 までは、プロセスを強制的に止めることがあるからである
    kernel = windows_kernel()
    handle = kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid)
    if not handle:
        return False
    try:
        # 終わったプロセスでも、ほかにハンドルが残っていると開ける。待ち時間 0 で、動いているかを見る
        if kernel.WaitForSingleObject(handle, 0) != WAIT_TIMEOUT:
            return False
        name = ctypes.create_unicode_buffer(32768)
        size = ctypes.c_uint32(len(name))
        if not kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
            return False
        if re.split(r"[\\/]", name.value)[-1].lower() != "dumpcap.exe":
            return False
        return windows_created(kernel, handle) == identity
    finally:
        kernel.CloseHandle(handle)


def capturing(state, folder):
    """記録のキャプチャを、まだ取っているかを返す（設計書の 6章の「取っている」）。

    次の3つが、どれも合うときだけ、取っているとする。記録に結果がない。記録の dumpcap が動いている。
    ログに、最後の数の行がない（Windows では、ファイルを閉じた後も、dumpcap が終わらないことがあった）。
    """
    return (state["result"] is None and capture_is_running(state)
            and not final_lines(read_text(os.path.join(folder, LOG_NAME))))


# ---- 取り始める（設計書の 4.6） ----

def check_recorded_capture(folder):
    """記録があれば読んで、前のキャプチャを確かめる（設計書の 4.6 の 2 と、6 の 5）。

    読めなければ F28、まだ取っていれば F24（REQ-910）にする。どちらも、結果に tshark を入れない。
    start は、ロックを取った後にも、もう一度確かめるが、どこで分かっても、同じ形にする。
    取っていなくて、結果をまだ記録に入れていなければ、ここで作って入れる。ログと記録を、新しいキャプチャのものに
    する前に、前のキャプチャの結果を、前のキャプチャのログから作るためである。記録を書けなくても、先へ進む。
    """
    state = read_state(folder)  # F28
    if state is None:
        return
    if capturing(state, folder):  # F24
        raise Stop(2, "この作業フォルダでは、もうキャプチャを取っています。一度に取れるのは、1つだけです。"
                      "stop で止めてから、取り始めてください。", file=capture_place(folder, state["file"]), bare=True)
    if state["result"] is None:
        keep_result(folder, state)


def prepare_start(options):
    """start の初めの確かめ（OS と、キャプチャのフォルダと、記録）。tshark を探す前にする。

    何も作らない（前のキャプチャの結果を、記録に入れるほかは）。
    """
    if sys.platform not in ("win32", "linux"):  # F30。記録も読まず、プロセスも動かさない
        raise Stop(2, f"この版では、キャプチャを取れるのは、Windows と Linux だけです。この OS（{sys.platform}）では、取り始めません。"
                      "既にあるキャプチャを調べる操作（overview、list、detail）は、使えます。")
    folder = capture_folder()
    refuse_linked_folder(folder)  # F29。リンクなら、記録も読まない
    check_recorded_capture(folder)  # F28、F24


def dumpcap_arguments(interface, capture_filter, seconds, file):
    """キャプチャを取る dumpcap の引数の並び。利用者の値は、-i と -f のすぐ後ろにだけ置く（REQ-602）。

    2つの上限（長さ、大きさ）は、いつも渡す。スクリプトや CLI が止まっても、dumpcap は自分で止まる（REQ-907）。
    -q は、取っている間に、取れたパケットの数をログに書き続けない指定である。
    """
    return (["-i", interface] + (["-f", capture_filter] if capture_filter else [])
            + ["-a", f"duration:{seconds}", "-a", f"filesize:{CAPTURE_SIZE_LIMIT_KB}", "-q", "-w", file])


def stop_time(started_at, seconds):
    """自動で止まる時刻。取り始めた時刻に、dumpcap に渡した長さを足したものである。"""
    stop_at = datetime.datetime.fromisoformat(started_at) + datetime.timedelta(seconds=seconds)
    return stop_at.isoformat(timespec="seconds")


def start_report(tshark, dumpcap, args, file, options, capture_filter, started_at, seconds):
    """start の成功の結果を作る。"""
    return {"ok": True, "message": "キャプチャを取り始めました。", "tshark": tshark,
            "dumpcap": {"path": dumpcap, "args": args}, "file": file, "interface": options.interface,
            "capture_filter": capture_filter, "started_at": started_at, "stop_at": stop_time(started_at, seconds),
            "stop_after_seconds": seconds, "size_limit_mb": CAPTURE_SIZE_LIMIT_KB // 1000}


def launch(command, log):
    """キャプチャを取る dumpcap を、裏で動かす。終わるのを待たない。subprocess.Popen を呼ぶのは、ここだけである。

    スクリプトの標準出力と標準エラー出力は、渡さない。渡すと、dumpcap が止まるまで、CLI のコマンドが終わらない。
    dumpcap の標準エラー出力は、ログのファイルに書かせる。
    """
    settings = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": log, "close_fds": True,
                "env": tool_environment()}
    try:
        if sys.platform == "win32":
            # 窓を出さずに、自分のコンソールを持たせる（止める指示の Ctrl+Break は、コンソールを通して届く）。
            # CLI に送られた Ctrl+C を受けないように、新しいプロセスグループにする。CLI のジョブからも外す。
            # ジョブが、外すことを許していないと OSError になるので、そのときは、外さずに、1回だけ動かし直す
            flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            try:
                return subprocess.Popen(command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **settings)
            except OSError:
                return subprocess.Popen(command, creationflags=flags, **settings)
        # 新しいセッションで動かす。スクリプトを動かした側に Ctrl+C が送られても、dumpcap は止まらない
        return subprocess.Popen(command, start_new_session=True, **settings)
    except OSError as error:  # F27
        raise Stop(1, f"dumpcap を動かせませんでした（{type(error).__name__}: {cut(str(error))}）。"
                      + NOT_CAPTURED + "dumpcap を動かせるかを確かめてください。")


def has_file_line(log):
    """ログに、File: で始まる行があるか。dumpcap は、取り始めたときに、この行を書く。"""
    return any(line.startswith("File: ") for line in re.split(r"[\r\n]", log))


def start_failure(log, interface):
    """取り始める前に終わった dumpcap のログの文で、失敗を分ける（F20〜F23、F27）。終了コードは、どれも同じなので見ない。

    見る順は、F23、F20、F21、F22、F27 である（設計書の 4.6 の表）。
    """
    # F23 を、いちばん先に見る。dumpcap は、取る条件の誤りの文に、利用者が書いた取る条件を、そのまま書く。
    # ほかの失敗の言葉を先に見ると、取る条件に npcap.com などと書いただけで、取る条件の誤りが、その失敗になる。
    # Npcap がないときの dumpcap の文には、Invalid capture filter はないので、Npcap がないときは、F20 のままである
    if "Invalid capture filter" in log:  # F23（REQ-914）
        return Stop(2, BAD_CAPTURE_FILTER, dumpcap_message=log)
    # F20 は、取る口の一覧（list_interfaces）と同じ、2つの言葉で見分ける。Npcap という言葉だけでは、F20 にしない。
    # Windows の口の名前には、Npcap が入ることがあり（Npcap Loopback Adapter）、dumpcap は、その名前をログに書く。
    # Npcap がないときの dumpcap は、could not be initiated も書くので、F22 より先に見る
    if "wpcap.dll" in log or "npcap.com" in log:  # F20
        return Stop(2, NO_NPCAP, dumpcap_message=log)
    if "You do not have permission to capture" in log:  # F21。権限を変えるコマンドは、動かさない（REQ-917）
        if sys.platform == "win32":
            how = "Npcap を、管理者だけが取れる設定で入れていないかを確かめてください。"
        else:
            how = ("Ubuntu や Debian では、sudo dpkg-reconfigure wireshark-common で、管理者でないユーザーも取れるようにして、"
                   "wireshark のグループに入ってから、ログインし直します。"
                   "ほかの Linux では、dumpcap に、cap_net_raw と cap_net_admin の権限があるかを、getcap で確かめてください。")
        return Stop(2, "キャプチャを取る権限がありません。" + how
                    + "権限がないときは、取る口と取る条件の誤りも、この失敗になります。", dumpcap_message=log)
    if any(words in log for words in ("There is no device named", "There is no interface with that adapter index",
                                      "could not be initiated")):  # F22
        return Stop(2, f"取る口 {cut(interface)} が見つからないか、使えません。" + PICK_FROM_LIST, dumpcap_message=log)
    return Stop(1, "dumpcap が、思わぬ終わり方をしました。" + NOT_CAPTURED + "dumpcap のメッセージを見てください。",
                dumpcap_message=log)  # F27


def end_started_program(process):
    """start が動かしたプログラムを、強制的に止めて、終わるのを、最長で STOP_WAIT 秒待つ（設計書の 4.6 の、片づけの 1）。

    まだ動いているとき（Popen.poll() が None）にだけ呼ぶ。動かした Popen を持っているので、プロセスを確かめずに止められる。
    Linux では、プロセスグループごと止める（os.killpg）。dumpcap は、新しいセッションで動かしたので（launch）、
    動かしたプロセスの番号が、そのまま、プロセスグループの番号である。そのグループにいるのは、start が動かしたものと、
    その子だけである。見つけた dumpcap が、本物の dumpcap を子として動かす包みでも、子の dumpcap が残らない。
    Popen.kill() は、使わない（包みだけが終わる。中で、os.kill を呼ぶ）。os.killpg は、呼ぶたびに、os から引く。
    もう終わっていたとき（ProcessLookupError）は、何もしない。ほかの誤りは、受け止めない（思わぬ誤りの F16 になる）。
    Windows では、Popen.kill() で止める。終わるのは、start が動かしたプロセスだけである。
    待っても終わらなくても、先へ進む。
    """
    if sys.platform == "win32":
        process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=STOP_WAIT)
    except subprocess.TimeoutExpired:
        pass


def wait_until_ready(process, log_path, interface):
    """dumpcap が取り始めるのを、50 ミリ秒ごとに見て、最長で READY_TIME_LIMIT 秒待つ。

    取り始めた印は、ログの File: の行である。取り始めずに終わったときと、時間切れのときは、Stop を起こす。
    時間切れのときは、ここで、動かしたプログラムを止める（止め方は、片づけの 1 と同じ）。片づけに任せると、Linux で、
    包みだけが先に終わったときに、片づけが何もせず、包みの子の dumpcap が残る。
    """
    deadline = time.monotonic() + READY_TIME_LIMIT
    while True:
        if has_file_line(read_text(log_path)):
            return
        if process.poll() is not None:
            log = read_text(log_path)  # 終わる直前に書かれた行を、読み落とさないように、もう一度だけ読む
            if has_file_line(log):
                return  # 取り始めた後で終わったときも、取り始めたとする。終わった訳は、stop と status が返す
            raise start_failure(log, interface)
        if time.monotonic() >= deadline:  # F27
            end_started_program(process)
            raise Stop(1, f"dumpcap が、{READY_TIME_LIMIT} 秒たっても、取り始めませんでした。dumpcap を止めました。"
                          + NOT_CAPTURED + "取る口を確かめてください。", dumpcap_message=read_text(log_path))
        time.sleep(0.05)


def catch_sigterm():
    """Linux で、SIGTERM の扱いを、SystemExit(143) を起こす関数に変える。(変えたか, 前の扱い) を返す（設計書の 4.6）。

    SIGTERM のふつうの扱いは、片づけをせずに、すぐ終わる。CLI は、時間切れのときなどに、動かしたコマンドに SIGTERM を
    送ることがある。例外にすれば、start の片づけが動き、dumpcap も、ロックも、書きかけの記録も残らない。
    終了コードは、143（128 + 15）になる。結果は、書かない。
    Windows では、変えない（Windows には、ほかのプロセスから送れる SIGTERM がない）。
    主スレッドでない所から動かされたとき（signal.signal が ValueError を起こす）は、変えずに進む。
    """
    if sys.platform != "linux":
        return False, None

    def terminate(number, frame):
        raise SystemExit(143)
    try:
        return True, signal.signal(signal.SIGTERM, terminate)
    except ValueError:
        return False, None


def leftover_message(message, file):
    """取り始めに失敗した start の message を、押さえたファイルが残ったことを伝える文にして返す（設計書の 4.6 の「取りかけのファイル」）。

    message の中の「キャプチャは取っていません。」の文を、残ったファイルの文に置き換える。その文がない message では、
    終わりに足す。フォルダの部分は、いつも CAPTURE_FOLDER/ と書く。結果に、file の項目は足さない。
    """
    left = (f"dumpcap が書きかけたキャプチャのファイル（{CAPTURE_FOLDER}/{os.path.basename(file)}）が、残っています。"
            "中身は、途中までです。スクリプトは消さないので、要らなければ、消してください。")
    return message.replace(NOT_CAPTURED, left, 1) if NOT_CAPTURED in message else message + left


def undo_start(folder, progress, error):
    """取り始めに失敗した start の片づけの 1〜3（設計書の 4.6）。error は、起きた例外である。

    この順にする。dumpcap が動いている間は、ファイルの大きさが変わるからである。
    1. 動かした dumpcap が、まだ動いていれば止める（end_started_program。Linux では、プロセスグループごと）。
       止めるところが誤りを起こしたときは、受け止めない。2 と 3 は、しない（dumpcap が、まだ動いているかもしれず、
       新しい記録が残っていれば、stop で止められる）。ロックは、do_start が消す。
    2. 新しいキャプチャの記録を書いていたら、記録を、前の記録に戻す。前の記録が「ない」なら、記録を消す。
       戻せなくても、先へ進む（止めた dumpcap を指す、新しい記録が残る）。
    3. 押さえたファイルが 0 バイトのままなら、消す。消すのは、自分で押さえた、0 バイトのファイルだけである。
       0 バイトでなければ、取りかけでも、取ったデータなので、消さずに残し（REQ-916）、失敗の message で伝える。
       Ctrl+C や SIGTERM で止められたときは、結果を書かないので、message はない。ファイルは、残る。
    """
    process = progress["process"]
    if process is not None and process.poll() is None:
        end_started_program(process)
    if progress["written"]:
        try:
            if progress["previous"] is None:
                os.remove(os.path.join(folder, STATE_NAME))
            else:
                write_state_bytes(folder, progress["previous"])
        except OSError:
            pass
    file = progress["file"]
    if file is not None:
        try:
            if os.path.getsize(file) == 0:
                os.remove(file)
            elif isinstance(error, Stop):
                error.message = leftover_message(error.message, file)
        except OSError:
            pass


def begin_capture(tshark, dumpcap, options, capture_filter, seconds, started, folder, progress):
    """start の、ロックを取る所から、取り始めたのを確かめる所まで（設計書の 4.6 の、6 の 4 から 10）。成功の結果を返す。

    作ったものと、動かしたものは、そのつど progress に覚える。失敗したときに、do_start が片づけるためである。
    """
    progress["lock"] = take_lock(folder)  # F24、F29
    # ロックを取るまでの間に、ほかの start が取り始めたときのために、記録を、もう一度確かめる
    check_recorded_capture(folder)  # F28、F24
    try:
        # 前の記録を、バイトのまま覚える。取り始めに失敗したら、記録を、この形に戻す。記録がなければ None である
        progress["previous"] = read_state_bytes(folder)
    except OSError:  # F28。確かめた後で、読めないものに置き換えられた
        raise unreadable_state()
    file = progress["file"] = reserve_file(folder, started)  # F29
    log_path = os.path.join(folder, LOG_NAME)
    args = dumpcap_arguments(options.interface, capture_filter, seconds, file)
    log = open_log(log_path)  # F29。リンクや、ふつうのファイルでないものは、開かない
    try:
        process = progress["process"] = launch([dumpcap] + args, log)  # F27
    finally:
        log.close()  # dumpcap に渡した後は、自分の側のファイルを閉じる
    identity = process_identity(process.pid)  # 取り始めるのを待つ前に読む
    if identity is None:  # F27
        # 見分ける値のない記録の dumpcap は、後で「取っている」にならず、stop は止める指示を送れない。
        # まだ Popen を持っているうちに、自分で止めて、取るのをやめる（片づけ）。記録は書かない。
        # 終わったが片付けていない dumpcap も、値は読める（Linux の Z、Windows の、Popen が持つハンドル）
        if sys.platform == "win32":
            how = "もう一度試してください。"
        else:
            how = ("/proc/<番号>/stat を読めるかを確かめてください"
                   "（/proc を hidepid の設定で使っていると、権限を付けた dumpcap の情報を読めないことがあります）。")
        raise Stop(1, "dumpcap を動かしましたが、そのプロセスを確かめられませんでした。確かめられないと、後で止められないので、"
                      "dumpcap を止めて、取るのをやめました。" + NOT_CAPTURED + how)
    # 記録は、取り始めるのを待つ前に書く。待つ間に start が止められても、動いている dumpcap を、stop で止められる。
    # started_at と started は、dumpcap を動かす前の時刻である。dumpcap は、長さを、File: の行が出るより前から数える
    started_at = started.isoformat(timespec="seconds")
    state = {"pid": process.pid, "identity": identity, "file": file, "interface": options.interface,
             "capture_filter": capture_filter, "started_at": started_at, "started": started.timestamp(),
             "duration": options.duration, "stop_after_seconds": seconds, "size_limit_kb": CAPTURE_SIZE_LIMIT_KB,
             "dumpcap": dumpcap, "args": args, "stop_sent": False, "result": None}
    progress["written"] = True  # 書いている途中で止められたときも、片づけで、記録を、前の記録に戻す
    try:
        write_state(folder, state)
    except OSError as error:  # F29。記録がないと、止められないので、取るのをやめる。記録には、触れていない
        progress["written"] = False
        raise cannot_create(error)
    wait_until_ready(process, log_path, options.interface)  # F20〜F23、F27
    # 動いている dumpcap を、書いた記録から見分けられるかを確かめる。stop と status が使うのと、同じ関数である。
    # 見分けられないと（dumpcap が、別の名前のプログラムを通して動くときなど）、status は、すぐに「止まった」と言い、
    # stop は、何も送らない。呼ぶ順は、いつも、capture_is_running が先、poll() が後である。逆にすると、
    # 2つの間に dumpcap が終わったときに、誤って F27 になる。もう終わった dumpcap は、F27 にしない
    if not capture_is_running(state) and process.poll() is None:  # F27
        raise Stop(1, "dumpcap を動かしましたが、動いている dumpcap を、スクリプトが見分けられませんでした。"
                      "見分けられないと、後で止められないので、dumpcap を止めて、取るのをやめました。" + NOT_CAPTURED
                      + "dumpcap が、別の名前のプログラムを通して動く形（包みのスクリプトなど）になっていないかを確かめてください。")
    return start_report(tshark, dumpcap, args, file, options, capture_filter, started_at, seconds)


def do_start(tshark, options):
    """start：dumpcap を裏で動かして、キャプチャを取り始める。取り始めたら、止まるのを待たずに返す（REQ-906）。

    OS と、キャプチャのフォルダと、記録は、main が、tshark を探す前に確かめている（prepare_start）。
    ここでは、設計書の 4.6 の 4 から 11 を進める。
    """
    dumpcap = need_dumpcap(tshark)  # F19
    # 取るのは、この PC の、一覧にある取る口だけである。一覧の name と、1文字も違わないときだけ取る（REQ-904、REQ-905）
    if options.interface not in [interface["name"] for interface in list_interfaces(dumpcap)]:  # F20、F27、F22
        raise Stop(2, f"取る口 {cut(options.interface)} は、取る口の一覧にありません。" + PICK_FROM_LIST)
    seconds = CAPTURE_TIME_LIMIT if options.duration is None else options.duration
    capture_filter = options.capture_filter or None  # 空の文字列は、書かなかったものとして扱う（REQ-913）
    folder = capture_folder()
    # now() を呼ぶのは、この1回だけである。キャプチャの名前の日時と、started_at と、started は、同じ日時になる
    started = now()
    # 成功の結果の長さを、dumpcap を動かす前に確かめる。取り始めた後で F17 を返すと、dumpcap だけが取り続けてしまう
    trial = os.path.join(folder, f"capture-{started.strftime('%Y%m%d-%H%M%S')}-9999.pcapng")
    trial_args = dumpcap_arguments(options.interface, capture_filter, seconds, trial)
    trial_report = start_report(tshark, dumpcap, trial_args, trial, options, capture_filter,
                                started.isoformat(timespec="seconds"), seconds)
    if len(dump(trial_report)) > RESULT_CHARS:  # F17。まだ何も作っていない
        raise Stop(2, too_long(RESULT_CHARS), bare=True)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as error:  # F29。wireshark-captures という名前のふつうのファイルがあるときも、ここに入る
        raise cannot_create(error)
    refuse_linked_folder(folder)  # F29。初めに確かめた後で、リンクに置き換えられたときのため
    # ここから後は、どの形で終わるときも（成功、失敗、思わぬ誤り、Ctrl+C、SIGTERM）、片づける
    progress = {"lock": None, "previous": None, "file": None, "process": None, "written": False}
    changed, handler = False, None
    try:
        changed, handler = catch_sigterm()
        try:
            report = begin_capture(tshark, dumpcap, options, capture_filter, seconds, started, folder, progress)
        except BaseException as error:
            undo_start(folder, progress, error)  # 片づけの 1〜3。dumpcap を止め、記録を戻し、押さえたファイルを見る
            raise
        # dumpcap が終わるのを、わざと待たない。returncode を 0 にしておくと、Python が ResourceWarning を書かない。
        # 取り始めるのを待つ間と、失敗の片づけの間は、0 にしない。0 にすると、poll() は dumpcap を見ずに 0 を返し、
        # kill() は何もしなくなる。記録は、ここでは書かない（dumpcap を動かした直後に、書いてある）
        progress["process"].returncode = 0
        return report
    finally:
        # 片づけの 4。自分で取ったロックを消す。消せなくても、そのままにする。ロックを取れなかったときは、消さない
        # （あるのは、ほかの start のロックである）。SIGTERM の扱いは、前の扱いに戻す。前の扱いが None のとき
        # （Python の外で置かれた扱い）は、既定に戻す
        if progress["lock"] is not None:
            try:
                os.remove(progress["lock"])
            except OSError:
                pass
        if changed:
            signal.signal(signal.SIGTERM, signal.SIG_DFL if handler is None else handler)


# ---- 止める、取っているかを見る（設計書の 4.7、4.8） ----

def count_packets(path):
    """キャプチャのファイル（pcapng）を、ブロックごとにたどり、(パケットの数, 最後が切れているか, 大きさ) を返す。

    読むだけで開く。書き換えない（REQ-603）。ブロックの中身は読み飛ばす。大きさは、開いたファイルの os.fstat で見る
    （同じ場所を、もう一度たどらない）。ファイルがないとき、0 バイトのとき、ふつうのファイルでないとき（名前付きパイプなど。
    open_regular）は、(0, False, 0) である。
    """
    try:
        file = open_regular(path)
    except (OSError, ValueError):
        return 0, False, 0
    if file is None:
        return 0, False, 0
    with file:
        size = os.fstat(file.fileno()).st_size
        position, packets, order = 0, 0, None
        while position < size:
            if size - position < 12:
                return packets, True, size
            file.seek(position)
            head = file.read(12) or b""  # 入れ替えられた名前付きパイプでは、None が返ることがある
            if len(head) < 12:
                return packets, True, size
            if head[:4] == b"\x0a\x0d\x0d\x0a":  # 見出しのブロック。バイトの並びを、そのたびに決め直す
                order = {b"\x4d\x3c\x2b\x1a": "little", b"\x1a\x2b\x3c\x4d": "big"}.get(head[8:12])
                if order is None:  # 印が、どちらの並びでもない
                    return packets, True, size
            elif order is None:  # 最初のブロックが、見出しのブロックでない
                return packets, True, size
            kind, length = int.from_bytes(head[:4], order), int.from_bytes(head[4:8], order)
            if length < 12 or length % 4 or length > size - position:
                return packets, True, size
            if kind in (6, 3, 2):  # 拡張パケット、単純なパケット、古いパケット
                packets += 1
            position += length
        return packets, False, size


def stopped_facts(folder, state):
    """止まったキャプチャの結果を、ログとキャプチャのファイルから作る（設計書の 4.7 の「止まったときの読み方」）。"""
    log_path = os.path.join(folder, LOG_NAME)
    log = read_text(log_path)
    final = final_lines(log)
    # キャプチャのファイルは、記録のフォルダと、記録の file の名前の部分をつないだ場所で読む
    packets, broken, size = count_packets(capture_place(folder, state["file"]))
    try:
        # ログの更新時刻は、ナノ秒の整数で読む。秒より細かい部分があるかを、正しく見るためである
        changed = os.stat(log_path).st_mtime_ns
    except OSError:
        changed = None
    late = False  # ログの最後の更新が、長さ（か上限の時間）の過ぎた頃か、それより後か
    if changed is not None:
        # started は、dumpcap を動かす前の時刻である。長さで止まれば、ログの更新時刻は、started に秒数を足した時刻より
        # 後になる。余裕は、時計と、ファイルの時刻のずれの分である。更新時刻に、秒より細かい部分がないときは、
        # 時刻のきざみが粗いファイルシステム（FAT32 は 2 秒きざみ）とみなして、余裕を広げる
        margin = REASON_MARGIN + (COARSE_TIME_STEP if changed % 10 ** 9 == 0 else 0)
        late = changed / 10 ** 9 >= state["started"] + state["stop_after_seconds"] - margin
    # 止まった理由は、上から順に決める。dumpcap は、止まった理由を書かない
    if state["stop_sent"] is True:
        reason = "stop"  # 止める指示で止めた。強制的に止めたときも、これである
    elif not final:
        reason = "other"  # 止める指示より前に、ほかから強制的に止められたか、落ちた
    elif size >= state["size_limit_kb"] * 1000:
        reason = "size_limit"
    elif late:
        reason = "time_limit" if state["duration"] is None else "duration"
    else:
        reason = "other"  # 余裕より前に止まった（取る口がなくなった、パイプが閉じた、など）
    stopped_at = None
    if final and changed is not None:  # 最後の数の行がないときは、ログの更新時刻は、取り始めた時刻のままである
        stopped_at = datetime.datetime.fromtimestamp(changed / 10 ** 9).astimezone().isoformat(timespec="seconds")
    facts = {"stopped_at": stopped_at, "reason": reason, "packets": packets,
             "dropped": sum(int(line.group(2)) for line in final) if final else None, "cut": broken}
    if reason == "other":
        facts["dumpcap_message"] = cut(log.strip(), MESSAGE_CHARS)
    return facts


def stop_message(reason, broken):
    """止まったキャプチャの message。reason と、最後が切れているか（cut）だけで決まる。

    だから、message は、記録に入れずに、そのつど作り直せる。reason は、5つのどれかである（記録を読むときに確かめてある）。
    切れている文は、cut が true のときだけ足す。
    """
    message = {
        "stop": "止める指示で、キャプチャを止めました。",
        "duration": "頼まれた長さが過ぎたので、キャプチャが自動で止まりました。",
        "time_limit": f"上限の時間（{CAPTURE_TIME_LIMIT // 60} 分）が過ぎたので、キャプチャが自動で止まりました。",
        "size_limit": f"キャプチャのファイルが、上限の大きさ（{CAPTURE_SIZE_LIMIT_KB // 1000} MB）になったので、"
                      "キャプチャが自動で止まりました。",
        "other": "キャプチャは、止める指示より前に止まりました。取る口がなくなった、パイプが閉じた、"
                 "CLI が dumpcap を止めた、dumpcap が落ちた、などです。dumpcap のメッセージ（dumpcap_message）を見てください。",
    }[reason]
    if broken:
        message += "ファイルの最後が、パケットの途中で切れています。overview が、最後まで読めないという失敗になることがあります。"
    return message


def capture_report(folder, state, facts=None, prefix=""):
    """stop と status の成功の結果を作る。facts がないときは、取っている間の結果である。

    キャプチャの中身は、返さない（REQ-909）。返すのは、場所、時刻、パケットの数、止まった理由だけである。
    記録の文字列は、だれでも書ける値である。file は、記録の文字そのものではなく、キャプチャのフォルダと、
    記録の file の名前の部分をつないだ場所を返す。interface と capture_filter は、120 文字で切って返す（REQ-607）。
    facts は、スクリプトが作ったものか、記録を読むときに形を確かめたもの（valid_result）である。
    """
    capturing = facts is None
    if capturing:
        message = "キャプチャを取っています。"
        facts = dict.fromkeys(("stopped_at", "reason", "packets", "dropped", "cut"))
    else:
        message = prefix + stop_message(facts["reason"], facts["cut"])
    capture_filter = state["capture_filter"]
    result = {"ok": True, "message": message, "capturing": capturing, "file": capture_place(folder, state["file"]),
              "interface": cut(state["interface"]),
              "capture_filter": None if capture_filter is None else cut(capture_filter),
              "started_at": state["started_at"], "stop_at": stop_time(state["started_at"], state["stop_after_seconds"]),
              "stopped_at": facts["stopped_at"], "reason": facts["reason"], "packets": facts["packets"],
              "dropped": facts["dropped"], "cut": facts["cut"]}
    if facts["reason"] == "other":
        result["dumpcap_message"] = facts["dumpcap_message"]
    return result


def wait_while(still, seconds):
    """still() が真の間、50 ミリ秒ごとに見て、最長で seconds 秒待つ。待っても真のままなら True を返す。"""
    deadline = time.monotonic() + seconds
    while still():
        if time.monotonic() >= deadline:
            return True
        time.sleep(0.05)
    return False


def group_is_alive(group):
    """Linux で、番号が group のプロセスグループに、動いているプロセスが残っているかを返す（設計書の 4.7）。

    /proc の中の、名前が数字だけの項目を、1つずつ見る。プロセスグループの番号（stat の 5 番目の値）が group と同じで、
    状態が Z でないプロセスが、1つでもあれば、残っているとする。状態が Z のプロセスは、もう終わっていて、
    何も書かないので、数えない。読めない項目（見ている間に終わったプロセスなど）は、飛ばす。
    """
    for name in os.listdir("/proc"):
        if name.isdigit():
            found = linux_process(name)
            if found is not None and found[3] == group and found[0] != b"Z":
                return True
    return False


def stop_on_linux(folder, state):
    """Linux で、記録の dumpcap を止める。止める指示（SIGINT）を2回まで送り、止まらなければ、強制的に止める（SIGKILL）。

    どの指示も、os.kill ではなく、os.killpg で、記録の pid のプロセスグループの全体に送る（設計書の 4.7）。
    記録の dumpcap は、自分のセッションと、自分のプロセスグループの先頭であることを、確かめてある（capture_is_running）。
    だから、記録の pid は、そのまま、プロセスグループの番号で、そのグループにいるのは、start が動かしたものと、その子だけである。
    見つけた dumpcap が、本物の dumpcap を子として動かす包みでも、子の dumpcap に、同じ指示が届く。
    os.killpg は、呼ぶたびに、os から引く（テストが、差し替えて、送る順を見る）。もう終わっていたとき
    （ProcessLookupError）は、止まったとする。そのグループに、プロセスが1つもないので、グループが終わるのも、待たない。
    ほかの誤り（送る権限がない、など）は、受け止めない（F16 になる）。
    指示を送る前の確かめは、「取っている」だけで見る。指示を送った後は、「取っている」でなくなっても、
    プロセスグループに、動いているプロセスが残っている間は、止まったとしない。包みが、止める指示で、子の dumpcap より
    先に終わることがあるからである。子が、最後の数の行を書き終わる前に、ログを読まないようにする。
    待つ時間が過ぎても、止まっていなければ、次の指示を、同じグループに送る（「取っている」でなくなっていても、送る）。
    """
    def running():
        return capturing(state, folder)

    def unfinished():
        return running() or group_is_alive(state["pid"])
    if not running():
        return
    time.sleep(STOP_GRACE)  # 直前に届いたパケットを、失わないために待つ
    if not running():
        return  # 待つ間に、上限で止まった。送らないので、上限の理由になる
    mark_stop_sent(folder, state)
    for sign in (signal.SIGINT, signal.SIGINT, signal.SIGKILL):
        try:
            os.killpg(state["pid"], sign)  # 直前に「取っている」を確かめた dumpcap の、プロセスグループにだけ送る
        except ProcessLookupError:
            return  # もう終わっていた。止まったとする
        if not wait_while(unfinished, STOP_WAIT):
            return
    raise RuntimeError(f"dumpcap (pid {state['pid']}) or its process group is still running after SIGKILL")  # F16


def send_ctrl_break(pid):
    """Windows で、dumpcap に止める指示（Ctrl+Break）を、小さな Python から送る。失敗しても、何もしない。

    小さな Python は、-I を付けて（隔てて）動かす。付けないと、Python は、今いるフォルダを sys.path の先頭に入れ、
    そこに置かれた ctypes.py などが、標準ライブラリの代わりに動く（設計書の 4.7）。今いるフォルダも、利用者のファイルの
    置かれない、スクリプトのフォルダ（scripts/）にする。
    """
    try:
        subprocess.run([sys.executable, "-I", "-c", CTRL_BREAK_PROGRAM, str(pid)],
                       cwd=os.path.dirname(os.path.abspath(__file__)), creationflags=subprocess.CREATE_NO_WINDOW,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
                       errors="replace", timeout=TIME_LIMIT)
    except (OSError, subprocess.TimeoutExpired):
        pass  # 止まらなければ、もう一度送り、それでも止まらなければ、強制的に止める


def open_dumpcap(kernel, state):
    """Windows で、記録の dumpcap を、止められる権限で開き、capture_is_running で確かめる。(ハンドル, 誤りの番号) を返す。

    開けて、確かめが合ったときは、(ハンドル, None) である。ハンドルは、呼んだ所が閉じる。ハンドルを開いている間は、
    プロセスの番号が使い回されないので、確かめたプロセスは、開いたプロセスと同じである。
    開けなかったとき（OpenProcess が NULL を返した）は、(None, 誤りの番号) である。誤りの番号は、ほかの関数を呼ぶ前に読む。
    確かめが合わないとき（記録の dumpcap でない、もう終わっている）は、ハンドルを閉じて、(None, None) を返す。
    pid が、記録の pid として使える整数（valid_pid）でなければ、開かずに、(None, None) を返す。
    """
    pid = state["pid"]
    if not valid_pid(pid):
        return None, None
    handle = kernel.OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE, False, pid)
    if not handle:
        return None, ctypes.get_last_error()
    verified = False
    try:
        verified = capture_is_running(state)
    finally:
        if not verified:  # 確かめが合わないときも、確かめの途中で誤りが起きたときも、ハンドルを閉じる
            kernel.CloseHandle(handle)
    return (handle, None) if verified else (None, None)


def send_stop_on_windows(kernel, handle, folder, state):
    """Windows で、開いて確かめたハンドルの dumpcap に、止める指示を送る。止まったら返る。os.kill は使わない。

    止める指示（Ctrl+Break）を2回まで送り、止まらなければ、このハンドルで、強制的に止める（TerminateProcess）。
    だから、止める指示が、別のプロセスに届くことがない。ログに、最後の数の行があれば（ファイルは、もう閉じている。
    「取っている」でない）、何も送らない。
    """
    log_path = os.path.join(folder, LOG_NAME)

    def running():
        # 待ち時間 0 で見る。長く待つと、ファイルを閉じた後も残る dumpcap を、止まっていないとしてしまう
        return kernel.WaitForSingleObject(handle, 0) == WAIT_TIMEOUT and not final_lines(read_text(log_path))
    if final_lines(read_text(log_path)):
        return
    time.sleep(STOP_GRACE)  # 直前に届いたパケットを、失わないために待つ
    if not running():
        return  # 待つ間に、上限で止まった。送らないので、上限の理由になる
    mark_stop_sent(folder, state)
    for force in (False, False, True):
        if force:
            kernel.TerminateProcess(handle, 1)
        else:
            send_ctrl_break(state["pid"])
        if not wait_while(running, STOP_WAIT):
            return
    raise RuntimeError(f"dumpcap (pid {state['pid']}) is still running after TerminateProcess")  # F16


def end_lingering_dumpcap(kernel, handle, folder):
    """Windows の stop の「残ったプロセスの片づけ」（設計書の 4.7）。handle は、開いて確かめた、dumpcap のハンドルである。

    Windows では、dumpcap が、最後の数の行を書いて、ファイルを閉じた後も、プロセスが残ることがあった。
    残ったプロセスは、もう何も取っていないが、利用者には見えず、だれも終わらせない。
    終わらせるのは、ログに最後の数の行がある（ファイルを閉じたと分かっている）dumpcap だけである。
    先に、STOP_WAIT 秒まで、自分で終わるのを待つ。まだ動いていれば、このハンドルで終わらせ、もう一度、STOP_WAIT 秒まで待つ。
    それでも動いていても、誤りにしない。片づけは、結果を変えない。
    """
    if not final_lines(read_text(os.path.join(folder, LOG_NAME))):
        return

    def alive():
        return kernel.WaitForSingleObject(handle, 0) == WAIT_TIMEOUT
    if wait_while(alive, STOP_WAIT):
        kernel.TerminateProcess(handle, 1)
        wait_while(alive, STOP_WAIT)


def stop_on_windows(folder, state):
    """Windows の stop。記録の dumpcap を止めて、成功の結果を返す。os.kill は使わない（設計書の 4.7）。

    止める指示を送る前に、dumpcap のハンドルを1回だけ開いて確かめ（open_dumpcap）、止まったと分かって、
    残ったプロセスの片づけが終わるまで、閉じない。
    止める権限で開けないのに、まだ取っているとき（管理者として動かした dumpcap など）は、何も送らず、記録も書かずに、
    思わぬ誤り（F16）にする。止まったとして結果を書くと、F24 と F25 が効かなくなるからである。
    取っていなければ（プロセスがない）、止まったとして、結果を作る。
    残ったプロセスの片づけは、成功の結果を返す直前にする（記録の結果を返すときも、結果を作ったときも）。
    結果は、片づけの前に決めて、記録にも、片づけの前に入れる。
    """
    kernel = windows_kernel()
    handle = None  # 開いて確かめた、dumpcap のハンドル
    try:
        if state["result"] is not None:
            report = capture_report(folder, state, state["result"], ALREADY_STOPPED)
        else:
            handle, code = open_dumpcap(kernel, state)
            if handle:
                send_stop_on_windows(kernel, handle, folder, state)
            elif code is not None and capturing(state, folder):
                # 「取っている」で、もう一度確かめた（capture_is_running は、問い合わせの権限だけで開く）。
                # プロセスはあるのに、止める権限がない
                raise RuntimeError(f"cannot open dumpcap (pid {state['pid']}) to stop it (Windows error {code})")  # F16
            report = capture_report(folder, state, keep_result(folder, state))
        if not handle:  # 止める手順で、確かめたハンドルを開いていなければ、ここで開いて確かめる
            handle, code = open_dumpcap(kernel, state)
        if handle:
            end_lingering_dumpcap(kernel, handle, folder)
        return report
    finally:
        if handle:
            kernel.CloseHandle(handle)


def do_stop(options):
    """stop：取っているキャプチャを止めて、結果を返す（REQ-908）。tshark も dumpcap も探さない。

    もう止まっていれば、記録の結果を返す。何回動かしても、誤りにしない。
    キャプチャのフォルダがリンクなら、記録もログも読まず、何も送らず、何も書かずに、F29 にする。
    """
    folder = capture_folder()
    refuse_linked_folder(folder)  # F29
    state = read_state(folder)  # F28
    if state is None:  # F26
        raise Stop(2, "止めるキャプチャがありません。この作業フォルダでは、まだキャプチャを取っていません。")
    if sys.platform == "win32":
        return stop_on_windows(folder, state)
    if state["result"] is not None:
        return capture_report(folder, state, state["result"], ALREADY_STOPPED)
    if sys.platform == "linux":
        stop_on_linux(folder, state)
    # ほかの OS では、何も送らない。capture_is_running が、いつも False を返すので、止まったとして結果を作る
    return capture_report(folder, state, keep_result(folder, state))


def do_status(options):
    """status：取っているか、止まったか、止まった理由を返す（REQ-909）。tshark も dumpcap も探さない。

    --wait があるときは、止まるまで、0.5 秒ごとに見て、最長で WAIT_LIMIT 秒待つ（REQ-912）。待つだけで、止めない。
    どの OS でも、プロセスには、何も送らない。Windows で、キャプチャが止まった後に残ったプロセスも、終わらせない。
    キャプチャのフォルダがリンクなら、記録もログも読まず、何も書かずに、F29 にする（--wait があっても、待たない）。
    """
    folder = capture_folder()
    refuse_linked_folder(folder)  # F29
    state = read_state(folder)  # F28
    if state is None:
        empty = dict.fromkeys(("file", "interface", "capture_filter", "started_at", "stop_at", "stopped_at", "reason",
                               "packets", "dropped", "cut"))
        return dict({"ok": True, "message": "この作業フォルダでは、まだキャプチャを取っていません。", "capturing": False},
                    **empty)
    deadline = time.monotonic() + WAIT_LIMIT
    while capturing(state, folder):
        left = deadline - time.monotonic()
        if not options.wait or left <= 0:
            return capture_report(folder, state)
        time.sleep(min(0.5, left))
        current = read_state(folder, strict=False)  # 待つ間は、読むだけで、記録を書かない
        if current is not None and current["file"] == state["file"]:
            state = current
    facts = state["result"]
    if facts is None:  # 止まった後の結果を作って、記録に入れる。後の stop が、同じ結果を返せる
        facts = keep_result(folder, state)
    return capture_report(folder, state, facts)


class Parser(argparse.ArgumentParser):
    """引数の誤りを、失敗の結果（F1）として返すための、argparse の小さな拡張。

    もとの argparse は、標準エラー出力に英語の使い方を書いて、プログラムを終わらせる。
    """

    def error(self, message):
        # message には、利用者の引数が、そのまま入っている。長い引数で、使い方の案内が押し出されないように、切る
        raise Stop(2, f"引数の書き方が違います（{cut(message)}）。{USAGE}")


def read_arguments(argv):
    """引数を読んで返す。受け付けるのは、8つの操作と、ここで決めた引数だけである（REQ-602）。

    引数の誤りは、ここで全部見つける。tshark を探す前なので、tshark がなくても、引数の誤りを伝えられる。
    """
    # --help は持たない。標準出力には、JSON 1つだけを書くからである。使い方は、失敗の文に入れる。
    # 引数の名前を、途中まで書いた形（--lim など）も、受け付けない
    plain = {"add_help": False, "allow_abbrev": False}
    parser = Parser(**plain)
    operations = parser.add_subparsers(dest="operation", required=True)
    operations.add_parser("check", **plain)
    for name in ("overview", "list", "detail"):
        operation = operations.add_parser(name, **plain)
        operation.add_argument("capture")
        operation.add_argument("--decode-as", action="append", default=[])
        operation.add_argument("--lua", action="append", default=[])
        if name == "list":
            operation.add_argument("--filter")
            operation.add_argument("--columns", nargs="+", default=[])
            operation.add_argument("--limit", type=int, default=LIMIT_DEFAULT)
            operation.add_argument("--start", type=int, default=1)
        if name == "detail":
            operation.add_argument("--frames", nargs="+", type=int, required=True)
            operation.add_argument("--layers", nargs="+")
            operation.add_argument("--hex", action="store_true")
    operations.add_parser("interfaces", **plain)
    operation = operations.add_parser("start", **plain)
    operation.add_argument("--interface", action="append", required=True)
    operation.add_argument("--duration", type=int)
    operation.add_argument("--capture-filter")
    operations.add_parser("stop", **plain)
    operation = operations.add_parser("status", **plain)
    operation.add_argument("--wait", action="store_true")
    options = parser.parse_args(argv)
    # 範囲の外の値は、上限に丸めずに、失敗にする。丸めると、頼んだ数と、返る数が食い違う
    if options.operation == "list":
        if not 1 <= options.limit <= LIMIT_MAX:  # F2
            raise Stop(2, f"--limit {options.limit} は、範囲の外です。"
                          f"--limit は、1 から {LIMIT_MAX} までの数で書いてください。")
        if options.start < 1:  # F2
            raise Stop(2, f"--start {options.start} は、範囲の外です。--start は、1 以上の数で書いてください。")
    if options.operation == "detail":
        options.frames = sorted(set(options.frames))  # 同じ番号は1つにまとめ、小さい順に並べる
        if options.frames[0] < 1 or len(options.frames) > FRAMES_MAX:  # F3
            raise Stop(2, "--frames の書き方が違います。"
                          f"1 以上のフレーム番号を、1 個から {FRAMES_MAX} 個まで書いてください。")
    if options.operation == "start":
        if len(options.interface) > 1:  # F1。一度に取る口は、1つだけである（REQ-905）
            raise Stop(2, f"引数の書き方が違います（--interface は、1つだけ書きます）。{USAGE}")
        options.interface = options.interface[0]
        if options.duration is not None and not 1 <= options.duration <= CAPTURE_TIME_LIMIT:  # F2（REQ-907）
            raise Stop(2, f"--duration {options.duration} は、範囲の外です。"
                          f"--duration は、1 から {CAPTURE_TIME_LIMIT} までの数で書いてください。")
    return options


def main(argv=None):
    """引数で指定された操作を動かし、結果の JSON を1行、標準出力に書く。終了コードを返す。"""
    tshark = None         # 見つけた tshark の、場所、版、最後に動かした引数。見つけた後は、失敗の結果にも入れる（REQ-608）
    limit = RESULT_CHARS  # この操作の、結果の文字数の上限
    try:
        options = read_arguments(argv)
        if options.operation == "overview":
            limit = OVERVIEW_CHARS
        if options.operation in ("overview", "list", "detail"):
            refuse_capture_in_progress(options.capture)  # F25。tshark を探す前に確かめる
        if options.operation == "start":
            prepare_start(options)  # F30、F29（リンク）、F28、F24。tshark を探す前に確かめる
        if options.operation in ("stop", "status"):
            # 止めることと、取っているかを見ることには、道具は要らない。tshark も dumpcap も探さない
            code, result = 0, {"stop": do_stop, "status": do_status}[options.operation](options)
        else:
            tshark = {"path": find_tshark(), "version": None, "args": None}
            check_version(tshark)
            operation = {"check": do_check, "overview": do_overview, "list": do_list, "detail": do_detail,
                         "interfaces": do_interfaces, "start": do_start}
            code, result = 0, operation[options.operation](tshark, options)
    except Stop as stop:
        code, result = stop.code, failure(stop.message, None if stop.bare else tshark, stop.tshark_message,
                                          stop.dumpcap_message, stop.file)
    except Exception as error:  # F16
        # 誤りの記録は、最後の 2,000 文字だけを、標準エラー出力に書く。ここでも、大きさの上限を守る
        sys.stderr.write(traceback.format_exc()[-2000:])
        code, result = 1, failure(f"スクリプトの中で思わぬ誤りが起きました（{type(error).__name__}: {cut(str(error))}）。"
                                  "標準エラー出力を見てください。", tshark)
    line = dump(result)
    # 行やフレームを減らしても、収まらないことがある（引数がとても長いとき、など）。そのときは、短い失敗の結果に置き換える。
    # 標準出力は、どんなときも、上限を超えない
    if len(line) > limit:  # F17
        code, line = 2, dump(failure(too_long(limit)))
    sys.stdout.write(line + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
