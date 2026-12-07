# 安全策略

## 报漏洞

不要开公开 issue。用 GitHub 的私有漏洞报告（Security → Advisories → Report a vulnerability），
或者在仓库里找到维护者的联系方式直接说。

请写清：影响哪个组件（`bot` / `napcat` 桥 / `brain` / `stt` / `gsv` / `/v1` 调用）、
怎么复现、能不能从外部触发、以及你判断的影响范围。

## 本仓的凭据规矩

- **凭据不进仓库**。`BOT_TOKEN`、`NAPCAT_TOKEN`、`NAPCAT_REPORT_TOKEN`、`SERVICE_TOKEN`、
  `GSV_TOKEN`、`BOT_ADMIN_PASSPHRASE`、模型 API key 全部只放部署机的 `.env`。
  仓库里只有 `.env.bot.example`（值全空）。
- **号码与域名是占位的**：`1000100010`（主号）、`1000100011`（测试号）、`2000100010`（群）、
  `203.0.113.x`（IP）、`example.invalid`（域名）。真实值只在部署机与本机 `.pii-hard.local`。
- 提交前本地会跑 `scripts/pii-scan.sh --strict`（`.pre-commit-config.yaml` 里已挂），
  全历史扫描用 `scripts/history-scan.sh`。

## 历史上的一次清洗

本仓 2026-11-24 做过一次全历史清洗（`git filter-repo --replace-text`，把所有真实号码/域名/IP
换成上面的占位值，旧对象已 `gc`）。所以**不要把"历史里还有真实值"当成结论**：先跑
`bash scripts/history-scan.sh` 看一眼，它是逐条扫的。

## 不做什么

- 不接受"把真实部署值提交进来以便一键部署"这类 PR。
- 不接受把 `napcat` 的登录态、cookie、二维码文件提交进来。
