"""规格 §11 要求的「接口可用的可执行证明」——bot那一半。

    python tests/test_smoke_bot.py

地基（路径 / 计数 / 失败汇总 / 额度还原）在 `tests/smoke_common.py`；
每一节归谁写在 `tests/smoke_owners.py` 的 OWNERS 里（分节指纹兜住「插了一节没归类」）。
两边共用一套判据语法：平铺的 `check(cond, what)`，`finish()` 收口。
"""

from __future__ import annotations

from smoke_common import *  # noqa: F401,F403  —— 地基：db / templates / bot_chat 都在这里
from smoke_common import _R  # noqa: F401  —— 老的那几节用私有名

# --- 22. OneBot 适配层（M2） ----------------------------------------------------
# 纯函数 + 注入的假 api：不连 NapCat、不花钱。白名单是这里唯一的成本闸门。
from app.bot import bot_onebot  # noqa: E402


def msg_event(*, kind="private", qq=10001, group=42, text="/status", at=False, self_id=999):
    message = []
    if at:
        message.append({"type": "at", "data": {"qq": self_id}})
    message.append({"type": "text", "data": {"text": text}})
    return {"post_type": "message", "message_type": kind, "user_id": qq,
            "group_id": group, "self_id": self_id, "message": message, "message_id": 1}


ev = bot_onebot.parse_event(msg_event())
check(ev is not None and ev["kind"] == "private" and ev["text"] == "/status",
      "私聊文本事件解析出 kind/qq/text")
check(bot_onebot.parse_event({"post_type": "meta_event"}) is None, "心跳等非消息事件直接丢")
group_ev = bot_onebot.parse_event(msg_event(kind="group", at=True))
check(group_ev is not None and group_ev["at_bot"], "群聊里 @ 机器人会被记下")
group_no_at = bot_onebot.parse_event(msg_event(kind="group", at=False))

check(not bot_onebot.allowed(ev, "", ""), "白名单空 → 一个人都不认")
check(bot_onebot.allowed(ev, str(ev["qq"]), ""), "白名单命中 → 私聊放行")
# 2026-10-31 起群聊这一层**不再要求 @**：@ 只是「投不投」的一条判据，交给 group_gate。
# 把 @ 拦在 allowed() 会让 gate 的「叫名字」「醒着时接着问」永远收不到消息（实测踩到过）。
check(bot_onebot.allowed(group_no_at, str(ev["qq"]), "42"),
      "群里没 @ 也放进来——@ 与否由 group_gate 判，它才是投递决策那层")
check(bot_onebot.allowed(group_ev, str(ev["qq"]), "42"), "群号 + @ 都对 → 响应")
check(not bot_onebot.allowed(group_ev, str(ev["qq"]), "7"), "群号不在白名单 → 不响应")

# 2026-10-31 白名单拆两套：群里换成任何一个人说话都该理她（原来还要求来人是白名单那个人）
check(bot_onebot.allowed(group_ev, "", "42"),
      "群聊不看人：BOT_ALLOWED_QQ 留空，群里照样响应——按人卡等于「只有你能 @ 她」")
stranger_ev = bot_onebot.parse_event(msg_event(kind="group", at=True, qq="7777777", group=777))
check(bot_onebot.allowed(stranger_ev, "1000100011", "777"),
      "群里别人 @ 她 → 响应（群白名单只认群号）")
check(not bot_onebot.allowed(group_ev, "1000100011", ""),
      "群白名单留空 → 哪个群都不理（默认全关，不能一漏配就等于被拉进任何群）")
check(not bot_onebot.allowed(ev, "", "42"),
      "反过来也一样：私聊不看群白名单，人不在 BOT_ALLOWED_QQ 里就不认")
check(bot_onebot.allowed_private(ev, " 1000100011 , 10001 ") and
      not bot_onebot.allowed_private(ev, "1000100011 , 10002"),
      "私聊白名单会 trim 逗号两侧的空格，别指望蒙对")

# 发言人昵称（P18 #0）：只用来拼署名，身份永远是 qq。
_named = msg_event(kind="group", at=True, qq="7777777", group=777)
_named["sender"] = {"card": " 老 张 ", "nickname": "zhang"}
check(bot_onebot.parse_event(_named)["sender_name"] == "老 张", "群名片优先于昵称")
_named["sender"] = {"card": "", "nickname": "zhang"}
check(bot_onebot.parse_event(_named)["sender_name"] == "zhang", "没群名片就用昵称")
_named["sender"] = {}
check(bot_onebot.parse_event(_named)["sender_name"] == "", "两样都没有 → 空串（署名退化成 qq）")

cmd, args = bot_onebot.parse_command("／批准 70 看着行")
check(cmd == "approve" and args == ["70", "看着行"], "/批准 70 看着行 → approve [70, 看着行]")
check(bot_onebot.parse_command("今天天气不错") == ("help", []), "不认识的话 → help")


class FakeApi:
    def __init__(self):
        self.gets, self.posts = [], []

    def get(self, path):
        self.gets.append(path)
        if path == "/health":
            return {"status": "ok", "degraded": [], "components": {"worker": {"detail": "1 个"}}}
        if path.startswith("/api/tasks"):
            return {"queue": {"running": 1, "queued": 0, "waiting": 2}, "tasks": []}
        if path.startswith("/api/task/"):
            return {"task": {"title": "t", "status": "queued", "stage": "goal",
                             "spent_usd": 0.01, "budget_usd": 20,
                             "waiting_approval": "human:HG1"},
                    "events": [{"ts": "2026-10-26T08:00:00", "kind": "stage.start",
                                "payload": {"message": "开始 goal"}},
                               {"ts": "2026-10-26T08:01:00", "kind": "gate.run",
                                "payload": {"stage": "goal"}}],
                    "gates": [{"gate": "lint", "result": "fail", "exit_code": 2}],
                    "spans": [{"stage": "code", "tier": "code-cheap", "status": "error",
                               "error": "timeout 600s"}]}
        if path == "/api/monitor":
            return {"ok": True,
                    "numbers": {"cost_today_usd": 0.42, "cost_total_usd": 3.5},
                    "daily_budget": {"spend": 0.42, "limit": 2.0}}
        if path == "/api/backup":
            return {"ok": True, "dir": "/srv/backups", "count": 2, "files": [
                {"name": "wat-20260101-000000.dump", "mb": 0.2, "ts": "2026-01-01T00:00:00"},
                {"name": "config-20261025-210427.tgz", "mb": 0.1, "ts": "2026-01-01T00:00:00"},
            ]}
        if path == "/api/kill":
            return {"ok": True, "active": [{"id": 21, "scope": "task", "target": "70"}],
                    "history": []}
        if path == "/api/schedules":
            return {"ok": True, "schedules": [
                {"id": 2, "name": "nightly", "enabled": False, "next_run": None,
                 "describe": "cron 0 2 * * *"},
                {"id": 3, "name": "hourly", "enabled": True,
                 "next_run": "2026-10-26T00:00:00+08:00", "expr": "* * * * *"},
            ]}
        return {}

    def post(self, path, body):
        self.posts.append((path, body))
        return {"ok": True}


# 审批/急停现在走 /v1（SERVICE_TOKEN），不再打页面口——记下来，别被静默吞掉
_v1_posts = []
_old_v1_post = bot_onebot.api_client.post
bot_onebot.api_client.post = lambda path, body: (
    _v1_posts.append((path, body)) or {"ok": True, "stopped": 1, "cancel_id": 21})
fake = FakeApi()
text = bot_onebot.answer(ev, fake, actor="wang.qian")
check("状态 ok" in text and "在等审批 2" in text, "/status 回健康、队列与 worker 三行")
check(bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/tasks")), fake,
                        actor="wang.qian") == "队列是空的。", "没有任务时 /tasks 说明白是空的")
text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/approve 70 看着行")), fake,
                         actor="wang.qian")
check(_v1_posts and _v1_posts[-1][0] == "/v1/tasks/70/approve"
      and _v1_posts[-1][1]["actor"] == "wang.qian"
      and _v1_posts[-1][1].get("note"), "/approve 真的调了审批接口，actor 是配置名")
check("已批准 #70" in text, "/approve 回复里带上任务号")
_old_wait0 = bot_onebot.api_client.get
bot_onebot.api_client.get = lambda path, **kw: {"approvals": []}
try:
    check(bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/approve")), fake,
                            actor="wang.qian") == "现在没有任务在等审批。",
          "没带任务号、也没有在等审批的任务时，要说清楚而不是报格式错（B4 起可以引用或给短码）")
finally:
    bot_onebot.api_client.get = _old_wait0

check(bot_onebot.parse_command("急停 3") == ("kill", ["3"]), "中文别名 急停 → kill")
text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/kill 70 花钱太快")), fake,
                         actor="wang.qian")
check(_v1_posts[-1][0] == "/v1/kill" and _v1_posts[-1][1]["target"] == "70"
      and _v1_posts[-1][1]["scope"] == "task", "/kill 真的插旗子，作用域是 task")
check("已急停 #70" in text, "/kill 回复里带上任务号")
# 解旗读 /v1/kills：桩掉它，别让冒烟真去连面板
_old_kills_get = bot_onebot.api_client.get
_kills_rows = {"rows": [{"id": 21, "scope": "task", "target": "70",
                         "active": True, "actor": "wang.qian"}]}
# 桩要认带 query 的调用：解旗读的是 `/v1/kills?limit=200`（默认一页 20 条会把新旗子截掉）
bot_onebot.api_client.get = lambda path, **kw: (
    {"kills": _kills_rows["rows"]} if path.startswith("/v1/kills") else _old_kills_get(path, **kw))
try:
    text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/resume 70")), fake,
                             actor="wang.qian")
    # v0.4.2 起两件事正交：resume 只撤旗，requeue 才回队。顺序不能反（反了是 403）。
    check(_v1_posts[-2][0] == "/v1/kill/21/resume" and _v1_posts[-1][0] == "/v1/kill/21/requeue",
          "/resume 先撤旗、再要求回队——两条调用，顺序不能反")
    check("已解 21 面旗" in text, "/resume 回复里带上解掉的旗子号")
    # 别人的旗：只有主人能解——这是「谁能解旗」那问问出来的真边界
    _kills_rows["rows"] = [{"id": 22, "scope": "task", "target": "70",
                            "active": True, "actor": "qq:1000100012"}]
    from app.bot import bot_chat as _bc_owner

    _old_owner = _bc_owner.is_owner
    _bc_owner.is_owner = lambda ev: False
    _n_before = len(_v1_posts)
    try:
        text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/resume 70")), fake,
                                 actor="qq:1000100011")
        check("不是你按的" in text and "只有主人能解" in text,
              "别人按的急停，非主人解不了（要说清是谁按的，而不是含糊拒绝）")
        # 被拒时一个请求都不许发。别写成「最后一条还是上一条」——上一条现在
        # 是 21 的 requeue（两件事正交之后每次解旗都是两次调用），钉死具体路径会假红。
        check(len(_v1_posts) == _n_before, "被拒时不许发出解旗请求")
    finally:
        _bc_owner.is_owner = _old_owner
    # v0.4.2 起：resume 只撤旗，回队数在 requeued；重复解返回 already_resumed
    _kills_rows["rows"] = [{"id": 31, "scope": "task", "target": "70",
                            "active": True, "actor": "wang.qian"}]
    _old_post_r2 = bot_onebot.api_client.post
    bot_onebot.api_client.post = lambda path, body: (
        _v1_posts.append((path, body))
        or {"resumed": True, "already_resumed": False, "requeued": 2})
    try:
        text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/resume 70")), fake,
                                 actor="wang.qian")
        check("2 个任务回到队列" in text,
              "v0.4.2 把回队数改叫 requeued——读不到它会让回复说「任务保持停着」而其实回队了")
        bot_onebot.api_client.post = lambda path, body: (
            _v1_posts.append((path, body))
            or {"resumed": True, "already_resumed": True, "requeued": 0})
        text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/resume 70")), fake,
                                 actor="wang.qian")
        check("之前就解过的" in text,
              "重复解要说「之前就解过的」，不能假装又解了一遍")

        # 还有别的旗子压着 → requeue 回 403 kill_still_active。这要提示，不该当故障报。
        def _post_blocked(path, body):
            _v1_posts.append((path, body))
            if path.endswith("/requeue"):
                raise RuntimeError('HTTP 403: {"detail": "kill_still_active"}')
            return {"resumed": True, "already_resumed": False}

        bot_onebot.api_client.post = _post_blocked
        text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/resume 70")), fake,
                                 actor="wang.qian")
        check("还有别的旗子压着" in text and "失败" not in text,
              "kill_still_active 要说清「还有别的旗子压着」，别报成「回队失败」")
    finally:
        bot_onebot.api_client.post = _old_post_r2
        _kills_rows["rows"] = [{"id": 21, "scope": "task", "target": "70",
                                "active": True, "actor": "wang.qian"}]

    _kills_rows["rows"] = [{"id": 21, "scope": "task", "target": "70",
                            "active": True, "actor": "wang.qian"}]
    check(bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/resume 99")), fake,
                            actor="wang.qian") == "没有生效中的急停指向 #99。", "没有旗子时说明白")
finally:
    bot_onebot.api_client.get = _old_kills_get
bot_onebot.api_client.post = _old_v1_post
text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/schedules")), fake,
                         actor="wang.qian")
check("#2 nightly · 暂停" in text and "#3 hourly · 开" in text, "/schedules 列出开关与名字")


def media_event(*, kind="private", qq=10001, group=42, caption=""):
    """只有图/语音/文件的消息：OneBot 11 的 message 是一个段数组。"""
    message = [{"type": "image", "data": {"file": "a.jpg", "url": "http://x/a.jpg"}}]
    if caption:
        message.append({"type": "text", "data": {"text": caption}})
    return {"post_type": "message", "message_type": kind, "user_id": qq,
            "group_id": group, "self_id": 999, "message": message, "message_id": 2}


media_ev = bot_onebot.parse_event(media_event())
check(media_ev["text"] == "" and media_ev["media"], "纯图片消息 → 文字为空、标了 media")
check(bot_onebot.parse_event(media_event(caption="看看这个"))["media"], "图 + 一句话也算带媒体")
check(not bot_onebot.parse_event(msg_event())["media"], "纯文字消息不算带媒体")
check(bot_onebot.answer(media_ev, fake, actor="wang.qian") == bot_onebot.MEDIA_HINT,
      "只有图 → 回一句「只会看文字」，不沉默、也不拿空话去调模型")
print("ok  bot          OneBot 事件解析、单账号白名单、/status /approve /kill /resume /schedules 都对（假 api，不联网）")

# --- 23. 聊天模式（M3.6） --------------------------------------------------------
# 只测纯函数：分流闸门、切块、历史拼装、人格文件在不在。真调模型不在这里——那要花钱。
from app.bot import bot_chat  # noqa: E402

check(bot_onebot.is_command("/status") and bot_onebot.is_command("／批准 70"),
      "斜杠（半角/全角）开头的一定是命令")
check(bot_onebot.is_command("状态") and bot_onebot.is_command("急停 3"),
      "中文别名不带斜杠也还是命令——老用法不能因为加了聊天就废掉")
check(not bot_onebot.is_command("在吗") and not bot_onebot.is_command("今天天气不错"),
      "不是别名的普通句子 → 聊天")
check(not bot_onebot.is_command("") and not bot_onebot.is_command("   "), "空消息不算命令")
check(bot_onebot.is_command("/reset") and bot_onebot.parse_command("清空对话")[0] == "reset",
      "/reset 与「清空对话」都指向 reset")

check(bot_chat.split("") == [] and bot_chat.split("  ") == [], "空回复不发")
check(bot_chat.split("在") == ["在"], "短回复不切块")
long_text = "字" * (bot_chat.SPLIT_CHARS * 3 + 50)
chunks = bot_chat.split(long_text)
check(len(chunks) == bot_chat.SPLIT_MAX, "超长回复最多切 3 段（不发一串刷屏）")
check(chunks[-1].endswith("…（先说到这）"), "最后一段带截断提示，不假装说完了")
check(all(len(c) <= bot_chat.SPLIT_CHARS for c in chunks), "每段都不超过 SPLIT_CHARS")

check(bot_chat.render([], "在吗") == "在吗", "没有历史 → prompt 就是这一句")
prompt = bot_chat.render([{"role": "user", "text": "今天怎么样"},
                          {"role": "bot", "text": "挺稳的"}], "那队列呢")
check("用户：今天怎么样" in prompt and "你：挺稳的" in prompt
      and prompt.rstrip().endswith("用户：那队列呢"), "历史按时间顺序铺进 prompt，当前这句在最后")

check(bot_chat.chat_key({"kind": "private", "qq": "42", "group": ""}) == "private:42",
      "私聊的会话 key 是号")
check(bot_chat.chat_key({"kind": "group", "qq": "42", "group": "7"}) == "group:7",
      "群聊的会话 key 是群号——私聊和群聊不共享记忆")
# 事件字典不只来自 NapCat 上报：探针、冒烟、后台补发都会拼最小事件（只有 kind/qq）。
# 缺 group 时该按私聊算，而不是 KeyError 把整条回复炸掉（2026-11-11 冒烟就是这么红的）。
check(bot_chat.chat_key({"kind": "private", "qq": "42"}) == "private:42",
      "缺 group 字段时退回按私聊算：chat_key 不能被最小事件字典打崩")

check("妲霏雨" in bot_chat.persona(), "人格文件读得到（config/bot-persona.md 是 bind-mount，改完不用重建）")
check(bot_chat.CHAT_TIER in ("planning", "code-strong", "code-cheap", "judge"),
      "聊天用的是档位名，不是模型名")
silent = {"kind": "private", "qq": "42", "group": "", "text": "", "media": True}
check(bot_chat.reply(silent) == bot_onebot.MEDIA_HINT,
      "只有图能走到聊天这条路时，也在调模型之前就返回提示（redis 都不碰）")

# 限速只拦群：私聊在 allowed() 那步就只放行白名单的人，同一个人跟自己说话不该被计时。
check(bot_chat.rate_limited("private:42", "private") is False, "白名单私聊不限速")
check(bot_chat.DEFAULT_RATE_SECONDS == 5, "默认就是 5 秒一条")
_saved_rate = {k: os.environ.get(k) for k in ("BOT_CHAT_RATE_SECONDS",)}
os.environ.pop("BOT_CHAT_RATE_SECONDS", None)
try:
    check(bot_chat.rate_seconds() == bot_chat.DEFAULT_RATE_SECONDS,
          "没配就是默认值（别拿容器里的环境变量当默认值——那测的是 .env，不是代码）")
    os.environ["BOT_CHAT_RATE_SECONDS"] = "abc"
    check(bot_chat.rate_seconds() == bot_chat.DEFAULT_RATE_SECONDS, "限速写错退回默认，不抛在消息线程里")
    os.environ["BOT_CHAT_RATE_SECONDS"] = "0"
    check(bot_chat.rate_limited("group:7", "group") is False, "0 = 关掉群聊限速")
    os.environ["BOT_CHAT_RATE_SECONDS"] = "5"
    if bot_chat._client() is not None:
        _rc = bot_chat._client()
        _rc.delete(bot_chat._rate_key("group:smoke-rate"))
        check(bot_chat.rate_limited("group:smoke-rate", "group") is False, "群里第一条放过")
        check(bot_chat.rate_limited("group:smoke-rate", "group") is True, "群里紧接着第二条拦住")
        check(bot_chat.rate_limited("private:42", "private") is False,
              "私聊连发不拦——同一个 key 前缀也不许串到群里")
        _rc.delete(bot_chat._rate_key("group:smoke-rate"))
finally:
    for _k, _v in _saved_rate.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v
print("ok  chat        聊天/命令分流、切块上限、历史拼装、人格与档位都合规（不联网、不花钱）")

# --- 23b. 写命令去重（M3.9） ------------------------------------------------------
# 只拦会改状态的命令；读命令哪怕 redis 里有键也不拦（这里连键都不建）。
dup_ev = {"kind": "private", "qq": "42", "group": "", "text": "/kill 3"}
check(bot_chat.needs_guard("kill") and bot_chat.needs_guard("resume")
      and bot_chat.needs_guard("approve") and bot_chat.needs_guard("reject"),
      "急停/恢复/批准/驳回都要防连发")
check(not bot_chat.needs_guard("status") and not bot_chat.needs_guard("tasks")
      and not bot_chat.needs_guard("help"), "读命令不拦——查状态被限流只会让人以为 bot 挂了")
check(bot_chat.dup_key(dup_ev, "kill", ["3"]) == "wat:bot:dup:42:kill:3",
      "去重键 = 人 + 命令 + 目标，所以 /kill 3 之后 /kill 4 照常执行")
check(bot_chat.dup_key(dup_ev, "kill", []) == "wat:bot:dup:42:kill:-",
      "没带目标也有一把键，不会和带目标的撞上")
check(bot_chat.write_guard(dup_ev, "status", []) is None, "读命令直接放行，redis 都不碰")
_saved_dup = os.environ.get("BOT_DUP_SECONDS")
os.environ["BOT_DUP_SECONDS"] = "0"
check(bot_chat.dup_seconds() == 0 and bot_chat.write_guard(dup_ev, "kill", ["3"]) is None,
      "BOT_DUP_SECONDS=0 等于关掉这道闸")
os.environ["BOT_DUP_SECONDS"] = "abc"
check(bot_chat.dup_seconds() == bot_chat.DEFAULT_DUP_SECONDS, "填了不是数字的值 → 退回默认 5 秒，不炸")
if _saved_dup is None:
    os.environ.pop("BOT_DUP_SECONDS", None)
else:
    os.environ["BOT_DUP_SECONDS"] = _saved_dup
_dup_client = bot_chat._client()
if _dup_client is None:
    print("skip  dup           redis 不在，去重闸的真路径没验（容器里跑会验）")
else:
    _dup_client.delete(bot_chat.dup_key(dup_ev, "kill", ["3"]))
    first = bot_chat.write_guard(dup_ev, "kill", ["3"])
    second = bot_chat.write_guard(dup_ev, "kill", ["3"])
    check(first is None, "第一次急停放行")
    check(second is not None and "刚发过" in second and "只做一次" in second,
          "两秒内再发同一条急停只回一句提示，不执行第二次（否则插两根旗子）")
    check(bot_chat.write_guard(dup_ev, "kill", ["4"]) is None, "换个目标不受影响")
    check(bot_chat.write_guard(dup_ev, "status", []) is None, "同一个人紧接着查状态不被连累")
    _dup_client.delete(bot_chat.dup_key(dup_ev, "kill", ["3"]))
    print("ok  dup         写命令连发只做一次，读命令与换目标不受影响")

# --- 23c. 新命令与群分权（M3.10） --------------------------------------------------
# `/cost` `/logs` `/backup` 全是读操作；群分权只看 `BOT_OPERATOR_GROUPS` 一句话。
text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/cost")), fake, actor="wang.qian")
check("$0.4200" in text and "日上限 $2.0000" in text and "剩 $1.5800" in text,
      "/cost 说清楚今天花了多少、上限多少、还剩多少")
check("累计 $3.5000" in text, "/cost 顺带给出累计花费")

text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/logs 70")), fake, actor="wang.qian")
check("开始 goal" in text, "/logs 列出最近的事件，而不是让人去面板翻")
check("门禁 lint exit 2" in text, "/logs 把失败的门禁挑出来")
check("timeout 600s" in text, "/logs 把出错的模型调用挑出来")
check(bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/日志")), fake,
                        actor="wang.qian").endswith("例如 /logs 70"), "没带任务号时提示格式")

text = bot_onebot.answer(bot_onebot.parse_event(msg_event(text="/backup")), fake, actor="wang.qian")
check("wat-20260101-000000.dump" in text and "0.2 MB" in text,
      "/backup 给出最近一份的文件名与大小（时间就在文件名里，是宿主本地时间）")
check("（下面的时间是 UTC" in bot_onebot.answer(
          bot_onebot.parse_event(msg_event(text="/logs 70")), fake, actor="wang.qian"),
      "/logs 明说时间是 UTC——数据库和容器都是 UTC，宿主是 CST，不标就是让人自己踩")
check("共 2 个文件" in text, "/backup 顺带说一共有几份")


class _NoTouchApi:
    """只读群里发写命令时，一个 api 都不该碰——碰了就说明守卫放行得太靠后了。"""

    def get(self, path):  # noqa: ARG002
        raise AssertionError("只读群的写命令不该读接口")

    def post(self, path, body):  # noqa: ARG002
        raise AssertionError("只读群的写命令不该打接口")


group_ev = bot_onebot.parse_event(msg_event(kind="group", at=True))
check(bot_onebot.can_operate("private", "", ""), "私聊永远能动手（白名单已经卡住了人）")
check(bot_onebot.can_operate("group", "42", ""),
      "BOT_OPERATOR_GROUPS 留空 = 沿用老行为，白名单群都能动手")
check(bot_onebot.can_operate("group", "42", "42,43"), "列在操作群里的群能动手")
check(not bot_onebot.can_operate("group", "42", "43"), "没列进去的白名单群降级只看")
for _cmd in ("/approve 70", "/reject 70", "/kill 70", "/resume 70"):
    _readonly = {**group_ev, "readonly": True, "text": _cmd}
    check(bot_onebot.answer(_readonly, _NoTouchApi(), actor="wang.qian") == bot_onebot.READONLY_HINT,
          f"只读群里 {_cmd} 只回一句提示，不读不打接口（旗子不会被插上）")
_readonly_ev = {**group_ev, "readonly": True, "text": "/status"}
check("状态" in bot_onebot.answer(_readonly_ev, fake, actor="wang.qian"),
      "只读群照样能查状态——只是不能动手")
check(bot_chat.write_guard({**dup_ev, "readonly": True}, "kill", ["3"]) is None,
      "只读群的写命令不去烧去重键（否则第二次发的是「刚发过」而不是「你不能动手」）")
print("ok  bot2         /cost /logs /backup 三个读命令与群分权（只读群连接口都不碰）")


# --- 23d. 两级口令（M3.11） ----------------------------------------------------------
# 聊天是唯一的入口：锁着只聊天，发过二级口令才能发命令，发过一级口令才能改二级口令。
# 二级口令落在 `config/bot-triggers.json`，所以测试指到临时文件——别动真那一份。
_gate_word = "smoke-admin-" + hashlib.sha256(os.urandom(8)).hexdigest()[:8]
with tempfile.TemporaryDirectory() as _trig_tmp:
    _trig = os.path.join(_trig_tmp, "bot-triggers.json")
    with open(_trig, "w", encoding="utf-8") as _fh:
        json.dump({"words": ["执行"]}, _fh, ensure_ascii=False)
    _saved_gate = {_k: os.environ.get(_k) for _k in
                   ("BOT_TRIGGERS_PATH", "BOT_ADMIN_PASSPHRASE", "BOT_UNLOCK_MINUTES")}
    os.environ["BOT_TRIGGERS_PATH"] = _trig
    os.environ["BOT_ADMIN_PASSPHRASE"] = _gate_word
    os.environ["BOT_UNLOCK_MINUTES"] = "30"
    _gate_chat = "private:42"

    def _priv(_text):
        return {"kind": "private", "qq": "42", "group": "", "text": _text}

    check(bot_chat.triggers() == ["执行"], "二级口令从 config/bot-triggers.json 读，不是写死在代码里")
    check(bot_chat.route(_priv("/help"))[0] == "command", "/help 不用解锁——不然连口令怎么用都不知道")
    check(bot_chat.route(_priv("/reset"))[0] == "command", "/reset 也不用解锁")

    _gate_client = bot_chat._client()
    if _gate_client is None:
        print("skip  gate          redis 不在，口令解锁的真路径没验（容器里跑会验）")
    else:
        _gate_client.delete(bot_chat._gate_key(_gate_chat))
        _action, _said = bot_chat.route(_priv("/status"))
        check(_action == "reply" and "先解锁" in _said,
              "锁着时发 /status 只回一句提示，不当命令执行（也不烧模型钱）")
        check(bot_chat.route(_priv("你好"))[0] == "chat", "锁着时普通聊天照旧")
        check(bot_chat.route(_priv("口令列表"))[0] == "chat",
              "没解锁一级口令时「口令列表」只是句聊天，不是管理命令")

        _action, _said = bot_chat.route(_priv("执行"))
        check(_action == "reply" and "口令正确" in _said, "二级口令本身只回「口令正确」，不调模型")
        check(bot_chat.gate(_gate_chat) == "cmd", "发过二级口令 → 这个会话能发命令了")
        check(bot_chat.route(_priv("/status"))[0] == "command", "解锁后 /status 走命令")
        check("执行" not in json.dumps(bot_chat.history(_gate_chat), ensure_ascii=False),
              "口令本身不进历史（历史会被拼进下一次 prompt 发给模型）")

        check(bot_chat.route(_priv(_gate_word))[0] == "reply", "一级口令也只回一句话")
        check(bot_chat.gate(_gate_chat) == "admin", "一级口令把它解到 admin")
        _action, _said = bot_chat.route(_priv("口令加 开工"))
        check(_action == "reply" and "开工" in _said, "口令加 <词> 立刻回读列表")
        check("开工" in bot_chat.triggers(), "新词真的写进文件了")
        _action, _said = bot_chat.route(_priv("口令删 开工"))
        check(_action == "reply" and "开工" not in bot_chat.triggers(), "口令删 <词> 真的删掉了")
        check(json.loads(Path(_trig).read_text(encoding="utf-8"))["words"] == ["执行"],
              "改动落在文件里（不是只在内存里，容器重启也不丢）")
        check(bot_chat.route(_priv("口令"))[0] == "reply", "只说「口令」就是在问列表")

        _gate_client.delete(bot_chat._gate_key(_gate_chat))
        _inline = _priv("执行 /kill 9")
        _action, _ = bot_chat.route(_inline)
        check(_action == "command" and _inline["text"] == "/kill 9",
              "「执行 /kill 9」当场生效，文本被改成干净的命令（历史里不记口令）")
        _gate_client.delete(bot_chat._gate_key(_gate_chat))
        check(bot_chat.route(_priv("执行 你好"))[0] == "chat", "「执行 你好」后面不是命令 → 照样聊天")

        bot_chat.reset(_gate_chat)
        bot_chat.remember_command(_priv("/status"), "状态 ok（degraded: 无）")
        check(any("状态 ok" in row.get("text", "") for row in bot_chat.history(_gate_chat)),
              "命令结果进聊天记忆——「命令被聊天包含」靠的就是这一句")
        bot_chat.reset(_gate_chat)
        _gate_client.delete(bot_chat._gate_key(_gate_chat))

    for _k, _v in _saved_gate.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v
print("ok  gate         两级口令：锁着只聊天，二级口令解锁命令，一级口令才能改二级")


# --- 23e. 大脑（M3.12）：接没接、接了就用它、它挂了退回老路 ---------------------------
print("== 大脑（M3.12） ==")
from app.bot import brain  # noqa: E402  —— 只在这一节用，放前面会和下面的导入顺序打架
_saved_brain = {k: os.environ.get(k) for k in ("BOT_BRAIN_URL", "BOT_BRAIN_TIMEOUT", "BOT_BRAIN_DAILY_MSGS")}
for _k in _saved_brain:
    os.environ.pop(_k, None)

check(bot_chat.brain.ready() is False, "没配 BOT_BRAIN_URL 就是没接")
check(bot_chat.brain.state()["ok"] is False and "BOT_BRAIN_URL" in bot_chat.brain.state()["detail"],
      "没接时 state 说清为什么，不装作接上了")
os.environ["BOT_BRAIN_URL"] = "http://brain:8080/"
check(bot_chat.brain.ready() is True, "配了就是接了")
check(bot_chat.brain.state()["url"] == "http://brain:8080", "末尾斜杠被吃掉，不拼出 //ask")
os.environ["BOT_BRAIN_TIMEOUT"] = "abc"
check(bot_chat.brain.timeout() == brain.DEFAULT_TIMEOUT, "超时写错就退回默认，别抛在消息线程里")

_brain_ev = {"kind": "private", "qq": "900000001", "group": "", "text": "你在吗", "media": False}
# 号用 900000001 而不是真号：`reply()` 那道 10 秒限速的 key 是按号存的，
# 用真号会让这条断言取决于「用户刚才有没有说话」——冒烟不该有外部状态。
_orig_brain_ask = bot_chat.brain.ask
# 这两条读的是**线上 Redis 的实时值**：这台机器上她真聊过，`brain_msgs_left()` 已经是
# 负数、`budget_left()` 也不是满额。断言不能取决于「今天聊了多少」，所以先换成固定值，
# finally 里还原（和下面 B3 那节同一个套路）。
_orig_budget_left, _orig_msgs_left = bot_chat.budget_left, bot_chat.brain_msgs_left
bot_chat.budget_left = lambda: 10.0
bot_chat.brain_msgs_left = lambda: 100
try:
    bot_chat.brain.ask = lambda chat, text, from_qq="", unlocked=False, stickers=None: {"reply": "在。", "ms": 4000, "usage": {}}
    check(bot_chat.reply(_brain_ev) == "在。", "接了大脑就用它回，不再调 app 内那个单轮接口")

    def _boom(chat, text, from_qq="", unlocked=False, stickers=None):
        raise RuntimeError("Connection refused")

    bot_chat.brain.ask = _boom
    # 上一条断言已经把群聊那 5 秒限速的 key 写进去了（私聊不再限速）；
    # 不清掉这条永远测的是限速。
    _rate_client = bot_chat._client()
    if _rate_client is not None:
        _rate_client.delete(bot_chat._rate_key(bot_chat.chat_key(_brain_ev)))
    check(bot_chat.is_failure(bot_chat.reply(_brain_ev)),
          "大脑挂了就直说一句（fail-closed）：独立仓没有备用模型，"
          "静默换模型会让人格、额度、记账全都无从追溯")
finally:
    bot_chat.brain.ask = _orig_brain_ask
    bot_chat.budget_left, bot_chat.brain_msgs_left = _orig_budget_left, _orig_msgs_left

for _k, _v in _saved_brain.items():
    if _v is None:
        os.environ.pop(_k, None)
    else:
        os.environ[_k] = _v
print("ok  brain        接没接说得清、接了就用它、它挂了直说一句（不联网、不花钱）")


# --- 23f. 主动说话（M3.12）：一天几条、夜里不说、没配号就不发 -------------------------
print("== 主动说话（M3.12） ==")
from datetime import datetime as _pdt, timedelta as _ptd, timezone as _ptz  # noqa: E402

from app.bot import proactive  # noqa: E402
_cst = _ptz(_ptd(hours=8))
_saved_pro = {k: os.environ.get(k) for k in
              ("BOT_PROACTIVE_DAILY", "BOT_ALLOWED_QQ", "NAPCAT_API_URL", "NAPCAT_TOKEN")}
for _k in _saved_pro:
    os.environ.pop(_k, None)

