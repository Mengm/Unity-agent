# Windows Player 关窗与退出

玩家请求关闭或取消退出时，Player 应完整结束当前帧，避免重复清理，保留指定退出码。

## Sub-features
- close 窗口关闭、系统菜单和帧内同步请求。
- veto 否决、重入、同帧 Application.Quit。

## How to get to it (user POV)
在独立测试 Player 中点关闭、用系统菜单关闭，并用已审查的测试场景分别触发帧内同步请求。

## Driving it with verification-harness
Preconditions: 核实实际加载的 UnityPlayer.dll 路径与摘要、PDB GUID/age、图形 API、IL2CPP 变体。对照组使用相同游戏数据，不操作用户进程。
- 按 `JNPM-868635-verification.md` 的测试矩阵分别启动每个用例。记录 WM_CLOSE 或 SC_CLOSE、同步调用返回、Update 返回、帧末、wantsToQuit、PlayerCleanup 和进程退出。确认帧内不提前释放、批准后仅清理一次。
- 同帧重复关闭和退出回调重入只询问一次。首次否决后确认游戏继续多帧且能再次关闭。把 Application.Quit(37) 与关闭请求按两种顺序运行，核对退出码 37。登记 VH.player、VH.lifetime。

## Gotchas
- 历史 #868635 的 D3D11 矩阵含 9 种操作。消息泵离线回放不能代替真实 Player。普通登录资源加载不覆盖启用 GSDK 的实名回调。
