# NBA 伤停信息

## 自动流程

1. 本机每 12 小时运行 `run-sync.ps1`，采集 ESPN 英文伤停数据。
2. 只有数据变化时，脚本会提交 `data/espn-injuries.raw.json` 到 GitHub。
3. GitHub Actions 使用仓库 Secret `DEEPSEEK_API_KEY` 调用 DeepSeek，生成中文 `data/injuries.json`。
4. Cloudflare Pages 检测到提交后自动发布网页。

## 首次本机配置

```powershell
git clone https://github.com/panlei4218-byte/nba-injury-cn.git
cd nba-injury-cn
python scripts/collect_espn.py
```

确认 `git push origin main` 能正常使用后，执行：

```powershell
.\install-scheduled-task.ps1
```

在 GitHub 仓库 Settings → Secrets and variables → Actions 中创建 `DEEPSEEK_API_KEY`。密钥不要提交到代码或网页中。

## 访问次数（Cloudflare D1）

在 Cloudflare 的 **Storage & databases → D1** 创建一个免费数据库，例如 `nba-injury-visits`。在该数据库 Console 执行 `schema.sql` 的内容，然后在 Pages 项目 **Settings → Functions → D1 database bindings** 新增绑定：

- Variable name：`VISITS_DB`
- D1 database：`nba-injury-visits`

保存后重新部署一次即可在网页顶部显示累计访问次数。