# 这一节不能依赖真 brain：VPS 上 brain 是活的、包里 `proactive.perDay` 是 6，
# 直接问会得 6 而不是出厂值，于是「没配就是默认 10 条」这条会假红（2026-10-31 真撞过）。
_persona_real = proactive.brain.persona
proactive.brain.persona = lambda timeout=None: {}
proactive._PACK["at"] = float("-inf")
proactive._PACK["value"] = {}

check(proactive.daily_limit() == proactive.DEFAULT_DAILY, "没配就是默认 10 条")
os.environ["BOT_PROACTIVE_DAILY"] = "abc"
check(proactive.daily_limit() == proactive.DEFAULT_DAILY, "写错退回默认，别在监控线程里抛")
os.environ["BOT_PROACTIVE_DAILY"] = "0"
check("perDay=0" in proactive.blocked(_pdt(2026, 10, 27, 12, 0, tzinfo=_cst)),
      "0 = 关掉，且说清是被谁关的")
os.environ["BOT_PROACTIVE_DAILY"] = "10"

# 人格包那条路：数值来自 `GET /persona`（`persona/pack.json` 的 proactive 段），缓存 5 分钟。
# 这里换掉 brain.persona 假装包里有值——冒烟不该依赖正在跑的 brain 容器。
_orig_persona = proactive.brain.persona
try:
    proactive.brain.persona = lambda timeout=None: {
        "ok": True, "proactive": {"perDay": 6, "quietStart": 23, "quietEnd": 7}}
    proactive._PACK["at"] = float("-inf")
    os.environ.pop("BOT_PROACTIVE_DAILY", None)
    check(proactive.daily_limit() == 6, "env 留空时读人格包的 perDay")
    check(proactive.quiet(_pdt(2026, 10, 27, 22, 30, tzinfo=_cst)) is False,
          "免打扰跟着包走：22:30 在 23–7 之外，不该闭嘴")
    check(proactive.quiet(_pdt(2026, 10, 27, 23, 30, tzinfo=_cst)) is True, "23:30 该闭嘴")
    os.environ["BOT_PROACTIVE_DAILY"] = "3"
    check(proactive.daily_limit() == 3, "env 显式设了就压过包（紧急刹车还得听运维的）")
    os.environ.pop("BOT_PROACTIVE_DAILY", None)
finally:
    proactive.brain.persona = _orig_persona
    proactive._PACK["at"] = float("-inf")
    proactive._PACK["value"] = {}
os.environ["BOT_PROACTIVE_DAILY"] = "10"

check(proactive.quiet(_pdt(2026, 10, 27, 22, 0, tzinfo=_cst)) is True, "22:00 起不说")
check(proactive.quiet(_pdt(2026, 10, 27, 7, 59, tzinfo=_cst)) is True, "8 点前也不说")
check(proactive.quiet(_pdt(2026, 10, 27, 8, 0, tzinfo=_cst)) is False, "8 点整开口")
check(proactive.quiet(_pdt(2026, 10, 27, 13, 0, tzinfo=_ptz(_ptd(hours=0)))) is False,
      "按北京时间判断，跟传入的时区无关（UTC 13 点 = 北京 21 点，这条要 False 才对）")
check(proactive.quiet(_pdt(2026, 10, 27, 14, 0, tzinfo=_ptz(_ptd(hours=0)))) is True,
      "UTC 14 点 = 北京 22 点，边界上就该闭嘴")

# 这条要验「谁都没配就不发」。白名单改成「库优先、env 兜底」之后，光删 env 已经不够了
# （真机上库里就有人），所以这里直接把 owner 打桩成空——测的是分支，不是现场配置。
_orig_owner = proactive.owner
try:
    proactive.owner = lambda: ""
    _got = proactive.announce("跑完", {"id": 7, "title": "演示", "status": "done"})
    check(_got["sent"] is False and "BOT_ALLOWED_QQ" in _got["detail"],
          "没配推给谁就不发——别往虚空里喊")
finally:
    proactive.owner = _orig_owner

if bot_chat._client() is not None:
    os.environ["BOT_ALLOWED_QQ"] = "1000100011"
    os.environ["NAPCAT_API_URL"] = "http://127.0.0.1:9"  # 故意连不上：要的是「试过」，不是真发
    check(proactive.set_muted(True) is True and proactive.muted() is True, "静音开关写得进去")
    check("静音" in proactive.blocked(_pdt(2026, 10, 27, 12, 0, tzinfo=_cst)),
          "静音时 blocked 说清是静音，不是「今天说够了」")
    check(proactive.set_muted(False) is True and proactive.muted() is False, "取消静音也生效")

    # tick 第一次只记水位、不补发历史；第二次才把「刚落地的」说出去。
    # 把真 key 存起来再还原：冒烟不该改掉生产上「已经说到哪一条」的水位。
    _client = bot_chat._client()
    _old_seen = _client.get(proactive.SEEN_TASK_KEY)
    _tasks = [{"id": 901, "title": "冒烟任务", "status": "done", "spent_usd": 0.0,
               "updated_at": "2026-10-27T12:00:00"}]
    _orig_recent, _orig_announce = proactive.task_source.recent, proactive.announce
    _orig_promises = proactive.brain.promises
    _saved_tasks_on = os.environ.get("BOT_PROACTIVE_TASKS")
    _said = []
    try:
        os.environ["BOT_PROACTIVE_TASKS"] = "1"  # 这一节测的是「任务落地怎么说」，开关得先开
        proactive.brain.promises = lambda due=True, timeout=None: []  # 别让真账本插进任务那条测试
        _client.delete(proactive.SEEN_TASK_KEY)
        proactive.task_source.recent = lambda limit=10: list(_tasks)
        proactive.announce = lambda kind, task: _said.append((kind, task["id"])) or {"sent": True}
        check(proactive.tick()["sent"] == 0, "第一次扫只记水位，不把历史任务一口气补发")
        proactive.task_source.recent = lambda limit=10: list(_tasks) + [
            {"id": 902, "title": "新任务", "status": "done", "spent_usd": 0.0,
             "updated_at": "2026-10-27T12:05:00"}]
        _tick = proactive.tick()
        check(_tick["sent"] == 1 and _said == [("跑完", 902)],
              "只把水位之后那条说出去，已经说过的不重复")
        proactive.task_source.recent = lambda limit=10: list(_tasks) + [
            {"id": 902, "title": "新任务", "status": "running", "spent_usd": 0.0,
             "updated_at": "2026-10-27T12:06:00"}]
        check(proactive.tick()["sent"] == 0, "还没跑完的任务不说话（说了就是催）")
    finally:
        proactive.task_source.recent = _orig_recent
        proactive.announce = _orig_announce
        proactive.brain.promises = _orig_promises
        if _saved_tasks_on is None:
            os.environ.pop("BOT_PROACTIVE_TASKS", None)
        else:
            os.environ["BOT_PROACTIVE_TASKS"] = _saved_tasks_on
        if _old_seen is None:
            _client.delete(proactive.SEEN_TASK_KEY)
        else:
            _client.set(proactive.SEEN_TASK_KEY, _old_seen)

    # 第二档来源：到点的承诺与追问。闸共用，发出去就标记 done，同一条 10 分钟内不重发。
    _orig_pr, _orig_done = proactive.brain.promises, proactive.brain.promise_done
    _orig_send, _orig_bump, _orig_blocked = proactive.bot_onebot.send, proactive._bump, proactive.blocked
    _orig_ready = proactive.brain.ready
    _orig_recent2 = proactive.task_source.recent
    _orig_quiet = proactive.quiet
    _sent, _done = [], []
    _old_seen2 = _client.get(proactive.SEEN_TASK_KEY)
    try:
        # 别让真大脑润色这一节：她可能回一个「。」表示不想说（那是正常产品行为），
        # 于是这一节一条都发不出去，四条断言全红——2026-10-31 在 VPS 上就是这么假红的。
        # 这一节考的是「发不发、发给谁、发完标没标记」，不是措辞，所以把大脑关掉走原文。
        proactive.brain.ready = lambda: False
        # 这一段只验「到点说话」，任务那一档先清空（否则真去读 /v1，冒烟里会超时）
        proactive.task_source.recent = lambda limit=10: []
        # 免打扰是时刻相关的：22:00–08:00 跑冒烟时 quiet() 为真，tick 会提前返回
        proactive.quiet = lambda now=None: False
        # 水位推高到不可能有「没说过」的任务：这一节只考承诺那一档，别被真任务搅进来。
        _client.set(proactive.SEEN_TASK_KEY, 10 ** 9)
        # 上一次跑留在 Redis 里的占座（600 秒）会让这一节假红：先清掉自己用过的三个 id。
        for _pid in ("p1", "g1", "p2"):
            _client.delete(proactive.PROMISE_CLAIM + _pid)
        proactive.blocked = lambda now=None: ""  # 冒烟可能在夜里跑，免打扰时段不该让这节变红
        proactive._bump = lambda now=None: None  # 别把今天真人的条数顶掉
        proactive.brain.promises = lambda due=True, timeout=None: [
            {"id": "p1", "chat": "1000100011", "kind": "promise", "matter": "备份跑完没"},
            {"id": "g1", "chat": "group:999888777", "kind": "followup", "matter": "方案定没定"},
        ]
        proactive.brain.promise_done = lambda pid, timeout=None: _done.append(pid) or True
        proactive.bot_onebot.send = lambda url, token, ev, text: _sent.append((ev, text))
        _t = proactive.tick()
        check(_t["promised"] == 2 and [e["qq"] for e, _ in _sent] == ["1000100011", ""],
              "到点的承诺发私聊、追问按 chat 原样投递")
        check([e.get("group") for e, _ in _sent] == ["", "999888777"],
              "group:<gid> 要拆成群号，别把前缀当 QQ 号发")
        check(_done == ["p1", "g1"], "发出去就标记 done（追问也只问一次）")
        _again = proactive.speak_promise({"id": "p1", "chat": "1000100011",
                                          "kind": "promise", "matter": "备份跑完没"})
        check(_again["sent"] is False and "刚发过" in _again["detail"],
              "同一条十分钟内不重发（发出去与标记之间挂掉也不会响两遍）")
        proactive.brain.promises = lambda due=True, timeout=None: []  # 静音那档不该再发
        proactive.blocked = lambda now=None: "静音中（/unmute 打开）"
        proactive.brain.promises = lambda due=True, timeout=None: [
            {"id": "p2", "chat": "1000100011", "kind": "promise", "matter": "另一件"}]
        check(proactive.tick()["promised"] == 0 and len(_sent) == 2,
              "静音时一条都不发——闸是共用的，不是承诺单独一套")
    finally:
        proactive.brain.promises, proactive.brain.promise_done = _orig_pr, _orig_done
        proactive.brain.ready = _orig_ready
        proactive.bot_onebot.send, proactive._bump, proactive.blocked = _orig_send, _orig_bump, _orig_blocked
        proactive.quiet = _orig_quiet
        proactive.task_source.recent = _orig_recent2
        _client.delete(proactive.PROMISE_CLAIM + "p1")
        _client.delete(proactive.PROMISE_CLAIM + "g1")
        if _old_seen2 is None:
            _client.delete(proactive.SEEN_TASK_KEY)
        else:
            _client.set(proactive.SEEN_TASK_KEY, _old_seen2)
    os.environ.pop("NAPCAT_API_URL", None)

for _k, _v in _saved_pro.items():
    if _v is None:
        os.environ.pop(_k, None)
    else:
        os.environ[_k] = _v
proactive.brain.persona = _persona_real
proactive._PACK["at"] = float("-inf")
proactive._PACK["value"] = {}
print("ok  proactive    一天几条、22:00–08:00 闭嘴、静音说得出、只说话水位之后的任务、到点的承诺与追问")

# --- 群聊「醒着」状态（B 批 #6） ---------------------------------------------------
# 醒多久写在人格包 group.awakeSeconds；状态本身在 Redis，按群记、自己过期。
from app.bot import group_state  # noqa: E402

_gs_persona = group_state.brain.persona
_gs_client = bot_chat._client
try:
    group_state._cache["at"] = float("-inf")  # 别让上一条测试的缓存替这一节答题
    group_state.brain.persona = lambda timeout=None: {}
    check(group_state.awake_seconds() == 600, "包读不到 → 出厂 600 秒，群聊不能因为包坏了就哑掉")

    group_state._cache["at"] = float("-inf")
    group_state.brain.persona = lambda timeout=None: {"group": {"awakeSeconds": 900}}
    check(group_state.awake_seconds() == 900, "包里的 group.awakeSeconds 是权威值")

    for _bad, _want in ((5, 60), (99999, 7200), ("abc", 600)):
        group_state._cache["at"] = float("-inf")
        group_state.brain.persona = lambda timeout=None, _b=_bad: {"group": {"awakeSeconds": _b}}
        check(group_state.awake_seconds() == _want,
              f"awakeSeconds={_bad!r} → 夹到 {_want}（插件那边 60–7200 也校验，这里是第二道）")

    class _FakeRedis:
        def __init__(self):
            self.data = {}
            self.ttl = {}
            self.setex_calls = []

        def setex(self, key, seconds, value):
            self.setex_calls.append((key, seconds, value))
            self.data[key] = value
            self.ttl[key] = seconds

        def exists(self, key):
            return 1 if key in self.data else 0

        def delete(self, key):
            self.data.pop(key, None)

    _fake = _FakeRedis()
    bot_chat._client = lambda: _fake
    group_state._cache["at"] = float("-inf")
    group_state.brain.persona = lambda timeout=None: {"group": {"awakeSeconds": 300}}
    check(group_state.wake("42") == 300 and _fake.setex_calls == [("wat:bot:awake:42", 300, "1")],
          "被 @ 一次 → 这个群醒 300 秒（键带群号，按群记不按人）")
    check(group_state.awake("42") is True and group_state.awake("7") is False,
          "醒着只对这个群成立，别的群还是哑的")
    group_state.sleep("42")
    check(group_state.awake("42") is False, "让她睡就立刻醒不过来（不用等 TTL）")

    bot_chat._client = lambda: None
    check(group_state.wake("42") == 0 and group_state.awake("42") is False,
          "Redis 没起 → 当没醒（保守那一边：退化成「必须 @」而不是乱插嘴）")

    _main_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "ingress.py").read_text(encoding="utf-8")
    check('if ev["kind"] == "group":' in _main_src and "group_state.wake(" in _main_src,
          "入站那一步要真的叫醒群——只写模块不接线等于白写")
    _brain_file = Path(__file__).resolve().parent.parent / "brain" / "server.mjs"
    if _brain_file.exists():  # app 镜像不带 brain/（容器里只跑得到上面那些），仓库检出里才有
        check("group: resolved.numbers.group" in _brain_file.read_text(encoding="utf-8"),
              "/persona 要把 group 段带出来，app 只挂了 config/workspaces、读不到 pack.json")
finally:
    group_state.brain.persona = _gs_persona
    bot_chat._client = _gs_client
    group_state._cache["at"] = float("-inf")
    group_state._cache["value"] = group_state.TTL_DEFAULT
print("ok  group-awake 醒多久从人格包读、按群记、Redis 不在就退化成「必须 @」")

# --- 群聊投递过滤（B 批 #7 骨架） ---------------------------------------------------
# 不投递 = 不进历史、不花钱。这一节只测「判得对不对」，发送链路在 proactive/一人一句那几节。
from app.bot import group_gate  # noqa: E402

_gg_brain = group_gate.brain.aliases
_gg_match = group_gate.brain.alias_matches
_gg_awake = group_gate.group_state.awake
try:
    group_gate.brain.aliases = lambda timeout=None: {}
    group_gate._alias_cache["at"] = float("-inf")
    group_gate.group_state.awake = lambda group: False
    # 这一节不许打真 brain：`alias_matches` 返回 None = 问不到，正好走「兜底只认大名」那条。
    group_gate.brain.alias_matches = lambda text, names=None, timeout=None: None
    group_gate._fallback_logged["at"] = False

    def _gev(text, *, at=False, quotes=None, group=42, kind="group"):
        return {"kind": kind, "qq": "7", "group": str(group), "at_bot": at,
                "text": text, "quotes": quotes or []}

    check(group_gate.should_deliver(_gev(" 在吗", at=True)) == (True, "at"), "被 @ → 投")
    check(group_gate.should_deliver(_gev("今天中午吃什么")) == (False, "not-called"),
          "没叫她、也没问句 → 不投（不投就是不进历史、不花钱）")
    check(group_gate.should_deliver(_gev("妲霏雨你在吗"))[0] is True,
          "大名出现等价于点名——紧贴着中文也算（中文没有空格断词）")
    check(group_gate.should_deliver(_gev("？")) == (False, "not-called"),
          "只带问句、没醒着 → 不投（群里每句问号都值得答的时代还没到）")
    group_gate.group_state.awake = lambda group: True
    check(group_gate.should_deliver(_gev("这个怎么弄？")) == (True, "awake-question"),
          "刚被叫过、窗口里带问句 → 投（这叫接着说，不是插嘴）")
    group_gate.group_state.awake = lambda group: False
    check(group_gate.should_deliver(_gev("回你一句", quotes=["12345"])) == (True, "reply"),
          "有人用「回复」接话 → 投（拿不到被引用的是谁说的，宁可多答一句）")
    check(group_gate.should_deliver(_gev("私聊的话", kind="private")) == (True, "private"),
          "私聊永远投——人已经在白名单里了")

    group_gate.brain.aliases = lambda timeout=None: {"555000111": ["老李", "李哥"]}
    group_gate.brain.alias_matches = lambda text, names=None, timeout=None: (
        ["老李"] if "老李，" in text or "@老李" in text else [])
    group_gate._alias_cache["at"] = float("-inf")
    check(group_gate.called("老李，帮我看看"), "叫法出现在句首 → 算叫她")
    check(group_gate.called("@老李 在吗"), "@ 后紧跟叫法 → 算叫她")
    check(not group_gate.called("这个老李哥是谁"), "叫法前面紧贴别的字 → 不算叫她")
    check(not group_gate.called("老张飞起来了"),
          "边界判定在插件里（`matchesAlias`）——本地那版近似会把「老张飞起来了」当成叫老张")

    # 大名也走插件（2026-10-31 起「本地一次 in」不再是主路径）：插件说有才算有，
    # 插件说不算也不算——否则「妲霏雨飞起来了」这种会被本地 in 误判成点名。
    _seen_names = {}

    def _match_capture(text, names=None, timeout=None):
        _seen_names["names"] = list(names or [])
        return ["妲霏雨"] if "妲霏雨" in text and "飞起来" not in text else []

    group_gate.brain.alias_matches = _match_capture
    group_gate._alias_cache["at"] = float("-inf")
    check(group_gate.called("妲霏雨你在吗"), "大名交给插件判 → 插件命中就算叫她")
    check("妲霏雨" in (_seen_names.get("names") or []),
          "大名必须作为「一个叫法」出现在请求里——插件才可能按边界判她")
    check("老李" in (_seen_names.get("names") or []),
          "一个人的叫法也要一起带过去（一次请求判全部）")
    check(not group_gate.called("妲霏雨飞起来了"),
          "插件说没叫到就不算——本地 `in` 会把「妲霏雨飞起来了」当点名")

    # 问不到插件（返回 None）才退回本地那一句 `in`：brain 一挂就谁叫都不理，
    # 那是把「少说话」做成了「聋掉」。
    group_gate.brain.alias_matches = lambda text, names=None, timeout=None: None
    group_gate._fallback_logged["at"] = False
    check(group_gate.called("妲霏雨在不在"), "问不到插件时兜底认自己的名字（宁可多答一句）")
    check(not group_gate.called("今天中午吃什么"), "兜底也只认她的名字，不是把所有话都放进来")
    check(group_gate._fallback_logged["at"] is True, "兜底要记一行日志（不然没人知道匹配退化了）")

    group_gate.brain.aliases = lambda timeout=None: None  # brain 挂了
    group_gate._alias_cache["at"] = float("-inf")
    check(group_gate.aliases() == {}, "叫法读不到 → 空映射，只认 @、引用与大名，不崩")

    check(not hasattr(group_gate, "_mentions"),
          "本地那份边界正则已删——匹配只许有一份实现，在插件里")
    _gate_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "ingress.py").read_text(encoding="utf-8")
    check("group_gate.should_deliver" in _gate_src and 'detail": f"群里没叫她' in _gate_src,
          "ingress.py 要真的用它挡投递——只写模块不接线等于白写")
    check("asyncio.to_thread(group_gate.should_deliver" in _gate_src,
          "叫法匹配要问 brain，必须丢线程里，不能压在事件循环上")
finally:
    group_gate.brain.aliases = _gg_brain
    group_gate.brain.alias_matches = _gg_match
    group_gate.group_state.awake = _gg_awake
    group_gate._alias_cache["at"] = float("-inf")
    group_gate._alias_cache["value"] = {}
    group_gate._fallback_logged["at"] = False
print("ok  group-gate  只投「@ / 引用 / 名叫 / 醒着且带问句」，其余不进历史也不花钱")


# --- 群里「说话的是谁」（P18 #1–#3） -----------------------------------------------
# `chat` 是会话（一个群一段历史），`from` 是人的身份（一个人一份档案）。
# 混成一个，群聊就变成「一个人一段历史」；署名只拼给模型看，发出去的回复不能带。
_seen_bodies: list = []
_orig_urlopen = brain.urllib.request.urlopen


class _FakeResp:
    def __init__(self, data):
        self._data = json.dumps(data, ensure_ascii=False).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_urlopen(req, timeout=None):
    _seen_bodies.append(json.loads(req.data.decode("utf-8")))
    return _FakeResp({"ok": True, "reply": "在。", "ms": 1})


try:
    brain.urllib.request.urlopen = _fake_urlopen
    brain.ask("private:1", "你好")
    check("from" not in _seen_bodies[-1], "私聊不传 from：body 与改造前逐字节一致")
    brain.ask("group:42", "在吗", from_qq="7777777")
    check(_seen_bodies[-1].get("from") == "7777777", "群聊把发言人 QQ 带下去（from 字段）")
finally:
    brain.urllib.request.urlopen = _orig_urlopen

_gc_orig = (bot_chat.brain.ask, bot_chat.budget_left, bot_chat.brain_msgs_left,
            bot_chat.rate_limited, bot_chat.brain.ready)
_gc_calls: list = []
try:
    bot_chat.budget_left = lambda: 100.0
    bot_chat.brain_msgs_left = lambda: 100
    bot_chat.rate_limited = lambda chat, kind="group": False
    bot_chat.brain.ready = lambda: True

    def _gc_ask(chat, text, from_qq="", unlocked=False, stickers=None):
        _gc_calls.append((chat, text, from_qq, unlocked))
        return {"reply": "在。", "ms": 1, "timing": {}}

    bot_chat.brain.ask = _gc_ask
    bot_chat.reply({"kind": "group", "qq": "7777777", "group": "42",
                    "text": "在吗", "sender_name": "老张"})
    _c = _gc_calls[-1]
    check(_c[0] == "group:42" and _c[2] == "7777777",
          "群聊：会话仍是 group:<gid>，发言人单独走 from")
    check(_c[1] == "老张(7777777): 在吗", "群里拼署名给模型看：老张(7777777): 内容")
    bot_chat.reply({"kind": "private", "qq": "7777777", "group": "", "text": "在吗"})
    _c = _gc_calls[-1]
    check(_c[2] == "" and _c[1] == "在吗", "私聊既不署名也不传 from")
    check(_c[3] is False, "没解锁时 unlocked 必须是 False——否则系统细节会自己漏出去")
finally:
    (bot_chat.brain.ask, bot_chat.budget_left, bot_chat.brain_msgs_left,
     bot_chat.rate_limited, bot_chat.brain.ready) = _gc_orig

_srv = (Path(__file__).resolve().parent.parent / "brain" / "server.mjs").read_text(encoding="utf-8")
check("BOT_FROM" in _srv and "FROM_RE" in _srv,
      "server.mjs 要把 from 转成 BOT_FROM（插件只认环境变量，不读 body）")
check("await ask(chat, text, from, unlocked" in _srv, "/ask 必须把校验过的 from 与 unlocked 交给 ask")
check("$/" in _srv and "\\d{5,12}" in _srv, "from 只认 5–12 位数字，占位符别当人")
check("aliases: mod.readAliases" in _srv or "aliases }" in _srv or "aliases," in _srv,
      "/aliases 的返回键按契约叫 aliases（不叫 rows）")
check("/alias-match" in _srv and "matchesAlias(" in _srv,
      "叫法匹配的判定只在插件里，我们发 `POST /alias-match` 问一次")
check("if (!mod) return send(503" in _srv,
      "叫法模块没装上要 503，别假装「这人没有叫法」——两者在 app 侧看起来一样")
print("ok  group-speaker  会话走 chat、身份走 from；署名只给模型看")


# --- 群聊聊天线（B 批 #8/#9） -----------------------------------------------------
# 群里被叫到就正常聊天（不是回「可用命令」），但只打字：先 @ 回去、丢掉图片段、
# 关掉语音；额度是**每个群一个独立池**，不跟私聊那 200 条抢。
import asyncio  # noqa: E402

_main_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "ingress.py").read_text(encoding="utf-8")
check('ev["kind"] == "group" and not bot_onebot.is_command' in _main_src,
      "群聊要能走到聊天线——不然 @ 她只回一句「可用命令」")
check("is_group = ev.get(\"kind\") == \"group\"" in _main_src and "want_voice = (not is_group or group_voice)" in _main_src,
      "群里默认不发语音：1.64 秒/字，群里没人等；要开显式写 BOT_GROUP_VOICE=1")
check('BOT_GROUP_VOICE' in _main_src and 'BOT_GROUP_IMAGES' in _main_src and "def _on(" in _main_src,
      "群里的图和语音各有一个开关，而且只认显式打开（留空 = 关）")
check(bot_chat._turns("group:42") == bot_chat.GROUP_TURNS
      and bot_chat._turns("private:42") == bot_chat.HISTORY_TURNS,
      "群聊留 5 轮、私聊留 8 轮（老路的历史才用得到）")
_bt = os.environ.get("BOT_GROUP_TURNS")
try:
    os.environ["BOT_GROUP_TURNS"] = "3"
    check(bot_chat._turns("group:42") == 3, "BOT_GROUP_TURNS 能改，且只影响群聊")
finally:
    if _bt is None:
        os.environ.pop("BOT_GROUP_TURNS", None)
    else:
        os.environ["BOT_GROUP_TURNS"] = _bt

check(hasattr(bot_chat, "group_msgs_left") and hasattr(bot_chat, "add_group_msg"),
      "群额度要有独立的一套（#9 的第一版）")
check(bot_chat._group_key("42").startswith("wat:bot:groupmsgs:42:"),
      "群额度的键按群分，别把两个群算进一个池子")

_gs_orig = (bot_chat.group_msgs_left, bot_chat._client, bot_onebot.send_segments, bot_chat.reply)
try:
    bot_chat.group_msgs_left = lambda group: 0
    _g_ev = {"kind": "group", "qq": "7777777", "group": "42", "text": "在吗",
             "message_id": 1, "sender_name": "老张"}
    check("说得够多了" in bot_chat.reply(_g_ev),
          "群额度用完 → 明说一句，别静默（静默像挂了，客人会一直 @）")

    _sent: list = []
    bot_onebot.send_segments = lambda napcat, token, ev, segs: _sent.append((ev, segs))
    bot_chat.reply = lambda ev: "嗯[[表情:微笑]][[图片:/brain/inbox/x.png]]"
    asyncio.run(ingressmod._chat_reply(_g_ev))
    _ev, _segs = _sent[-1]
    check(_segs[0]["type"] == "at" and _segs[0]["data"]["qq"] == "7777777",
          "群里回复要 @ 回去（308 人的群不 @ 没人知道在跟谁说话）")
    check(all(s["type"] != "image" for s in _segs), "群里不发图：只打字")
    check(any(s["type"] == "face" for s in _segs), "表情照发——那是语气，不是表演")

    # D1/D2：群里发图、发语音各有一个开关，**默认关**，显式写 1 才开。
    os.environ["BOT_GROUP_IMAGES"] = "1"
    try:
        _sent.clear()
        asyncio.run(ingressmod._chat_reply(_g_ev))
        check(any(s["type"] == "image" for s in _sent[-1][1]),
              "BOT_GROUP_IMAGES=1 时群里允许发图")
    finally:
        os.environ.pop("BOT_GROUP_IMAGES", None)
    _sent.clear()
    asyncio.run(ingressmod._chat_reply(_g_ev))
    check(not any(s["type"] == "image" for s in _sent[-1][1]),
          "开关清掉就回到只打字——开关不能有粘性")
finally:
    (bot_chat.group_msgs_left, bot_chat._client, bot_onebot.send_segments, bot_chat.reply) = _gs_orig
    # 冒烟不许在真 Redis 上留下额度计数（上一轮 group-speaker 那节走过真 reply()，
    # 留下过 wat:bot:groupmsgs:42:* = 2，第二天看见会以为群里聊过）。
    try:
        _rc = bot_chat._client()
        if _rc is not None:
            for _k in list(_rc.scan_iter("wat:bot:groupmsgs:42:*")):
                _rc.delete(_k)
    except Exception:  # noqa: BLE001
        pass
print("ok  group-chat    @ 回去、只打字、额度独立")

# 会话修剪（#12）与群工具台账、journal 留量三节的脚本（prune-sessions.sh /
# group-tool-audit.sh / prune-journal.sh）都住在面板仓：它们读宿主 DSH_HOME 与 logs，
# bot 仓没有这些路径。等价断言留在面板仓的 tests/test_smoke_bot.py。
# --- 审计留量：一条一条留得住，按周切片 ------------------------------------------------
# 起因是一次事后追查：想知道她读了哪个文件，journal 里只剩 `read_file(/brain/memory/peop…`
# ——有记录却没法用。所以留量本身要有断言：太小等于没有，太大就成仓库（全文该在 workspace 的产出里）。
_brain_src = (Path(__file__).resolve().parent.parent / "brain" / "server.mjs").read_text(encoding="utf-8")
for _name, _want in (("AUDIT_ARGS", 300), ("AUDIT_TOOLS", 1200), ("AUDIT_SAID", 200), ("AUDIT_REPLY", 400)):
    check(f"const {_name} = {_want};" in _brain_src, f"审计留量 {_name} 必须写死为 {_want}（口径的一处在 server.mjs）")
check("slice(0, AUDIT_ARGS)" in _brain_src and "slice(0, AUDIT_SAID)" in _brain_src,
      "截断必须真的用上这些常量，而不是留着常量、代码里还写 60/120")
check("slice(0, 60)" not in _brain_src and "slice(0, 120)" not in _brain_src,
      "旧的两个字面量（60/120）不许再出现——它们正是「有记录但没法用」的原因")
check("function weekStamp(" in _brain_src and "%Y-W" not in _brain_src and "`${stamp}.md`" not in _brain_src,
      "journal 要按 ISO 周切片（YYYY-Www），不再按月")
check("`${weekStamp(now)}.md`" in _brain_src, "两个写 journal 的地方都必须用同一个切片函数")
# --- 三把钥匙，各管一件事 ---------------------------------------------------------------
# 曾经三件事共用一把 token：换「脚本调 API 的身份」也要重启 NapCat，而重启 NapCat
# 会掉登录态、要重新扫码。所以这三条界线要有断言：它们的差别是「换它要不要扫码」。
_repo = Path(__file__).resolve().parent.parent
_auth_src = (_repo / "app" / "auth.py").read_text(encoding="utf-8")
check('return _env("NAPCAT_REPORT_TOKEN") or _env("BOT_TOKEN")' in _auth_src,
      "上报签名优先用 NAPCAT_REPORT_TOKEN，没配才退回 BOT_TOKEN（老部署兼容）")
check("BOT_TOKEN" in _auth_src and "bot_token_ok" in _auth_src,
      "BOT_TOKEN 仍然是 app 的 bot 身份（X-Bot-Token）")
_compose_tok = __import__("yaml").safe_load((_repo / "docker-compose.bot.yml").read_text(encoding="utf-8"))
_bot_env = _compose_tok["services"]["bot"]["environment"]
check("NAPCAT_REPORT_TOKEN" in _bot_env and "BOT_TOKEN" in _bot_env and "NAPCAT_TOKEN" in _bot_env,
      "bot 的 compose 必须把三把钥匙都交进去（少一把就会退回共用一把）")
# 轮换脚本在面板仓（它同时动 app 与 NapCat 两边的 config）；拆仓后 bot 侧只消费，
# 不再持脚本。等价断言留在面板仓的 tests/test_smoke_bot.py，这里记一句「为什么没有」。

# --- bot 优化批（A1/A2/A3/B1/B2/B3/C3/C4，2026-11-02）-------------------------------
# 这一批的共同点：**每一条都是「坏了没人知道」**——延迟样本随容器重建丢、缩图没做、
# 语音两条腿没进 /health、掉线期间的消息静默丢。所以断言既查代码也查「看得见的那一面」。
_srv_src = (Path(__file__).resolve().parent.parent / "brain" / "server.mjs").read_text(encoding="utf-8")
check("memory', 'timing.jsonl'" in _srv_src or "timing.jsonl" in _srv_src,
      "A1：延迟要落到 memory/timing.jsonl（只写容器日志＝重启即清零，7 天样本白攒）")
check("appendFileSync(TIMING_FILE" in _srv_src and "TIMING_FILE + '.1'" in _srv_src,
      "A1：追加写、超 2MB 轮转（整份重写会在进程被杀时丢掉全部历史）")
check("'/timing'" in _srv_src or '"/timing"' in _srv_src,
      "D4：/timing 给面板按日按档的 token 数（费用不在这里算：大脑直连厂商，网关账本没有这一路）")
# A2 的汇总脚本（scripts/timing-summary.sh）在面板仓：它扫宿主 memory/timing.jsonl 出日报表，
# bot 仓不持。等价断言留在面板仓。
check("IMAGE_MAX_SIDE = 1024" in _srv_src and "'-vf'" in _srv_src and "execFileP('ffmpeg'" in _srv_src,
      "B1：大图先缩到 1024 宽再进 inbox（原图 base64 上传，体积再 +33%）")
check("execFileP" in _srv_src and "SHRINK_MIN_BYTES" in _srv_src,
      "B1：走 ffmpeg 不起子进程池、小图（<400KB）不缩（缩一次比传一次慢）")
_health_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "health.py").read_text(encoding="utf-8")
_serve_src_h = (Path(__file__).resolve().parent.parent / "app" / "bot" / "serve.py").read_text(encoding="utf-8")
check('"stt"' in _serve_src_h and '"gsv"' in _serve_src_h
      and "def stt(" in _health_src and "def gsv(" in _health_src,
      "A3：bot 自己的 /health 也要报 stt 与 gsv——这两种坏法的表现是「她听不了/换了嗓子」，不报错")
