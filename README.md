# Shadowrocket Enhanced · 小火箭分流增强版

基于 [johnnyliat/shadowrocket-lazy-dns-split](https://github.com/johnnyliat/shadowrocket-lazy-dns-split)，保留 36 张分流规则表、未知域名按 IP 判断和每日同步。增加独立服务分组、固定 AI 出口、自动测速、故障切换和广告例外。两版都需要自备节点，建议使用 Shadowrocket 2.2.92 或更高版本。

## 导入

平时使用 **jsDelivr 主线路**。完整保留 36 张分流表，包括 Global 和 China。下面两个配置文件都约 13 KB，去广告版会另行下载一张广告表。已经正常使用的配置无需重新导入。

| [基础版](https://cdn.jsdelivr.net/gh/hhzz317318-web/shadowrocket-enhanced@main/dist/cdn.conf) | [去广告版](https://cdn.jsdelivr.net/gh/hhzz317318-web/shadowrocket-enhanced@main/dist/cdn-ad.conf) |
| :---: | :---: |
| <img src="docs/cdn.png" width="210" alt="基础版二维码"> | <img src="docs/cdn-ad.png" width="210" alt="去广告版二维码"> |
| 36 张规则表 | 36 张分流表与 1 张广告表 |

**从 GitHub Raw 切换** 如果旧链接超时，请保留旧文件，在下方「手机操作」中按步骤添加上面的链接并选择「使用配置」。只刷新旧文件中的规则集不会改掉下载地址。已使用本仓库的 `cdn.conf` 或 `cdn-ad.conf` 可继续使用原地址。

### GitHub Pages 备用线路

主线路下载超时或多张规则表反复失败时，保留原文件，添加同版本的备用链接并点 **使用配置**。备用版的主配置、全部规则表和后续更新独立走 GitHub Pages。规则顺序、DNS、策略组和广告例外与主线路一致。

| [基础版备用](https://hhzz317318-web.github.io/shadowrocket-enhanced/backup.conf) | [去广告版备用](https://hhzz317318-web.github.io/shadowrocket-enhanced/backup-ad.conf) |
| :---: | :---: |
| <img src="docs/backup.png" width="210" alt="基础版 GitHub Pages 二维码"> | <img src="docs/backup-ad.png" width="210" alt="去广告版 GitHub Pages 二维码"> |

**切换需要手动操作一次。** 两条线路使用独立文件名。在「配置」中选中要使用的文件即可切换，切换后核对代理分组选择。主线路异常时，备用线路可能暂时停留在上次通过校验的版本。[备用下载页](https://hhzz317318-web.github.io/shadowrocket-enhanced/)

### 兼容原文件名的 jsDelivr 链接

| [基础版](https://cdn.jsdelivr.net/gh/hhzz317318-web/shadowrocket-enhanced@main/dist/enhanced.conf) | [去广告版 · 内嵌广告表](https://cdn.jsdelivr.net/gh/hhzz317318-web/shadowrocket-enhanced@main/dist/enhanced-ad.conf) |
| :---: | :---: |
| <img src="docs/base.png" width="210" alt="基础版配置二维码"> | <img src="docs/ad.png" width="210" alt="去广告版配置二维码"> |
| 与上面的基础版规则相同 | 广告规则随主配置一起下载，其余 36 张分流表单独下载 |

### 手机操作

1. 先保留当前可用的配置。在小火箭底部打开 **配置**，用左上角扫码，或复制对应的配置链接，在 **配置 → 远程文件 → ＋** 中粘贴。首页的扫码入口用于节点。
2. 点远程文件，选择 **使用配置**。核对本地文件的选中标记，回首页选一个可用节点，将 **全局路由** 设为 **配置**，再连接。
3. 要每天检查更新，在小火箭 **设置 → 配置** 中开启 **自动后台更新**，间隔选 **1 天**。在 iOS **设置 → 通用 → 后台 App 刷新** 中允许 Shadowrocket 刷新。iOS 决定实际执行时间。手动刷新整份配置用 **更新配置**。仅使用或编译本地配置只刷新规则集等远程资源。[更新说明](https://github.com/LOWERTOP/Shadowrocket/wiki#自动更新)

### 固定 ChatGPT、Claude、Gemini 的出口

在首页下拉进入代理分组，在 **AI固定** 里选定一个节点，再把 **AI服务** 切到 **AI固定**。有多个美国节点时也可用 **美国手选**。默认的 **PROXY** 跟随首页，切换首页节点会改变这类服务的出口。固定选择不会保证节点供应商提供静态 IP。

| 分组或服务 | 默认行为 |
| --- | --- |
| 通用代理、谷歌服务、YouTube、开发平台、海外影音、游戏平台 | 按节点顺序故障切换，可切到自动优选、地区组或首页节点 |
| AI服务、Netflix、TikTok | 各自独立，初始跟随首页 |
| Telegram | 按延迟自动优选 |
| 微软服务、OneDrive | 微软默认用通用代理，个人云盘指定域名默认直连，可单独切换 |
| 微信、哔哩哔哩、Apple、国内下载节点、汇丰和 PayMe 专用域名 | 直连 |
| 通义千问、DeepSeek、豆包、cn.bing.com、bing.com.cn、ip.cn | 直连，ip.cn 显示的通常是本地出口 |

自动组使用现有节点，每 600 秒按需测试一次，超时 5 秒，延迟优选的切换公差为 80 毫秒。它会经候选节点请求 Google 的 204 测试地址，消耗少量流量。可用性依赖最近一轮测试，无法保证即时切换。地区组按节点备注匹配。若分组为空，请使用 PROXY 或选择有节点的分组。

## DNS 和隐私边界

- 已知直连域名和节点服务器域名使用阿里、腾讯加密 DNS。Apple 和 iCloud 跟随直连策略，取消原配置中这两个域名的系统 DNS 特例。
- 未命中的域名先经默认节点向 Cloudflare 和 Google 查询，再按 GEOIP 判断。中国 IP 直连，其余使用通用代理并强制远端解析。备用 DNS 改用经代理的 [Quad9 无过滤服务](https://docs.quad9.net/services/)。关闭普通系统 DNS 回退和直连域名解析失败后自动改走代理的选项。
- 默认节点失效时，即使其他策略组仍有可用节点，预解析和备用解析也可能一起失败。这时先检查首页节点。配置不能控制所有 App 内建的 DNS、系统旁路或上游节点行为。
- 保留局域网旁路，默认关闭 IPv6，限制非 A/AAAA 查询，仅阻断代理连接的 QUIC。节点不支持 UDP 时拒绝对应流量。部分局域网、IPv6 或音视频应用可能需要单独调整。
- 不含代理服务器、脚本、HTTPS 解密、证书或 URL 重写。去广告版将账户登录、验证及 r.openai.com 等例外放在拦截规则前。遇到功能异常，可切回基础版对照，查看连接记录中的 REJECT。

## 同步和维护

[GitHub Actions](../../actions/workflows/update.yml) 计划在北京时间每天 17:23 运行，周日 21:41 额外检查线上文件。实际调度可能延迟。默认分支上的配置源或构建代码变化会触发更新，也可以在 Actions 手动运行。公开仓库长期无活动时应留意 GitHub 的定时任务停用提示。

1. 锁定上游当前提交，只读下载一份归档。按上游清单核对两版配置和 36 张规则表的 SHA-256，不执行上游代码。
2. 检查规则类型、顺序、IP 规则的 no-resolve 标记、广告库差异与规模。只取规则数据，DNS、分组和例外由本仓库管理。
3. 核对分组引用、DNS、去广告差异与实际规则顺序下的代表域名。展开广告表并统一自更新文件名后，配置必须逐字节相同。备用版只改下载和自更新地址，逐字节还原核对。测试或生成失败时不推送。
4. 发布后从 jsDelivr 下载 4 份配置、37 张表和[校验清单](dist/manifest.json)，与本次生成的文件逐一比对。只重试失败项。发现内容过期或文件缺失时按文件请求刷新缓存，再次下载确认。仅连接超时会重试，不会清空正常缓存。手机端与其他地区的缓存仍可能稍有延迟。
5. 主线路复核持续失败时，停止部署备用版。若本次自动任务刚推送了生成文件，且远端没有后续提交，则追加一次还原提交，恢复发布前的配置与规则并重新校验。任务保持失败状态，便于在 Actions 中排查。遇到其他人新提交时停止回退，保护手工修改。
6. 主线路通过后，向 GitHub Pages 部署备用配置、规则表和下载页，再检查全部 40 个文件。如果备用线路校验失败，保留已经验证的主线路，工作流会报告失败。周日另做两条线路的只读巡检。所有线上检查都以执行任务的网络为准。

**定制** 请改 [profile.toml](profile.toml) 中的默认策略、白名单和路由规则。DNS 参数位于 [general.conf.in](general.conf.in)。修改受保护的样本时请一并核对 [verify.py](verify.py)。手机本地编辑和临时分组选择可能在更新后被覆盖。公开仓库中请勿写入私人节点、订阅链接、令牌或内部域名。

### 本地构建

使用 Python 3.11 或更高版本，无需安装运行时依赖。以下命令先运行测试，再下载公开规则生成 local 下的两份本地配置。它们通过 jsDelivr 引用上游在线规则，未写入整份文件的更新地址。

```
python -m unittest discover -s tests -v
python build.py
```

如需在自己的仓库生成托管版，工作流会从 GitHub 读取当前仓库和默认分支，自动填写各自的 update-url。手动构建可用 `python build.py --repo OWNER/REPO --branch main`。离线复核可附加 `--archive 路径/完整提交号.zip`，使用 GitHub 对应提交的原始 ZIP。复制项目时请在仓库 Settings → Pages 选择 GitHub Actions 发布，使用默认的项目站点地址，并同步更改此页的链接和二维码。

使用 `python verify.py` 只读校验主线路，`python release.py health` 只读校验两条线路。使用 `python release.py stage --output local/pages` 可生成备用站点，输出目录需要尚未创建。自动刷新与还原由工作流处理。

如果两条线路都无法连接，可使用完整仓库内的已发布数据生成离线文件。在项目根目录运行 `python delivery.py`，将 local 中的 enhanced-offline.conf 或 enhanced-ad-offline.conf 保存到 iPhone 的“文件”，通过 **配置 → 从云导入** 选择该文件。离线版内嵌全部规则，体积较大，不自动更新。恢复联网后可重新订阅在线版。

## 来源和许可

上游为 [johnnyliat](https://github.com/johnnyliat/shadowrocket-lazy-dns-split)。原始配置及广告规则来自 [Johnshall](https://github.com/Johnshall/Shadowrocket-ADBlock-Rules-Forever) 和 [LOWERTOP](https://github.com/LOWERTOP/Shadowrocket)。规则表来自 [SynlenceLab](https://github.com/SynlenceLab/SynlenceRule)，补充数据来自 [v2fly](https://github.com/v2fly/domain-list-community)、[ACL4SSR](https://github.com/ACL4SSR/ACL4SSR)、[GFWList](https://github.com/gfwlist/gfwlist) 和 [DuskWander87](https://github.com/DuskWander87/shadowrocket-config)。[镜像来源清单](https://github.com/johnnyliat/shadowrocket-lazy-dns-split/blob/main/mirrors.txt)

构建脚本与文档采用 [MIT 许可](LICENSE)，保留上游声明。配置数据、广告库和镜像内容仍适用各自原项目许可。
