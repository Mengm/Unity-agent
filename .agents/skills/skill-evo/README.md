# skill-evo

> 把本地 `skill-evo-runtime` 包装成 Claude Code 可直接调用的 skill,给 monorepo 里任何一个 skill 跑一轮 LLM-as-Judge 评估,并打开 dashboard 看结果。

---

## TL;DR

```
/skill-evo i18n          # 评估 i18n skill,结果展示在浏览器 8765 端口
/skill-evo /path/to/AGENTS.md
                         # 用 repo-relative path + hash 自动生成唯一 run 名
```

需要预先满足:
- `python3.13` 已装(`brew install python@3.13`)
- 兄弟仓库 `skill-evo-runtime` 已 clone 到 `../skill-evo-runtime/`(与本 repo 同级)
- 待评估的 skill 已有评测数据(`eval_set.jsonl` + `judge_config.json`)放在 `~/.skill-evo/data/runs/<name>-eval/`

首次使用追加 `--install`:`/skill-evo --install` 会跑 bootstrap 自动建 venv + 同步 runtime。

需要在本地仓库改 runtime Python 代码并立即生效?用 `/skill-evo --install --sync <repo-root>`:把 `~/.skill-evo/runtime/` 变成本地 checkout 的软链接。`<repo-root>` **必填**且必须是仓库根目录(如 `$HOME/path/to/skill-evo-runtime`,其下需包含 `packages/skill-evo-runtime/`)。不接受 subtree 目录,也没有 env 变量或默认值兜底。详见下方"调试本地 runtime"FAQ。

---

## 这个 skill 解决什么问题?

**你写了一个 skill (比如 `i18n`、`security-audit`),怎么知道它是不是真的能让 agent 把任务做对?**

传统做法:写完 → 找几个 case 手动跑 → 用眼睛看 agent 输出 → 凭感觉打分。问题:不能复现、没有维度拆分、改一行就要重头来。

`skill-evo` 的做法:
1. **数据驱动**:把测试 case 落成 `eval_set.jsonl`,每条带 `prompt` + `expected.completion_criteria`
2. **多维度评分**:在 `judge_config.json` 定义评分维度(如"组件选用准确性"、"复用既有 util"、"类型安全"),每个维度自带权重 + 0/0.5/1 三档锚定描述
3. **LLM-as-Judge**:让强 LLM 按维度逐 case 打分,产出 `report.json` (含 `overall_score` + `by_dimension` + `worst_cases`)
4. **Dashboard 可视化**:FastAPI SSR 页面,可看每个 case 的逐维度分数 + judge reasoning + 跨 run 对比

成本侧:默认 `--mode judge-only` 只调 LLM 评 doc 文本,不跑 agent rollout,**不烧 Claude/Codex 配额、不依赖 Docker、不依赖 sandbox**。

需要真正跑 agent 时切 `--mode full`,runtime 会按当前环境自动挑 **Claude Code** 或 **Codex CLI**(可通过 `SKILL_EVO_AGENT_BACKEND=claude|codex|auto` 强制切换)。默认 plan-only / read-only:agent 只阅读+产出 transcript,不改代码;改完后把 transcript 喂给 judge LLM 打分。

---

## 适用场景

### 场景 1:写完新 skill,验收质量

刚写完一个 `arco-component` skill,想知道它能不能让 agent 在不同复杂度的 PRD 下都选对组件。

```
1. 准备 5-10 个 case,放进 ~/.skill-evo/data/runs/arco-component-eval/eval_set.jsonl
2. 定义 3 个评分维度(组件准确性 / 复用既有 hook / 类型完整),放进 judge_config.json
3. /skill-evo arco-component
4. 看 dashboard → 哪个 case 得分低 → 改 skill → 再跑
```

### 场景 2:跨 skill 版本对比(回归)

升级了 `i18n` skill 的内容(比如把术语表从 30 词扩到 100 词),想确认新版本不退化。