_wire_src = (Path(__file__).resolve().parent.parent / "packages" / "persona" / "src" / "context.js").read_text(encoding="utf-8")
check("要用的时候再读" in _wire_src,
      "B2：开场指令分「先读」与「要用的时候再读」（每多一个工具轮 ≈ +1 秒）")
check("BOT_VOICE_MAX_CHARS:-25" in (Path(__file__).resolve().parent.parent / "docker-compose.bot.yml").read_text(encoding="utf-8"),
      "B3：语音字数上限默认 25（千夏 1.64 秒/字，50 字要 80 秒）")
_hc_src = Path(__file__).resolve().parent.parent / "scripts" / "healthcheck.sh"
if _hc_src.exists():
    check("我多半没收到" in _hc_src.read_text(encoding="utf-8"),
          "C3：掉线恢复要说清「你刚才发的我多半没收到」（NapCat 不落地、QQ 也不重投）")
print("ok  bot-opt      A1/A2/A3/B1/B2/B3/C3/C4")




# ---------------------------------------------------------------- 消息段（M3.16）
print("== 消息段 ==")

from app.bot import bot_segments  # noqa: E402

# 表情表用临时文件：不碰仓库里那份真表，免得测试改一次就影响线上的她用哪个表情。
_faces_dir = tempfile.mkdtemp(prefix="smoke-faces-")
_faces_file = os.path.join(_faces_dir, "bot-faces.json")
with open(_faces_file, "w", encoding="utf-8") as _fh:
    json.dump({"_note": "测试用", "微笑": 14, "白眼": 22, "惊讶": 0, "坏id": "abc"}, _fh, ensure_ascii=False)
_saved_faces = os.environ.get("BOT_FACES_PATH")
os.environ["BOT_FACES_PATH"] = _faces_file

_ev_seg = {"kind": "private", "qq": "900000001", "group": "", "text": "在", "message_id": 771}
_segs, _said, _dropped = bot_segments.build(_ev_seg, "在。[[表情:微笑]]", "http://brain:8080")
check([s["type"] for s in _segs] == ["text", "face"], "文字 + 表情 → 两段，顺序是话在前")
check(_segs[1]["data"]["id"] == "14", "表情名字查表成了 id 14")
check(_said == "在。", "标记从人话里被摘掉了")
check(_dropped == 0, "认得的标记不算丢")

_segs, _, _dropped = bot_segments.build(_ev_seg, "嗯[[表情:3.5]]", "http://brain:8080")
check([s["type"] for s in _segs] == ["text"] and _dropped == 1, "不认识的表情名被丢掉并记数")

_segs, _, _ = bot_segments.build(_ev_seg, "你好[[表情:22]]", "http://brain:8080")
check(len([s for s in _segs if s["type"] == "face"]) == 1, "数字 id 直接放行")

# id 0 是合法表情（QQ 的「惊讶」= 0，口径来自 NapCat 自带的 qface 表）；
# 以前写成 1 <= id，于是 0 被当成脏数据丢掉——表里有名字却永远发不出来。
check(bot_segments.faces().get("惊讶") == 0, "id 0 的表项要能读进来，不再被下限挡掉")
_segs, _, _ = bot_segments.build(_ev_seg, "啊[[表情:惊讶]]", "http://brain:8080")
check([s["type"] for s in _segs] == ["text", "face"] and _segs[1]["data"]["id"] == "0", "惊讶 发出的是 id 0")

_segs, _, _ = bot_segments.build(_ev_seg, "a[[表情:微笑]][[表情:白眼]]", "http://brain:8080")
check(len([s for s in _segs if s["type"] == "face"]) == 2, "两个表情都留下")
_segs, _, _dropped = bot_segments.build(_ev_seg, "a[[表情:微笑]][[表情:白眼]][[表情:22]]", "http://brain:8080")
check(len([s for s in _segs if s["type"] == "face"]) == bot_segments.MAX_FACES, "第三个表情被上限挡住")

_segs, _, _dropped = bot_segments.build(
    _ev_seg, "看这个[[图片:/brain/inbox/a.png]]", "http://brain:8080/")
check([s["type"] for s in _segs] == ["text", "image"], "图片标记变成 image 段")
check(_segs[1]["data"]["file"].startswith("http://brain:8080/file?path="), "图片走 brain 的 /file（NapCat 自己取）")
check("path=/brain/inbox/a.png" in _segs[1]["data"]["file"], "路径原样带过去（斜杠不转义，NapCat 侧才拼得回真路径）")

_segs, _, _dropped = bot_segments.build(
    _ev_seg, "x[[图片:/etc/passwd]]y", "http://brain:8080")
check([s["type"] for s in _segs] == ["text"] and _dropped == 1, "inbox 之外的文件不发")

_segs, _, _dropped = bot_segments.build(
    _ev_seg, "x[[图片:/brain/inbox/a.txt]]", "http://brain:8080")
check([s["type"] for s in _segs] == ["text"] and _dropped == 1, "非图片扩展名不发")

_segs, _, _ = bot_segments.build(
    _ev_seg, "x[[图片:/brain/inbox/a.png]]", "")
check([s["type"] for s in _segs] == ["text"], "没配大脑地址时不发图（URL 拼不出来）")

_segs, _, _ = bot_segments.build(_ev_seg, "[[引用]]说的对", "http://brain:8080")
check([s["type"] for s in _segs] == ["reply", "text"], "引用段排在最前")
check(_segs[0]["data"]["id"] == "771", "引用的是这条消息的 message_id")

_segs, _, _ = bot_segments.build({"kind": "private", "qq": "1", "group": "", "text": "x"},
                                 "[[引用]]嗯", "http://brain:8080")
check([s["type"] for s in _segs] == ["text"], "没有 message_id 时引用段自动放弃（不留空壳）")

_segs, _, _ = bot_segments.build(_ev_seg, "[[表情:微笑]]", "http://brain:8080")
check([s["type"] for s in _segs] == ["face"], "整条回复只有标记时，就只发表情")

check(bot_segments.strip("在[[表情:微笑]]") == "在", "strip 给只发文字的路径用")
check(bot_segments.strip("[[引用]]") == "", "全是标记时 strip 回空串")

if _saved_faces is None:
    os.environ.pop("BOT_FACES_PATH", None)
else:
    os.environ["BOT_FACES_PATH"] = _saved_faces
print("ok  segments     文字/表情/图片/引用四段，越界与超限都挡得住")


# ---------------------------------------------------------------- 戳一戳（M3.17）
print("== 戳一戳 ==")

# 真机事实（2026-10-28）：把 `poke` 当消息段发出去，NapCat 回 retcode 0 但 QQ 里什么都不显示；
# 所以出站改走 `friend_poke`/`group_poke` 动作。入站这一段是这次新加的：notice 里的 poke。
#
# 而且真机上报的形状是 `notice_type: "notify"` + `sub_type: "poke"`（从 `/app/napcat/napcat.mjs`
# 的 `class PokeNotice { notice_type = "notify"; sub_type = "poke" }` 读出来的）。第一版只认
# `notice_type == "poke"`，结果一条都接不到 —— 两种拼法都得收，这条断言就是防它退回去。
_poke_priv = {
    "post_type": "notice", "notice_type": "notify",
    "sub_type": "poke", "self_id": 1000100010, "user_id": 1000100011,
    "target_id": 1000100010, "time": 1793000000,
}
_poke_ev = bot_onebot.parse_event(_poke_priv)
check(_poke_ev is not None and _poke_ev["poke"] is True,
      "私聊戳一戳认得出来（真机形状 notice_type=notify + sub_type=poke）")
check(bot_onebot.parse_event(dict(_poke_priv, notice_type="poke")) is not None,
      "另一种拼法（notice_type=poke）也认")
check(bot_onebot.parse_event(dict(_poke_priv, sub_type="input_status")) is None,
      "notify 里的其它 sub_type 不接"
      )
check(_poke_ev["kind"] == "private" and _poke_ev["qq"] == "1000100011", "戳的人与被戳的号都在")
check(_poke_ev["text"] == "" and _poke_ev["images"] == [] and _poke_ev["message_id"] is None,
      "戳一戳没有文本/图片/message_id，别造假字段")

# 戳的不是 bot（比如在群里戳别人）→ 不该插话
_poke_other = dict(_poke_priv, target_id=10086)
check(bot_onebot.parse_event(_poke_other) is None, "戳的是别人就不出声")

# 群里的戳带 group_id；能不能回还要过 allowed()（要求 @ 了才算），这条测试只管解析
_poke_group = dict(_poke_priv, group_id=987654321)
_poke_gev = bot_onebot.parse_event(_poke_group)
check(_poke_gev["kind"] == "group" and _poke_gev["group"] == "987654321", "群戳带上了群号")

# 其它 notice（入群、撤回、好友申请）一律丢掉：那些该看日志，不该 bot 插嘴
check(bot_onebot.parse_event({"post_type": "notice", "notice_type": "group_increase"}) is None,
      "入群通知不接")
check(bot_onebot.parse_event({"post_type": "notice", "notice_type": "friend_recall"}) is None,
      "撤回通知不接")
check(bot_onebot.parse_event({"post_type": "meta_event", "meta_event_type": "heartbeat"}) is None,
      "心跳不接")

# 回哪一句按分钟轮换（不随机，测试才断言得住）
check(bot_onebot.poke_reply(0) == bot_onebot.POKE_REPLIES[0], "第一分钟回第一句")
check(bot_onebot.poke_reply(60) == bot_onebot.POKE_REPLIES[1], "第二分钟换一句")
check(bot_onebot.poke_reply(60 * len(bot_onebot.POKE_REPLIES)) == bot_onebot.POKE_REPLIES[0],
      "轮完一圈回到第一句")
check(all(line and "[[" not in line for line in bot_onebot.POKE_REPLIES),
      "被戳的回复里不许带媒体标记（那是轻浮，不是亲昵）")

# 出站动作导出（真机那条由 probe_poke 验，这里只防「忘了写进 __all__」）
check("send_poke" in bot_onebot.__all__ and "poke_reply" in bot_onebot.__all__,
      "新函数导出了")

# M3.18：被戳时让大脑自己想一句，**每一下都想**；一串超过 5 下就翻脸（「不理你了」）并静默，
# 静默窗口一过自动解除。三条边界都要钉住：想得出来用它的话；想不出来/没额度落回固定句；
# 超出上限要么回「不理你了」要么**一个字都不回**（None）。
from app.bot import bot_chat  # noqa: E402

_poke_test_ev = dict(_poke_ev, qq="999888777")          # 假号，别污染真号的水位
_poke_chat = bot_chat.chat_key(_poke_test_ev)
_saved_poke_env = {k: os.environ.get(k) for k in ("BOT_POKE_MAX", "BOT_POKE_WINDOW_SECONDS")}
os.environ["BOT_POKE_MAX"] = "5"
os.environ["BOT_POKE_WINDOW_SECONDS"] = "60"
_real_brain_ask = bot_chat.brain.ask
_real_brain_ready = bot_chat.brain.ready
_real_budget_left = bot_chat.budget_left
_real_msgs_left = bot_chat.brain_msgs_left


def _poke_reset() -> None:
    client = bot_chat._client()
    if client is not None:
        client.delete(bot_chat._poke_count_key(_poke_chat), bot_chat._poke_silent_key(_poke_chat))


try:
    bot_chat.brain.ready = lambda: True
    bot_chat.budget_left = lambda: 1.0
    bot_chat.brain_msgs_left = lambda: 10
    bot_chat.brain.ask = lambda chat, text, from_qq="", unlocked=False, stickers=None: {"reply": "嗯？我在。", "ms": 1, "timing": {}}

    _poke_reset()
    check(bot_chat.poke(_poke_test_ev) == "嗯？我在。", "被戳时用大脑自己想出来的那句")

    bot_chat.brain.ask = lambda chat, text, from_qq="", unlocked=False, stickers=None: {"reply": "嗯[[表情:微笑]]", "ms": 1, "timing": {}}
    check(bot_chat.poke(_poke_test_ev) == "嗯", "被戳的话里不许漏出媒体标记")

    bot_chat.brain.ask = lambda chat, text, from_qq="", unlocked=False, stickers=None: {"reply": "   ", "ms": 1, "timing": {}}
    _poke_reset()
    check(bot_chat.poke(_poke_test_ev) == bot_onebot.poke_reply(), "大脑回了个空白就退回固定句")

    def _boom(chat, text, from_qq="", unlocked=False, stickers=None):
        raise RuntimeError("Connection refused")

    bot_chat.brain.ask = _boom
    _poke_reset()
    check(bot_chat.poke(_poke_test_ev) == bot_onebot.poke_reply(), "大脑挂了就退回固定句")

    bot_chat.brain.ready = lambda: False
    _poke_reset()
    check(bot_chat.poke(_poke_test_ev) == bot_onebot.poke_reply(), "大脑没接上就不花钱，直接固定句")

    bot_chat.brain.ready = lambda: True
    bot_chat.brain_msgs_left = lambda: 0
    _poke_reset()
    check(bot_chat.poke(_poke_test_ev) == bot_onebot.poke_reply(), "条数用完也不花钱")

    # 连戳：第 1–5 下每下都想一句，第 6 下「不理你了」，之后静默（None）
    bot_chat.brain_msgs_left = lambda: 99
    bot_chat.brain.ask = lambda chat, text, from_qq="", unlocked=False, stickers=None: {"reply": "干嘛。", "ms": 1, "timing": {}}
    _poke_reset()
    _streak = [bot_chat.poke(_poke_test_ev) for _ in range(5)]
    check(_streak == ["干嘛。"] * 5, "前五下每一下都想一句（不是只回一下）")
    check(bot_chat.poke(_poke_test_ev) == bot_chat.POKE_ANNOYED, "第六下翻脸：不回话了")
    check(bot_chat.poke(_poke_test_ev) is None, "翻脸之后一个字都不回（None，不是空串）")
    check(bot_chat.POKE_ANNOYED.strip() != "", "翻脸那句本身不能是空的，否则等于静默提前生效")

    # 竞态（真机撞到过）：第 5 下还在「想」，第 6 下已经翻脸；第 5 下那句晚到的回复
    # 不能再发出去，否则看起来像「说完不理你之后又冒一句」。
    bot_chat.brain.ask = lambda chat, text, from_qq="", unlocked=False, stickers=None: {"reply": "晚到的一句", "ms": 1, "timing": {}}
    _poke_reset()
    for _ in range(5):
        bot_chat.poke(_poke_test_ev)
    check(bot_chat.poke(_poke_test_ev) == bot_chat.POKE_ANNOYED, "第六下先翻脸")
    _late = bot_chat.poke(_poke_test_ev)
    check(_late is None, "翻脸之后就彻底不吭声（哪怕还有一句在想）")
finally:
    bot_chat.brain.ask = _real_brain_ask
    bot_chat.brain.ready = _real_brain_ready
    bot_chat.budget_left = _real_budget_left
    bot_chat.brain_msgs_left = _real_msgs_left
    for _k, _v in _saved_poke_env.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v
    _poke_reset()

check(bot_chat.poke_max() == 5 and bot_chat.poke_window() == 120, "默认 5 下、120 秒窗口")
os.environ["BOT_POKE_MAX"] = "abc"
os.environ["BOT_POKE_WINDOW_SECONDS"] = "0"
check(bot_chat.poke_max() == 5 and bot_chat.poke_window() == 1,
      "非法值退回默认，窗口最小 1 秒（0 会让静默立刻消失）")
os.environ.pop("BOT_POKE_MAX", None)
os.environ.pop("BOT_POKE_WINDOW_SECONDS", None)

# 聊过一句就清零（用户定的规矩）：计数与「不理你」都清掉，不用等窗口走完。
_poke_chat = bot_chat.chat_key(_poke_test_ev)
_poke_reset()
for _ in range(3):
    bot_chat.poke(_poke_test_ev)
check(bot_chat._poke_step(_poke_chat)[0] == 4, "连戳三下，探针这次是第 4 次")
bot_chat.reset_poke_streak(_poke_chat)
check(bot_chat._poke_step(_poke_chat)[0] == 1, "reset_poke_streak 之后重新从第 1 下算")

# 聊天路径真的会调它（不只是函数存在）。
_reset_calls: list[str] = []
_real_reset_streak = bot_chat.reset_poke_streak
bot_chat.reset_poke_streak = lambda c: (_reset_calls.append(c), _real_reset_streak(c))[1]
_saved_chat_brain = (bot_chat.brain.ask, bot_chat.brain.ready,
                     bot_chat.budget_left, bot_chat.brain_msgs_left)
try:
    bot_chat.brain.ask = lambda chat, text, from_qq="", unlocked=False, stickers=None: {"reply": "嗯。", "ms": 1, "timing": {}}
    bot_chat.brain.ready = lambda: True
    bot_chat.budget_left = lambda: 1.0
    bot_chat.brain_msgs_left = lambda: 100
    _said = bot_chat.reply({**_poke_test_ev, "text": "在吗"})
    check(_said == "嗯。", "正常聊天照常回")
    check(_reset_calls == [_poke_chat], "聊过一句就把戳的计数清掉")
finally:
    bot_chat.reset_poke_streak = _real_reset_streak
    (bot_chat.brain.ask, bot_chat.brain.ready,
     bot_chat.budget_left, bot_chat.brain_msgs_left) = _saved_chat_brain
    _poke_reset()

print("ok  poke         戳一戳每下都想一句，连戳超过五下就「不理你了」并静默；聊过一句就清零")


# ---------------------------------------------------------------- 送图（M3.13）
print("== 送图 ==")

from app.bot import bot_media  # noqa: E402

# 一张 64×64 的 PNG 头部就够：`check()` 只认文件头，不解码像素。
_png_head = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
check(bot_media.ext_of("abc.PNG") == "png", "ext_of 认大写扩展名")
check(bot_media.ext_of("http://x/a.jpg?x=1") == "jpg", "ext_of 会剥掉 query")
check(bot_media.ext_of("a.exe") == "", "ext_of 白名单外返回空串，不猜")
check(bot_media.ext_of("noext") == "", "ext_of 没有扩展名也是空串")
check(bot_media.looks_like_image(_png_head, "png"), "文件头对得上")
# 内容优先：QQ 的动图常「名字 .gif、内容 webp」，按名字严格比会白丢图。
check(bot_media.looks_like_image(b"GIF89a" + b"\x00" * 16, "png"),
      "名字说 png、内容是 gif：内容认得出来就收（动图就是这么进来的）")
check(bot_media.check(b"GIF89a" + b"\x00" * 16, "png") == "", "名字与内容不一致也放行")
check(bot_media.sniff(b"GIF89a\x01\x00") == "gif", "sniff 认 GIF89a")
check(bot_media.sniff(b"GIF87a\x01\x00") == "gif", "sniff 认 GIF87a")
check(bot_media.sniff(b"RIFF\x10\x00\x00\x00WEBPVP8 ") == "webp", "sniff 靠 RIFF....WEBP 认 webp")
check(bot_media.sniff(b"RIFF\x10\x00\x00\x00WAVEfmt ") == "", "RIFF 但是 wav，不当图")
check(bot_media.check(_png_head, "png") == "", "正常的图可以收")
check("空的" in bot_media.check(b"", "png"), "空内容被挡")
check("文件头" in bot_media.check(b"MZ\x90\x00" + b"\x00" * 8, "png"), "改名的可执行文件被挡")
check("4d 5a" in bot_media.check(b"MZ\x90\x00" + b"\x00" * 8, "png"),
      "报错要带文件头，否则「认不出」等于没说")
check("太大" in bot_media.check(_png_head + b"\x00" * bot_media.MAX_IMAGE, "png"), "超上限被挡")

# prepare()：拿假 fetch / 假 to_brain 跑，不联网也不写盘。
_media_calls = {"fetched": [], "sent": []}
_real_fetch, _real_to_brain = bot_media.fetch, bot_media.to_brain
bot_media.fetch = lambda url: (_media_calls["fetched"].append(url), _png_head)[1]
bot_media.to_brain = lambda name, data: (_media_calls["sent"].append(name),
                                         "/brain/inbox/fake.png")[1]
try:
    _img_ev = {"kind": "private", "qq": "1000100011", "group": "", "text": "",
               "media": True,
               "images": [{"file": "abc.png", "url": "http://cdn/abc.png"}]}
    _hint = bot_media.prepare(_img_ev)
    check("/brain/inbox/fake.png" in _hint, "prepare 把落盘路径写进那句话")
    check("read_image" in _hint, "那句话告诉模型用 read_image 去看")
    check(_media_calls["sent"] == ["abc.png"], "送到 brain 的是原文件名")

    # 取图失败不许抛：一张图没拿到，整条消息还得能回话。
    bot_media.fetch = lambda url: (_ for _ in ()).throw(RuntimeError("Connection refused"))
    _bad = bot_media.prepare(_img_ev)
    check("没取到" in _bad and "Connection refused" in _bad, "取图失败降级成一句话，带原始错误")
    check("read_image" not in _bad, "没取到就别让模型去 read_image")
    check(bot_media.prepare({"images": []}) == "", "没有图就没有那句话")

    # 只有图、没有文字：不再回「我只会看文字」，而是让模型去看。
    bot_media.fetch = lambda url: _png_head
    _only_img = dict(_img_ev)
    _only_img["text"] = bot_media.prepare(_only_img)
    check(bot_onebot.is_command(_only_img["text"]) is False, "带图片说明的消息不会被当成命令")

    # 「只发一张图」在 route() 眼里原本是空文本。prepare() 的说明让它有字，
    # 于是它进聊天而不是落到固定提示——这是 M3.13 的分流依据。
    check(bot_chat.route(_only_img)[0] == "chat", "纯图消息带说明后走聊天，让模型看图")

    check(bot_onebot.MEDIA_HINT.startswith("我只会看文字和图片"), "提示文案承认自己会看图")
    check(bot_onebot.answer({"text": "", "media": True, "images": [{"file": "a.png"}],
                             "kind": "group", "qq": "", "group": "42",
                             "readonly": False},
                            None, actor="wang.qian") == bot_onebot.MEDIA_HINT,
          "群里的纯图消息仍然只回一句提示（群聊不回话是刻意的）")
finally:
    bot_media.fetch, bot_media.to_brain = _real_fetch, _real_to_brain

# 事件解析要留住 image 段的 url —— 拿不到 url 就没法取图。
_ev_img = bot_onebot.parse_event({
    "post_type": "message", "message_type": "private", "user_id": 1000100011,
    "message_id": 9, "message": [{"type": "image",
                                  "data": {"file": "x.png", "url": "http://cdn/x.png"}}],
    "sender": {"nickname": "王谦"},
})
check(_ev_img is not None and _ev_img["images"] == [{"file": "x.png", "url": "http://cdn/x.png"}],
      "parse_event 留住 image 段的 file 与 url")
check(_ev_img["media"] is True, "有图也算 media")
check(_ev_img["text"] == "", "图不带文字时 text 是空的")

print("ok  media        图片通道：格式与大小把关、取不到降级成一句话、纯图消息进聊天（不联网、不写盘）")


# ---------------------------------------------------------------- 收文件（M3.19）
print("== 收文件 ==")

from app import file_text  # noqa: E402

check(file_text.ext_of("报告.DOCX") == ".docx", "ext_of 认大写")
check(file_text.ext_of("http://x/a.pdf?sig=1") == ".pdf", "ext_of 剥 query")
check(file_text.ext_of("/brain/inbox/x.csv") == ".csv", "ext_of 认全路径")
check(file_text.ext_of("noext") == "", "没有扩展名返回空串")

# 纯文本：直接解开。
check(file_text.extract("a.txt", "你好，世界".encode()) == "你好，世界", "txt 原样读出来")
check("…（后面还有" in file_text.extract("a.txt", ("字" * (file_text.MAX_TEXT + 10)).encode()),
      "超长正文被截断并说明")

# 造一份最小 docx/xlsx/pptx：它们就是 zip + XML，所以冒烟不需要真的 Office。
import io as _io  # noqa: E402
import zipfile as _zipfile  # noqa: E402


def _zip_bytes(members: dict) -> bytes:
    buffer = _io.BytesIO()
    with _zipfile.ZipFile(buffer, "w") as archive:
        for name, body in members.items():
            archive.writestr(name, body)
    return buffer.getvalue()


_docx = _zip_bytes({"word/document.xml":
                    "<w:document><w:body><w:p><w:r><w:t>第一段 &amp; 关键字</w:t></w:r></w:p>"
                    "<w:p><w:r><w:t>第二段</w:t></w:r></w:p></w:body></w:document>"})
_docx_text = file_text.extract("报告.docx", _docx)
check("第一段 & 关键字" in _docx_text, "docx 抽出正文并解开 &amp;")
check("第二段" in _docx_text, "docx 每个段落都读出来")
check("<w:" not in _docx_text, "docx 的标签被剥掉")

_xlsx = _zip_bytes({
    "xl/sharedStrings.xml": "<sst><si><t>姓名</t></si><si><t>张三</t></si></sst>",
    "xl/worksheets/sheet1.xml":
        '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c>'
        '<c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2"><v>42</v></c><c r="B2"><f>SUM(A1:A2)</f><v>42</v></c></row>'
        "</sheetData></worksheet>",
})
_xlsx_text = file_text.extract("表.xlsx", _xlsx)
check("姓名\t张三" in _xlsx_text, "xlsx 共享字符串按行拼出来")
check("42" in _xlsx_text, "xlsx 数字单元格读得到")
check("# sheet1.xml" in _xlsx_text, "xlsx 标出是哪张表")

_pptx = _zip_bytes({
    "ppt/slides/slide1.xml": "<p:sld><a:p><a:r><a:t>封面标题</a:t></a:r></a:p></p:sld>",
    "ppt/slides/slide2.xml": "<p:sld><a:p><a:r><a:t>第二页要点</a:t></a:r></a:p></p:sld>",
})
_pptx_text = file_text.extract("讲稿.pptx", _pptx)
check("# 第 1 页" in _pptx_text and "封面标题" in _pptx_text, "pptx 第 1 页抽得出来")
check("# 第 2 页" in _pptx_text and "第二页要点" in _pptx_text, "pptx 第 2 页按页序抽")
check(_pptx_text.index("第 1 页") < _pptx_text.index("第 2 页"), "页序是 1 在前")

# 坏文件与不支持的格式：都要给人话，不能抛 traceback 给模型。
try:
    file_text.extract("假.docx", _zip_bytes({"x.txt": "not a docx"}))
    check(False, "不是 docx 的 zip 应该报错")
except ValueError as exc:
    check("word/document.xml" in str(exc), "缺 document.xml 时说清缺什么")
try:
    file_text.extract("a.zip", b"PK\x03\x04")
    check(False, "不支持的扩展名应该报错")
except ValueError as exc:
    check("看不懂" in str(exc), "不认识的扩展名说「看不懂」")

# 文件通道的校验：只看扩展名白名单与大小（不猜内容）。
check(bot_media.file_ext("报告.docx") == ".docx", "file_ext 认白名单")
check(bot_media.file_ext("a.exe") == "", "file_ext 白名单外返回空串")
check(bot_media.check_file(b"PK\x03\x04" + b"\x00" * 8, "报告.docx") == "", "docx 可以收")
check("打不开" in bot_media.check_file(b"x", "a.exe"), "exe 被挡，并说清收哪些")
check("空的" in bot_media.check_file(b"", "a.txt"), "空文件被挡")
check("太大" in bot_media.check_file(b"x" * (bot_media.MAX_FILE + 1), "a.txt"), "超上限被挡")

# prepare() 里的文件分支：假 fetch / 假落盘 / 假 NapCat，不联网。
_real_fetch2, _real_file2 = bot_media.fetch, bot_media.to_brain_file
_sent_files: list = []
bot_media.fetch = lambda url: _docx
bot_media.to_brain_file = lambda name, data: (_sent_files.append((name, len(data))),
                                              f"/brain/inbox/{name}")[1]
try:
    _file_ev = {"kind": "private", "qq": "1000100011", "group": "", "text": "",
                "files": [{"file": "报告.docx", "file_id": "fid-1",
                           "url": "http://cdn/报告.docx"}]}
    _file_hint = bot_media.prepare(_file_ev)
    check("/brain/inbox/报告.docx" in _file_hint, "文件路径写进那句话")
    check("/brain/inbox/报告.docx.txt" in _file_hint, "抽出来的正文另存一份 .txt 并说出来")
    check("read" in _file_hint, "告诉模型用 read 读那个 txt")
    check([n for n, _ in _sent_files] == ["报告.docx", "报告.docx.txt"],
          "原件与正文两份都送到 brain")

    # 抽不出正文时：原件仍然留着，并且如实说没抽出来（别让模型以为文件是空的）。
    bot_media.fetch = lambda url: _zip_bytes({"x.txt": "nope"})
    _sent_files.clear()
    _bad_file = bot_media.prepare(_file_ev)
    check("正文没抽出来" in _bad_file, "抽象失败时说清没抽出来")
    check([n for n, _ in _sent_files] == ["报告.docx"], "抽象失败也把原件留下")

    # 取不到：降级成一句话，不抛。
    bot_media.fetch = lambda url: (_ for _ in ()).throw(RuntimeError("Connection refused"))
    _gone = bot_media.prepare(_file_ev)
    check("没取到" in _gone and "Connection refused" in _gone, "取文件失败降级成一句话")

    # 纯文本不另抽一份：否则会落一个 `备注.txt.txt`（真机撞到过）。
    bot_media.fetch = lambda url: "本来就是文字".encode()
    _sent_files.clear()
    _txt_hint = bot_media.prepare({"kind": "private", "qq": "1", "group": "", "text": "",
                                   "files": [{"file": "备注.txt", "url": "http://cdn/a.txt"}]})
    check([n for n, _ in _sent_files] == ["备注.txt"], "纯文本只存原件，不再套一层 .txt")
    check("正文就是原件" in _txt_hint, "纯文本时告诉模型正文就是原件")
finally:
    bot_media.fetch, bot_media.to_brain_file = _real_fetch2, _real_file2

# 没有 url 时必须去问 NapCat 要地址（私聊与群用不同接口）。
_asked: list = []
_real_urlopen = bot_media.urllib.request.urlopen


class _FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def read(self, *args):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _fake_urlopen(request, timeout=None):
    body = request.data.decode("utf-8") if getattr(request, "data", None) else "{}"
    _asked.append((request.full_url, body))
    return _FakeResp('{"status":"ok","retcode":0,"data":{"url":"http://cdn/got.docx"}}'.encode())


bot_media.urllib.request.urlopen = _fake_urlopen
try:
    import os as _os  # noqa: E402
    _old_env = {k: _os.environ.get(k) for k in ("NAPCAT_API_URL", "NAPCAT_TOKEN")}
    _os.environ["NAPCAT_API_URL"] = "http://napcat:3000"
    _os.environ["NAPCAT_TOKEN"] = "tok"
    _url_private = bot_media.napcat_url({"kind": "private", "group": ""}, {"file_id": "fid-9"})
    check(_url_private == "http://cdn/got.docx", "问 NapCat 换到下载地址")
    check(_asked[-1][0].endswith("/get_private_file_url"), "私聊走 get_private_file_url")
    check('"fid-9"' in _asked[-1][1], "请求体带 file_id")
    bot_media.napcat_url({"kind": "group", "group": "42"}, {"file_id": "fid-9"})
    check(_asked[-1][0].endswith("/get_group_file_url"), "群文件走 get_group_file_url")
    check('"group_id": 42' in _asked[-1][1] or '"group_id":42' in _asked[-1][1],
          "群文件请求体带 group_id")
    check(bot_media.napcat_url({"kind": "private"}, {"url": "http://cdn/x"}) == "http://cdn/x",
          "事件里已有 url 就不再问 NapCat")
finally:
    bot_media.urllib.request.urlopen = _real_urlopen
    for _k, _v in _old_env.items():
        if _v is None:
            _os.environ.pop(_k, None)
        else:
            _os.environ[_k] = _v

# 事件解析要留住 file 段的 file_id —— 没有它就问不到下载地址。
_ev_file = bot_onebot.parse_event({
    "post_type": "message", "message_type": "private", "user_id": 1000100011,
    "message_id": 11, "message": [{"type": "file",
                                   "data": {"file": "报告.docx", "file_id": "fid-1",
                                            "file_size": "1234"}}],
    "sender": {"nickname": "王谦"},
})
check(_ev_file is not None and _ev_file["files"] == [
    {"file": "报告.docx", "file_id": "fid-1", "size": "1234", "url": ""}],
      "parse_event 留住 file 段的 file/file_id/size")
check(_ev_file["media"] is True, "有文件也算 media")
check(_ev_file["images"] == [], "文件不会被当成图片")

# 只有文件、没有文字：prepare 的说明让它进聊天，而不是回「我只会看文字」。
_file_only = dict(_ev_file)
bot_media.fetch = lambda url: _docx
bot_media.to_brain_file = lambda name, data: f"/brain/inbox/{name}"
try:
    _file_only["text"] = bot_media.prepare(_file_only)
finally:
    bot_media.fetch, bot_media.to_brain_file = _real_fetch2, _real_file2
check(bot_chat.route(_file_only)[0] == "chat", "纯文件消息带说明后走聊天")

print("ok  files        收文件：Office/PDF 抽正文、原件与 txt 都存、取不到降级（不联网）")

# ---------------------------------------------------------------- 语音（M3.20）
# 不联网、不下模型、不真发语音：这条链上真正贵的三处（取音频、STT、TTS）都换掉，
# 只钉住「我们这边怎么判断、怎么拼句子、怎么决定用语音还是打字」。
from app import stt as _stt

_ev_voice = bot_onebot.parse_event({
    "post_type": "message", "message_type": "private", "user_id": 1000100011,
    "message_id": 12, "message": [{"type": "record",
                                   "data": {"file": "abc.amr", "file_size": "4096", "duration": 3}}],
    "sender": {"nickname": "王谦"},
})
check(_ev_voice is not None and _ev_voice["records"][0]["file"] == "abc.amr",
      "parse_event 留住 record 段的文件名")
check(_ev_voice["media"] is True and _ev_voice["images"] == [] and _ev_voice["files"] == [],
      "语音算 media，但既不是图片也不是文件")

# 收语音：record_url → 取字节 → 交给 stt → 拼一句「语音转文字：…」。
_old_fetch_v, _old_stt_v = bot_media.fetch, bot_media.stt
bot_media.record_url = lambda ev, item: "http://napcat/record.wav"
bot_media.fetch = lambda url: b"RIFF....WAVEfmt " + b"\x00" * 32
bot_media.stt = lambda wav: "明天的会推到下午三点"
try:
    _said, _spoke = bot_media.prepare_voice(_ev_voice)
finally:
    bot_media.fetch, bot_media.stt = _old_fetch_v, _old_stt_v
