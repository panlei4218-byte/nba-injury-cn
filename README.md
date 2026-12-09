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