```
1. /skill-evo i18n   # 旧版基线
2. 修改 .claude/skills/i18n/SKILL.md
3. /skill-evo i18n   # 新版 report.json 自动覆盖,但 iterations/ 保留历史
4. 在 dashboard 用 "improvements" 视图 diff iter-N 与 iter-N+1
```

### 场景 3:跨 skill 横向打榜

想看 monorepo 内 5 个 skill 哪个相对最弱,优先优化哪一个。

```
for s in arco-component i18n security-audit fixloop graphify; do
  /skill-evo $s
done
# Dashboard /runs 列表自动按 overall_score 排序,一眼看完
```

### 场景 4:CI 守门(高级用法)

把 skill doc 改动放进 PR 时,CI 自动跑 `evaluate_skill.py --mode judge-only`,分数低于阈值就拦截。

> 注:这是 skill 主流程之外的接入方式,直接调底层脚本即可,不走 `/skill-evo`。

### 场景 5:循环迭代 skill 内容(实验性)

不只是评估,而是用 GEPA 5 步循环让 reflection LLM 自动改写 skill doc。这是 `references/improvement-loop.md` 覆盖的能力,目前要写少量 Python 启动代码。

### 不适用的场景

- ❌ **评测后端代码的功能正确性** —— 用 unit test / e2e test,不要用 LLM judge
- ⚠️ **评测 agent 完整轨迹**(多轮、工具调用、文件改动) —— 走 `--mode full`,runtime 支持 Claude Code 与 Codex 两种 CLI 后端;默认 read-only,只读源码+产出 transcript,judge LLM 再据此打分。如需真正改代码再跑 `tsc:build`/lint,需要把 `SKILL_EVO_AGENT_PERMISSION=acceptEdits` / `SKILL_EVO_AGENT_SANDBOX=danger-full-access` / `SKILL_EVO_RUN_STATIC_CHECKS=1` 都打开
- ❌ **当 ground truth 评测** —— LLM judge 有 ±0.05 抖动,不适合做精确的"对/错"判定

---

## 文件清单

```
.claude/skills/skill-evo/        (软链到 .agents-standard/skills/skill-evo/)
├── SKILL.md                     主入口,Claude 调 /skill-evo 时读这个
├── install.sh                   幂等 bootstrap (venv + rsync runtime)
├── README.md                    本文档,给人类看
└── references/
    └── improvement-loop.md      GEPA 5 步循环指南(可选进阶)
```

运行时数据落在 `~/.skill-evo/`(skill 之外):

```
~/.skill-evo/
├── .venv/                       Python 3.13 venv
├── runtime/                     skill-evo-runtime 的 rsync 镜像(`--install --sync` 模式下是软链接,指向本地 checkout)
├── VERSION                      用于幂等同步比对(sync 模式会写入 `<版本>+sync` 哨兵)
└── data/runs/<name>-eval/
    ├── eval_set.jsonl           测试 case 集
    ├── judge_config.json        评分维度与权重定义
    ├── report.json              ← 每次 /skill-evo 覆盖
    ├── eval.log                 完整 stdout 日志
    └── iterations/iter-N/{before,after}/   循环优化的历史快照(仅循环模式产生)
```

---

## 准备数据:`eval_set.jsonl` 与 `judge_config.json`

参考已有 run:`~/.skill-evo/data/runs/i18n-eval/`。

### `eval_set.jsonl`(每行一个 JSON object)

最小字段:
```json
{
  "id": "i18n-001",
  "category": "translation",
  "difficulty": "easy",
  "prompt": "给以下英文按钮文本加上 zh-CN / ja-JP 翻译: 'Save', 'Cancel'",
  "expected": {
    "completion_criteria": [
      "返回的 zh-CN 文案符合产品术语表",
      "ja-JP 使用敬体而非常体",
      "key 命名遵循 module.submodule.label 规范"
    ]
  }
}
```