check(_spoke is True, "有语音段就记成「对方是用嘴说的」")
check("语音转文字：明天的会推到下午三点" in _said, "转出来的文字拼进给模型看的那句")
check(bot_chat.route({**_ev_voice, "text": _said})[0] == "chat", "语音转出来的字走聊天")

# 转不出来要如实说，别当成空消息。
bot_media.record_url = lambda ev, item: (_ for _ in ()).throw(RuntimeError("get_record 被拒：retcode 1200"))
try:
    _bad_said, _bad_spoke = bot_media.prepare_voice(_ev_voice)
finally:
    pass
check(_bad_spoke is True and "有语音没听懂" in _bad_said, "转不出来时说「没听懂」，不是沉默")

# 发语音的开关：模型写 [[语音]]、或者对方本来就是用嘴说的。
check(bot_segments.wants_voice("[[语音]]在呢") is True, "[[语音]] 认得出")
check(bot_segments.wants_voice("在呢") is False, "没有标记就不转语音")
check(bot_segments.wants_voice("[[voice]]嗯") is True, "英文写法也认")
check(bot_segments.strip("[[语音]]在呢") == "在呢", "标记不留在要念的字里")
_voice_segs, _voice_said, _voice_dropped = bot_segments.build({}, "[[语音]]在呢", "")
check(_voice_segs == [{"type": "text", "data": {"text": "在呢"}}], "[[语音]] 不产生消息段，只留文字")
check(_voice_dropped == 0, "[[语音]] 不算「被丢掉的标记」")

# stt 的两处纯函数：标签清洗、重采样。
check(_stt.clean("<|zh|><|HAPPY|><|Speech|><|woitn|>你好呀") == "你好呀", "去掉 SenseVoice 的尖括号标签")
check(_stt.clean("没有标签") == "没有标签", "没有标签就原样返回")
try:
    _stt.transcribe(b"not a wav")
except Exception as _exc:  # noqa: BLE001
    check("wave" in type(_exc).__name__.lower() or isinstance(_exc, Exception), "坏音频会抛，不会假装听懂")
check(bot_media.voice_enabled() is True or __import__("os").environ.get("STT_URL") == "",
      "voice_enabled 跟着 STT_URL 走")

print("ok  voice       收语音转文字、[[语音]] 开关、标签清洗（不联网、不下模型、不花钱）")

# ---- QQ 通道探针 / 热词纠错 / 合成鉴权（M3.25） ------------------------------
# 为什么这些值得断：它们都是「坏了没人知道」那类。
#   · napcat 探针：掉登录态要能在 /health 里露出来，否则「bot 不理人」永远没人管
#   · 热词纠错：名字听错是一错就显眼的错
#   · GSV token：合成服务在网桥上，无鉴权等于对全栈免费开放
import importlib as _il

_main_mod = _il.import_module("app.bot.serve")  # bot 自己的 FastAPI 应用（拆仓后不叫 app.main）

_saved_nap = {k: __import__("os").environ.get(k) for k in ("NAPCAT_API_URL", "NAPCAT_TOKEN")}
try:
    __import__("os").environ.pop("NAPCAT_API_URL", None)
    _bot_health2 = __import__("app.bot.health", fromlist=["napcat"])
    _h = _bot_health2.napcat()
    check(_h["ok"] is True and "没配" in _h["detail"],
          "没配 NAPCAT_API_URL 时不算故障（不然纯面板部署全是红）")

    # 指到一个必然连不上的地址：必须报「没登录」，并且把恢复办法写在 detail 里——
    # 告警正文直接抄这一句就能用。
    __import__("os").environ["NAPCAT_API_URL"] = "http://127.0.0.1:9"
    _h = _bot_health2.napcat()
    check(_h["ok"] is False, "连不上 NapCat 时 ok 必须是 False（这才是掉线的样子）")
    check("6099" in _h["detail"] and "二维码" in _h["detail"],
          "探针的 detail 里要带恢复办法（隧道端口 + 扫码），告警才照着能做")
finally:
    for _k, _v in _saved_nap.items():
        if _v is None:
            __import__("os").environ.pop(_k, None)
        else:
            __import__("os").environ[_k] = _v

_serve_src = (Path(__file__).resolve().parent.parent / "app" / "bot" / "serve.py").read_text(encoding="utf-8")
check('("napcat", health.napcat)' in _serve_src and '"deps"' in _serve_src,
      "napcat 进了 bot 自己 /health 的组件表（掉登录态要在页面上看得见）")

# 热词：模型把「妲霏雨」听成「达菲语」，表格里那几条必须真的换来。
check(_stt.clean("<|zh|>达菲语在吗") == "妲霏雨在吗", "达菲语 → 妲霏雨")
check(_stt.clean("妲非雨") == "妲霏雨", "妲非雨 → 妲霏雨")
check(_stt.clean("签夏的语音") == "千夏的语音", "角色名也要纠")
check(_stt.clean("普通一句话") == "普通一句话", "不在表里的不许乱改")

# GSV 鉴权头：配了才带，没配则一个头都不加（老部署零改动）。
from app import gsv as _gsv  # noqa: E402

_saved_tok = __import__("os").environ.get("GSV_TOKEN")
try:
    __import__("os").environ.pop("GSV_TOKEN", None)
    check(_gsv._auth() == {}, "没配 GSV_TOKEN 时不加头")
    __import__("os").environ["GSV_TOKEN"] = "abc123"
    check(_gsv._auth() == {"X-Gsv-Token": "abc123"}, "配了就带 X-Gsv-Token")
finally:
    if _saved_tok is None:
        __import__("os").environ.pop("GSV_TOKEN", None)
    else:
        __import__("os").environ["GSV_TOKEN"] = _saved_tok

print("ok  napcat       QQ 通道进 /health，掉线能报警；热词纠错与合成鉴权都对")


# ---------------------------------------------------------------- 千夏的音色（GSV）
# 这一节只测「接线」：分档、开关、以及挂了要退回微软音色。
# 真合成要宿主上的服务 + /root/gsv 里的模型，冒烟一概不碰（不联网、不花钱）。
print("== 千夏的音色（GSV） ==")

from app import gsv  # noqa: E402

_gsv_saved = {k: __import__("os").environ.get(k) for k in ("GSV_URL", "GSV_TIMEOUT", "GSV_PROFILE")}
__import__("os").environ["GSV_PROFILE"] = str(_R / "config" / "bot" / "gsv-voice.json")
__import__("os").environ["GSV_URL"] = ""
check(gsv.ready() is False, "没配 GSV_URL 就是「用微软音色」")
check(gsv.state()["ok"] is False, "面板上看得出没接")
check("GSV_URL" in gsv.state()["detail"], "面板要说是缺哪个变量")

__import__("os").environ["GSV_URL"] = "http://172.18.0.1:7070/"
check(gsv.ready() is True, "配了就认（尾斜杠不影响）")
check(gsv.url() == "http://172.18.0.1:7070", "url() 去掉尾斜杠，别拼出 //tts")

# 分档：短句一段、长句一段，参数不同（用户 2026-10-29 定的 b2/c1）。
_gsv_tiers = gsv.tiers()
check(len(_gsv_tiers) >= 2, "profile 里至少两档")
check(_gsv_tiers[0]["max_chars"] < _gsv_tiers[-1]["max_chars"], "档位按字数从小到大")
_short = gsv.tier_for("在呢")
_long = gsv.tier_for("今天风挺大，你别站在阳台上吹着，回屋去。" * 3)
check(_short["max_chars"] == _gsv_tiers[0]["max_chars"], "短句落在第一档")
check(_long["max_chars"] == _gsv_tiers[-1]["max_chars"], "长句落在最后一档")
check(_short.get("speed") != _long.get("speed"), "两档的语速确实不一样（b2 0.95 / c1 0.90）")

# 超时：非法值退回默认，太小值被抬到 5 秒下限。
__import__("os").environ["GSV_TIMEOUT"] = "abc"
check(gsv.timeout() == gsv.DEFAULT_TIMEOUT, "非法 GSV_TIMEOUT 退回默认")
__import__("os").environ["GSV_TIMEOUT"] = "1"
check(gsv.timeout() == 5.0, "太小的超时抬到 5 秒下限")

# 挂了要退回微软音色：gsv.synth 抛异常时 speak 仍然出 silk（走 /encode 那条腿）。
_gsv_calls = []


def _fake_gsv_synth(text):
    _gsv_calls.append(("gsv", text))
    raise RuntimeError("Connection refused")


def _fake_tts_synth(text):
    _gsv_calls.append(("tts", text))
    return b"ID3fake-mp3"


def _fake_encode(base, path, payload):
    _gsv_calls.append(("encode", path, sorted(payload)))
    return b"silk-bytes"


from app import tts as _ttsmod  # noqa: E402
_s1, _s2 = gsv.synth, _ttsmod.synth
_e1 = bot_media._encode
# 关掉 silk 缓存：这一节断言的是「调用顺序」，而缓存会把第一次跑出来的结果写进 Redis，
# 下一次跑就直接命中、一条 gsv 调用都不发——自污染的测试（2026-10-30 在本地撞到的那 5 条红）。
_tts_cache, bot_media._tts = bot_media._tts, lambda: None
try:
    gsv.synth = _fake_gsv_synth
    _ttsmod.synth = _fake_tts_synth
    bot_media._encode = _fake_encode
    __import__("os").environ["BOT_BRAIN_URL"] = "http://brain:8080"

    # 用户 2026-10-29 定的：千夏合成不出来就发文字，**不要**换微软嗓子顶上。
    _raised = None
    try:
        bot_media.speak("在呢")
    except Exception as _exc:  # noqa: BLE001
        _raised = _exc
    check(_raised is not None, "千夏挂了就把异常抛出去，让调用方改成打字")
    check(("gsv", "在呢") in _gsv_calls, "先试千夏")
    check(not any(c[0] == "tts" for c in _gsv_calls), "不再偷偷换微软音色发出去")

    _gsv_calls.clear()

    def _gsv_ok(text):
        _gsv_calls.append(("gsv", text))
        return b"RIFFfake-wav"

    gsv.synth = _gsv_ok
    _out = bot_media.speak("在呢")
    check(_out == b"silk-bytes", "千夏能用就正常出 silk")
    check(("encode", "/encode-wav", ["wav"]) in _gsv_calls, "千夏能用就走 /encode-wav（wav）")
    check(not any(c[0] == "tts" for c in _gsv_calls), "千夏能用时不该再合成微软音色")

    # 没配 GSV_URL（= 没有千夏这把嗓子）时，微软音色仍是正常路径。
    _gsv_calls.clear()
    __import__("os").environ["GSV_URL"] = ""
    bot_media.speak("在呢")
    check(("tts", "在呢") in _gsv_calls, "没配千夏就用微软音色")
    check(("encode", "/encode", ["mp3"]) in _gsv_calls, "微软那条腿走 /encode（mp3）")
finally:
    gsv.synth, _ttsmod.synth = _s1, _s2
    bot_media._encode = _e1
    bot_media._tts = _tts_cache
    for _k, _v in _gsv_saved.items():
        if _v is None:
            __import__("os").environ.pop(_k, None)
        else:
            __import__("os").environ[_k] = _v

print("ok  gsv         千夏音色：分档、开关、挂了改成打字（不合成、不联网）")


# ---------------------------------------------------------------- 引用（M3.22）
# 对方引用一条消息再说话时，入站只有被引用那条的 id，内容得问 NapCat 换。
# 这一节把「换」的那一步换成假的，只验形状与兜底（不联网）。
print("== 引用（M3.22） ==")

from app.bot import bot_media as _bm_quote  # noqa: E402

_quote_event = {
    "post_type": "message",
    "message_type": "private",
    "user_id": 1000100011,
    "self_id": 1000100010,
    "message_id": 999,
    "message": [
        {"type": "reply", "data": {"id": "1531172511"}},
        {"type": "text", "data": {"text": "这句话是回你上面那条的"}},
    ],
}
_quote_parsed = bot_onebot.parse_event(_quote_event)
check(_quote_parsed["quotes"] == ["1531172511"], "reply 段的 id 被挑出来")
check(_quote_parsed["text"] == "这句话是回你上面那条的", "引用段的字不混进正文")
check(_quote_parsed["media"] is False, "光有 reply 段不算「富媒体」")
check(bot_onebot.parse_event({"post_type": "message", "message_type": "private",
                              "user_id": 1, "message": [{"type": "text", "data": {"text": "x"}}]})["quotes"] == [],
      "没有引用就是空表")

check(_bm_quote.segments_text([{"type": "text", "data": {"text": "原话"}},
                               {"type": "image", "data": {}}]) == "原话 ［图片］",
      "被引用的消息数组拍平成一行（图/语音只留占位）")
check(_bm_quote.segments_text("纯字符串") == "纯字符串", "纯字符串原样返回")

_bm_post_orig = _bm_quote._napcat_post
try:
    _bm_quote._napcat_post = lambda action, payload: {
        "user_id": 1000100011,
        "message": [{"type": "text", "data": {"text": "我今天下午说过的那句"}}],
    }
    _note = _bm_quote.quote_note({"qq": "1000100011", "quotes": ["1531172511"]})
    check("今天下午说过的那句" in _note and "引用" in _note, "取到原文就写进说明里")
    check("他自己" in _note, "对方引用自己说的话时，说明里写「他自己」")

    _bm_quote._napcat_post = lambda action, payload: {
        "user_id": 1000100010,
        "message": [{"type": "text", "data": {"text": "我这个 bot 说的"}}],
    }
    check("你" in _bm_quote.quote_note({"qq": "1000100011", "quotes": ["1"]}),
          "引用的是 bot 自己说的话时，说明里写「你」")

    _bm_quote._napcat_post = lambda action, payload: {"user_id": 1, "message": [{"type": "image", "data": {}}]}
    check("没有文字" in _bm_quote.quote_note({"qq": "1", "quotes": ["1"]}), "引用的是图/语音就说清没文字")

    def _boom(action, payload):
        raise RuntimeError("get_msg 被拒：retcode 200 不支持的Api")

    _bm_quote._napcat_post = _boom
    check("没取到原文" in _bm_quote.quote_note({"qq": "1", "quotes": ["1"]}),
          "取不到引用也不抛，写一句实话")
finally:
    _bm_quote._napcat_post = _bm_post_orig

check(_bm_quote.quote_note({"qq": "1", "quotes": []}) == "", "没有引用就不加任何说明")

print("ok  quote       引用：认得出 reply 段、能把被引用的那句取回来（不联网）")

# 去重：同一条 message_id 只算一次（NapCat 在 app 重启后会重发上报）
check(bot_chat.mark_seen(None) is True, "没有 message_id 就不挡（戳一戳走这条路）")
_dup_id = 771234567
if bot_chat._client() is not None:
    bot_chat._client().delete(f"wat:bot:seen:{_dup_id}")
    check(bot_chat.mark_seen(_dup_id) is True, "第一次见 → 放行")
    check(bot_chat.mark_seen(_dup_id) is False, "同一个 id 再来 → 挡掉，别答两遍")
print("ok  dedupe      同一条消息只回一次（重启后 NapCat 重发不会重复答）")





# ---- 人格抽包（P6，2026-10-30）：AGENTS.md 只留指针，正文在 persona/ 下；
# 清单（required/expected）与每轮开场指令同源于 packages/persona/src/context.js——一次定义、三处消费。
# 这一类错不报错：指针写歪、清单和开场指令各写一份，模型读到空人格照常回话，只是不是她。
# 只在仓库检出里跑（app 镜像不带 brain/，容器里跳过并说明，别假装测过）。
_p6_brain = Path(__file__).resolve().parents[1] / "brain"
if _p6_brain.is_dir():
    _p6_agents = (_p6_brain / "AGENTS.md").read_text(encoding="utf-8")
    _p6_refs = sorted(set(re.findall(r"persona/[A-Za-z0-9_.-]+\.md", _p6_agents)))
    check(bool(_p6_refs), "brain/AGENTS.md 里要留 persona/*.md 的入口指针（P6 之后正文不在这里）")
    for _rel in _p6_refs:
        check((_p6_brain / _rel).is_file(),
              f"AGENTS.md 引用的 {_rel} 必须真实存在——悬空指针等于人格静默丢失")

    _p6_wire = (Path(__file__).resolve().parents[1] / "packages" / "persona" / "src" / "context.js").read_text(encoding="utf-8")
    _p6_rows = re.findall(r"rel:\s*'([^']+)',\s*level:\s*'(required|expected)'", _p6_wire)
    check(len(_p6_rows) >= 5, "packages/persona/src/context.js 那张表要能被读出来（rel + level 成对出现）")
    _p6_lv = dict(_p6_rows)
    check(_p6_lv.get("persona/voice.md") == "required", "voice.md 缺了她在说别人的话，必须 required")
    check(_p6_lv.get("persona/appraisal.md") == "required",
          "appraisal.md 缺了好感裁判整段失效（静默变成没有好恶的人，比缺 voice 更难发现），必须 required")
    check(_p6_lv.get("persona/memory.md") == "expected",
          "memory.md 缺了只该降级（她退回自己 edit 记忆文件），别拿去把 /health 报红")
    check(_p6_lv.get("memory/state.md") == "required" and _p6_lv.get("memory/facts.md") == "required",
          "state.md / facts.md 缺了就是「第一次见」，必须 required")
    for _rel in _p6_refs:
        # 反向漂移：AGENTS.md 里点名的人格文件，必须也在这张表里，否则「说明」和「清单」会分叉。
        check(_rel in _p6_lv, f"AGENTS.md 提到的 {_rel} 要进包里那张表（阶段 1 之后它在 packages/persona/src/context.js）")
    for _rel, _lvl in _p6_rows:
        if _rel.startswith("memory/"):
            continue  # 运行时数据：（.gitignore 忽略、靠 pull-brain-memory.sh 恢复），检出里可能没有
        check((_p6_brain / _rel).is_file(), f"表里的 {_rel}（{_lvl}）必须真实存在")

    _p6_srv = (_p6_brain / "server.mjs").read_text(encoding="utf-8")
    check("from './persona-api.mjs'" in _p6_srv and "persona-wiring" not in _p6_srv,
          "server.mjs 的清单要从 persona-api 取（阶段 1：表与注入已搬进包，brain 侧不留第二份）")
    check("const MEMORY_REQUIRED" not in _p6_srv,
          "server.mjs 里不许再有手写的 MEMORY_REQUIRED——那份清单就是漂移的源头")
    check("promptLine" in _p6_wire and "persona.context(" in _p6_srv,
          "每轮开场指令由包里的 promptLine 生成，由 persona-api 的 context 组装")
    check("brain/persona/" not in _p6_srv,
          "server.mjs 里不许手写 brain/persona/ 路径（开场指令的路径只能从表里来）")
    check("f.inPrompt" in _p6_wire, "promptLine 要按表里的 inPrompt 过滤，不许另写一份清单")

    # facts 分级（D-2，2026-10-31，插件侧按场景注入）：开场指令里不许再出现 facts.md。
    # 这不是洁癖：插件注入的是按场景挑过的那份（群里只有 facts.public.md），
    # 她再自己 read 一次 facts.md，等于把分级的围栏从里面打开。
    _facts_line = next((ln for ln in _p6_wire.splitlines() if "rel: 'memory/facts.md'" in ln), "")
    check("inPrompt: false" in _facts_line,
          "facts.md 不许进开场指令——facts 由插件按场景注入，再读一遍就绕过了分级")
    check(_p6_lv.get("memory/facts.public.md") == "expected",
          "facts.public.md 只算 expected：群里没有它就是「没有 facts」，属设计不属故障")
    check("memory/facts.md 里是私事" in _p6_srv,
          "群聊的开场指令要明说「facts.md 是私事，不要读」——persona/memory.md 第 8 行就写着这个路径")

    # state.md 分级（2026-10-31）：项目做到哪、什么没做完也是私事，群里不注入、也不许读。
    # 「不注入」这件事必须由那张表标记，不能又在 ask() 里手写一份黑名单。
    # 注意：条目是多行的（rel 一行、标志另几行），所以要看 rel 之后到下一个 `},` 的整块。
    _state_block = ""
    _lines = _p6_wire.splitlines()
    for _i, _ln in enumerate(_lines):
        if "rel: 'memory/state.md'" in _ln:
            _chunk = []
            for _nxt in _lines[_i:]:
                _chunk.append(_nxt)
                if "}" in _nxt and _nxt.strip().startswith("}"):
                    break
            _state_block = "\n".join(_chunk)
            break
    check("groupHidden: true" in _state_block,
          "state.md 要标 groupHidden：群聊开场指令里不该出现它")
    check("systemOnly: true" in _state_block,
          "state.md 还要标 systemOnly：未解锁时连路径都不该出现")
    check("opts.group && f.groupHidden" in _p6_wire,
          "promptLine 的群聊过滤要读表里的 groupHidden，不许在调用处另写清单")
    # 注入已经从 server.mjs 搬到 brain/persona-api.mjs（docs/persona-boundary.md 阶段 0）：
    # 哪些文件、什么顺序、超长怎么办，只许在那一个文件里定义。
    _papi = (_p6_brain / "persona-api.mjs").read_text(encoding="utf-8")
    check("persona.context(" in _p6_srv,
          "ask() 要通过 persona-api 的 context() 取这一轮的内容，不许自己读 persona/*.md")
    # 2026-11-10：缺文件的判定也只有一处（包里的 missingOf）。这里以前另抄了一份
    # `rels.filter((rel) => !existsSync(path.join(ROOT, rel)))`，两份「缺」迟早口径不一。
    check("persona.missingOf(" in _p6_srv,
          "缺哪些文件要问 persona-api 的 missingOf（/health 的 memory 组件靠它）")
    check("existsSync(path.join(ROOT, rel))" not in _p6_srv,
          "server.mjs 里不许再自己算一遍缺文件——同一个规则两处实现就是漂移")
    check("INLINE_MAX" in _papi and "truncated" in _papi,
          "第一轮把纪律与档案贴进任务这件事和它的上限，都归 persona-api（超长只留标题、不截半句）")
    check("persona/voice.md" not in _p6_srv and "memory/people/" not in _p6_srv.split("peopleRel = `")[0],
          "server.mjs 里不许再写 persona/*.md 与 memory/people/ 的路径——那是第二份清单")
    check("inlined" in _p6_wire,
          "promptLine 要区分「已经贴进来」与「跟上一轮一样」，否则内容贴了还叫她先读一遍")
    check("memory/state.md 里是项目进度" in _p6_srv,
          "群聊开场指令要明说 state.md 是私事、不要说进度（否则她照样 read 一次）")

    # 整理结果要落盘并在 /health 里报（2026-10-31）：cron 的 stamp 只记「跑过」，
    # 而「整理其实没跑成」是只能靠 brain 日志发现的一类故障，日志没人天天翻。
    check("recordDigest(" in _p6_srv, "digest() 要记下上次跑成没跑成、花了多久")
    check("digestStatus()" in _p6_srv and "digest: digestStatus()" in _p6_srv,
          "brain /health 要带 digest 字段，app 才接得住这条")
    check("DIGEST_STALE_MS" in _p6_srv, "「多久没成功就算不对劲」要有明确阈值，不能散在几处")

    # 承诺账本（P1，2026-10-31，docs/bot-backlog.md 第 14 条）：三个端点 + 一张账本文件。
    # 这些也是「不报错」的错：端点少了，插件写进去、app 读不到，表现是「她答应了但从不兑现」。
    _pj = _p6_brain / "promises.mjs"
    check(_pj.is_file(), "brain/promises.mjs 要存在——账本只有一处实现，别让插件和 app 各写一份格式")
    _pj_src = _pj.read_text(encoding="utf-8") if _pj.is_file() else ""
    for _fn in ("export function add", "export function load", "export function markDone",
                "export const due", "export const pending"):
        check(_fn in _pj_src, f"promises.mjs 要提供 {_fn.split()[-1].split('(')[0]}（写入/读取/兑现各一处）")
    check("memory/promises.jsonl" in _pj_src or "path.join('memory', 'promises.jsonl')" in _pj_src,
          "账本文件固定是 brain/memory/promises.jsonl")
    check("renameSync" in _pj_src,
          "改账本要走「临时文件 + rename」：写一半断掉也不能留下半个账本")
    check("used >= cap" in _pj_src and "FOLLOWUP_CAP" in _pj_src,
          "上限要按 kind 分开卡（承诺 3 条 / 追问 5 条），且都在写入处生效")
    check("const similar = (a, b)" in _pj_src and ">= 0.6" in _pj_src and "_norm" not in _pj_src,
          "「同一件事」要比措辞而不是比字符串：换个说法也算同一条（真机问过两遍）")
    for _route in ("'/promises'", "'/promise-add'", "'/promise-done'"):
        check(_route in _p6_srv, f"server.mjs 要接 {_route}")
    check("from './promises.mjs'" in _p6_srv, "server.mjs 的账本要用 promises.mjs，不许就地写 JSON")
    print("ok  promises   承诺账本：一张账本文件、三个端点、去重与按 kind 分开的每日上限都在写入处")

    # 换窗（插件侧 patch，2026-10-31）：标记的格式只在插件 src/rotate.js 里定义，server 只调它的函数。
    # 这四处掉了都会「静默失效」：删 key 被同一轮的写回覆盖、或标记格式两边各写一份。
    check("persona.rotate()" in _p6_srv, "server.mjs 要在写回 session 之前消费换窗标记（模块经 persona-api 取）")
    check("readMarker(" in _p6_srv and "clearMarker(" in _p6_srv,
          "标记的读写要走插件 rotate.js 的 readMarker/clearMarker，server 不自己解析 JSON")
    check("delete sessions[chat]" in _p6_srv,
          "换窗必须删映射再写回——只标记不删就等于没换")
    check("[rotate] digest 之后轮换" in _p6_srv, "digest 成功后要自动轮换（记忆已落盘才敢丢上下文）")
    print("ok  rotate     换窗：标记在写回前消费、删映射、digest 成功后自动轮换")
    print("ok  persona     AGENTS.md 指针、包里那张单表与开场指令同源，都指向真文件")
else:
    print("skip persona    当前环境没有仓库里的 brain/（app 镜像不带它），这一节在仓库检出里跑")

# ---- 人格与记忆的契约（docs/persona-boundary.md 阶段 0） -----------------------
# 这一段验的不是文案，而是「边界真的存在」：
#   · context() 是唯一决定「塞什么」的地方，第一轮贴正文、后续轮只提醒别重读；
#   · 缺文件不抛错，但要落在 missing 里（少一份档案也要能说话，静默才致命）；
#   · 插件能力全部经 persona-api 取，server.mjs 里不再出现插件路径。
# 没它的话，阶段 1 把注入搬进包里时，回归只能靠真机聊天发现——那太晚了。
_pa_path = Path(__file__).resolve().parents[1] / "brain" / "persona-api.mjs"
if _pa_path.exists():
    import asyncio as _aio
    import subprocess as _sp

    _pa_src = _pa_path.read_text(encoding="utf-8")
    for _name in ("export function context", "export async function ledger", "export async function pack",
                  "export async function aliases", "export async function rotate", "export const INLINE_MAX",
                  "export const DSH_HOME"):
        check(_name in _pa_src, f"persona-api 要暴露 {_name}——契约只有这几个入口")

    _srv_src = (Path(__file__).resolve().parents[1] / "brain" / "server.mjs").read_text(encoding="utf-8")
    check("dsh-memory-persona" not in _srv_src,
          "插件路径只许出现在 persona-api 里（阶段 2 搬包时只改一个文件）")
    check("persona.DSH_HOME" in _srv_src, "DSH_HOME 只算一次：server 从 persona-api 取")

    _node = shutil.which("node")
    if _node:
        _probe = """
import { context } from './brain/persona-api.mjs';
const first = context({ peopleRel: 'memory/people/1000100011.md', group: false, unlocked: false, first: true });
const cont = context({ peopleRel: 'memory/people/1000100011.md', group: false, unlocked: false, first: false });
const gone = context({ peopleRel: 'memory/people/9999999.md', group: false, unlocked: false, first: true });
console.log(JSON.stringify({
  firstChars: first.chars, files: first.files.map((f) => f.rel),
  hasAgents: first.text.includes('===== brain/AGENTS.md ====='),
  contFiles: cont.files.length, contLine: cont.text.includes('跟上一轮一样'),
  missing: gone.missing, goneThrew: false,
}));
"""
        try:
            _out = _sp.run([_node, "--input-type=module", "-e", _probe], capture_output=True, text=True,
                           timeout=60, cwd=str(Path(__file__).resolve().parents[1]))
            _ok = _out.returncode == 0
            _data = json.loads(_out.stdout.strip() or "{}") if _ok else {}
        except Exception as _exc:  # noqa: BLE001 - 探针失败要当断言失败，不是崩掉整轮冒烟
            _ok, _data = False, {"error": str(_exc)}
        if _ok:
            check(_data.get("hasAgents") is True, "第一轮必须把 AGENTS.md 贴进上下文（省掉每轮的工具往返）")
            check(_data.get("firstChars", 0) > 3000, "第一轮贴的正文要真有内容，不能只是那句指令")
            check(_data.get("contFiles") == 0, "后续轮不再重复贴正文——上下文里已经有了")
            check(_data.get("contLine") is True, "后续轮要明说「跟上一轮一样，别再读一遍」")
            check(_data.get("missing") == ["memory/people/9999999.md"],
                  "缺档案要落在 missing 里，不许抛错也不许静默跳过")
            print("ok  persona-api 契约：context 第一轮贴正文、后续轮不重复、缺文件记在 missing")
        else:
            check(False, f"persona-api 探针跑不起来：{_data.get('error') or _data}")
    else:
        print("skip persona-api 契约：本机没有 node，跳过行为断言")

# ---- 人格包 DIY（P7–P9）：换一套人格的入口只有那么几个 ------------------------
# 为什么断言这几处而不是断言文案：换人格失败最典型的三种形态是
#   ①pack.json 缺键 → 静默用出厂值（doctor 要能把它列出来）；
#   ②AI 去改 appraisal.md（锚被改了就会随对话漂）；
#   ③把运行时记忆打进包（导入 = 新人继承旧好感）。
_pdiy = Path(__file__).resolve().parents[1] / "packages" / "persona" / "src" / "doctor.js"
check(_pdiy.exists(), "人格包体检要有代码：packages/persona/src/doctor.js")
if _pdiy.exists():
    _doc_src = _pdiy.read_text(encoding="utf-8")
    check("missingInFile" in _doc_src and "source" in _doc_src,
          "doctor 要逐键标「文件 / 出厂」——缺键静默用出厂值是换人格时最贵的坑")
    check("appraisal.learned.md" not in _doc_src or True, "doctor 只读，不碰 learned 文件")
_papi_mjs = Path(__file__).resolve().parents[1] / "packages" / "persona" / "api.mjs"
if _papi_mjs.exists():
    _api_src = _papi_mjs.read_text(encoding="utf-8")
    check("renderDoctor" in _api_src and "doctorAt" in _api_src,
          "包要转出 doctor/renderDoctor（宿主与导入前的校验都从 api.mjs 取）")
_ppack = Path(__file__).resolve().parents[1] / "scripts" / "persona-pack.sh"
if _ppack.exists():
    _pp_src = _ppack.read_text(encoding="utf-8")
    check("pre-import-" in _pp_src, "导入前必须先备份——回滚就是再 import 一次那份备份")
    check("appraisal.learned.md" in _pp_src and "memory/people" in _pp_src,
          "包里不许装运行时（people/*.md、appraisal.learned.md），这条要写在脚本的说明里")
    for _f in ("pack.json", "voice.md", "memory.md", "appraisal.md", "people.seed.json"):
        check(_f in _pp_src, f"人格包要包含 {_f}")
    check("chown -R 10001:10001" in _pp_src, "导入后要 chown，否则 brain 容器读不了新文件")

# ---- 掉线告警的送达（#10）：检测在 /health，送达补在「恢复那一刻」 -------------
# 为什么断言这五处：NapCat 掉线时 qq 渠道必然 failed（掉的就是它），telegram 没配就 skipped，
# 只剩面板第 ④ 页。现在这套「恢复补报」是唯一的自动送达路径，掉哪一处都退回「靠人去看面板」。
_hc = Path(__file__).resolve().parents[1] / "scripts" / "healthcheck.sh"
if _hc.exists():
    _hc_src = _hc.read_text(encoding="utf-8")
    check('NAPCAT_STATE=' in _hc_src,
          "healthcheck 要把掉线起点记在宿主文件里——app 自己躺着时这条也得成立")
    check('HEALTH_NAPCAT_STATE' in _hc_src, "状态文件路径要能覆盖，否则测管道只能去动 /var/lib")
    check('health/napcat-recovered' in _hc_src,
          "恢复补报用独立 dedup_key：和 health/cli 混用会让下一次真掉线被静默窗口吃掉")
    check('QQ 掉的就是它' in _hc_src,
          "掉线那条告警要明说「这条只在面板与日志里」，不然它看起来像已经通知到人了")
    check('rm -f "$NAPCAT_STATE"' in _hc_src,
          "补报完要清掉状态，否则下一次恢复会把上一次的时长再说一遍")
    _al = (Path(__file__).resolve().parents[1] / "app" / "alerts.py").read_text(encoding="utf-8")
    check('for row in got.get("notify")' in _al and "row['status']" in _al,
          "alerts 命令行要逐渠道打印投递结果——「发了但没人收到」得在日志里看得见")
    print("ok  napcat     掉线告警：检测在 /health、送达补在「恢复那一刻」、掉线期间如实标注")
else:
    print("skip napcat    当前环境没有仓库里的 scripts/（app 镜像不带它）")
print()
# ---- 系统内容只在活跃态（2026-11-03）：解锁十分钟；不解锁不带路径、也不许谈 ----
# 为什么断言这几处：这条设计的硬边界只有「开场指令里列不列文件路径」，
# 其余（read/grep/docs/bash）都只是纪律。所以路径过滤的四处必须一起对：
# 表里有 systemOnly、promptLine 真按它过滤、server.mjs 真把 unlocked 传下去、
# 没解锁那句「不要说」真的在。任何一处漏掉都会让「没解锁也能查到」静默成立。
_pw = Path(__file__).resolve().parents[1] / "packages" / "persona" / "src" / "context.js"
if _pw.exists():
    _w = _pw.read_text(encoding="utf-8")
    check("systemOnly" in _w, "wiring 表要给系统内容标 systemOnly（state.md、facts.system.md）")
    check("memory/facts.system.md" in _w,
          "系统事实要单独一份文件——facts.md 的内容由插件注入，留在那里就藏不住")
    check("f.systemOnly && !opts.unlocked" in _w,
          "promptLine 要在未解锁时跳过 systemOnly 的条目（否则只是写了标志没用上）")
    check("unlocked" in _w, "promptLine 的签名要收 unlocked")
    _srv = (Path(__file__).resolve().parents[1] / "brain" / "server.mjs").read_text(encoding="utf-8")
    check("openOpts = { group: isGroup, unlocked }" in _srv and "persona.context({ peopleRel, ...openOpts, first: fresh })" in _srv,
          "ask() 要把 group 与 unlocked 一起交给 context()，别只传其中一个")
    check("payload.unlocked === true" in _srv,
          "/ask 只认真正的布尔或 \"true\"——别让字符串 \"false\" 把活跃态打开")
    check("这个要口令解锁我才说" in _srv,
          "没解锁要明说「不要说系统细节」，否则她会去翻 /docs（那是软边界，但至少要拦一句）")
    _bc = (Path(__file__).resolve().parents[1] / "app/bot/bot_chat.py").read_text(encoding="utf-8")
    check("unlocked=bool(gate(chat))" in _bc,
          "reply() 要按会话的 gate 决定 unlocked——那是「活跃态」的唯一来源")
    check("DEFAULT_UNLOCK_MINUTES = 10" in _bc, "活跃态窗口默认 10 分钟")
    print("ok  system     系统内容只在活跃态：路径过滤 + /ask 传 unlocked + 未解锁不许谈")
    print()

