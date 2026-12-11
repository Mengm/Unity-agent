"""Check or provision the local Unity Bots and discussion group."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WORKSPACE = ROOT / "T3-FullStack"
GROUP = "unity 技术讨论群"
HOST = "unity技术讨论主持人"
COORDINATOR = "Unity任务协调官"
MEMBERS = (HOST, "方案架构师", "Unity开发工程师")


def missing_workspace_entries(workspace):
    entries = ("AGENTS.md", "jnunity/.git", "jnunity-packages/.git",
               "Project-T3/client/ProjectSettings/ProjectVersion.txt")
    return [entry for entry in entries if not (workspace / entry).exists()]


def templates(workspace, all_bots):
    workspace_path = workspace.as_posix()
    result = {}
    for path in sorted((ROOT / "bots").glob("*.md")):
        title, _, body = path.read_text(encoding="utf-8-sig").partition("\n")
        name = title.removeprefix("# ").strip()
        if name not in MEMBERS and not all_bots:
            continue
        if not title.startswith("# ") or not name or not body.strip() or name in result:
            raise ValueError(f"请检查 Bot 模板 {path}")
        body = body.strip().replace("<T3-FullStack>", workspace_path)
        if workspace_path not in body:
            body += f"\n\n工作区 {workspace_path}。只用本机 Orca，按工作区入口选择项目工具。"
        if name == COORDINATOR:
            body = body.replace("<Unity-agent>", ROOT.as_posix())
        result[name] = body
    if not set(MEMBERS) <= result.keys():
        raise ValueError("讨论群成员模板缺失或名称已变更")
    if all_bots and COORDINATOR not in result:
        raise ValueError("Unity 任务协调官模板缺失或名称已变更")
    return result


def local_inventory(rows):
    if not isinstance(rows, list):
        raise ValueError("Orca 未返回完整 Bot 列表")
    names = {}
    for bot in rows:
        if bot.get("server") or bot.get("client") or bot.get("onClient"):
            continue
        name = bot["name"]
        if not name or name in names or not bot.get("id"):
            raise ValueError(f"本机 Bot 名称为空或重复，无法唯一定位 {name!r}")
        names[name] = bot
    return names


class Orca:
    def __init__(self, exe):
        self.exe = exe or shutil.which("orca.exe") or str(
            Path(os.environ["LOCALAPPDATA"]) / "Programs/orca/resources/bin/orca.exe")

    def query(self, *args):
        output = subprocess.check_output(
            [self.exe, "bot", *args, "--environment", "local", "--json"],
            timeout=30, encoding="utf-8")
        data = json.loads(output)
        if data.get("ok") is not True:
            raise RuntimeError(f"Orca 查询失败 {args}")
        return data["result"]

    def listing(self):
        return local_inventory(self.query("list")["bots"])

    def group_exists(self, bots):
        # A group has a different member session per Bot. A regular chat title
        # alone does not establish group membership.
        found = []
        for name in bots:
            chats = self.query("chats", "--bot", name, "--all")["chats"]
            if not isinstance(chats, list):
                raise RuntimeError(f"无法盘点 {name} 的群会话")
            for chat in chats:
                if chat["title"] == GROUP and chat["id"].startswith("bot-group-member"):
                    if chat["closed"]:
                        raise RuntimeError(f"{name} 存在已关闭的同名群会话，请核实")
                    found.append(name)
        if found and Counter(found) != Counter(MEMBERS):
            raise RuntimeError(f"同名群成员不符或存在重复会话，请核实 {found}")
        return bool(found)


def wait_for(read, label, timeout=15):
    until = time.monotonic() + timeout
    while True:
        value = read()
        if value:
            return value
        if time.monotonic() >= until:
            raise RuntimeError(f"等待超时，未确认{label}。请检查 Orca，不会自动重复提交。")
        time.sleep(0.3)


def provision(orca, roles, apply=False, desktop=None):
    bots = orca.listing()
    existing = orca.group_exists(bots)
    missing = [name for name in roles if name not in bots]
    for name in roles:
        if name in bots and bots[name]["paused"]:
            raise RuntimeError(f"本机 Bot 已暂停，请核实 {name}")
    print("缺少的本机 Bot", "、".join(missing) or "无")
    print(GROUP, "已有三位成员会话" if existing else "未发现成员会话")
    if not apply:
        print("只读检查不操作桌面，默认回复人需在应用时核验。")
        return not missing and existing
    ui = desktop() if desktop else DesktopOrca()
    for name in missing:
        if name in orca.listing():
            raise RuntimeError(f"盘点后出现同名 Bot，请重新运行 {name}")
        ui.create_bot(name, roles[name])
        bot = wait_for(lambda: orca.listing().get(name), name, 45)
        if not bot["specialty"].startswith(roles[name][:16]):
            raise RuntimeError(f"{name} 的身份摘要与模板不符，请核实 SOUL.md")
        print("已创建", name)
    if not existing:
        if orca.group_exists(orca.listing()):
            raise RuntimeError("盘点后群组已变化，请重新运行")
        ui.create_group(orca.listing())
        wait_for(lambda: orca.group_exists(MEMBERS), "三位群成员", 45)
    ui.ensure_host()
    print("已核实", GROUP, "、".join(MEMBERS), "默认回复人", HOST)
    return True


class DesktopOrca:
    """Use named Windows controls. Never enter text in the chat composer."""
    def __init__(self):
        try:
            from pywinauto import Desktop
            import psutil
        except ImportError as exc:
            raise RuntimeError("请安装 uv 或运行 python -m pip install pywinauto==0.6.9 psutil") from exc

        windows = [w for w in Desktop(backend="uia").windows(title="Orca")
                   if psutil.Process(w.process_id()).name().lower() == "orca.exe"]
        if len(windows) != 1:
            raise RuntimeError("请打开一个 Orca 主窗口，展开 Bots 侧栏")
        self.win = windows[0]
        self.win.set_focus()
        self.one("Button", "新建 bot 或群组", "New bot or group")

    def find(self, kind, *labels, parent=None, prefix=False):
        controls = (parent or self.win).descendants(control_type=kind)
        matches = [c for c in controls if (c.element_info.name.startswith(labels)
                   if prefix else c.element_info.name in labels)]
        if len(matches) > 1:
            raise RuntimeError(f"控件不唯一 {labels}")
        return matches[0] if matches else None

    def one(self, kind, *labels, **kw):
        return wait_for(lambda: self.find(kind, *labels, **kw), str(labels))

    def dialog(self, *labels):
        self.one("Button", "新建 bot 或群组", "New bot or group").invoke()
        self.one("MenuItem", *labels).invoke()
        return self.one("Window", *labels)

    @staticmethod
    def fill(field, value):
        if field.get_value():
            raise RuntimeError("表单已有内容，保留原值并停止")
        field.set_edit_text(value)
        wait_for(lambda: field.get_value().split() == value.split(), "表单字段")

    def submit(self, dialog):
        button = self.one("Button", "创建", "Create", parent=dialog)
        wait_for(button.is_enabled, "创建按钮可用")
        title = dialog.element_info.name
        button.invoke()
        wait_for(lambda: not self.find("Window", title), "创建窗口关闭", 45)

    def create_bot(self, name, body):
        dlg = self.dialog("新建 bot", "New bot")
        self.one("Text", "本地 Windows", "Local Windows", parent=dlg)
        self.fill(self.one("Edit", "名称", "Name", parent=dlg), name)
        self.fill(self.one("Edit", "身份", "Identity", parent=dlg), body)
        self.submit(dlg)

    def create_group(self, bots):
        if self.find("Text", GROUP):
            raise RuntimeError("界面中已有同名条目，请核实群组")
        dlg = self.dialog("新建群组", "New group")
        self.fill(self.one("Edit", "名称", "Name", parent=dlg), GROUP)
        rows = self.one("Group", "成员", "Members", parent=dlg)
        local = self.find("Group", "这台电脑", "This computer", parent=rows)
        if local is None:
            # Orca hides computer labels with just one host. In this case
            # require the whole picker to match the local CLI inventory.
            boxes = rows.descendants(control_type="CheckBox")
            names = [box.element_info.name for box in boxes]
            if len(names) != len(bots) or any(
                sum(label == n or label.startswith(n + " ") for label in names) != 1
                for n in bots
            ):
                raise RuntimeError("无法确认成员列表只包含本机 Bot")
            local = rows
        for name in MEMBERS:
            box = self.one("CheckBox", name + " ", parent=local, prefix=True)
            if box.get_toggle_state() != 0:
                raise RuntimeError(f"新建群组时成员状态异常 {name}")
            box.toggle()
            wait_for(lambda: box.get_toggle_state() == 1, name)
        self.one("Text", "已选择 3 个", "3 picked", parent=dlg)
        self.submit(dlg)

    def ensure_host(self):
        # A sidebar row and an open room both contain the group's name.
        def active():
            return self.find("Button", "复制 " + GROUP, "Copy " + GROUP)

        if not active():
            self.one("Text", GROUP).click_input()
            wait_for(active, "目标群组")
        members = self.one("Button", "成员：", "Members: ", prefix=True).element_info.name
        if Counter(members.replace("：", ":").split(":", 1)[1].strip().split(", ")) != Counter(MEMBERS):
            raise RuntimeError(f"当前群成员不符 {members}")
        current = self.one("Button", "回复：", "Replies: ", prefix=True)
        expected = ("回复：" + HOST, "Replies: " + HOST)
        if current.element_info.name not in expected:
            current.invoke()
            self.one("Text", "谁来回复你的消息", "Who answers your messages")
            if not active():
                raise RuntimeError("当前群组已切换，停止选择回复人")
            self.one("Button", HOST).invoke()
        self.one("Button", *expected)
        if not active():
            raise RuntimeError("当前群组已切换，无法确认结果")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orca", help="Path to orca.exe")
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE,
                        help="T3 workspace directory, default: checkout's T3-FullStack")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--group-only", dest="all_bots", action="store_false",
                       help="Include only the three discussion group members")
    scope.add_argument("--all-bots", action="store_true", help="Include all repository Bot templates (default)")
    parser.set_defaults(all_bots=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Create missing Bots and configure the group")
    mode.add_argument("--check", action="store_true", help="Report missing configuration without opening the desktop")
    args = parser.parse_args(argv)
    try:
        workspace = args.workspace.resolve()
        missing = missing_workspace_entries(workspace)
        print("T3 工作区", workspace)
        if missing:
            print("缺少工作区入口", "、".join(missing))
            if args.apply:
                raise ValueError("请先补齐三仓入口或通过 --workspace 指定已配置的工作区")
        ok = provision(Orca(args.orca), templates(workspace, args.all_bots), args.apply)
        return int(args.check and (not ok or bool(missing)))
    except Exception as exc:
        print(f"Orca setup 停止。{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
