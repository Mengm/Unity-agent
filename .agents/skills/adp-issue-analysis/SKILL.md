---
name: adp-issue-analysis
description: ADP / JN Workflow 历史包体搜索、内网包体链接、ADP Query、App ID、客户端版本、底包版本和热更版本核对。按授权下载独立文件、构建日志、BuildSVT.log、Manifest、资源清单和索引。按 App ID 追溯 Unity 引擎 Git Revision、P4 CL 和 Alfred 构建。
---

# ADP 历史包体查询

在已获授权的 T3 调查中，按设备、事件时间和上报版本分组。缺少包体链接也可按已知组合查找。PC 首次安装和当前版本可分别用 `--adp-version` 对照，运行时热更号单独核实。不要跨组拼接版本，不使用默认包或最新包。

1. Windows 使用 Python 3.11+，读取 `download-install-apk` Skill 目录下明文 `adp.credential.json` 的 `token` 项，详见[凭据说明](../jnpm-cli/references/credentials.md)。将 `$SkillDir` 设为本技能真实目录。[命令及字段](references/command-catalog.md)列出允许的输入、范围和失败处理。
2. 搜索页或关键词用 `search`，在有限分页内做本地元数据匹配。网页的查询标识可能无法直接命中。已知数字 App ID 或详情链接用 `detail`，仅核对文件用 `files`。这些命令只查元数据。修复测试交接已授权下载时，核对 App ID、有效文件名和文件 ID 后优先取独立日志和清单，再按需取包体。仅在内存使用临时链接，不向下载地址转发 ADP 凭据。
3. 逐项复核候选、分页覆盖、项目、平台、版本语义、实际文件名和构建标识。未核实字段保持未知，多候选保留差异。搜索结果不能证明事故设备使用了该构建。
4. 仅在需要额外的构建详情或阶段日志时读 [Alfred](../alfred-issue-analysis/SKILL.md)。核实设备、时间、平台、底包、热更（含 0）和构建标识的对应关系。按原查询范围记录证据，分页不全、无权限或执行失败均不能判定为不存在。下载前核对已有文件的版本、来源与哈希，版本变化或文件损坏时重新获取。保留脱敏标识，勿粘贴原始响应。

## 独立文件

使用核实过的 `$appId`。先复用已有文件，缺文件时从 `files` 结果选取本轮需要的登记全名赋给 `$fileName`，按授权取该文件，不加载平台整包技能。

```powershell
py -3 -P -B -X utf8 (Join-Path $SkillDir 'scripts/adp_query.py') files --app-id $appId
py -3 -P -B -X utf8 (Join-Path $SkillDir 'scripts/download_evidence.py') --app-id $appId --file-name $fileName
```

默认输出至新临时目录。文件重名时单独指定 `--file-name` 和 `--file-id`。检查退出码、`ok` 及每项的路径、大小和 SHA-256。[文件类型与失败处理](references/command-catalog.md#独立文件下载)

## 从 App ID 查引擎提交

已授权读取打包及引擎构建日志、P4 元数据时执行以下命令。支持一次传入多个数字 ID。仅获准查 ADP 元数据时仍用 `detail`。

```powershell
py -3 -P -B -X utf8 (Join-Path $SkillDir 'scripts/trace_engine_revision.py') --app-id 144334
```

按[引擎追溯结果说明](references/command-catalog.md#引擎追溯)区分日志交叉验证、仅 P4 取证和证据冲突。用 `platform_cl` 定位平台构建，保留 ADP 的 `unity_cl` 作为对照。