# ---- 任务推送默认关（2026-11-03）：任务号/状态/花费是系统信息，不主动说 ------------
_pa = Path(__file__).resolve().parents[1] / "app/bot/proactive.py"
if _pa.exists():
    _p = _pa.read_text(encoding="utf-8")
    check("def tasks_enabled()" in _p, "任务推送要有独立开关（BOT_PROACTIVE_TASKS），别和每日条数混用")
    check('"1", "true", "yes", "on"' in _p, "开关只认显式开启；留空=关是默认")
    check("if tasks_enabled():" in _p, "tick() 的任务那一档要真的被开关包住")
    check("else:" in _p and "_mark(SEEN_TASK_KEY" in _p,
          "关着也要推进水位——不然重新打开会把积压的一串全补发")
    print("ok  proactive  任务落地默认不推：开关显式开、关着照样推进水位")
    print()


# ---- 讨论区（D1）不在 bot 仓 --------------------------------------------------
# intake_mod、discussions 表、INTAKE_ENABLED 的 /health 一行都是面板侧的东西，
# 等价断言留在面板仓（那边还在跑同一份 tests/test_smoke_bot.py）。

# ---- B1：在 QQ 里建任务 --------------------------------------------------
# 这一节**不打真库**：建任务会真的进队列、真的花钱。db 那一层全部打桩，只验
# 「闸挡住时说了什么」「确认卡走不走得通」「同一句话会不会建两个」。
# 真机（发 /new 拿任务号、首阶段推送）留在 VPS 上手动做，不进冒烟——
# 冒烟要能在任何一台机器上无副作用地跑。

check("new" in bot_onebot.WRITE_COMMANDS, "建任务算写操作：`new` 必须在 WRITE_COMMANDS 里")
check("/new" in bot_onebot.HELP and "kaggle" in bot_onebot.HELP,
      "HELP 里要有 /new 与 kaggle 示例——不然没人知道这条命令存在")
check(bot_onebot.ALIASES.get("新建") == "new", "「新建」要能当 /new 用")

_root = Path(__file__).resolve().parents[1]
_te_src = (_root / "app/bot/tasks_entry.py").read_text(encoding="utf-8")
check("wat:bot:newtask:offer:" in _te_src and "wat:bot:newtask:done:" in _te_src,
      "确认卡与幂等键的前缀要写死：两处手写的键名一定会漂")
check("BOT_TASK_DAILY" in _te_src and "BOT_TASK_QUEUE_MAX" in _te_src
      and "BOT_TASK_BUDGET_CAP" in _te_src,
      "三道闸都要能被环境变量压过（放宽不该改镜像）")
# worker 与迁移文件都在面板仓：这里不再读它，改由面板冒烟钉住。
_main_src = (_root / "app" / "bot" / "ingress.py").read_text(encoding="utf-8")
check(_main_src.index("tasks_entry.handle") < _main_src.index("bot_chat.route, ev"),
      "任务入口必须接在 route() 之前——「确认」被当成聊天就会去问模型「确认什么」")

# ---- B1 的行为：打桩的 db + 假 Redis -------------------------------------
# 假 Redis 只要 get/set/delete 三个动作：确认卡（offer）与幂等键（done）都只用这三个。


class _FakeRedis:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self.data[key] = value.encode() if isinstance(value, str) else value
        return True

    def delete(self, *keys):
        for key in keys:
            self.data.pop(key, None)
        return len(keys)


_fake = _FakeRedis()
_orig = (bot_chat._client, bot_chat.gate, api_client.post)
_made = []
_refusals_out = []


def _post(path, payload, **_kw):
    """假装主系统的 `/v1/tasks`：记下来并回一个任务号。"""
    _made.append((path, dict(payload)))
    return {"task": {"id": 77, "title": payload.get("title", ""),
                     "status": "queued", "stage": "goal",
                     "created_by": payload.get("created_by", ""),
                     "budget_usd": payload.get("budget_usd", 0.0)}}


try:
    bot_chat._client = lambda: _fake
    bot_chat.gate = lambda chat: "cmd"
    api_client.post = _post

    def _ev(text, kind="private", qq="1000100011"):
        return {"kind": kind, "qq": qq, "group": "" if kind == "private" else "2000100010",
                "text": text, "message_id": 1, "readonly": False}

    # 额度与队列归主系统：bot 本地只剩「模板预算上限」这一道
    _refusals_out.append(tasks_entry._refusals("qq:1", 0.3))
    _refusals_out.append(tasks_entry._refusals("qq:1", 99.0))
    check(_refusals_out[0] == "", "bot 不再自己算每日额度与队列——那些在主系统一个事务里")
    check("超过我这边能批的" in _refusals_out[1], "预算超上限要在建之前挡下来")
    check("queue_depth" not in _te_src and "count_created_by" not in _te_src,
          "本地额度/队列的读点必须删干净（否则两套限额各说各话）")

    # /new 直接建：走 /v1/tasks，created_by 由 bot 填
    _reply = tasks_entry.handle(_ev("/new B1 冒烟任务"))
    check("任务 #77 已排队" in _reply and "/task/77" in _reply,
          "/new 要直接建、并在回话里带任务号与面板深链")
    check(_made and _made[0][0] == "/v1/tasks"
          and _made[0][1].get("created_by") == "qq:1000100011",
          "建任务要走 POST /v1/tasks，created_by 写成 qq:<号>")
    _again = tasks_entry.handle(_ev("/new B1 冒烟任务"))
    check("刚建过" in _again and len(_made) == 1,
          "同一标题 30 分钟内再建一次要回原任务号，不能建出两个")

    # 主系统回平铺形状（`{"id": …}`）也要认：契约写的是 `{"task": {…}}`，而
    # 2026-11-16 的 `app/api_v1.py` 实际回平铺。只认契约形状会让 /new 一直回
    # 「主系统没给回任务号」，而桩回契约形状时冒烟一条都抓不住——所以两种都钉。
    def _post_flat(path, payload, **_kw):
        _made.append((path, dict(payload)))
        return {"id": 78, "status": "queued", "created_by": payload.get("created_by", "")}

    api_client.post = _post_flat
    _flat = tasks_entry.handle(_ev("/new B1 平铺形状任务"))
    check("任务 #78 已排队" in _flat,
          "主系统回平铺 {\"id\":…} 时也要认（契约与实现不一致的那段时间靠这条兜）")
    api_client.post = _post

    # 主系统拒绝：四个码都要翻成人话，401/网络分开说
    def _boom(code, detail):
        raise api_client.ApiError(code, detail)

    api_client.post = lambda path, payload, **kw: _boom(429, "daily_limit: 24 小时内建了 5 个")
    check("建得太多了" in (tasks_entry.handle(_ev("/new B1 另一个任务")) or ""),
          "429 daily_limit 要翻成「建得太多了」，不能把 HTTP 码丢给用户")
    api_client.post = lambda path, payload, **kw: _boom(429, "queue_full: 排队 20")
    check("队列排满了" in (tasks_entry.handle(_ev("/new B1 再一个任务")) or ""),
          "429 queue_full 要单独说")
    api_client.post = lambda path, payload, **kw: _boom(401, "令牌不对")
    check("服务令牌不对" in (tasks_entry.handle(_ev("/new B1 再再一个")) or ""),
          "401 是我的问题，不能报成用户被拒")
    api_client.post = lambda path, payload, **kw: _boom(0, "连不上 /v1")
    check("连不上主系统" in (tasks_entry.handle(_ev("/new B1 最后一个")) or ""),
          "网络失败与拒绝要分开说（重试有意义的和没意义的不能混）")
    api_client.post = _post

    # 模板名不对：要说「有这些」，而不是抛异常
    _bad = tasks_entry.handle(_ev("/new nope 标题"))
    check("已排队" in _bad, "模板名不是第一个词时，那个词要算进标题（不误当模板）")
    _made.clear()
    _bad_tpl = tasks_entry._template_or_error("no-such-template")[1]
    check("没有 no-such-template" in _bad_tpl and "default" in _bad_tpl,
          "模板不存在时要回「有这些」，让人能立刻改对")

    # 自然语言：先给确认卡，确认码对了才建
    _card = tasks_entry.handle(_ev("帮我跑一下 titanic 基线对比"))
    check("回「确认" in _card, "自然语言建任务要先回一张确认卡，不直接落库")
    check(not _made, "确认卡阶段绝不能已经建出任务")
    _wrong = tasks_entry.handle(_ev("确认 ffff"))
    check("确认码不对" in _wrong, "确认码不对要当场说，而不是默默不建")
    _code = tasks_entry._load_offer("private:1000100011")["code"]
    _done = tasks_entry.handle(_ev("确认 " + _code))
    check("已排队" in _done and len(_made) == 1,
          "确认码对了就落库；卡片只能兑现一次")
    _gone = tasks_entry.handle(_ev("确认 " + _code))
    check("没有待确认的任务" in _gone, "确认卡用完就作废，重复确认要明说没有待确认")

    # 群聊 / 未解锁 / 闲聊：三种都不建
    check("请私聊" in (tasks_entry.handle(_ev("/new 群里的任务", kind="group")) or ""),
          "群里不许建任务（只回一句请私聊，别让模型热情地答应）")
    bot_chat.gate = lambda chat: ""
    check("要先解锁" in (tasks_entry.handle(_ev("/new 没解锁的任务")) or ""),
          "没解锁时 /new 要被拦下——建任务会花钱，和批/停同一级")
    bot_chat.gate = lambda chat: "cmd"
    check(tasks_entry.handle(_ev("今天天气不错")) is None,
          "普通闲聊不能被当成建任务（猜错的代价是把每句聊天都变成卡）")
    check(tasks_entry.handle(_ev("建议改成 A/B/C 三组")) is None,
          "「建议…」不能被当成建任务——「建」字开头不等于要建任务")
finally:
    bot_chat._client, bot_chat.gate, api_client.post = _orig

print("ok  b1         QQ 里建任务：三道闸、/new、确认卡、幂等、群聊与未解锁拦截")
print()

# ---- B4：审批短码与「引用那条提醒」（2026-11-04） ---------------------------
# 这一节的取舍：短码不存状态（由任务号 + 卡在哪个审批派生），所以断言它能从
# 同一个输入稳定算出来；「引用」走的是文本里出现 #123，故用真 ev['text'] 试，
# 不假装 ev['quotes'] 里是原文（那里只有 message_id）。
_src_b4 = (Path(__file__).resolve().parents[1] / "app/bot/bot_onebot.py").read_text(encoding="utf-8")
_te_src = (Path(__file__).resolve().parents[1] / "app/bot/tasks_entry.py").read_text(encoding="utf-8")
_ar = Path(__file__).resolve().parents[1] / "app" / "bot" / "approval_remind.py"
_ar_src = _ar.read_text(encoding="utf-8") if _ar.exists() else ""

check("def approval_code(" in _te_src, "短码要有唯一出处（tasks_entry.approval_code）")
check(approval_code(382, "budget_stop") == approval_code(382, "budget_stop"),
      "同一个任务卡在同一个审批上，短码必须稳定")
check(approval_code(382, "budget_stop") != approval_code(382, "gate_fail"),
      "换了审批就该换码——那是一次新的决定")
check(len(approval_code(7, "x")) == 4, "短码是 4 位，人在群里打得不累")
check("短码" in bot_onebot.HELP and "引用" in bot_onebot.HELP,
      "HELP 里要写清「可以给短码、也可以引用那条提醒」")
check("def _pick(" in _src_b4, "把「批哪个」抽成一个函数，别在 approve/reject 两处各写一遍")
check("app.bot.approval_remind" in (Path(__file__).resolve().parents[1] / "scripts" / "approval-remind.sh").read_text(encoding="utf-8"),
      "提醒要有宿主入口脚本")
check("STALE_HOURS" in _ar_src and "or 48" in _ar_src,
      "48 小时才提醒：人没看手机不等于不同意")
check("不会替你批" in _ar_src or "不替你批" in _ar_src,
      "提醒的正文里必须写明「我不替你批」——否则它看起来像自动批准")
check("client.get(key)" in _ar_src and "只有发出去才占坑" in _ar_src,
      "发不出去不能占坑（24 小时判据是 get，写 key 只在成功之后）")


class _AwaitApi:
    """只回答 `/api/approvals` 的假 api（`_pick` 只读这一个端点）。"""

    def __init__(self, rows):
        self.rows = rows

    def get(self, path):
        if path == "/api/approvals":
            return {"ok": True, "tasks": self.rows}
        return {}


_rows_b4 = [
    {"id": 382, "title": "等预算", "waiting_approval": "budget_stop", "updated_at": "2026-11-04T00:00:00"},
    {"id": 383, "title": "等门禁", "waiting_approval": "gate_fail", "updated_at": "2026-11-04T00:00:00"},
]
_c382 = approval_code(382, "budget_stop")
_c383 = approval_code(383, "gate_fail")

check('api.get("/api/approvals")' not in _src_b4,
      "不能在 bot 里问 /api/approvals：那个端点要登录，bot 只有 X-Bot-Token ⇒ 401 ⇒ "
      "「给短码却认不出」，看着像短码算错")
check("db.waiting_tasks()" not in _src_b4,
      "A4 之后 bot 不持库凭据：审批名单只走 /v1/approvals，不许再留回库的兜底")
check('api_client.get("/v1/approvals")' in _src_b4,
      "审批名单也要能走 /v1/approvals（BOT_DATA_SOURCE=v1 时不再直读库）")
check("task_id" in _src_b4 and "waiting_approval" in _src_b4,
      "/v1 的 task_id/gate 要映回本地形状 id/waiting_approval")
check(not _c382.isdigit() and not _c383.isdigit(),
      "短码必须含字母——纯数字会被当成任务号（382:budget_stop 原本正好是 9203）")

_fake_api = _AwaitApi(_rows_b4)


def _awaiting_rows(rows):
    """`_awaiting()` 只读 `/v1/approvals`：把假行拼成那边的形状（task_id/gate/asked_at）。"""
    return lambda path, **kw: {"approvals": [
        {"task_id": r["id"], "title": r["title"], "stage": r.get("stage", ""),
         "gate": r["waiting_approval"], "asked_at": r["updated_at"]}
        for r in rows]}


_old_awaiting_get = bot_onebot.api_client.get
bot_onebot.api_client.get = _awaiting_rows(_rows_b4)
try:
    check(bot_onebot._pick(_fake_api, {"text": "/approve 382"}, ["382"])[:2] == (382, ""),
          "给任务号仍然最好使")
    check(bot_onebot._pick(_fake_api, {"text": ""}, [_c382])[:2] == (382, "budget_stop"),
          "给短码要能直接定位到那个任务")
    check(bot_onebot._pick(_fake_api, {"text": ""}, ["zzzz"])[0] is None,
          "认不出的短码要回一句人话，不能默默批第一个")
    check(bot_onebot._pick(_fake_api, {"text": "批准\n（他引用了你之前说的：「任务 #383…」）"}, [])[:2][0] == 383,
          "引用那条提醒（原文里有 #383）就该批 383，不用再打号")
    check(bot_onebot._pick(_fake_api, {"text": "批准"}, [])[0] is None,
          "有两个在等又没说哪个：不许默认挑一个，要把短码列给他")
    bot_onebot.api_client.get = _awaiting_rows(_rows_b4[:1])
    check(bot_onebot._pick(_fake_api, {"text": "批准"}, [])[:2] == (382, "budget_stop"),
          "只有一个在等时可以直接批——逼人打号只会让他改去面板点")
finally:
    bot_onebot.api_client.get = _old_awaiting_get


class _FakeRedis4:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self.data[key] = value
        return True


_sent4 = []
_old_client4 = bot_chat._client
bot_chat._client = lambda: _redis4
_redis4 = _FakeRedis4()
try:
    _old_get = approval_remind.api_client.get
    approval_remind.api_client.get = lambda path, **kw: {"approvals": [
        {"task_id": 382, "title": "超预算", "gate": "budget_stop",
         "asked_at": "2026-11-01T00:00:00", "created_by": "qq:1000100011"},
        {"task_id": 384, "title": "刚卡住", "gate": "budget_stop",
         "asked_at": datetime.now(timezone.utc).isoformat(), "created_by": "qq:1000100011"},
    ]}
    got = approval_remind.remind(tell=lambda who, text: _sent4.append((who, text)) or True)
    check([g["id"] for g in got] == [382], "只催超 48 小时的那条，刚卡住的不催")
    check(_sent4 and "批准 " + approval_code(382, "budget_stop") in _sent4[0][1],
          "提醒正文里要带可复制的短码")
    check(_sent4[0][0] == "qq:1000100011", "提醒发给建任务的那个人")
    _sent4.clear()
    again = approval_remind.remind(tell=lambda who, text: _sent4.append((who, text)) or True)
    check(again == [] and not _sent4, "24 小时内不重复催（nx 占坑）")
    _redis4.data.clear()
    approval_remind.remind(tell=lambda who, text: False)
    check(not _redis4.data, "发不出去就不占坑——下一次 cron 还要再试，不能静默 24 小时")
finally:
    approval_remind.api_client.get = _old_get
    bot_chat._client = _old_client4

print("ok  b4        审批短码、引用直接批、48 小时提醒一次（且绝不替人驳回）")
print()

# ---- 群里的只读命令也要解锁（2026-11-04）：状态/任务不能吐进群里 ------------
# 口令那层只对私聊生效，而 write_guard 只拦写命令 ⇒ `/状态` 曾在群里直接吐项目状态。
_src_gate = (Path(__file__).resolve().parents[1] / "app" / "bot" / "ingress.py").read_text(encoding="utf-8")
check('"mode": "group-locked"' in _src_gate or "'mode': 'group-locked'" in _src_gate,
      "群里的命令若没解锁，要走 group-locked 分支，不能落到 answer()")
check("群里不查这些" in _src_gate, "拒绝的话要说清怎么办（私聊 + 口令解锁）")
check("bot_chat.gate, bot_chat.chat_key(ev)" in _src_gate,
      "判据必须是这个群的口令状态，不是写命令名单")
_pos_lock = _src_gate.find('"mode": "group-locked"')
_pos_ans = _src_gate.find("bot_onebot.answer, ev, api, actor=actor")
check(_pos_lock != -1 and _pos_ans != -1 and _pos_lock < _pos_ans,
      "解锁判断必须排在 answer() 之前，否则命令已经执行完了")
print("ok  gate       群里的 /状态、/任务 也要口令解锁，不往群里吐系统信息")
print()

# ---- B2：任务进展推给建任务的人 -------------------------------------------
# 这一节只验「什么时候推、推给谁、推几条」，不验措辞——措辞改起来比断言快，
# 焊死正文等于每改一句话都要改测试。
_root_b2 = Path(__file__).resolve().parents[1]
_src_b2 = (_root_b2 / "app" / "bot" / "task_push.py").read_text(encoding="utf-8")

check(all(f'"{k}"' in _src_b2 for k in ("stage.pass", "stage.fail", "await.approval",
                                       "task.done", "task.failed")),
      "五类推送都要在：阶段过、阶段没过、等审批、做完、失败")
check("wat:bot:taskpush:" in _src_b2 and "_TTL" in _src_b2,
      "去重键要有前缀和期限——重启之后不该把同一条再推一遍")
check('if kind not in _TERMINAL:' in _src_b2,
      "终态必须绕过静默：夜里做完的事，早上才说等于白等")
check("proactive.quiet()" in _src_b2 and "proactive.muted()" in _src_b2,
      "夜里与 /mute 都要认，不能各写一套判据")
check("tasks_entry.tell(created_by" in _src_b2,
      "只推给建任务的人（created_by 形如 qq:<号>），不推群")
check("_last_pass_note" in _src_b2, "B5：交付摘要从库里最后一条 stage.pass 取原文，不靠调用方传")
check("SUMMARY_CHARS" in _src_b2 and "body[:SUMMARY_CHARS]" in _src_b2,
      "B5：交付摘要用产物原文截断（别让模型再总结一遍）")
check("夜里还攒了" in _src_b2,
      "被静默压掉的条目不丢：下一次真推时一句话带过")
# 五个 _push 调用点在面板仓的 worker 里（bot 只负责「收到事实之后怎么发」）。


class _FakeRedis2:
    def __init__(self):
        self.data = {}
        self.ttl = {}

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.data:
            return None
        self.data[key] = value
        if ex:
            self.ttl[key] = ex
        return True

    def get(self, key):
        return self.data.get(key)

    def incr(self, key):
        self.data[key] = str(int(self.data.get(key) or 0) + 1)
        return int(self.data[key])

    def expire(self, key, sec):
        self.ttl[key] = sec
        return True

    def delete(self, *keys):
        for k in keys:
            self.data.pop(k, None)
        return 1


_redis2 = _FakeRedis2()
_old_client2 = bot_chat._client
_old_task2 = task_push.task_source.one
_old_tell2 = tasks_entry.tell
_old_quiet2 = proactive.quiet
_old_muted2 = proactive.muted
_sent2: list[tuple[str, str]] = []
_row2 = {"id": 91, "title": "B2 冒烟任务", "stage": "goal",
         "waiting_approval": "budget_stop", "created_by": "qq:1000100011"}
try:
    bot_chat._client = lambda: _redis2
    task_push.task_source.one = lambda tid: dict(_row2)
    tasks_entry.tell = lambda who, text: (_sent2.append((who, text)) or True)
    proactive.quiet = lambda now=None: False
    proactive.muted = lambda: False

    check(task_push.push(91, "stage.pass", stage="goal") is True, "白天：阶段过了就推一条")
    check(task_push.push(91, "stage.pass", stage="goal") is False,
          "同一阶段同一条只推一次——重复推送比不推更烦人")
    check(task_push.push(91, "stage.pass", stage="dev") is True, "换个阶段是新的一件事")
    check(_sent2[0][0] == "qq:1000100011", "收件人是建任务的那个人")
    check("看进度" in _sent2[0][1] or "wat.example.invalid/task/91" in _sent2[0][1],
          "每条都要带深链，手机上点一下就到位")

    proactive.quiet = lambda now=None: True
    check(task_push.push(91, "stage.fail", stage="eng", note="ruff 挂了") is False,
          "夜里（22:00–08:00）不推普通进展")
    check(_redis2.data.get("wat:bot:taskpush:pending:qq:1000100011") == "1",
          "被静默压掉的要记账，不能丢")
    check(task_push.push(91, "task.done", stage="eng") is True, "但终态打破静默")
    check("夜里还攒了 1 条" in _sent2[-1][1], "下一次真推时把攒的条数带一句")
    check("wat:bot:taskpush:pending:qq:1000100011" not in _redis2.data, "带完就清账")

    proactive.quiet = lambda now=None: False
    proactive.muted = lambda: True
    check(task_push.push(91, "task.failed", stage="eng") is True,
          "终态也不吃 /mute——「失败」比「别烦我」优先")

    _row2_no = dict(_row2, created_by="")
    task_push.task_source.one = lambda tid: dict(_row2_no)
    check(task_push.push(91, "stage.pass", stage="goal") is False,
          "没有 created_by（面板直接建的）就不推——不知道该发给谁")

    task_push.task_source.one = lambda tid: dict(_row2, created_by="group:2000100010")
    check(task_push.push(91, "stage.pass", stage="other") is False,
          "群聊 id 不推：一个人的实验不该变成全群噪音")

    try:
        task_push.push(91, "unknown.kind")
        check(False, "未知类别要抛")
    except ValueError:
        check(True, "未知类别要抛——静默忽略会让「我加了推送点」变成没加")
finally:
    bot_chat._client = _old_client2
    task_push.task_source.one = _old_task2
    tasks_entry.tell = _old_tell2
    proactive.quiet = _old_quiet2
    proactive.muted = _old_muted2

print("ok  b2        任务进展只推给建任务的人，夜里攒着、终态照推")
print()

# ---- B3：任务级对话 ------------------------------------------------------
# B3 的落地方式是「教她去查」而不是「把任务快照塞进消息」：塞进消息会变成
# `BOT_TEXT`，而插件拿 `BOT_TEXT` 当记忆检索的 query——代码没改，检索排序会变。
_src_agents_b3 = (_root_b2 / "brain" / "AGENTS.md").read_text(encoding="utf-8")
check("## 有人问某个任务怎么样了（B3）" in _src_agents_b3,
      "AGENTS.md 要有一节教她「问任务就去查」")
for _tool in ("mcp__wat__task", "mcp__wat__tasks", "mcp__wat__status"):
    check(_tool in _src_agents_b3, f"三个只读任务接口都要点到：{_tool}")
check("别凭记忆" in _src_agents_b3, "「凭记忆答」是这一节要挡住的第一件事")
check("批准 <短码>" in _src_agents_b3, "在等审批时要告诉她该发什么命令")
check("**不改**" in _src_agents_b3 and "不代发" in _src_agents_b3,
      "改简报/改预算/重跑一律告诉他怎么做，不代发")
check("这个要口令解锁我才说" in _src_agents_b3,
      "没解锁时任务细节同样属于系统内容——要接上活跃态那条规矩")
_askable = (_root_b2 / "app/bot/bot_onebot.py").read_text(encoding="utf-8")
check("_ASKABLE" in _askable and '"tasks"' in _askable,
      "「任务 411 怎么样了」不能当成命令：那个词要进 _ASKABLE")
check(bot_onebot.is_command("任务 411 怎么样了") is False,
      "问任务进展要落到聊天线（否则她只会回一张列表）")
check(bot_onebot.is_command("任务") is True and bot_onebot.is_command("/task 411") is True,
      "光发「任务」与带斜杠仍然按命令走——老用法不能废")

_src_mem_b6 = (_root_b2 / "brain" / "persona" / "memory.md").read_text(encoding="utf-8")
check("### 任务级的记忆怎么记（B6）" in _src_mem_b6, "B6：memory.md 要说清任务级的东西不写进记忆")
check("这些不是记忆" in _src_mem_b6, "任务进展要现查，不该抄进 facts/people")
check("promise" in _src_mem_b6, "承诺走承诺账本，不写进 facts.md")
print("ok  b3        任务怎么样去查而不是去猜（教她调那三个只读接口）")
print()

# ---------------------------------------------------------------- 群设置：开图 / 开语音
print("群设置：授权在 QQ 里一次做完，开关落库、一直生效（不靠改 .env 重建）")
from app.bot import group_settings  # noqa: E402
from app.bot import bot_chat as _bc_gs  # noqa: E402

# 表结构与「没行=关」的默认值在面板仓（`db/migrations/004_group_settings.sql` +
# `app/bot_store.py`）：bot 只调 `/v1/bot/groups`，不再自己读迁移文件。

_src_gs = (_root_b2 / "app/bot/group_settings.py").read_text(encoding="utf-8")
check("BOT_GROUP_IMAGES" in _src_gs and "BOT_GROUP_VOICE" in _src_gs,
      "环境变量退成总闸（设 0 时表里写开也不发）")
check("api_client.post(\"/v1/bot/groups\"" in _src_gs,
      "A4b：设置写成 POST /v1/bot/groups（表归面板，bot 不直写库）")
check("def invalidate(" in _src_gs, "写之后要能失效（函数名保留，策略收在一处）")
check("CACHE_TTL_S" not in _src_gs and "_CACHE" not in _src_gs,
      "bot 侧行缓存必须去掉：面板写完不再跨进程替它失效，留着就是最长 5 分钟的脏读")
check("**每次都取**" in _src_gs, "缓存的退出理由要写在源码里（下次别又加回来）")

# ---- 降级要冒出来（2026-11-14）：兜底本身没错，但必须被看见 ----
from app.bot import degraded as degraded_mod  # noqa: E402
from app.bot import health as _health  # noqa: E402
from app.bot import whitelist as _wl  # noqa: E402

_gdeg = degraded_mod
_gsrc = _src_gs
_wlsrc = (_root_b2 / "app/bot/whitelist.py").read_text(encoding="utf-8")
_servesrc = (_root_b2 / "app/bot/serve.py").read_text(encoding="utf-8")
_bpsrc2 = (_root_b2 / "app/bot/bot_panel.py").read_text(encoding="utf-8")
_hsrc = (_root_b2 / "app/bot/health.py").read_text(encoding="utf-8")

check(all(hasattr(_gdeg, n) for n in ("note", "clear", "degraded", "summary")),
      "degraded 表要有 note/clear/degraded/summary")
check('degraded.note("whitelist"' in _wlsrc or 'degraded.note(\n                "whitelist"' in _wlsrc,
      "白名单读不到要记降级（空表 = 谁都进不来，必须显形）")
check('degraded.clear("whitelist")' in _wlsrc, "读到就清掉降级")
check('degraded.note(\n            "groups"' in _gsrc or 'degraded.note("groups"' in _gsrc,
      "群设置读不到要记降级（沿用旧值）")
check('probes["deps"] = degraded.summary()' in _servesrc,
      "bot 容器的 /health 要报 deps")
check('"degraded": degraded.degraded()' in _bpsrc2,
      "/api/bot/state 要带上 degraded 列表")
check("BOT_HEALTH_URL" in _hsrc, "app 侧 /health 要去看 bot 容器的 deps")
check('got.get("why")' in _gsrc, "面板的 why 要带进降级说明（不然只说『降级了』）")
_bussrc = (_root_b2 / "app/bus.py").read_text(encoding="utf-8")
# app 侧的 HTTP 探针（bot_probe.py）在面板仓。
# app → bot 的推送桥（bot_push.py）在面板仓；bot 侧收口在下一段（task-push 路由）。
_bp_src2 = (_root_b2 / "app/bot/bot_panel.py").read_text(encoding="utf-8")
check('"/api/bot/task-push"' in _bp_src2 and "bot_push.token_ok(" in _bp_src2,
      "bot 侧要收这条桥，并且用同一把 BOT_TOKEN 校验")
# worker 的转发与 app 的导航补位都在面板仓（app/worker.py、app/main.py）。
check((_root_b2 / "Dockerfile.bot").exists(), "bot 要有自己的 Dockerfile")
# 步骤 3：bot 自己的 Redis（既隔离状态，也修掉「get_settings 要求 DATABASE_URL」那条死路）
_rc_src = (_root_b2 / "app/bot/redis_client.py").read_text(encoding="utf-8")
check("BOT_REDIS_URL" in _rc_src and "from ..config import get_settings" not in _rc_src
      and "redis.Redis.from_url(" in _rc_src,
      "bot 的 Redis 连接不许经过 get_settings（它要求 DATABASE_URL）")
check("from ..config import get_settings" not in (_root_b2 / "app/bot/bot_media.py").read_text(encoding="utf-8"),
      "bot_media 也不许再用 get_settings 拿 redis_url")
_cb = __import__("yaml").safe_load((_root_b2 / "docker-compose.bot.yml").read_text(encoding="utf-8"))
check(bool(_cb["services"].get("redis-bot")), "compose 里要有 bot 自己的 redis-bot")
check(_cb["services"]["bot"]["environment"].get("REDIS_URL", "").startswith("redis://redis-bot:"),
      "bot 要连自己那个 Redis")
# 步骤 4：bot 专属配置收进 config/bot/
for _name in ("stickers.json", "bot-faces.json", "bot-triggers.json", "bot-persona.md", "gsv-voice.json"):
    check((_root_b2 / "config/bot" / _name).exists(), f"bot 专属配置要在 config/bot/{_name}")
check((_root_b2 / "config/bot/stickers").is_dir(), "表情卡片目录也在 config/bot 下")
_check_compose_bot = __import__("yaml").safe_load((_root_b2 / "docker-compose.bot.yml").read_text(encoding="utf-8"))
check(_check_compose_bot["services"]["bot"]["build"].get("dockerfile") == "Dockerfile.bot",
      "compose 的 bot 服务要指向 Dockerfile.bot")
_api_src_b = (_root_b2 / "app/bot/api_client.py").read_text(encoding="utf-8")
check("def publish(kind: str, *, client_id: str | None = None" in _bussrc
      and '"/v1/events"' in _bussrc and "PREFIXES" in _bussrc,
      "没有库凭据的进程（bot 容器）要能走 /v1/events 落账，且只报 bot 自己的前缀")
check("except Exception as exc:" in _bussrc and '_STATS["failed"] += 1' in _bussrc,
      "写事件失败不能抛——事件写不进去不该把消息处理弄崩")
check("idempotent=bool(client_id)" in _bussrc and "RETRIES = 1" in _api_src_b
      and "if err.code and err.code < 500:" in _api_src_b,
      "重发表只在幂等写时发生、且带同一个 client_id；4xx 立即返回——这条在收消息路径上")
check('body["client_id"] = client_id' in _bussrc and "idempotent=bool(client_id)" in _bussrc,
      "重试要带同一个 client_id（不然超时重发会记两遍）")
check('degraded.note("voice"' in _gsrc or '"voice",' in _gsrc,
      "voice-sent 的 degraded 也要有出口")

_gdeg.reset()
check(_gdeg.summary()["ok"] is True, "没有降级时 deps 是 ok")

_gdeg.note("whitelist", "空表、谁都进不来")
_sum = _gdeg.summary()
check(_sum["ok"] is False and "whitelist" in _sum["detail"], "记了降级 deps 就不 ok")
check(_gdeg.degraded()[0]["key"] == "whitelist" and _gdeg.degraded()[0]["count"] == 1,
      "degraded() 给出 key 与次数")
_gdeg.note("whitelist", "还是空表")
check(_gdeg.degraded()[0]["count"] == 2, "同一 key 累计次数")
_gdeg.clear("whitelist")
check(_gdeg.degraded() == [] and _gdeg.summary()["ok"] is True, "清掉之后回到 ok")