可选增强字段(具体见 `~/.skill-evo/data/runs/i18n-eval/eval_set.jsonl`):
- `context.files_to_read[]` — 让 agent 先读哪些文件
- `context.domain_hint` — 业务领域提示
- `tags[]` — 自定义标签,dashboard 可分组
- `weights{}` — 当前 case 覆盖全局维度权重

### `judge_config.json`

最小骨架:
```json
{
  "target_name": "i18n",
  "dimensions": [
    {
      "name": "terminology_accuracy",
      "weight": 0.4,
      "description": "翻译用词是否符合产品术语表",
      "score_anchors": {
        "0.0": "完全错用术语或自造词",
        "0.5": "部分正确,有 1-2 处偏离术语表",
        "1.0": "完全遵循术语表,无歧义"
      }
    },
    {
      "name": "key_naming",
      "weight": 0.3,
      "description": "i18n key 命名是否遵循 module.submodule.label",
      "score_anchors": {
        "0.0": "key 命名混乱或冲突",
        "0.5": "命名规范但层级不准确",
        "1.0": "完全遵循约定且层级清晰"
      }
    },
    {
      "name": "locale_completeness",
      "weight": 0.3,
      "description": "是否所有目标 locale 都有翻译",
      "score_anchors": {
        "0.0": "缺失目标 locale",
        "1.0": "完整覆盖所有目标 locale"
      }
    }
  ],
  "related_files": {
    "glossary": "docs/i18n/glossary.md",
    "naming_spec": "docs/i18n/key-naming.md"
  }
}
```

`related_files` 中列出的文件会被自动读取并塞进 judge 的 prompt 上下文,**让 judge 也能看到你的术语表**(否则它没法判断"符合术语表"这种维度)。

---

## 命令一览

| 命令 | 行为 |
|---|---|
| `/skill-evo` | 引导式:列出已有 run,问你选哪个 |
| `/skill-evo <name>` | 跑 `~/.skill-evo/data/runs/<name>-eval/` 下的评测 → 起 dashboard |
| `/skill-evo /path/to/SKILL.md` 或 `/path/to/AGENTS.md` | 根据候选文件的 repo-relative path 派生稳定唯一的 `<name>`,避免多个 `AGENTS.md` 都落到 `AGENTS-eval` |
| `/skill-evo <name> --cases id1 id2` | 只跑指定 case id,做小范围验证 |
| `/skill-evo <name> --mode full` | 加跑 agent rollout(慢、贵;Claude Code 或 Codex CLI 后端,由 `SKILL_EVO_AGENT_BACKEND` 控制) |
| `/skill-evo --ui-only` | 跳过评测,只起 dashboard |
| `/skill-evo --ui-only <name>` | 起 dashboard 并直跳到该 run |
| `/skill-evo --install` | 强制重跑 bootstrap (从 git 拉最新 runtime,rsync 到 `~/.skill-evo/runtime/`) |
| `/skill-evo --install --sync <repo-root>` | 跳过 git,把 `~/.skill-evo/runtime/` 软链接到本地 checkout;`<repo-root>` **必填**,且必须是含 `packages/skill-evo-runtime/` 的外层仓库根目录 |

---

## 常见问题

**Q: 第一次跑卡在 `python3.13 not found`?**
A: `brew install python@3.13`,再 `/skill-evo --install`。

**Q: 卡在 `runtime source not found at ../skill-evo-runtime/runtime`?**
A: 检查上游 sparse checkout 里是否存在 `packages/skill-evo-runtime/runtime`。如果要调本地 runtime，用 `/skill-evo --install --sync /abs/path/to/skill-evo-runtime`。

**Q: Dashboard 起不来,提示三个端口都被占?**
A: `lsof -i :8765 -i :8766 -i :8767` 找占用进程。常见是上次会话留的 uvicorn,`kill <PID>` 即可。

**Q: 同一份 candidate 跑两次,分数差 0.05?**
A: LLM judge 抖动正常。**重跑 3 次取中位数**判断是否真实变化,不要据一次的差异下结论。详见 `references/improvement-loop.md` 的 pitfalls 表。

