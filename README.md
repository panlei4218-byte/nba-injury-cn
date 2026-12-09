# NBA 伤停信息

## 自动流程

1. 本机循环启动器每 12 小时运行 `run-sync.ps1`，采集 ESPN 英文伤停数据。
2. 只有数据变化时，脚本会提交 `data/espn-injuries.raw.json` 到 GitHub。
3. GitHub Actions 使用仓库 Secret `DEEPSEEK_API_KEY` 调用 DeepSeek，生成中文 `data/injuries.json`。
4. Cloudflare Pages 检测到提交后自动发布网页。

## 首次本机配置

```powershell
git clone https://github.com/panlei4218-byte/nba-injury-cn.git
cd nba-injury-cn
python scripts/collect_espn.py
```

在 GitHub 仓库 Settings → Secrets and variables → Actions 中创建 `DEEPSEEK_API_KEY`。密钥不要提交到代码或网页中。

## 访问次数（Cloudflare D1）

在 Cloudflare 的 **Storage & databases → D1** 创建一个免费数据库，例如 `nba-injury-visits`。在该数据库 Console 执行 `schema.sql` 的内容，然后在 Pages 项目 **Settings → Functions → D1 database bindings** 新增绑定：

- Variable name：`VISITS_DB`
- D1 database：`nba-injury-visits`

保存后重新部署一次即可在网页顶部显示累计访问次数。
# 本地自动采集启动

双击 `启动NBA伤停循环同步.cmd`，程序会立即同步一次 ESPN 伤停数据，之后每 12 小时自动重复一次。

- 保持弹出的窗口打开或最小化；关闭窗口、重启电脑后循环会停止，需要再次双击启动。
- 每次同步的采集、推送和报错日志在 `logs\\sync-日期.log`；循环本身的启动、完成和下次执行时间在 `logs\\loop-日期.log`。
- 只在 ESPN 数据变化时推送 GitHub；GitHub 再自动翻译并发布网站。