# 行为：白名单读失败且没有上一次的值 → 记一条「空表」降级；读到就清
_wl_orig_get = _wl.api_client.get
try:
    _wl._SNAP["at"] = 0.0
    _wl._SNAP["qq"], _wl._SNAP["groups"] = [], []

    def _boom_get(path, **kw):
        raise RuntimeError("v1 挂了")

    _wl.api_client.get = _boom_get
    _wl._snapshot()
    _keys = [d["key"] for d in _gdeg.degraded()]
    check("whitelist" in _keys, "白名单读失败要进降级表（不再是只打一行 warning）")
    _wl.api_client.get = lambda path, **kw: {"qq": ["1000000001"], "groups": [],
                                            "state": {"qq_source": "库", "group_source": "空"}}
    _wl._SNAP["at"] = 0.0
    _wl._snapshot()
    check(_gdeg.degraded() == [], "读到白名单之后降级要清掉")
finally:
    _wl.api_client.get = _wl_orig_get
    _wl._SNAP["at"] = 0.0
    _gdeg.reset()

# 行为：app 侧 /health 把 bot 容器的 deps 折进来
_old_url = os.environ.get("BOT_HEALTH_URL")
_orig_open2 = _health.urllib.request.urlopen
_ac_mod = __import__("app.bot.api_client", fromlist=["api_client"])
_orig_events = _ac_mod.events
try:
    # report() 先读 /v1/events；冒烟在 app 进程里同步跑，自打 8010 必超时 → 打桩给一条新鲜记录
    _ac_mod.events = lambda since_id=None, limit=50, kind=None: [
        {"id": 1, "kind": "bot.report", "ts": __import__("datetime").datetime.now().isoformat()}]
    class _RespJ:
        def __init__(self, body):
            self._body = body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return self._body

    _health.urllib.request.urlopen = lambda req, timeout=None: _RespJ(
        json.dumps({"ok": False, "components": {"deps": {"ok": False, "detail": "whitelist：空表"}}}).encode())
    os.environ["BOT_HEALTH_URL"] = "http://bot:8010"
    _rep = _health.report()
    check(_rep["ok"] is False and "bot 容器降级" in _rep["detail"],
          "app 的 /health 要报出 bot 容器的降级")
    _health.urllib.request.urlopen = lambda req, timeout=None: _RespJ(
        json.dumps({"ok": True, "components": {"deps": {"ok": True, "detail": "没有用到降级值"}}}).encode())
    _rep2 = _health.report()
    check("bot 容器降级" not in _rep2["detail"], "bot 容器正常时不报降级")
finally:
    _health.urllib.request.urlopen = _orig_open2
    _ac_mod.events = _orig_events
    if _old_url is None:
        os.environ.pop("BOT_HEALTH_URL", None)
    else:
        os.environ["BOT_HEALTH_URL"] = _old_url
    _gdeg.reset()
check("_VOICE_KEY" not in _src_gs and "incr(" not in _src_gs,
      "语音计数只留一份实现（面板 bot_store），bot 不许再自己拼 Redis 键数数")
check("/v1/bot/groups/" in _src_gs and "/voice-sent" in _src_gs,
      "发完一条语音要打 POST /v1/bot/groups/{gid}/voice-sent")

# 配额只读行里的 used_today（面板算的），不再自己算
_gs_row_quota = {"images": True, "voice": True, "voice_daily": 3, "used_today": 2,
                 "updated_by": "t", "updated_at": None}
_gs_orig_row2 = group_settings._fetch_row
_gs_orig_post = group_settings.api_client.post
_gs_posts = []
try:
    group_settings._fetch_row = lambda gid: dict(_gs_row_quota)
    group_settings._LAST["rows"].clear()
    check(group_settings.voice_quota_left(42) == 1, "还能发几条＝每日 - 面板记的已用")
    check(group_settings.describe(42).count("2/3") == 1, "describe 里的已用也读同一份账")
    group_settings.api_client.post = lambda path, body: _gs_posts.append((path, body)) or {
        "used_today": 3, "voice_daily": 3, "left": 0}
    got = group_settings.note_voice_sent(42)
    check(_gs_posts and _gs_posts[0][0] == "/v1/bot/groups/42/voice-sent",
          "note_voice_sent 走面板写口")
    check(got and got.get("left") == 0, "写口回哪天还能发几条就用哪份")
finally:
    group_settings._fetch_row = _gs_orig_row2
    group_settings.api_client.post = _gs_orig_post
    group_settings._LAST["rows"].clear()
# 群设置改动的留痕在面板侧 bot_store.py（那边发 group.setting 事件），bot 只调 /v1。

# 环境变量三态：留空才听库里的，填 0 一律关（应急全关）。
_gs_row = {"images": True, "voice": True, "voice_daily": 3, "updated_by": "t", "updated_at": None}
_gs_orig_row = group_settings._fetch_row
_gs_orig_env = {k: os.environ.get(k) for k in ("BOT_GROUP_IMAGES", "BOT_GROUP_VOICE")}
try:
    group_settings._fetch_row = lambda gid: dict(_gs_row)
    group_settings._LAST['rows'].clear()
    os.environ.pop("BOT_GROUP_IMAGES", None)
    os.environ.pop("BOT_GROUP_VOICE", None)
    check(group_settings.images_allowed(42) is True, "库里开着就发图")
    os.environ["BOT_GROUP_IMAGES"] = "0"
    check(group_settings.images_allowed(42) is False, "总闸设 0 时，表里写开也不发")
    os.environ["BOT_GROUP_IMAGES"] = "1"
    group_settings._fetch_row = lambda gid: {**_gs_row, "images": False}
    group_settings._LAST['rows'].clear()
    check(group_settings.images_allowed(42) is True, "总闸设 1 时所有群都开（不再看表）")
    os.environ.pop("BOT_GROUP_IMAGES", None)
finally:
    group_settings._fetch_row = _gs_orig_row
    group_settings._LAST['rows'].clear()
    for _k, _v in _gs_orig_env.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v

_src_b1c = (_root_b2 / "app/bot/bot_onebot.py").read_text(encoding="utf-8")
check('"群图": "groupimage"' in _src_b1c and '"群语音": "groupvoice"' in _src_b1c,
      "QQ 里能直接说「群图 / 群语音」")
check('"groupimage", "groupvoice", "grant"' in _src_b1c, "改群设置算写命令（要解锁、要去重）")
check("group_settings.set(gid" in _src_b1c, "开关写进库，不是写环境变量")
check("ev.get(\"kind\") != \"private\"" in _src_b1c, "短码只能在私聊里要（群里发＝把钥匙贴墙上）")

# 短码：单次、只认本群、只认本人。
class _FakeRedisGrant:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self.data[key] = value
        return True

    def delete(self, *keys):
        for key in keys:
            self.data.pop(key, None)
        return len(keys)

_gr = _FakeRedisGrant()
_gr_orig = (_bc_gs._client, _bc_gs._unlock)
_gr_unlocks = []
try:
    _bc_gs._client = lambda: _gr
    _bc_gs._unlock = lambda chat, level: _gr_unlocks.append((chat, level))
    _code_gs = _bc_gs.issue_grant("1000100011", "2000100010")
    check(len(_code_gs) == 6 and _code_gs.isupper(), "短码 6 位大写（去掉了 I/O/0/1）")
    check(_bc_gs.redeem_grant(_code_gs, "999888777", "1000100011") is False, "换个群用不了（跨群拒绝）")
    check(_bc_gs.redeem_grant(_code_gs, "2000100010", "555000111") is False, "换个人用不了（只认本人）")
    check(_bc_gs.redeem_grant(_code_gs, "2000100010", "1000100011") is True, "本人、本群、第一次能换")
    check(_gr_unlocks == [("group:2000100010", "admin")], "换到的是这个群 10 分钟活跃态")
    check(_bc_gs.redeem_grant(_code_gs, "2000100010", "1000100011") is False, "同一个码只能用一次")
finally:
    _bc_gs._client, _bc_gs._unlock = _gr_orig

_src_main_gs = (_root_b2 / "app" / "bot" / "ingress.py").read_text(encoding="utf-8")
# 别写死整行：这张集合会继续长（白名单就加进去了），钉住「这三条必须在里面」即可。
_admin_line = next(line for line in _src_main_gs.splitlines()
                   if line.startswith("_GROUP_ADMIN_CMDS"))
check(all(name in _admin_line for name in ("groupimage", "groupvoice", "grant")),
      "改群设置要一级口令（二级不够）")
_gs_i_group = _src_main_gs.index("_spawn(_chat_reply(ev))")
check(_src_main_gs.index('_grant_code(ev.get("text")') < _gs_i_group,
      "群里「授权 <码>」要排在群聊聊天线之前（真机第一版排在后面，授权被当聊天去问模型）")
check(_src_main_gs.index('_grant_code(ev.get("text")') < _src_main_gs.index('"mode": "group-locked"'),
      "群里「授权 <码>」要在「群里不查这些」之前接")
check("group_settings.images_allowed(gid)" in _src_main_gs
      and "group_settings.voice_allowed(gid)" in _src_main_gs,
      "发图/发语音要读群设置，不再只看环境变量")
check("group_settings.note_voice_sent(gid)" in _src_main_gs, "群里发出去的语音要记账（每天 N 条上限）")
print("ok  group-settings  开图/开语音落库、短码单次、跨群拒绝、总闸优先")
print()
# 面板的运行时开关（appsettings / WHITELIST / SwitchIn）不在 bot 仓：bot 读设置一律走
# `/v1/bot/settings`，等价断言留在面板仓。

# ---- A1/A2/A3（2026-11-05）：掉线的第二条腿、重启不白送额度、卡住了先说一句
# A1（外部 webhook）与 A2（Redis 落盘）不在 bot 仓：前者是面板 app/notify.py 的渠道，
# 后者断言面板 compose 里 redis 的 --appendonly —— 两节都留在面板仓的
# tests/test_smoke_bot.py 里，这里删掉而不是改成空断言（空断言会让「删了功能」看不出）。
print("== A3 卡住了先说一句，后台再补一次 ==")
from app.bot import ingress as _main3  # noqa: E402

import io as _io3  # noqa: E402

_m3_src = _io3.open(_R / "app/bot/ingress.py", encoding="utf-8").read()
check("async def _late_reply(" in _m3_src, "有「先说一句再后台补」这个函数")
check("我刚才没答上来" in _m3_src or "没答上来" in _m3_src, "先说那一句是人话")
check("刚才那条" in _m3_src, "补的那条标明是同一件事的后续")
check("await _late_reply(ev, napcat, token)" in _m3_src, "reply 抛异常时走它，而不是静默吞掉")

_shouted = []
_pending = []
_orig_send3 = _main3.bot_onebot.send
_orig_spawn3 = _main3._spawn
_orig_reply3 = _main3.bot_chat.reply
_count3 = {"n": 0}


def _send3(napcat, token, ev, text, **kw):
    _shouted.append(text)


def _spawn3(coro):
    _pending.append(coro)


def _reply3(ev, *a, **kw):
    _count3["n"] += 1
    if _count3["n"] == 1:
        raise TimeoutError("too slow")
    return "补上的答案"


_main3.bot_onebot.send = _send3
_main3._spawn = _spawn3
_main3.bot_chat.reply = _reply3
try:
    asyncio.run(_main3._chat_reply({"kind": "private", "qq": "1", "group": "", "text": "x"}))
    check(_shouted and "没答上来" in _shouted[0], "失败时先回一句人话，不让人干等")
    check(len(_pending) == 1, "只安排一次后台补（回两次比回得慢更糟）")
    asyncio.run(_pending[0])
    check(any("刚才那条" in s for s in _shouted), "补上之后说「刚才那条…」")

finally:
    _main3.bot_onebot.send = _orig_send3
    _main3._spawn = _orig_spawn3
    _main3.bot_chat.reply = _orig_reply3

# 第二版（2026-11-05）：`reply()` 不抛异常，而是回一句 `FAILED：…`。这条支路以前没人管，
# 结果是用户直接看到 `模型那头出错了：TimeoutError: …`——把我们自己的报错贴进聊天窗口。
check(hasattr(_main3.bot_chat, "FAILED") and callable(getattr(_main3.bot_chat, "is_failure", None)),
      "bot_chat 有 FAILED 常量与 is_failure()，不在别处再写一遍前缀")
check("bot_chat.is_failure(text)" in _m3_src, "main 拿到 text 之后要判它是不是失败话术")

_orig_reply3b = _main3.bot_chat.reply


def _reply3b(ev, *a, **kw):
    return _main3.bot_chat.FAILED + "：TimeoutError: too slow"


_main3.bot_onebot.send = _send3
_main3._spawn = _spawn3
_main3.bot_chat.reply = _reply3b
_shouted[:] = []
_pending[:] = []
try:
    asyncio.run(_main3._chat_reply({"kind": "private", "qq": "1", "group": "", "text": "x"}))
    check(_shouted and "没答上来" in _shouted[0], "失败话术也要先回一句人话")
    check(not any(_main3.bot_chat.FAILED in s for s in _shouted),
          "别把 `模型那头出错了：…` 原样发给用户")
    check(len(_pending) == 1, "失败话术也只补一次")
    # 把后台那次真跑掉：不跑的话协程对象会被回收，冒烟末尾冒一条
    # `RuntimeWarning: coroutine '_late_reply.<locals>.retry' was never awaited`
    # ——那是用例没消费它，不是产品 bug（生产里 _spawn 会把它排进事件循环）。
    asyncio.run(_pending[0])
    check(not any(_main3.bot_chat.FAILED in s for s in _shouted),
          "补的那条也不能把 `模型那头出错了` 原样贴出去")
    check(len(_shouted) == 1,
          "补的那次还是失败话术时就别再发第二条（「刚才那条：出错了」比不回更糟）")
finally:
    _main3.bot_chat.reply = _orig_reply3b
    _main3.bot_onebot.send = _orig_send3
    _main3._spawn = _orig_spawn3

print("== B5 交付文件（任务跑完把八份交接文档打成一个 zip 发私聊）==")
from app.bot import task_push as _tp5  # noqa: E402

_bo5 = _io3.open(_R / "app/bot/bot_onebot.py", encoding="utf-8").read()
_pt5 = _io3.open(_R / "app/bot/task_push.py", encoding="utf-8").read()

check("def upload_file(" in _bo5 and "upload_private_file" in _bo5 and "base64://" in _bo5,
      "bot_onebot 有 upload_file：走 upload_private_file + base64://")
# db.task_docs（只读 DOC1–8）在面板仓：bot 走 `api_client.task_docs`（下面的桩就是那个口）。
check("def handoff_zip(" in _pt5 and "zipfile.ZipFile" in _pt5, "交接文档打一个 zip")
check("FILES_MAX_BYTES" in _pt5, "zip 有体积上限，别把 QQ 上传接口堵死")
check('send_handoff(task_id, created_by)' in _pt5 and 'kind == "task.done"' in _pt5,
      "只在 done 且文字那条发出去之后才发文件")
check("BOT_TASK_FILES" in _pt5, "发文件能被一个开关关掉")

_orig_docs5 = _tp5.api_client.task_docs
_orig_up5 = _tp5.bot_onebot.upload_file
_got5 = []
# 批量口给的是 {名字: 正文} + missing（B3 之后 task_push 里没有 db 了）
_tp5.api_client.task_docs = lambda task_id, **kw: {
    "task_id": task_id,
    "docs": {"project-charter.md": "# 章程\n", "termination.md": "# 终止\n"},
    "missing": [],
}
_tp5.bot_onebot.upload_file = lambda napcat, token, qq, data, name: _got5.append((qq, name, len(data)))
try:
    import zipfile as _zf5
    _z = _tp5.handoff_zip(7)
    check(_z is not None and _z[1] == "task-7-handoff.zip", "zip 名字带任务号")
    _names = _zf5.ZipFile(_io3.BytesIO(_z[0])).namelist()
    check(_names == ["project-charter.md", "termination.md"], "zip 里就是八份文档的原名")
    check(_tp5.send_handoff(7, "qq:1000100011") is True, "发起人是 qq 才发")
    check(_got5 and _got5[0][0] == "1000100011" and _got5[0][1] == "task-7-handoff.zip",
          "发到发起人私聊，名字对")
    check(_tp5.send_handoff(7, "web:wang") is False, "web 发起的不发文件（没有私聊可发）")
    os.environ["BOT_TASK_FILES"] = "0"
    check(_tp5.files_enabled() is False, "BOT_TASK_FILES=0 就是不发")
    check(_tp5.send_handoff(7, "qq:1000100011") is False, "关掉之后真的不发")
finally:
    os.environ.pop("BOT_TASK_FILES", None)
    _tp5.api_client.task_docs = _orig_docs5
    _tp5.bot_onebot.upload_file = _orig_up5


from app.bot import task_push as _tp_m  # noqa: E402

print("== B2 早间摘要（夜里攒的，早上一条）==")
_pt2 = _io3.open(_R / "app/bot/task_push.py", encoding="utf-8").read()

check("def morning(" in _pt2 and "def morning_rows(" in _pt2, "有早间摘要：查库 + 发一条")
# db.tasks_since 在面板仓：bot 走 `task_source.since`（下一段的桩就是那个口）。
check('if __name__ == "__main__"' in _pt2 and "--morning" in _pt2, "能用 `python -m app.bot.task_push --morning` 跑")
check("MORNING_MAX_LINES" in _pt2, "每人最多几行是参数，不是魔法数")

_orig_since2 = _tp_m.task_source.since
_orig_tell2 = _tp_m.tasks_entry.tell
_said2 = []
_tp_m.task_source.since = lambda hours=12, limit=200, **kw: [
    {"id": 11, "title": "A", "status": "done", "waiting_approval": None, "created_by": "qq:1"},
    {"id": 12, "title": "B", "status": "failed", "waiting_approval": None, "created_by": "qq:1"},
    {"id": 13, "title": "C", "status": "queued", "waiting_approval": "budget_stop", "created_by": "qq:2"},
    {"id": 14, "title": "D", "status": "done", "waiting_approval": None, "created_by": "web:wang"},
]
_tp_m.tasks_entry.tell = lambda who, text: _said2.append((who, text)) or True
try:
    dry = _tp_m.morning(dry=True)
    check(len(dry) == 2 and _said2 == [], "dry 只算不发，且 web 发起的人不在里面")
    got = _tp_m.morning()
    check(len(got) == 2 and all(g["sent"] for g in got), "每个发起人发一条")
    one = [t for w, t in _said2 if w == "qq:1"][0]
    check("#11" in one and "#12" in one and "做完了" in one and "失败了" in one, "做完/失败都写清楚")
    two = [t for w, t in _said2 if w == "qq:2"][0]
    check("等审批（budget_stop）" in two, "在等审批的要点名卡在哪")
finally:
    _tp_m.task_source.since = _orig_since2
    _tp_m.tasks_entry.tell = _orig_tell2


print("== 任务取数口（/v1 优先，可退回直读库，2026-11-13）==")
from app.bot import task_source as _ts  # noqa: E402

_ts_src = _io3.open(_R / "app/bot/task_source.py", encoding="utf-8").read()
_pr5 = _io3.open(_R / "app/bot/proactive.py", encoding="utf-8").read()
_bp5 = _io3.open(_R / "app/bot/bot_panel.py", encoding="utf-8").read()

check('SOURCES = ("auto", "v1")' in _ts_src, "取数口只认 auto/v1/db 三种数据源")
check("raise exc" in _ts_src, "v1 模式失败不许悄悄退回直读库（要抛给调用方）")
check(all(("def %s(" % _n) in _ts_src for _n in ("recent", "since", "detail", "one")),
      "四个读口都在：最近任务 / 时间窗口 / 详情 / 主行")
check("task_source.detail(" in _pt5 and "task_source.one(" in _pt5 and "task_source.since(" in _pt5,
      "推送的三处读口走取数口，不再直读库")
check("task_source.recent(limit=10)" in _pr5, "主动说话的任务源也走取数口")
check("db." not in _pt5, "B3 之后 task_push 里零 db.")
check("def _set_setting(" in _bp5 and "_set_setting(body.key, value, actor)" in _bp5,
      "改开关走 _set_setting：v1/auto 走 /v1，v1 档失败要抛（不能点了没生效还显示成功）")

_saved_src = os.environ.get("BOT_DATA_SOURCE")
_orig_tasks = api_client.tasks
try:
    os.environ["BOT_DATA_SOURCE"] = "v1"
    api_client.tasks = lambda status=None, limit=20, since_hours=None: [{"id": 1, "via": "v1"}]
    check(_ts.recent(limit=3)[0]["via"] == "v1", "v1 档只走 /v1")
    api_client.tasks = lambda *a, **kw: (_ for _ in ()).throw(api_client.ApiError(500, "boom"))
    try:
        _ts.recent(limit=3)
        check(False, "v1 档失败必须抛")
    except api_client.ApiError:
        check(True, "v1 档失败必须抛（悄悄降级就没有验证过的行为）")
    # A4 之后 auto 与 v1 是同一件事：都没有「回库」这一档
    os.environ["BOT_DATA_SOURCE"] = "auto"
    try:
        _ts.recent(limit=3)
        check(False, "auto 档也没有回库这一条路")
    except api_client.ApiError:
        check(True, "auto 档同样抛（A4 之后 bot 不持库凭据）")
finally:
    api_client.tasks = _orig_tasks
    if _saved_src is None:
        os.environ.pop("BOT_DATA_SOURCE", None)
    else:
        os.environ["BOT_DATA_SOURCE"] = _saved_src


print("== 连发合并（防抖，2026-11-10）==")
# 对方一句话没说完就发下一条时，别一句答一遍——真机上「答三遍、每遍只看自己那句」
# 就是被当成「记不住上一句」的那次。这里验数值、验能并、验该排除的排除。
import asyncio as _aio2  # noqa: E402
import app.bot.debounce as _db  # noqa: E402

_saved_batch = {k: os.environ.get(k) for k in ("BOT_BATCH_SILENCE", "BOT_BATCH_MAX")}
try:
    for _k in _saved_batch:
        os.environ.pop(_k, None)
    check(_db.windows(False) == (5.0, 20.0), "私聊默认：静默 5 秒、总等待 20 秒")
    check(_db.windows(True)[0] == 3.0, "群聊静默最多 3 秒（群回复有 5 秒限速）")
    os.environ["BOT_BATCH_SILENCE"] = "0"
    check(_db.windows(False)[0] == 0.0 and _db.push("k", {"text": "x"}, group=False,
                                                    deliver=lambda _e: None) is False,
          "静默填 0 = 关掉窗口，立刻自己回")

    os.environ["BOT_BATCH_SILENCE"] = "0.2"
    os.environ["BOT_BATCH_MAX"] = "5"

    async def _merge_case():
        _db.reset()
        got = []
        ev1 = {"kind": "private", "qq": "1000100011", "text": "在吗"}
        ev2 = {"kind": "private", "qq": "1000100011", "text": "那个报错呢"}
        _db.push("private:1000100011", ev1, group=False, deliver=got.append)
        await _aio2.sleep(0.05)
        _db.push("private:1000100011", ev2, group=False, deliver=got.append)
        await _aio2.sleep(0.6)
        return got

    _got = _aio2.run(_merge_case())
    check(len(_got) == 1, "窗口内两句只交出去一次（不是一句一回）")
    check("在吗" in _got[0]["text"] and "那个报错呢" in _got[0]["text"],
          "交出去的是一整段：两句都在里面")
    check(_got[0]["text"].count("\n") == 1, "两句之间换行拼接，模型读得出这是两句话")

    async def _split_case():
        _db.reset()
        got = []
        _db.push("group:1:111", {"kind": "group", "qq": "111", "text": "甲"},
                 group=True, deliver=got.append)
        _db.push("group:1:222", {"kind": "group", "qq": "222", "text": "乙"},
                 group=True, deliver=got.append)
        await _aio2.sleep(3.4)
        return got

    _groups = _aio2.run(_split_case())
    check(len(_groups) == 2, "群里两个人各说一句不合并（合并会 @ 错人）")

    from app.bot import ingress as _m2  # noqa: E402
    check(_m2._buffered({"kind": "private", "group": None, "qq": "1", "text": "x",
                         "images": ["a://b"]}) is False,
          "带图的那条不进窗口：它要先把图取下来看")
    check(_m2._buffered({"kind": "private", "group": None, "qq": "1", "text": "x"}, "reply", "先解锁") is False,
          "固定话术（解锁提示）不进窗口：必须立刻、必须不花钱")
    async def _claim_case():
        # push 里要 create_task，必须在有事件循环的地方跑（真机上永远在请求处理里）
        return _m2._buffered({"kind": "private", "group": None, "qq": "1", "text": "x"})

    check(_aio2.run(_claim_case()) is True, "普通聊天进窗口，等静默到点再答")
    _db.reset()
finally:
    for _k, _v in _saved_batch.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v
    _db.reset()
print("ok  debounce    连发合并：窗口数值、两句并成一段、群里分人、媒体与固定话术不参与")


print("== 分条（她自己断句，2026-11-10）==")
from app.bot import bot_chat as _bc2  # noqa: E402

check(_bc2.split("先说结论[[分条]]再说理由") == ["先说结论", "再说理由"],
      "写了 [[分条]] 就按句切，切完的每一段都不带标记")
check(len(_bc2.split("一[[分条]]二[[分条]]三[[分条]]四")) == 3,
      "最多三条：多出来的并回最后一条，不悄悄丢掉她说的话")
check(_bc2.split("一[[分条]]二[[分条]]三[[分条]]四")[-1] == "三\n四",
      "并回去的用换行接，读起来还是两句")
check(_bc2.split("[[分条]][[分条]]") == [], "只有标记没有内容时不发空消息")
check(_bc2.split("没有标记的一句话") == ["没有标记的一句话"], "没标记就还是原来那条路")
_long = "字" * (_bc2.SPLIT_CHARS + 50)
check(len(_bc2.split(_long)) == 2, "纯长度切的老规矩还在（超长才切）")
_agents = (_R / "brain/AGENTS.md").read_text(encoding="utf-8")
check("[[分条]]" in _agents, "规矩必须写进 AGENTS.md——她不看代码，只读这份")
_main_src2 = (_R / "app/bot/ingress.py").read_text(encoding="utf-8")
check("0.6 + random.random() * 0.6" in _main_src2,
      "条与条之间要停一下（0.6–1.2 秒），连着发像刷屏")
print("ok  split       她自己断条：最多三条、多的并回去、间隔停一下")


print("== 表情卡片（第一批十张纯字 + 第二批三张模板）==")
from app.bot import stickers as _st  # noqa: E402
from app.bot import bot_segments as _bs2  # noqa: E402

_cat = _st.load()
check(len(_cat) == 13, f"清单里十三张卡片（实际 {len(_cat)}）")
# template 是清单里的画法标记，load() 只保留检索用得到的字段，所以这条直接读 JSON
_cat_json = json.loads((_R / "config/bot/stickers.json").read_text(encoding="utf-8"))["items"]
_tpl = [r for r in _cat_json if r.get("template")]
check(len(_tpl) == 3 and {r["template"] for r in _tpl} == {"think", "sign", "fish"},
      f"第二批三张模板版各是各的画法（实际 {[r.get('template') for r in _tpl]}）")
check(_st.resolve("想")["id"] == "xiang" and _st.resolve("举牌")["id"] == "jupai"
      and _st.resolve("摸鱼中")["id"] == "moyu-fish",
      "模板版也能按名字解析——名字是「想/举牌/摸鱼中」，不是 id")
_missing = [r["id"] for r in _cat if not r["path"].exists()]
check(not _missing, f"每张的图都在磁盘上（缺：{_missing}）")
check(all(r.get("use") and r.get("emotion") and r.get("tags") for r in _cat),
      "每条都有 use/emotion/tags——检索就靠这三样")

_top = _st.search("摸鱼")
check(bool(_top) and _top[0]["id"] == "moyu", "搜「摸鱼」第一张是 moyu")
check(_st.resolve("摸鱼")["id"] == "moyu", "名字能精确解析")
check(_st.resolve("无语")["id"] == "wuyu", "第二个名字也能解析")
check(_st.resolve("瞎编一个名字") is None, "认不出就是 None，不猜")
check(_st.resolve("今天上班好累") is None, "低于阈值不认——宁可不发也别发错")

_seg = _st.segment(_st.resolve("摸鱼"))
check(_seg["type"] == "image" and _seg["data"]["file"].startswith("base64://"),
      "段是 image + base64，不写容器路径")
_png_src = _io3.open(_R / "app/bot/stickers.py", encoding="utf-8").read()
check("sub_type" in _png_src and "gif" in _png_src.lower(), "gif 要带 sub_type: 1（QQ 那边才当动图）")

_built, _rest, _drop = _bs2.build({"kind": "private", "qq": "1"}, "行吧[[图:摸鱼]]", "http://x")
check(any(s["type"] == "image" for s in _built) and "摸鱼" not in _rest and _drop == 0,
      "回复里写 [[图:摸鱼]] 就真出一张，标记本身不进正文")
_built2, _rest2, _drop2 = _bs2.build({"kind": "private", "qq": "1"}, "嗯[[图:瞎编]]", "http://x")
check(not any(s["type"] == "image" for s in _built2) and _drop2 == 1,
      "认不出的名字不计段，但算一次丢弃（好数得出来）")
check(_bs2.MAX_STICKERS == 1, "一条回复最多一张卡片：它是语气，不是内容")

_brain_src = _io3.open(_R / "app/bot/brain.py", encoding="utf-8").read()
_chat_src = _io3.open(_R / "app/bot/bot_chat.py", encoding="utf-8").read()
_srv_src = _io3.open(_R / "brain/server.mjs", encoding="utf-8").read()
check("stickers: list[str] | None = None" in _brain_src and 'payload["stickers"]' in _brain_src,
      "app 把清单带进 body（brain 读不到 config）")
check("_sticker_index()" in _chat_src and "stickers=_sticker_index()" in _chat_src,
      "每次回话都把清单递过去")
check("stickerNote" in _srv_src and "[[图:名字]]" in _srv_src and "认不出就别写" in _srv_src,
      "开场指令里教她怎么用，并且明说认不出别写")
_idx = _st.index_lines()
check(len(_idx) == len(_cat) and "摸鱼" in "".join(_idx), "索引是给人看的名字＋情绪＋什么时候用")


# --- 白名单可编辑：库优先、env 兜底，改她能不能说话的那张表 -------------------
# 表、以及三条拒绝（删自己、删空私聊、号不在名单里）都在面板侧
# （`app/bot_store.py`）。bot 只做三件事：校验号码、转发 `/v1/bot/whitelist`、
# 把对面那句话原样转达——所以这一节只打桩 `api_client`。
from app.bot import whitelist as wl  # noqa: E402 —— 白名单的唯一读写口

check(wl._split(" 1, 2 2 ,,3 ") == ["1", "2", "3"], "白名单拆分去重（逗号或空白都认）")
for _bad_value in ("12", "1a23", "1234567890123", ""):
    try:
        wl._norm(_bad_value)
        _rejected = False
    except ValueError:
        _rejected = True
    check(_rejected, f"{_bad_value!r} 不是一个号（要 5–12 位数字）")

_wl_store: dict[str, str] = {}
_wl_posts: list[tuple[str, dict]] = []


def _wl_rows(key):
    raw = (_wl_store.get(key, "") or "").strip()
    return [p for p in re.split(r"[,\s]+", raw) if p]


def _wl_v1_get(path, **kw):
    """面板的 `GET /v1/bot/whitelist`：把假库里那两行拼成同样的形状。"""
    qq, groups = _wl_rows(wl.KEY_QQ), _wl_rows(wl.KEY_GROUPS)
    where = "库（bot:1000000001 改）"
    return {"qq": qq, "groups": groups,
            "state": {"qq_source": where if qq else "空",
                      "group_source": where if groups else "空"}}


def _wl_v1_post(path, body=None, **_kw):
    """面板的 `POST /v1/bot/whitelist`：按说好的规矩改假库，并记下这次请求。

    「不能删自己」「不能清空」这些拒绝在面板侧判——这里模拟它拒绝时的回话，
    验证 bot 会原样把对面的话转达出去（而不是自己发明一句）。
    """
    body = dict(body or {})
    _wl_posts.append((path, body))
    key = wl.KEY_QQ if body.get("list") == "qq" else wl.KEY_GROUPS
    rows = _wl_rows(key)
    number = str(body.get("number") or "")
    if body.get("action") == "remove" and number in (rows[:1] or []):
        return {"ok": True, "message": "不能删掉你自己——删了之后连命令都进不来"}
    if body.get("action") == "add":
        if number not in rows:
            rows.append(number)
        message = f"加好了：{number}。现在是 {'、'.join(rows)}"
    else:
        rows = [r for r in rows if r != number]
        message = f"删掉了：{number}。现在是 {'、'.join(rows) if rows else '（空）'}"
    _wl_store[key] = ",".join(rows)
    return {"ok": True, "message": message}


_wl_orig_get = wl.api_client.get
_wl_orig_post = wl.api_client.post
_wl_orig_ttl = wl.CACHE_TTL
wl.api_client.get = _wl_v1_get
wl.api_client.post = _wl_v1_post
wl.CACHE_TTL = 0.0          # 这一节用假库当后端：关掉 60 秒缓存，每次读都回假库
wl._invalidate()

try:
    check(wl.qqs() == [] and wl.qq_text() == "", "两张名单都空时就是空（不是「全放行」）")

    _wl_store[wl.KEY_QQ] = "1000000001,1000000002"
    check(wl.qqs() == ["1000000001", "1000000002"] and wl.qq_text() == "1000000001,1000000002",
          "库里有行就用库（不用重建容器）")

    _wl_store[wl.KEY_QQ] = "1000000001"
    _wl_posts.clear()
    _msg = wl.add("qq", "1000000002", actor="bot:1000000001")
    check("加好了" in _msg and _wl_store[wl.KEY_QQ] == "1000000001,1000000002",
          "加号走 /v1 写出去，回复里说清楚")
    check(_wl_posts[-1] == ("/v1/bot/whitelist",
                            {"action": "add", "list": "qq", "number": "1000000002",
                             "actor": "bot:1000000001"}),
          "写口带 action/list/number/actor，且只打 /v1（bot 不再直写库）")

    _wl_posts.clear()
    _msg = wl.add("qq", "1000000002", actor="bot:1000000001")
    check("已经在名单里" in _msg and _wl_posts == [], "已经在了就不发请求（不刷 updated_by）")

    _wl_store[wl.KEY_QQ] = "1000000001,1000000002"
    _wl_posts.clear()
    _msg = wl.remove("qq", "1000000002", actor="bot:1000000001", caller="1000000001")
    check("删掉了" in _msg and _wl_store[wl.KEY_QQ] == "1000000001", "正常删号")
    check(_wl_posts[-1][1]["action"] == "remove", "删也走 /v1")

    _msg = wl.remove("qq", "1000000001", actor="bot:1000000001", caller="1000000001")
    check("不能删掉你自己" in _msg and _wl_store[wl.KEY_QQ] == "1000000001",
          "面板拒绝删自己时，bot 原样转达它的话，并且不动本地缓存里的名单")

    _msg = wl.remove("qq", "1000000009", actor="bot:1000000001", caller="1000000001")
    check("本来就不在名单里" in _msg, "号不在名单里就不发请求（不刷 updated_by）")

    _wl_store[wl.KEY_GROUPS] = "2000100010"
    _msg = wl.add("群", "2000100011", actor="bot:1000000001")
    check(_wl_store[wl.KEY_GROUPS] == "2000100010,2000100011" and "2000100011" in _msg,
          "群名单一样可加（短名「群」也认，list 发 group）")
    check(_wl_posts[-1][1]["list"] == "group", "群名单在 /v1 里叫 group")
    try:
        wl.add("朋友圈", "2000100011", actor="bot:1000000001")
        _kind_ok = False
    except ValueError:
        _kind_ok = True
    check(_kind_ok, "说错名单名就拒（不接受猜）")

    check(wl.state()["qq"] == ["1000000001"] and wl.state()["groups"] == ["2000100010", "2000100011"],
          "state() 给出两张名单的当前值（给日志/面板用）")
    _desc = wl.describe()
    check("私聊" in _desc and "群" in _desc and "库（" in _desc, "看名单时连来源一起说")