**Q: 多个待评估文件都叫 `AGENTS.md`,run 名会不会撞?**
A: 不会。传路径时 `/skill-evo` 会调用 `derive_target_name.py`,用候选文件的 repo-relative path 生成 slug,再拼 8 位 SHA-1 路径 hash。例如 `packages/alpha/AGENTS.md` 会变成类似 `packages-alpha-agents-a1b2c3d4`,另一个目录下的 `AGENTS.md` 会得到不同 id。普通 `/skill-evo i18n` 这种显式名字保持不变。

**Q: 所有维度都打 0.3-0.5,看起来 judge 在"不知道答案"?**
A: 大概率是 `judge_prompt_template` 在让 judge 评"这个 doc 能不能让 agent 完成任务",但没给 judge 候选答案。改成评 doc 本身,或者在 prompt 里加入"假定 agent 完全按 doc 执行,产出会是什么"。

**Q: `--mode full` 用的是 Claude 还是 Codex?怎么切?**
A: 默认 `SKILL_EVO_AGENT_BACKEND=auto`,在 Codex 终端(检测 `CODEX_SHELL` / `CODEX_CI` / `CODEX_THREAD_ID`)用 `codex exec`,其他情况优先 Claude(`claude --print`),Claude 不可用时回退 Codex。强制切换:`SKILL_EVO_AGENT_BACKEND=codex /skill-evo <name> --mode full` 或 `SKILL_EVO_AGENT_BACKEND=claude …`。CLI 路径可用 `CLAUDE_CLI_PATH` / `CODEX_CLI_PATH` 覆盖。

**Q: 想在本地仓库改 runtime Python 代码并立即生效,不想每次 push 后再 install?**
A: `/skill-evo --install --sync $HOME/path/to/skill-evo-runtime`。`<repo-root>` 参数必传,且必须是含 `packages/skill-evo-runtime/` 子目录的仓库根目录;`install.sh` 内部固定追加 `packages/skill-evo-runtime/`,把 `~/.skill-evo/runtime/` 改成软链接指向 `<repo-root>/packages/skill-evo-runtime/runtime`。不接受直接传 subtree 目录,也没有 env 变量或默认值兜底——少传或传错会立即报错退出。之后改本地 .py 文件后直接重跑 `/skill-evo <name>` 即可,不必再 install。想切换回 git-pull 模式,跑一次 `/skill-evo --install`(不带 `--sync`),会自动删除软链接并 rsync 出真目录。`VERSION` 文件会写 `<版本>+sync` 哨兵帮助识别当前形态。

**Q: 这个 skill 和官方 `gepa-ai/gepa` 是什么关系?**
A: 上游 `gepa-ai/gepa` 是论文实现 + 通用框架,它的 `gskill` 子模块用 SWE-bench + Docker rollout 优化"编程 skill"。本地 runtime 是它的"judge-only + 多文件树 candidate + FastAPI dashboard"分支,适用于评估 skill **文档** 而非代码补丁。两者共享 `gepa.optimize_anything` 优化器。

---

## 想做得更深?

- 想看每个 judge 的具体职责 → `SKILL.md` 中的 "Judges" 表
- 想跑完整 GEPA 5 步循环让 reflection LLM 自动改 skill → `references/improvement-loop.md`
- 想自己写 judge → 参考 `~/.skill-evo/runtime/judges/base.py` 的 `BaseJudge` ABC + `~/.skill-evo/runtime/judges/generic_skill.py` 的实现

---

## 反馈与排查记忆

会话中累积的踩坑经验已沉淀到全局 memory:
- `feedback_gepa_judge_prompt.md` — judge prompt 框架陷阱
- `feedback_gepa_llm_jitter.md` — LLM 抖动识别方法
- `feedback_gepa_line_budget_tradeoff.md` — 行数 vs 分数权衡

下次 Claude 在跑评测时会自动应用这些经验,不需要手动提醒。