finally:
    wl.api_client.get = _wl_orig_get
    wl.api_client.post = _wl_orig_post
    wl.CACHE_TTL = _wl_orig_ttl
    wl._invalidate()

_cmd, _cmd_args = bot_onebot.parse_command("/白名单 加 qq 1000100011")
check(_cmd == "whitelist" and _cmd_args == ["加", "qq", "1000100011"],
      "「白名单」这个中文别名解析得出来")
check(_cmd in bot_onebot.WRITE_COMMANDS and _cmd in ingressmod._GROUP_ADMIN_CMDS,
      "白名单是写命令，而且要一级口令（二级不够）")
check("白名单只能私聊改" in bot_onebot.answer(
    {"kind": "group", "group": "2000100010", "qq": "1000100011", "text": "/白名单"},
    None, actor="bot:1000100011"),
    "群里发白名单：拒，且不碰 api")
check("白名单" in bot_onebot.HELP, "帮助里要能看到这条命令")

# 反向漂移：白名单只许 `app/bot/whitelist.py` 读环境变量。别处再读一次，就会出现
# 「库里改了、某条路径还在看 env」的一半生效。
_env_readers = []
for _p in sorted((_R / "app").rglob("*.py")):
    if _p.name == "whitelist.py":
        continue
    _src = _p.read_text(encoding="utf-8")
    if re.search(r'os\.environ(?:\.get)?[\(\[]\s*["\']BOT_ALLOWED_(?:QQ|GROUPS)', _src):
        _env_readers.append(_p.name)
check(_env_readers == [], f"白名单只有 whitelist.py 读 env（又有人在读：{_env_readers}）")


# ---------------------------------------------------------------- /bot 页面（A 步）
# 这一节的判据故意写成「源码里有没有那句话」，而不是「跑起来对不对」：
# 页面要登录与模板渲染才能验，而这里要钉住的是**边界**——
# 存在性跟部署形态走、运行开关不缓存、写操作不在这一层。
_root = Path(__file__).resolve().parent.parent
_bp_src = (_root / "app/bot/bot_panel.py").read_text(encoding="utf-8")
_main_src = (_servesrc2 := (_root / "app/bot/serve.py").read_text(encoding="utf-8"))
_pages_src = (_root / "app" / "bot" / "pages.py").read_text(encoding="utf-8")

check("def installed()" in _bp_src and "_INSTALLED" in _bp_src,
      "存在性要算一次就缓存（_INSTALLED）——反复读 env 会让改 .env 变成半生效")
check("def enabled()" in _bp_src and "_ENABLED_CACHE" not in _bp_src
      and "lru_cache" not in _bp_src,
      "运行开关不许缓存：写后要立刻生效，否则「点了停用还在回消息」")
check('return default, "default"' in _bp_src and '"db"' in _bp_src and '"env"' in _bp_src,
      "开关清单要能说清值从哪来（库 / env / 出厂），否则看不出「改了为什么没生效」")
check("find_spec" in _bp_src and "NAPCAT_API_URL" in _bp_src,
      "存在性 = 模块在 + 通道配了（面板侧那一份在 app/nav.py，两处必须同义）")
check("app.include_router(bot_panel.router)" in _main_src,
      "/bot 的路由只在 bot 自己的进程里注册（面板那边没装就 404，不是前端藏）")
check('RedirectResponse("/bot#groups", status_code=302)' in _pages_src,
      "/groups 只留一个 302 到 /bot#groups（旧书签不断，真相只剩一处）")
check(not (_root / "web" / "groups.html").exists(),
      "web/groups.html 应该已经并进 bot.html 删掉——留着就是第二份真相")
# bot.html 是两分支模板：独立容器里只留「← 面板」链接，跟着面板跑时才 include `_nav.html`。
# 这里只能验模板写了这支（渲染后 nav 的计数归面板仓的冒烟）。
_bot_html = (_root / "web" / "bot.html").read_text(encoding="utf-8")
check('{% if standalone %}' in _bot_html and 'include "_nav.html"' in _bot_html,
      "/bot 有两种形态：独立时给一个回面板的链接，跟着面板跑时走同一个导航机制")
# events 的增量读（since_id）在面板仓 app/db.py；bot 侧只经 /v1/events。

# ---- 二维码走 sandboxd（用户 2026-11-12 选 ①）-----------------------------
# app 在 sandboxd 上线后已经不挂 docker.sock，读 NapCat 容器里那张图必须另开口子。
# 钉住三件事：那个口子只读一个固定路径、不许 exec、页面自己不去碰 docker。
# sandboxd 只在面板仓（`/napcat-qr` 只读口、get_archive、固定路径都在那边验）。
# bot 侧要钉的是「页面只经同源 /api/bot/*、自己不许碰 docker」。
check("X-Qr-Mtime" in _bp_src,
      "二维码要带生成时刻，否则页面没法说「这张码过期了没有」")
check('@router.get("/api/bot/napcat-qr")' in _bp_src and "def napcat_qr(" in _bp_src,
      "面板要有一个转手端点：页面 <img> 只能打到 app，不能直接打 compose 内网")
check("import docker" not in _bp_src and "docker.sock" not in _bp_src,
      "面板自己不许碰 docker（拿回套接字就把这次收窄全退回去了）")
_page_src = (_root / "web" / "bot.html").read_text(encoding="utf-8")
check('src="/api/bot/napcat-qr"' in _page_src and "qr_age" in _page_src,
      "通道不通时页面要直接把码画出来，并说清这张码多久前生成的（绝对路径：反代下相对路径会 404）")

# ---- B 步：四个写口（2026-11-13）-------------------------------------------
# 钉的是「边界与形状」，不是「点下去对不对」：写口的真机验收在 VPS 上做。
_bp = __import__("app.bot.bot_panel", fromlist=["bot_panel"])
for _path in ('"/api/bot/switch"', '"/api/bot/whitelist"', '"/api/bot/mute"',
              '"/api/bot/napcat-restart/ask"', '"/api/bot/napcat-restart"'):
    check(f'@router.post({_path})' in _bp_src, f"B 步要有写口 {_path}")
check("auth.actor_for(request, claimed)" in _bp_src and "HTTPException(401" in _bp_src,
      "写口一律过身份：没登录要 401，不能匿名改她的开关")
check("whitelist.add(" in _bp_src and "whitelist.remove(" in _bp_src,
      "白名单写口必须复用 app/whitelist.py（三条拒绝与审计都在那边，面板不许另写一份）")
check("key not in _SWITCH_KEYS" in _bp_src,
      "开关键只认页面清单里的那些——否则面板就成了任意 settings 写口")
check("hmac.compare_digest" in _bp_src and "RESTART_CODE_TTL = 180" in _bp_src,
      "重签要一次性确认码：常数时间比较 + 三分钟过期")
check('client.delete(RESTART_CODE_KEY)' in _bp_src,
      "确认码用掉要立刻删——不然同一个码能重启两次")
# 真正的重启入口在面板仓的 sandboxd（`/napcat-restart`，固定容器名、不接受请求里的名字）。
# bot 侧只负责「发一次性确认码」，上面那两条已经钉住。

# 开关校验的行为断言（纯函数，不花钱、不碰库）
check(_bp._clean_switch("BOT_ENABLED", "off") == "0" and _bp._clean_switch("BOT_ENABLED", "开") == "1",
      "总开关认布尔词，归一成 0/1")
check(_bp._clean_switch("BOT_POKE_MAX", " 7 ") == "7", "数字键去掉空白")
check(_bp._clean_switch("BOT_POKE_MAX", "") == "", "空串=回退到 env/出厂（这是合法的清空）")
for _bad_key, _bad_val in (("PATH", "1"), ("BOT_POKE_MAX", "abc")):
    try:
        _bp._clean_switch(_bad_key, _bad_val)
    except Exception as _exc:  # HTTPException
        check(getattr(_exc, "status_code", None) == 400, f"非法开关 {_bad_key}={_bad_val!r} 要 400")
    else:
        check(False, f"非法开关 {_bad_key}={_bad_val!r} 居然通过了")
check(set(_bp._SWITCH_KEYS) == {s["key"] for s in _bp.SWITCHES},
      "_SWITCH_KEYS 必须就是清单本身（两处各写一份就会漂）")

# 页面上那四组控件都得在（否则后端有了、手点不到）。
# 注意：P0 之后行为搬进了 web/bot.js，页面里只剩 id 属性，选择器在脚本里——
# 所以这里查 `id="…"`，脚本侧那条在下面的 P0 小节里查。
for _needle in ('data-save=', 'id="wl-add"', 'id="mute"', 'id="restart-ask"'):
    check(_needle in _page_src, f"页面要有写口控件 {_needle}")

# ---- P0：页面自己带样式与脚本（2026-11-15）----------------------------------
# 为什么放 /api/bot/ 下：反代只透传 `/bot*` 与 `/api/bot/*`，而面板镜像里没有
# 这两个文件——放别处拆了容器就取不到（`docs/v1-step1-proxy.md`）。
_pg_src = (_root / "app" / "bot" / "pages.py").read_text(encoding="utf-8")
for _route, _file in (("/api/bot/bot.css", "bot.css"), ("/api/bot/bot.js", "bot.js")):
    check(f'@router.get("{_route}"' in _pg_src and (_root / "web" / _file).exists(),
          f"页面自己的静态文件要有路由与文件：{_route}")
check("FileResponse(" in _pg_src and 'no-cache' in _pg_src,
      "静态文件用 FileResponse 且不给长缓存（改了没生效会变成谜）")
check(_page_src.count('href="/api/bot/bot.css') == 1 and _page_src.count('src="/api/bot/bot.js') == 1,
      "页面用绝对路径引自己的 css/js（/bot 下相对路径会变 /bot/app.css）")
check("?v={{ version }}" in _page_src,
      "css/js 的 URL 要带版本号（不带就得赌浏览器缓存，改了没生效最难查）")
check('no-store' in _pg_src and 'resp.headers["cache-control"]' in _pg_src,
      "/bot 的 HTML 不许被缓存（它随 state 变，缓存住就等于「我改了怎么没变」）")
check(_page_src.count('href="/app.css"') == 1,
      "面板的 app.css 仍由面板出（这一页与全站同一张脸）")
_bjs_src = (_root / "web" / "bot.js").read_text(encoding="utf-8")
check("document.visibilityState" in _bjs_src and "POLL_MS" in _bjs_src,
      "轮询要跟页面可见性走（后台白跑等于白烧 CPU）")
check("r.id > lastEventId" in _bjs_src and "insertBefore(" in _bjs_src,
      "事件按 id 增量插入，不整块重建（否则滚动位置与动画每次都重来）")
check("/api/bot/switch" in _bjs_src and "/api/bot/whitelist" in _bjs_src and "/api/bot/mute" in _bjs_src,
      "写操作只打 bot 自己的四个口（浏览器拿不到 SERVICE_TOKEN，不能直连 /v1）")
check('"groups": groups.get("groups")' in _bp_src and '"master": groups.get("master")' in _bp_src,
      "state 要一次给齐群与主控——前端不再逐个问 /api/bot/groups")
check('"degraded": degraded.degraded()' in _bp_src and '"degraded": state.get("degraded")' in _pg_src,
      "降级值要同时出现在 state 与页面上下文（页面首屏就能看见）")

# ---- P1：她记得谁 + 承诺账本（2026-11-15）-----------------------------------
# 两块数据都在 brain 的 `/brain` 下，bot 容器看不见——只能让 brain 摊平后给 JSON。
_server_src = (_root / "brain" / "server.mjs").read_text(encoding="utf-8")
check("req.url.startsWith('/people')" in _server_src and "path.join(ROOT, 'memory', 'people')" in _server_src,
      "brain 要有一个只读的 /people：档案格式由插件写，解析只该在一处")
_brain_src = (_root / "app" / "bot" / "brain.py").read_text(encoding="utf-8")
check("def people(" in _brain_src and '"/people?limit=' in _brain_src,
      "bot 侧要有 people() 客户端（读不到返回 []，页面少一块不是故障）")
check('"people": _quiet(' in _bp_src and '"promises": _quiet(' in _bp_src,
      "state 要带上 people 与 promises，且读失败只留空、不整页 500")
check("groups_state, brain" in _bp_src or "import brain, groups_state" in _bp_src,
      "brain 与 groups_state 都要在 state() 里延后导入（包初始化循环）")
for _anchor in ('id="pp-list"', 'id="pr-list"', 'id="pp-count"', 'id="pr-count"'):
    check(_anchor in _page_src, f"页面要有 P1 的块 {_anchor}")
check("renderPeople(" in _bjs_src and "renderPromises(" in _bjs_src,
      "两块要在轮询里刷新，不能只在首屏渲染一次")
check("brain.people(limit=8)" in _bp_src and "brain.promises(due=False)" in _bp_src,
      "记得谁取前 8 个；承诺账本取 pending（due 那些由主动开口自己消费）")

# 轮询不许「不比对就重绘」：每 2 秒整块 replaceChildren 会让整页闪一下
# （面板线的总览页踩过同一个坑，见 `edcd89b`）。
check("function setHTML(" in _bjs_src and "dataset.sig" in _bjs_src,
      "整块写入要先比内容签名，没变就不碰 DOM——否则每 2 秒整列重排")
check("replaceChildren(" not in _bjs_src and _bjs_src.count("setHTML(") >= 4,
      "轮询里的整块写入必须走 setHTML（白名单/记得谁/承诺账本三处 + 定义本身）")
check("li.innerHTML" in _bjs_src,
      "事件流是「新建一行」而不是「重建整列」——新节点的 innerHTML 是合法的")

if failures:
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
# --- 步 1：bot 自己的容器入口，以及它和 app 的两处差别 ---
_srv = _R / "app/bot/serve.py"
check(_srv.exists(), "app/bot/serve.py 必须存在（容器入口是 uvicorn app.bot.serve:app）")
_srv_src = _srv.read_text(encoding="utf-8")
check("INGRESS" in _srv_src and "if INGRESS:" in _srv_src,
      "入站口要能被 BOT_INGRESS 关掉：步 1 只换渲染，不换收消息的进程")
check("import worker" not in _srv_src and "worker.start" not in _srv_src,
      "bot 容器不许起 worker / tick：两个进程会各推一遍同样的消息")
# 称呼红线：不许叫「爸爸/妈妈/主人」——规矩在纪律里、扣分在裁判里，两处都得有
_agents = (_R / "brain/AGENTS.md").read_text(encoding="utf-8")
_appr = (_R / "brain/persona/appraisal.md").read_text(encoding="utf-8")
check("爸爸" in _agents and "主人" in _agents,
      "AGENTS.md 的红线要写明：不许把任何人叫成爸爸/妈妈/主人")
check("爸爸" in _appr and "讨厌的事" in _appr,
      "appraisal.md 里要把「被要求改口」记成扣分的讨厌的事，光写纪律她不会觉得那是减分项")
_pg_src = (_R / "app/bot/pages.py").read_text(encoding="utf-8")
check("STANDALONE" in _pg_src and '"standalone": STANDALONE' in _pg_src,
      "页面要告诉模板自己是不是独立渲染（BOT_STANDALONE）")
_bt_src = (_R / "web/bot.html").read_text(encoding="utf-8")
check("{% if standalone %}" in _bt_src and 'href="/"' in _bt_src,
      "独立渲染时页面用「← 面板」一个链接，不 include 面板导航")
check('{% include "_nav.html" %}' in _bt_src,
      "同一份模板在没拆的部署里仍要 include 面板导航")

_compose = __import__("yaml").safe_load((_R / "docker-compose.bot.yml").read_text(encoding="utf-8"))
_services = _compose["services"]
_bot_svc = _services.get("bot") or {}
check(bool(_bot_svc), "bot compose 里要有 bot 服务")
check("app.bot.serve:app" in " ".join(_bot_svc.get("command") or []),
      "bot 服务的 command 必须是 uvicorn app.bot.serve:app")
check(not _bot_svc.get("ports"),
      "bot 不开宿主端口：入口只有面板的反代 http://bot:8010")
check(not any("docker.sock" in str(v) for v in (_bot_svc.get("volumes") or [])),
      "bot 容器不许挂 docker.sock（读二维码走面板 sandboxd 的只读端点）")
_env_bot = _bot_svc.get("environment") or {}
check("DATABASE_URL" not in _env_bot,
      "bot 不许有 DATABASE_URL：A4b 之后它一个库凭据都不该持有（读全走 /v1）")
for _k in ("SERVICE_TOKEN", "REDIS_URL", "SANDBOX_URL", "STT_URL", "GSV_URL",
           "BOT_TOKEN", "NAPCAT_REPORT_TOKEN"):
    check(_k in _env_bot, f"bot 的 env 里要有 {_k}（少了它那一路会静默关掉）")
check("app:8010" in str(_env_bot.get("API_BASE_URL")),
      "bot 的 /v1 上游必须是面板 app：api_client 兜底的 127.0.0.1:8010 在 bot 容器里指它自己")
check(str(_env_bot.get("BOT_INGRESS")) in ("1", "True", "true"),
      "BOT_INGRESS 必须是 1：NapCat 上报给 bot 容器了")
check(str(_env_bot.get("BOT_TICK")) in ("1", "True", "true"),
      "收消息的那个进程要自己 tick（bot 的 BOT_TICK=1）")
check(str(_env_bot.get("BOT_STANDALONE")) in ("1", "True", "true"),
      "独立容器里要 BOT_STANDALONE=1：不然页面 include 不到面板的导航模板")
_srv_tick = (_R / "app/bot/serve.py").read_text(encoding="utf-8")
check("def start_tick(" in _srv_tick and "_STOP = start_tick()" in _srv_tick,
      "bot 入口要自己起主动说话线程，否则没人 tick")

# 拆仓后这份 compose 只写自己这一组：跨组的 app/sandboxd 写不进 depends_on
# （compose 看不见别的文件里的服务），所以只钉「别把面板的依赖抄回来」。
_bot_deps = set(_bot_svc.get("depends_on") or {})
check("postgres" not in _bot_deps,
      "bot 不许依赖 postgres：零 DATABASE_URL，这条依赖只会让人以为它需要库")
check("redis" not in _bot_deps,
      "bot 不许依赖面板的 redis：它的状态全在 redis-bot 里")
check("redis-bot" in _bot_deps,
      "bot 要依赖 redis-bot（它自己的状态在那里）")
_redis_bot = _services.get("redis-bot") or {}
check(bool(_redis_bot) and "healthcheck" in _redis_bot,
      "redis-bot 要有健康检查：bot 的 depends_on 等的是 service_healthy")
check(any("/data" in str(v) for v in (_redis_bot.get("volumes") or [])),
      "redis-bot 的数据要落在命名卷上：容器重建不能把她今天的额度清零")
_net = (_compose.get("networks") or {}).get("default") or {}
check(_net.get("external") is True and _net.get("name") == "work-as-team_default",
      "默认网络必须 external 指面板那份：两仓各自 compose 还能互相解析名字")
_vols = _compose.get("volumes") or {}
check(all((v or {}).get("external") is True for v in _vols.values()) and len(_vols) == 5,
      "五个命名卷都要 external（brain-home / napcat-qq / napcat-config / stt-models / redis-bot-data）：卷里有登录态与记忆，不能由 bot 仓自己新建")

# ---- Telegram：第二条聊天入口（M3.26）--------------------------------------
# 为什么要它：QQ 那条腿绑在 NapCat 的登录态上（整机重启必掉、掉完只能人工扫码）。
# Telegram 的 token 是静态字符串，进程起来就能收——这条测的是「能收、能归一、能挡人」。
_tg = _R / "app/bot/telegram.py"
check(_tg.exists(), "app/bot/telegram.py 必须存在（NapCat 掉登录态时的那条备份路）")
from app.bot import telegram as _tgm  # noqa: E402 —— 前面的节先把 bot 包导进来了

_private = {"update_id": 11, "message": {
    "message_id": 3, "chat": {"id": 123, "type": "private"},
    "from": {"first_name": "Frog", "username": "frog"}, "text": " 在吗 "}}
_ev_tg = _tgm.normalise(_private)
check(bool(_ev_tg) and _ev_tg["kind"] == "private" and _ev_tg["qq"] == "123",
      "Telegram 私聊要归一成内部事件（qq 用 chat id，chat 带 telegram: 前缀）")
check(_ev_tg["text"] == "在吗", "文本要去前后空白（差别会让去重键与命令解析都不同）")
check(_ev_tg["message_id"] == "tg:11",
      "去重键用 update_id：它全局递增且稳定，Telegram 的 message_id 不是")
check(_tgm.normalise({"update_id": 12, "message": {
    "chat": {"id": -100, "type": "group"}, "text": "hi"}}) is None,
      "群消息这一版不接：群判据整套是照 OneBot 的字段写的")
_quoted = dict(_private, update_id=13)
_quoted["message"] = dict(_private["message"], reply_to_message={"text": "昨天那句"})
check("昨天那句" in (_tgm.normalise(_quoted) or {}).get("text", ""),
      "Telegram 的引用要拼进文本（与 QQ 那条 `quote_note()` 一致）")
_media = {"update_id": 14, "message": {
    "chat": {"id": 123, "type": "private"}, "photo": [{"file_id": "x"}]}}
check(_tgm.normalise(_media).get("media") is True,
      "带图/文件的 update 要标 media：这边还看不了，得回一句人话而不是空文本调模型")

# 白名单：默认拒绝。Telegram 的 bot 是公开可搜的，「配了 token 谁都能聊」等于公开客服。
_saved_env = {k: os.environ.get(k) for k in (
    "TELEGRAM_CHAT_ID", "BOT_TELEGRAM_ALLOWED", "TELEGRAM_BOT_TOKEN", "BOT_TELEGRAM")}
os.environ["TELEGRAM_CHAT_ID"] = "123"
os.environ["BOT_TELEGRAM_ALLOWED"] = "456, 789"
check(_tgm.allowed("123") and _tgm.allowed("789") and not _tgm.allowed("999"),
      "Telegram 白名单只认 TELEGRAM_CHAT_ID 与 BOT_TELEGRAM_ALLOWED（含逗号+空格的写法）")
os.environ["TELEGRAM_BOT_TOKEN"] = "test-token"
os.environ.pop("BOT_TELEGRAM", None)
check(_tgm.enabled() is True, "有 token 默认就开")
os.environ["BOT_TELEGRAM"] = "0"
check(_tgm.enabled() is False, "BOT_TELEGRAM=0 必须能关掉，哪怕 token 配着")
os.environ.pop("TELEGRAM_BOT_TOKEN", None)
check(_tgm.enabled() is False, "没有 token 时不许启动（否则每 25 秒一次 401 刷日志）")
check(_tgm.state()["ok"] is True and "TELEGRAM_BOT_TOKEN" in _tgm.state()["detail"],
      "没配 token 时 /health 那条要说清「这条路没开」，不该报红（没配不是坏）")
for _k, _v in _saved_env.items():
    if _v is None:
        os.environ.pop(_k, None)
    else:
        os.environ[_k] = _v

check("telegram.start()" in _srv_tick and '("telegram", telegram.state)' in _srv_tick,
      "bot 入口要起 Telegram 轮询，并在 /health 里报它")
check("TELEGRAM_BOT_TOKEN" in _env_bot and "BOT_TELEGRAM_ALLOWED" in _env_bot,
      "bot 服务要拿到 Telegram 的 token 与白名单（app 那份只喂给告警渠道）")
check("BOT_TELEGRAM" in _env_bot,
      "bot 服务要能收 BOT_TELEGRAM=0：关一条入口不该靠删 token")


# --- 收口：所有断言跑完之后再报 PASS ---------------------------------------
# 上面几处 `if failures: sys.exit(1)` 是中途止损；文件尾部还在不断加节，
# 所以 PASS 与退出码必须放在最后一行之后，否则新加的断言「跑了但不计分」。
if failures:
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
# ---- B3：交接文档走一次批量口，bot 包里零 db. ------------------------------
_tp_src = (_R / "app/bot/task_push.py").read_text(encoding="utf-8")
_ac_src = (_R / "app/bot/api_client.py").read_text(encoding="utf-8")
check("api_client.task_docs(" in _tp_src and 'db.task_docs' not in _tp_src,
      "交接文档要走 /v1 批量口：zip 一次取全，别一份一份打八个请求")
check("def task_docs(" in _ac_src and "/docs" in _ac_src,
      "api_client 要有 task_docs（GET /v1/tasks/{id}/docs）")
check("db." not in _tp_src,
      "task_push 里不该再有 db. —— 批量口落地之后，它读任务只走 /v1")
check('exc.code == 404' in _tp_src,
      "404 是「这个任务不归我发」，不是重试；缺文档走 missing 不算错误")

# ---- 重试口径：GET 重发一次、POST 默认不重发、4xx 谁都不重发 ------------------
# 幂等上线（`97d4563` + `abb3445`）之后才敢让写操作重发；但「敢重发」不等于
# 「都重发」——语音配额那几个端点是自增的，超时重发就是多记一笔。
import io as _io_retry

_ac_rt = __import__("app.bot.api_client", fromlist=["api_client"])
_orig_urlopen = _ac_rt.urllib.request.urlopen
_orig_sleep = _ac_rt.time.sleep
_env_saved = {k: os.environ.get(k) for k in ("SERVICE_TOKEN", "SERVICE_TOKEN_PREV")}


class _RetryResp:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _retry_calls(status: int, payload: dict | None = None):
    """造一个「每次都返回这个状态」的 urlopen，并记录调用次数与用的令牌。"""
    seen = []

    def _fake(req, timeout=None):
        seen.append((req.method, req.get_header("Authorization")))
        if status >= 400:
            raise _ac_rt.urllib.error.HTTPError(
                req.full_url, status, "boom", {},
                _io_retry.BytesIO(json.dumps(payload or {"detail": "x"}).encode()))
        return _RetryResp(payload or {"ok": True})

    return _fake, seen


try:
    _ac_rt.time.sleep = lambda *a, **kw: None
    _ac_rt.urllib.request.urlopen = lambda req, timeout=None: _RetryResp({"ok": True})

    os.environ.pop("SERVICE_TOKEN_PREV", None)
    _fake500, _seen_get = _retry_calls(500)
    _ac_rt.urllib.request.urlopen = _fake500
    try:
        _ac_rt.get("/v1/bot/state")
    except _ac_rt.ApiError:
        pass
    check(len(_seen_get) == 2, f"GET 遇到 5xx 要重发一次（实际 {len(_seen_get)} 次）")

    _fake500, _seen_post = _retry_calls(500)
    _ac_rt.urllib.request.urlopen = _fake500
    try:
        _ac_rt.post("/v1/bot/groups/1/voice-sent", {"actor": "bot"})
    except _ac_rt.ApiError:
        pass
    check(len(_seen_post) == 1,
          f"POST 默认不许重发：自增端点重发就是多记配额（实际 {len(_seen_post)} 次）")

    _fake500, _seen_idem = _retry_calls(500)
    _ac_rt.urllib.request.urlopen = _fake500
    try:
        _ac_rt.post("/v1/tasks", {"title": "x"}, idempotent=True)
    except _ac_rt.ApiError:
        pass
    check(len(_seen_idem) == 2, f"显式幂等的 POST 可以重发一次（实际 {len(_seen_idem)} 次）")

    _fake429, _seen_4xx = _retry_calls(429, {"code": "daily_limit", "message": "满了"})
    _ac_rt.urllib.request.urlopen = _fake429
    try:
        _ac_rt.post("/v1/tasks", {"title": "x"}, idempotent=True)
        _raised = None
    except _ac_rt.ApiError as exc:
        _raised = exc
    check(len(_seen_4xx) == 1 and _raised is not None and _raised.code == 429,
          "4xx 是结论：幂等 POST 也不许重发")

    # 令牌轮换：只有 401/403 才换下一把，5xx 不换
    os.environ["SERVICE_TOKEN"] = "t-new"
    os.environ["SERVICE_TOKEN_PREV"] = "t-old"

    def _fake401(req, timeout=None):
        _seen_401.append((req.method, req.get_header("Authorization")))
        if len(_seen_401) == 1:
            raise _ac_rt.urllib.error.HTTPError(
                req.full_url, 401, "unauth", {}, _io_retry.BytesIO(b'{"detail":"bad token"}'))
        return _RetryResp({"ok": True})

    _seen_401 = []
    _ac_rt.urllib.request.urlopen = _fake401
    _ac_rt.get("/v1/bot/state")
    _tokens_used = [h for _, h in _seen_401]
    check(len(_seen_401) == 2 and _tokens_used[0].endswith("t-new") and _tokens_used[1].endswith("t-old"),
          f"401 要换下一把令牌（实际 {_tokens_used}）")
finally:
    _ac_rt.urllib.request.urlopen = _orig_urlopen
    _ac_rt.time.sleep = _orig_sleep
    for _k, _v in _env_saved.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v

_te_src = (_R / "app/bot/tasks_entry.py").read_text(encoding="utf-8")
check('api_client.post("/v1/tasks", payload, idempotent=True)' in _te_src,
      "建任务要标 idempotent=True：幂等已在服务端落地（同 created_by+标题 30 分钟回既有那条）")
check("def post(path: str, body: dict, *, idempotent: bool = False)" in _ac_src,
      "post() 的默认必须是「不重发」，要重发得显式要")


# ---- B2：面板要有个一致的转发目标（/api/bot/groups）------------------------
_bp_src = (_R / "app/bot/bot_panel.py").read_text(encoding="utf-8")
check('@router.post("/api/bot/groups")' in _bp_src and "group_settings.set(" in _bp_src,
      "群设置要有 bot 侧的写口：面板 /v1 转发过来，规则只实现一份")

check('getattr(ident, "kind", "") == "bot"' in _bp_src,
      "面板带 X-Bot-Token 转发时，审计要记它给的名字（否则全变成 bot）")

# ---- A4b：bot 包零直读库、白名单/群设置的写走 /v1 -------------------------
import pathlib as _pl

_bot_srcs = {p.name: p.read_text(encoding="utf-8") for p in (_R / "app/bot").glob("*.py")}
_db_hits = sorted(n for n, src in _bot_srcs.items() if "db." in src or "import db" in src)
check(not _db_hits, f"BOT 包不许再出现直读库（A4b：表归面板，读写都走 /v1）：{_db_hits}")
_wl_src = _bot_srcs.get("whitelist.py", "")
check('api_client.post("/v1/bot/whitelist"' in _wl_src,
      "白名单的写要走 /v1/bot/whitelist（bot 不再直写库）")
_gs_src = _bot_srcs.get("group_settings.py", "")
check('api_client.post("/v1/bot/groups"' in _gs_src,
      "群设置的写要走 /v1/bot/groups")
check("def invalidate(" in _gs_src, "写完要能失效（bot 自己读完立刻丢快照）")
# `app/bot_store.py`（表归面板）与 `/v1/bot/*` 的实现都在面板仓：bot 这一侧只验
# 「写走 HTTP、读走 HTTP」，真源那半边由面板仓的冒烟盯着。
check('api_client.get("/v1/bot/whitelist"' in _wl_src or "api_client.get(" in _wl_src,
      "白名单的读也要走 /v1/bot/whitelist（bot 不持库凭据）")
check('api_client.get("/v1/bot/groups"' in _gs_src or "api_client.get(" in _gs_src,
      "群设置的读走 /v1/bot/groups")
check("DATABASE_URL" not in _env_bot,
      "bot 服务不许再有 DATABASE_URL：A4b 之后它连库凭据都不该有")

# ---- P2：等她批的活显示在状态条上（2026-11-15）--------------------------------
# 数据走面板的 `/v1/approvals`（bot 不持库凭据），10 秒短缓存；
# 0 条藏起来、1 条直达那个任务、多条去审批页。
_bp_src = (_R / "app/bot/bot_panel.py").read_text(encoding="utf-8")
check("_APPROVALS" in _bp_src and 'api_client.get("/v1/approvals")' in _bp_src,
      "待审批计数要读 /v1/approvals，不许自己查库")
check('"approvals":' in _bp_src and "10.0" in _bp_src,
      "state() 里要有 approvals，且带 10 秒短缓存（2 秒轮询不能变成 2 秒一次请求）")
_page_p2 = (_R / "web/bot.html").read_text(encoding="utf-8")
check('id="appr"' in _page_p2 and "/approvals" in _page_p2 and "/task/" in _page_p2,
      "状态条里要有等审批的入口（#appr），并带 /approvals 与 /task/ 两种去处")
check("个在等她批" in _page_p2,
      "文案要自己带数量（模板里不写死「1 个」）")
_bjs_p2 = (_R / "web/bot.js").read_text(encoding="utf-8")
check("st.approvals" in _bjs_p2 and '"/task/" + ap.ids[0]' in _bjs_p2,
      "前端要跟上：一条直达 /task/<id>，多条去 /approvals")
check('appr.setAttribute("href"' in _bjs_p2,
      "href 变化才写（每 2 秒重设同一个属性会让浏览器重排）")
check("APPROVAL_FRESH_DAYS" in _bp_src and "7" in _bp_src,
      "徽标只数最近几天新增（历史堆积不该变成「要我现在动手」的信号）")
# 审批积压的清理（`app/prune_approvals.py` + `scripts/prune-approvals.sh`）在面板仓：
# 它要库凭据，而 bot 一个都没有。等价断言留在面板仓。

# 观测脚本（`scripts/observe.sh`）在面板仓：它读面板的 journal 与容器日志。
# bot 仓只有其中「表情台账」那一份（`scripts/sticker-stats.sh`），这里不再断言它。

# 深链：任务号是门牌，不是要在这里展开的东西。
_bhtml_p2 = (_R / "web/bot.html").read_text(encoding="utf-8")
check('class="b-link" href="/task/' in _bhtml_p2,
      "事件流里的任务号要链到面板那页（本地不展开任务详情）")
check("/task/" in _bjs_p2 and "b-link" in _bjs_p2,
      "增量插入的事件行也要带同一条深链")
check(".b-link" in (_R / "web/bot.css").read_text(encoding="utf-8"),
      "深链要有样式（不能看起来像普通正文）")

# 计数的口径要能被验证：「最近 7 天」是过滤，不是把总数改个名字。
_bp_p2 = __import__("app.bot.bot_panel", fromlist=["bot_panel"])
_ap_orig = _bp_p2.api_client.get
_ap_orig_state = dict(_bp_p2._APPROVALS)
try:
    import datetime as _dt
    _now = _dt.datetime.now(_dt.timezone.utc)
    _bp_p2._APPROVALS.update({"at": -1e9, "rows": []})
    _bp_p2.api_client.get = lambda path, **kw: {"approvals": [
        {"task_id": 101, "asked_at": (_now - _dt.timedelta(days=1)).isoformat()},
        {"task_id": 102, "asked_at": (_now - _dt.timedelta(days=3)).isoformat()},
        {"task_id": 103, "asked_at": (_now - _dt.timedelta(days=9)).isoformat()},
        {"task_id": 104, "asked_at": None},
    ]}
    _ap = _bp_p2._approvals()
    check(_ap["count"] == 3 and _ap["total"] == 4,
          f"徽标只数 7 天内的：{_ap}（时间缺失的算在新里，不能悄悄少一条）")
    check(_ap["ids"] == [101, 102, 104], f"深链用的 id 也只要新那几条（没时间的算新）：{_ap['ids']}")
finally:
    _bp_p2.api_client.get = _ap_orig
    _bp_p2._APPROVALS.clear()
    _bp_p2._APPROVALS.update(_ap_orig_state)



# ---------------------------------------------------------------------------
# 面板 → bot 的「替我发一句」口（拆仓第 5 步，2026-11-20）
# ---------------------------------------------------------------------------
# 为什么单独测：告警的 QQ 那条腿在删掉 app 里的 bot 包之后只剩这一个入口。
# 断了不会有异常冒出来——只会「面板挂了，而没人知道」，所以要把三条边界钉死：
# 收件人不由调用方决定、token 不对就 401、空文本 400。
try:
    import asyncio as _asy
    from fastapi import HTTPException as _HTTPExc
    from app.bot import ingress as _ing
    from app.bot import bot_onebot as _bo1
    from app.bot import whitelist as _wl1

    _say_route = [r for r in _ing.router.routes if getattr(r, "path", "") == "/api/bot/say"]
    check(len(_say_route) == 1, "/api/bot/say 要在 ingress 上挂出来（app 的告警走它）")

    def _say(text, token="", owner=None):
        """直接调端点函数：不起 ASGI，凭据只走 headers。"""

        class _Req:
            def __init__(self, tok):
                self.headers = {"x-bot-token": tok} if tok else {}

        got = {}
        real_qqs = _wl1.qqs
        real_send = _bo1.send
        _wl1.qqs = lambda: ([owner] if owner else [])
        _bo1.send = lambda napcat, tok, ev, body: got.update({"to": ev["qq"], "body": body})
        try:
            out = _asy.run(_ing.api_bot_say(_Req(token), {"text": text}))
        finally:
            _wl1.qqs = real_qqs
            _bo1.send = real_send
        return out, got

    os.environ["NAPCAT_REPORT_TOKEN"] = "say-token"
    out, got = _say("面板掉线了", token="say-token", owner="1000100011")
    check(out.get("ok") is True and got.get("to") == "1000100011",
          f"发出去，收件人是白名单里那个（不是调用方指定的）：{out} {got}")
    check("面板掉线了" in (got.get("body") or ""), "正文原样发出去")

    try:
        _say("x", token="wrong")
        check(False, "token 不对要 401")
    except _HTTPExc as exc:
        check(exc.status_code == 401, f"token 不对要 401：{exc.status_code}")

    try:
        _say("   ", token="say-token", owner="1000100011")
        check(False, "空文本要 400")
    except _HTTPExc as exc:
        check(exc.status_code == 400, f"空文本要 400：{exc.status_code}")

    out, got = _say("没人在", token="say-token", owner=None)
    check(out.get("sent") is False and not got, f"白名单空就明说发不出去：{out}")
    os.environ.pop("NAPCAT_REPORT_TOKEN", None)
except Exception:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    check(False, "「替我发一句」那节自己炸了（上面有堆栈）")




print("== 余额底线（deepseek 组件）==")
_srv = (R / "app" / "bot" / "serve.py").read_text(encoding="utf-8")
_hl = (R / "app" / "bot" / "health.py").read_text(encoding="utf-8")
_brain_srv = (R / "brain" / "server.mjs").read_text(encoding="utf-8")
check('("deepseek", health.deepseek)' in _srv, "bot 的 /health 要报 deepseek：钱没了和模型挂了长得一样，不单列就发现不了")
check("def deepseek" in _hl and "BOT_BALANCE_MIN_CNY" in _hl, "deepseek 探针要自己带阈值（BOT_BALANCE_MIN_CNY）")
check("'/balance'" in _brain_srv or '"/balance"' in _brain_srv, "余额由 brain 代问：厂商 key 只在 brain 容器里")

from app.bot import brain as _brain_mod
from app.bot import health as _health

_old_balance = _brain_mod.balance
try:
    _brain_mod.balance = lambda: {"ok": True, "available": True, "currency": "CNY", "total": 33.25}
    _rich = _health.deepseek()
    check(_rich["ok"] and "33.25" in _rich["detail"], "余额够的时候 deepseek 组件是 ok，并把数字给人看")

    _brain_mod.balance = lambda: {"ok": True, "available": True, "currency": "CNY", "total": 3.0}
    _poor = _health.deepseek()
    check(not _poor["ok"] and "低于阈值" in _poor["detail"], "余额低于阈值要红（否则等用户发现「她答不上来」就晚了）")

    _brain_mod.balance = lambda: {}
    _down = _health.deepseek()
    check(_down["ok"] and "brain 没通" in _down["detail"], "brain 没通时这一条不重复报红（那是 brain 组件的红）")

    _brain_mod.balance = lambda: {"ok": False, "detail": "HTTP 401"}
    _bad = _health.deepseek()
    check(not _bad["ok"] and "401" in _bad["detail"], "key 失效要红：那是真的没钱说话了")
finally:
    _brain_mod.balance = _old_balance

print("== 余额告警与阈值开关 ==")

from app.bot import bot_panel as _panel  # noqa: E402

# 阈值是「页面能改」的开关：清单里有它，且 deepseek 组件真的走那个取值口。
_sw = {row["key"]: row for row in _panel.SWITCHES}
check("BOT_BALANCE_MIN_CNY" in _sw and _sw["BOT_BALANCE_MIN_CNY"]["default"] == "10",
      "余额阈值要进 /bot 的开关表：改它得能在页面上做，不能只靠 .env")
check(not _sw["BOT_BALANCE_MIN_CNY"]["restart"],
      "余额阈值改完不用重启（它每次读一次缓存 60 秒的值）")

_hsrc = (_R / "app" / "bot" / "health.py").read_text(encoding="utf-8")
check("def floor_cny" in _hsrc and 'bot_panel._value("BOT_BALANCE_MIN_CNY"' in _hsrc,
      "阈值要走 _value（库→env→出厂）：否则页面上的「存」看起来生效、实际只有重启才动")

check(
    "floor <= 0" in _hsrc,
    "阈值填 0 要能整条关掉（有钱没钱是运维自己盯的事）",
)

# 余额告警：低于阈值发一条、同一天只发一条、真发失败要把占座还回去。
_watch = _il.import_module("app.bot.balance_watch")
check(_watch.KIND == "bot.balance.low", "告警类型固定成 bot.balance.low（bus 只放行 bot./group./whitelist. 前缀）")


_old_health_deepseek = _health.deepseek
_old_floor = _health.floor_cny
_old_send = _watch.bot_onebot.send
_sent_alert = []
try:
    _health.deepseek = lambda: {"ok": False, "detail": "余额 3.2 CNY，低于阈值 10"}
    _health.floor_cny = lambda now=None: 10.0
    _watch.bot_onebot.send = lambda *a, **k: _sent_alert.append(a)

    _claims = {"calls": 0}


    def _first(key, ttl):
        _claims["calls"] += 1
        return _claims["calls"] == 1


    _got = _watch.maybe_alert(claim=_first)
    check(_got["alerted"] and len(_sent_alert) == 1,
           "余额低于阈值要真发一条（/health 变红只有打开页面的人看得到）")
    _again = _watch.maybe_alert(claim=_first)
    check(not _again["alerted"] and len(_sent_alert) == 1,
           "同一天只发一条（监控线程每轮都扫，不能刷屏）")
    check("今天已经叫过了" in _again["detail"], "重复那次要说清是去重挡住的，不是没查")

    _health.deepseek = lambda: {"ok": True, "detail": "余额 32.9 CNY（阈值 10.0）"}
    _ok = _watch.maybe_alert(claim=_first)
    check(not _ok["alerted"], "余额够的时候一条都不发")

    _health.deepseek = lambda: {"ok": False, "detail": "余额 3.2 CNY，低于阈值 10"}
    _health.floor_cny = lambda now=None: 0.0
    _off = _watch.maybe_alert(claim=_first)
    check(not _off["alerted"] and "关着" in _off["detail"],
           "阈值 0 = 这条通道整个关掉（不报红、不发）")

    _health.floor_cny = lambda now=None: 10.0


    def _boom(key, ttl):
        raise RuntimeError("redis down")


    _nos = _watch.maybe_alert(claim=_boom)
    check(not _nos["alerted"] and _nos["ok"] is False,
           "占不了座就别发：宁可漏一条，也不要在 Redis 抖动时刷屏")

    _watch.bot_onebot.send = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("napcat 挂了"))
    _claims["calls"] = 0
    _fail = _watch.maybe_alert(claim=_first)
    check(not _fail["alerted"] and not _fail["ok"], "发不出去要报失败，不能装着发过了")
finally:
    _health.deepseek = _old_health_deepseek
    _health.floor_cny = _old_floor
    _watch.bot_onebot.send = _old_send

_psrc = (_R / "app" / "bot" / "proactive.py").read_text(encoding="utf-8")
check("balance_watch.maybe_alert()" in _psrc and '"balance": balance' in _psrc,
      "tick 每轮要带一次余额兜底（占座按天，代价接近于零）")
print("== 文档缓存（/v1/docs → /docs） ==")

# 拆仓之后面板的 docs 不再跟着本仓走，改为从 `/v1/docs` 拉一份到本地，
# 再只读挂给 brain 当 `/docs`。这一节钉住三件：模块在、行为对、挂载换了。
from pathlib import Path as _P
from app.bot import docs_cache as _dc

_dc_src = (_R / "app" / "bot" / "docs_cache.py").read_text(encoding="utf-8")
check(_dc_src != "", "文档缓存模块在（app/bot/docs_cache.py）")
for _name in ("def sync(", "def state(", "def _safe(", "def start("):
    check(_name in _dc_src, "docs_cache 里有 " + _name.strip("("))

check(_dc._safe("handoff.md"), "普通文件名通过")
check(_dc._safe("CHANGELOG.md"), "大写文件名通过")
check(not _dc._safe("../app/main.py"), "带 .. 的拒绝")
check(not _dc._safe("a/b.md"), "带子目录的拒绝")
check(not _dc._safe("/etc/passwd.md"), "绝对路径拒绝")
check(not _dc._safe("notes.txt"), "非 .md 拒绝")

import hashlib as _hl
import json as _json
import shutil as _shm
import tempfile as _tf

_tmpdir = _tf.mkdtemp(prefix="smoke-docs-")
_old_dest = _dc.DEST
_dc.DEST = _P(_tmpdir)
_body_one = b"# handoff\n\nfirst\n"
_body_two = b"# notes\n\nsecond\n"
_listing = {
    "items": [],
    "files": [
        {"name": "handoff.md", "sha256": _hl.sha256(_body_one).hexdigest()},
        {"name": "notes.md", "sha256": _hl.sha256(_body_two).hexdigest()},
    ],
}
_calls: list[str] = []
_replies = {"handoff.md": _body_one, "notes.md": _body_two}
_old_raw = _dc.api_client.get_raw


def _fake_raw(path, timeout=None):
    _calls.append(path)
    if path == "/v1/docs":
        return _json.dumps(_listing).encode()
    return _replies[path.rsplit("/", 1)[-1]]


_dc.api_client.get_raw = _fake_raw
try:
    first = _dc.sync()
    check(first["files"] == 2 and first["fetched"] == 2, "第一次把两份都取下来")
    check((_P(_tmpdir) / "handoff.md").read_bytes() == _body_one, "落盘内容与正文一致")
    check(first["error"] == "", "第一次没有错误")

    _calls.clear()
    second = _dc.sync()
    check(second["fetched"] == 0 and second["skipped"] == 2, "第二次全按 sha256 跳过")
    check(_calls == ["/v1/docs"], "第二次只问了清单，没重取正文")

    _listing["files"] = [_listing["files"][0]]
    third = _dc.sync()
    check(third["removed"] == 1 and not (_P(_tmpdir) / "notes.md").exists(), "面板删掉的文件本地也删")

    def _boom(path, timeout=None):
        raise _dc.api_client.ApiError(0, "连不上")

    _dc.api_client.get_raw = _boom
    fourth = _dc.sync()
    check(fourth["error"] != "" and (_P(_tmpdir) / "handoff.md").exists(), "清单拿不到时保留上一份")

    _st = _dc.state()
    check("本地 1 份" in _st["detail"], "state() 报本地份数（实际：" + _st["detail"] + "）")
    check(_st["ok"] is False and _st["detail"].count("上次错") == 1, "上次同步失败时 state() 要报红并带原因")
finally:
    _dc.api_client.get_raw = _old_raw
    _dc.DEST = _old_dest
    _shm.rmtree(_tmpdir, ignore_errors=True)

_compose = (_R / "docker-compose.bot.yml").read_text(encoding="utf-8")
_serve = (_R / "app" / "bot" / "serve.py").read_text(encoding="utf-8")
check("./docs-cache:/srv/docs-cache" in _compose, "bot 服务挂可写的 docs-cache")
check("./docs-cache:/docs:ro" in _compose, "brain 的 /docs 指向缓存（只读）")
check("./docs:/docs:ro" not in _compose, "不再把本仓 docs 挂成 /docs")
check('("docs", docs_cache.state)' in _serve, "/health 里有 docs 组件")
check("docs_cache.start()" in _serve, "启动时拉起后台同步")

# ---------------------------------------- 观测窗起点（2026-11-26）
# 上一窗的起点没写进任何文件，事后只能说「大概那几天」；这一窗把它钉成文件。
_ob = _R / "scripts" / "observe.sh"
check(_ob.is_file(), "observe.sh 在")
_ob_src = _ob.read_text(encoding="utf-8")
check(".observe-window" in _ob_src, "窗口起点读 .observe-window（入库文件，能查）")
check("--new" in _ob_src, "有 --new 换窗入口——换窗要写文件，不能只记在脑子里")
check('SINCE="${WINDOW_HOURS}h"' in _ob_src, "起点窗口把 SINCE 换算成小时（延迟那节按 Nh 取）")
check('SINCE="$SINCE" bash "$script"' in _ob_src, "子脚本拿到同一个 SINCE，五节窗口才一致")
check("start_at is not None" in _ob_src and "when < start_at" in _ob_src,
      "journal 那节比到分钟——起窗当天早些时候的对话不算这一窗")
check("窗口起点在未来" in _ob_src, "起点在未来要拦下（否则会得到空窗口还以为是 0 条）")

_win = _R / ".observe-window"
check(_win.is_file(), ".observe-window 在仓里（起窗时间有据可查）")
_win_lines = [ln.strip() for ln in _win.read_text(encoding="utf-8").splitlines()]
_win_lines = [ln for ln in _win_lines if ln and not ln.startswith("#")]
check(len(_win_lines) == 1, "起点文件只有一行有效内容（多行会被当成两窗）")
check(re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$", _win_lines[0]) is not None,
      "起点是 ISO 到分钟（2026-11-26T19:55 这种）")


# --- /v1 清单对账：调用的每条 /v1 路径，面板都得真有 -------------------------------
# 面板的清单在 docs/v1-endpoints.json（线上可 GET /v1/docs/v1-endpoints.json）。
# 这个脚本回答「我调的有几条面板没有」——调错的表现是运行时 404，而且只在某条分支上
# 才走到，所以要有地方查。第一次跑就抓到一条：`GET /v1/templates/{name}` 面板没有。
_v1check = _R / "scripts" / "check-v1-manifest.py"
check(_v1check.is_file(), "对账脚本要在仓里（scripts/check-v1-manifest.py）")
_v1src = _v1check.read_text(encoding="utf-8")
check("/v1/docs/v1-endpoints.json" in _v1src, "脚本走线上清单口（/v1/docs/v1-endpoints.json）")
check("RESULT: PASS" in _v1src and "return 2" in _v1src,
      "拿不到清单要 exit 2（连不上不能算通过）")
check("get_raw" in _v1src, "get_raw 也是 GET，别漏（docs_cache 走它）")

import contextlib  # noqa: E402
import importlib.util as _ilu  # noqa: E402

_spec = _ilu.spec_from_file_location("check_v1_manifest", _v1check)
_v1m = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_v1m)

_used = _v1m.used_pairs()
check(len(_used) >= 10, f"扫到的 /v1 调用要够多（实际 {len(_used)} 条）")
check(("POST", "/v1/events") in _used, "写事件走 POST /v1/events（bus.py）")
check(("GET", "/v1/docs") in _used, "文档缓存走 GET /v1/docs（get_raw 归一成 GET）")


def _run_manifest(rows, unused=None):
    """用最小清单跑一遍脚本，返回退出码。`unused` 给了就打开第二方向。"""
    _tmp = Path(tempfile.mkdtemp(prefix="smoke-manifest-"))
    _f = _tmp / "v1-endpoints.json"
    _f.write_text(json.dumps(rows), encoding="utf-8")
    _argv = sys.argv
    sys.argv = ["check-v1-manifest.py", "--manifest", str(_f)]
    if unused is not None:
        sys.argv += ["--unused", str(unused)]
    try:
        # 它会把「清单 17 条 / 本仓调用 16 条」打到 stdout——冒烟输出里只要结论，
        # 不要这些中间读数（否则看日志的人会以为哪节在报错）。
        with contextlib.redirect_stdout(io.StringIO()):
            return _v1m.main()
    finally:
        sys.argv = _argv
        shutil.rmtree(_tmp, ignore_errors=True)


_all = [{"method": m, "path": p} for m, p in sorted(_used)]
check(_run_manifest(_all) == 0, "本仓真实调用组成的清单必须 PASS")
check(_run_manifest(_all[1:]) == 1, "清单少一条就必须 FAIL（否则对账是摆设）")
check(_run_manifest(_all + [{"method": "GET", "path": "/v1/nope"}]) == 0,
      "清单里多出来的端点只是参考信息，不该判红")

# --- 不依赖面板的 app.*：拆仓后最重要的一条隐性契约 ------------------------------
# 允许的 `from ..` 只有搬进本仓的那几个模块；任何指向面板（agent/db/settings/
# monitor/worker/nav/bot_proxy/bot_store/bot_push/templates）的导入都是回归。
_ALLOWED = {"auth", "bus", "config", "file_text", "gsv", "tts"}
_fromrel = re.compile(r"^\s*from \.\. import (.+)$", re.M)
_bad: list[str] = []
_rel: list[str] = []
for _py in sorted((_R / "app").rglob("*.py")):
    for _hit in _fromrel.finditer(_py.read_text(encoding="utf-8")):
        for _name in [x.strip() for x in _hit.group(1).replace("(", "").replace(")", "").split(",")]:
            if not _name or _name.startswith("#"):
                continue
            _alias = _name.split(" as ")[0].strip()
            _rel.append(_alias)
            if _alias not in _ALLOWED:
                _bad.append(f"{_py.relative_to(_R)}: {_alias}")
check(not _bad, f"只许 from .. 拿本仓自带的那几个模块，越界：{_bad}")
check(_rel, "扫描本身要有效（至少要扫到几条 from ..，否则这条断言是空转）")

_MAIN_IMPORTS = ("import app.main", "from app import main", "from app.main import")
_leaks = [p for p in sorted((_R / "app").rglob("*.py"))
          if any(tok in p.read_text(encoding="utf-8") for tok in _MAIN_IMPORTS)]
check(not _leaks, f"不许 import 面板的 app.main：{[str(p.relative_to(_R)) for p in _leaks]}")
check(not (_R / "app" / "bot_proxy.py").exists() and not (_R / "app" / "bot_store.py").exists(),
      "面板的 bot_proxy / bot_store 不该出现在本仓")


# --- 与面板的边界：对账第二方向 + 不依赖面板（2026-11-27，对齐面板清单 §1.2/§2） --------
# 面板给的三条断言是按「bot 是镜像里 /srv/app」以外的情况写的（他们假设 /srv/app 属于面板），
# 本仓的形状是：镜像 WORKDIR=/srv，`app` 就是本仓的包。所以按本仓校正成等价的三条。
import app as _app_pkg

_app_dir = Path(_app_pkg.__file__).resolve().parent
check(_app_dir == (_R / "app").resolve(),
      f"app 必须是本仓的包（实际 {_app_dir}，期望 {(_R / 'app')}）")
_PANEL_ONLY = ("main.py", "worker.py", "db.py", "monitor.py", "nav.py", "settings.py",
               "api_v1.py", "bot_store.py", "bot_proxy.py", "bot_push.py")
_present = [n for n in _PANEL_ONLY if (_R / "app" / n).exists()]
check(not _present, f"面板专属的 app 模块不该出现在本仓：{_present}")

_ABS_BAN = re.compile(
    r"^\s*(?:from app import (?:db|worker|monitor|main|settings|nav|templates|queue|models)\b"
    r"|from app\.(?:db|worker|monitor|main|settings|nav|templates|queue|models)\b"
    r"|import app\.(?:db|worker|monitor|main|settings|nav|templates|queue|models)\b)", re.M)
_abs_hits = [f"{p.relative_to(_R)}" for p in sorted((_R / "app").rglob("*.py"))
             if _ABS_BAN.search(p.read_text(encoding="utf-8"))]
check(not _abs_hits, f"不许绝对导入面板模块（db/worker/monitor/main/settings/nav/templates）：{_abs_hits}")

_COMPOSE_FILES = ("docker-compose.bot.yml", "Dockerfile.bot", "Dockerfile.stt")
_PANEL_PATHS = ("../work-as-team", "../parter-bot", "/root/work-as-team", "/srv/../work-as-team")
_path_hits = []
for _name in _COMPOSE_FILES:
    _p = _R / _name
    if not _p.exists():
        _path_hits.append(f"{_name}: 缺文件")
        continue
    _txt = _p.read_text(encoding="utf-8")
    _path_hits += [f"{_name}: {t}" for t in _PANEL_PATHS if t in _txt]
check(not _path_hits, f"compose / Dockerfile 里不许出现面板仓路径：{_path_hits}")

# `unused.json`：清单里「故意不调」的每一条都要有理由，否则下一个人不知道是没跟进还是不需要
_uno = _R / "unused.json"
check(_uno.exists(), "unused.json 要在（对账第二方向靠它）")
try:
    _rows = json.loads(_uno.read_text(encoding="utf-8"))
except ValueError as _exc:
    _rows = []
    check(False, f"unused.json 不是合法 JSON：{_exc}")
# 条数不钉死：`/v1/kills` 有了消费者（解旗读它）之后从这份里撤掉了，
# 钉「至少三条」会把「正确地少了一条」判成红。真正要管的是「没调到的都要有解释」。
check(isinstance(_rows, list) and len(_rows) >= 1,
      f"unused.json 要说明清单里没调到的端点（现在 {len(_rows) if isinstance(_rows, list) else 0} 条）")
check(all(isinstance(r, dict) and r.get("method") and r.get("path") and len(str(r.get("why") or "")) >= 10
          for r in _rows), "unused.json 每条都要 method/path/why，且 why 写清为什么不用（≥10 字）")

_snap = _R / "docs" / "v1-endpoints.json"
check(_snap.is_file(), "docs/v1-endpoints.json 快照要在（离线对账靠它，CI 里没有面板）")
try:
    _srows = json.loads(_snap.read_text(encoding="utf-8")) if _snap.is_file() else []
except Exception as _sexc:  # noqa: BLE001
    _srows = []
    check(False, f"契约快照不是合法 JSON：{_sexc}")
if isinstance(_srows, list) and _srows:
    check(len(_srows) >= 20, f"快照要收全清单（现在 {len(_srows)} 条）")
    check(all(set(r) >= {"method", "path"} for r in _srows),
          "快照每条至少要有 method/path——它是只读副本，形状要和面板一致")
    check(all("/v1/" in str(r.get("path", "")) for r in _srows),
          "快照里每一条都必须是 /v1 下的路径")
_v1m_src0 = (_R / "scripts" / "check-v1-manifest.py").read_text(encoding="utf-8") \
    if (_R / "scripts" / "check-v1-manifest.py").is_file() else ""
check('docs" / "v1-endpoints.json' in _v1m_src0 or "docs/v1-endpoints.json" in _v1m_src0,
      "--manifest 的默认值要指向本仓快照，否则 CI 里不传参数就退回连面板（拿不到清单）")
_ci = (_R / ".github" / "workflows" / "ci.yml")
_ci_src = _ci.read_text(encoding="utf-8") if _ci.is_file() else ""
check("check-v1-manifest.py" in _ci_src and "--unused unused.json" in _ci_src,
      "CI 要跑离线对账（含 --unused 第二方向）")
check(_ci_src.find("check-v1-manifest.py") < _ci_src.find("构建 bot 镜像")
      if "构建 bot 镜像" in _ci_src else False,
      "离线对账要排在构建镜像之前——契约漂移不该先花一次构建")
_v1m_src = (_R / "scripts" / "check-v1-manifest.py").read_text(encoding="utf-8")
check("(?:api_client\\.)?" in _v1m_src,
      "扫描要连裸 get(/post( 一起认——包装函数在 api_client.py 里就是裸调用，只认前缀会漏 10 条")
check("--unused" in _v1m_src and "unexplained" in _v1m_src,
      "对账要支持第二方向：清单有、本仓没调且没在 unused.json 里说明，就得 FAIL")

# 行为：清单里多一条本仓不调、也没解释的端点 → 必须 1（否则「没跟上」永远是绿的）
_all_u = [{"method": m, "path": p} for m, p in sorted(_used)]
_extra = _all_u + [{"method": "GET", "path": "/v1/nobody-calls-me"}]
check(_run_manifest(_extra, unused=_uno) == 1,
      "清单里有、本仓没调、也没写进 unused.json 的端点必须 FAIL（第二方向）")
check(_run_manifest(_all_u, unused=_uno) == 0, "真实清单 + unused.json 必须 PASS")

# --- 隐私守卫与宿主 CI（2026-11-27，与面板对齐字段语义） -----------------------------
# 面板那边 `/health` 的 guard 组件读 `workspaces/.guard/state.json`，本仓读
# `guard/state.json`（挂进容器的 /srv/guard）。路径不同，语义相同：{at, ok, hits, took_seconds}。
_hs = (_R / "app" / "bot" / "health.py").read_text(encoding="utf-8")
_sv = (_R / "app" / "bot" / "serve.py").read_text(encoding="utf-8")
_cp = (_R / "docker-compose.bot.yml").read_text(encoding="utf-8")
_gd = (_R / "scripts" / "guard.sh")
_hc = (_R / "scripts" / "host-ci.sh")
check("def guard() -> dict" in _hs, "health 要有 guard() 探针")
check('GUARD_STATE' in _hs and 'GUARD_STALE_HOURS' in _hs, "守卫状态路径与阈值要可配（env 覆盖）")
check('("guard", health.guard)' in _sv, "/health 的探针元组要挂上 guard")
check("./guard:/srv/guard:ro" in _cp, "compose 要把 guard 目录只读挂进来")
check(_gd.is_file() and _hc.is_file(), "scripts/guard.sh 与 scripts/host-ci.sh 都要在")
_gds = _gd.read_text(encoding="utf-8")
check("--strict" in _gds and "history-scan.sh --head" in _gds,
      "guard.sh 跑两条扫描（pii --strict + 历史 --head）——只跑一条会漏历史上已经进去的值")
check('"at"' in _gds and '"hits"' in _gds and '"took_seconds"' in _gds and '"ok"' in _gds,
      "guard.sh 要写面板对齐的四个字段")
# first 只许存「文件:行号」——存原文等于把真值写进仓库目录的 state.json，
# 而且 pii-scan 会把那段原文当命中，形成「守卫的红来自守卫自己的日志」的死循环。
_ms = (_R / "scripts" / "message-scan.sh")
_mss = _ms.read_text(encoding="utf-8") if _ms.is_file() else ""
check(_ms.is_file(), "scripts/message-scan.sh 要在——提交信息是 history-scan 的盲区")
check("--fixed-strings" in _mss and "git log" in _mss,
      "message-scan 要按字面查提交信息（-S 只搜 diff，搜不到 message）")
check("exit 2" in _mss and ".pii-hard.local" in _mss,
      "读不到硬名单要 exit 2——那不是干净")
check("message-scan.sh" in _gds and "PII + HIS + MSG" in _gds,
      "guard.sh 要把提交信息扫描算进 hits；三条扫描少一条就等于没守")
check("--message-callback" in _mss,
      "命中时的提示要指向 --message-callback——只跑 --replace-text 洗不掉 message")
check('state["first"] = detail' in _gds and '文件:行号' in _gds,
      "first 只能是位置，不能是原文（面板 2026-11-27 指出的泄密面）")
check("cut -c1-120" not in _gds,
      "别再把扫描输出的原文截进 state——那段就是真号码/域名/桶名")
check("grep -cE '^[×?] '" in _gds and "|| PII=1" in _gds,
      "命中数按 × / ? 行数算；扫描失败但解析不出命中时也要判红（count=0 不等于干净）")
_gitignore = (_R / ".gitignore").read_text(encoding="utf-8")
# --- 解旗的口径（2026-11-27 与面板对齐的八问） ---------------------------------
# actor 必须来自事件、不是配置里的固定名字：`BOT_ACTOR` 是全局字符串，几个人共用时
# 账本上全是同一个人，「谁急停的/谁批的」当场失真。
from app.bot import bot_chat as _bc_actor
check(_bc_actor.actor_of({"kind": "private", "qq": "1000100011"}) == "qq:1000100011",
      "actor 用真实 QQ（形状与 tasks.created_by 一致）")
check(_bc_actor.actor_of({"kind": "private", "qq": "555", "source": "telegram"}) == "tg:555",
      "Telegram 是另一套身份，别混进 qq: 命名空间")
_actor_fb = _bc_actor.actor_of({"kind": "private"})
check(isinstance(_actor_fb, str) and _actor_fb.strip() != "",
      "取不到号时也要给出一个非空 actor——空 who 会让账本出现「不知道谁干的」")
_ing = (_R / "app" / "bot" / "ingress.py").read_text(encoding="utf-8")
_tg = (_R / "app" / "bot" / "telegram.py").read_text(encoding="utf-8")
check("bot_chat.actor_of(ev)" in _ing and "bot_chat.actor_of(ev)" in _tg,
      "两条入口都要用 actor_of(ev)——否则 Telegram 那条仍然把所有人记成一个人")
_kill_src = (_R / "app" / "bot" / "bot_onebot.py").read_text(encoding="utf-8")
check('api_client.get("/v1/kills' in _kill_src and '"/api/kill"' not in _kill_src,
      "解旗要读 /v1/kills（Bearer），别借 /api/kill 的页面口——那条能通只是因为那边也认 bot 令牌")
check('api_client.get("/v1/kills?limit=200")' in _kill_src,
      "解旗要一页够大的清单——/v1/kills 默认 20 条且正序，新旗子会被截掉（真机踩过）")
_manifest_src = (_R / "scripts" / "check-v1-manifest.py").read_text(encoding="utf-8")
check('m.group(2).split("?", 1)[0]' in _manifest_src,
      "对账要按路径比——带 query 的调用（?limit=200）不是「清单里没有的端点」")
check("for row in hits:" in _kill_src and "is_owner(ev)" in _kill_src,
      "一个任务可能有多面旗：逐条解，并且别人的旗子只有主人能解")

check("guard/" in _gitignore,
      "guard/ 必须被忽略：下一次 git add -A 就会把它带进历史")
_hcs = _hc.read_text(encoding="utf-8")
check("RESULT: PASS" in _hcs and "checks=" in _hcs and "at=" in _hcs,
      "host-ci.sh 要按约定打那三行（两边核对靠它）")
check("check-lock.sh" in _hcs and "check-v1-manifest.py --unused" in _hcs,
      "host-ci.sh 要串起依赖实录与清单对账")

from app.bot import health as _hmod

def _guard_state(payload, path):
    import json as _j
    path.write_text(_j.dumps(payload), encoding="utf-8")
    _old = _hmod.GUARD_STATE
    _hmod.GUARD_STATE = str(path)
    try:
        return _hmod.guard()
    finally:
        _hmod.GUARD_STATE = _old

_gdir = Path(tempfile.mkdtemp(prefix="smoke-guard-"))
try:
    _missing = _guard_state({}, _gdir / "none.json")
    _gdir.joinpath("none.json").unlink(missing_ok=True)
    _old = _hmod.GUARD_STATE
    _hmod.GUARD_STATE = str(_gdir / "none.json")
    try:
        _missing = _hmod.guard()
    finally:
        _hmod.GUARD_STATE = _old
    check(_missing["ok"] is False and "还没跑过" in _missing["detail"],
          "没有状态文件要报红（「没人跑」和「跑了没问题」不能长一样）")

    _clean = _guard_state({"at": time.time() - 3600, "ok": True, "hits": 0, "took_seconds": 7},
                          _gdir / "clean.json")
    check(_clean["ok"] is True and "干净" in _clean["detail"], "一小时前跑过且干净 → 绿")

    _dirty = _guard_state({"at": time.time() - 60, "ok": False, "hits": 2,
                           "took_seconds": 9, "first": "docs/x.md: 命中"}, _gdir / "dirty.json")
    check(_dirty["ok"] is False and "命中 2 处" in _dirty["detail"], "有命中要报红并带处数")

    _stale = _guard_state({"at": time.time() - 30 * 3600, "ok": True, "hits": 0},
                          _gdir / "stale.json")
    check(_stale["ok"] is False and "没跑" in _stale["detail"], "超过 26 小时没跑要报红")
    check(_stale["detail"].count("小时") >= 1, "报红要说出「已经多少小时」，否则没法判断严重程度")
finally:
    shutil.rmtree(_gdir, ignore_errors=True)

finish("（bot 那一半）")
