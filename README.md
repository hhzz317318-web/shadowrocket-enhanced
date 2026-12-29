# Shadowrocket Enhanced · 小火箭分流增强版

基于 [shadowrocket-lazy-dns-split](https://github.com/johnnyliat/shadowrocket-lazy-dns-split)，每天同步 36 张分流表，包含 Global 和 China。支持独立服务分组、自动测速、节点故障转移和固定 AI 出口。**需自备节点**，建议使用 Shadowrocket 2.2.92 或更高版本。

## 导入

主线路使用 **jsDelivr**。用小火箭「配置」页左上角扫码，或在手机上长按版本名复制链接。

| [基础版][main-base] | [去广告版][main-ad] |
| :---: | :---: |
| [<img src="docs/cdn.png" width="180" alt="扫码导入基础版">][main-base] | [<img src="docs/cdn-ad.png" width="180" alt="扫码导入去广告版">][main-ad] |
| 36 张分流表 | 36 张分流表 + 1 张广告表 |

[main-base]: https://cdn.jsdelivr.net/gh/hhzz317318-web/shadowrocket-enhanced@main/dist/cdn.conf
[main-ad]: https://cdn.jsdelivr.net/gh/hhzz317318-web/shadowrocket-enhanced@main/dist/cdn-ad.conf

### 手机操作

1. **添加配置**　扫码或在「配置 → 远程文件 → ＋」粘贴链接。两版可以同时保存，每次选用一份。
2. **启用分流**　点文件名，选「使用配置」。回首页选择节点，将「全局路由」设为「配置」。
3. **核对下载**　点当前配置旁的 ⓘ →「规则集 URL」。单独使用时，全部下载成功应显示基础版 **36/36**、去广告版 **37/37**。

<details>
<summary><strong>主线路下载超时？展开 GitHub Pages 备用链接和二维码</strong></summary>

保留原配置，添加同版本的备用文件并选择「使用配置」。主配置、规则表和后续更新均从 GitHub Pages 下载，分流策略与主线路一致。

| [基础版备用][backup-base] | [去广告版备用][backup-ad] |
| :---: | :---: |
| [<img src="docs/backup.png" width="180" alt="扫码导入基础版备用配置">][backup-base] | [<img src="docs/backup-ad.png" width="180" alt="扫码导入去广告版备用配置">][backup-ad] |

[backup-base]: https://hhzz317318-web.github.io/shadowrocket-enhanced/backup.conf
[backup-ad]: https://hhzz317318-web.github.io/shadowrocket-enhanced/backup-ad.conf

两条下载线路需**手动切换**。主线路恢复后，重新选用原配置即可。切换后请核对代理分组。主线路异常时，备用版可能暂时停留在上次通过校验的版本。[打开备用下载页](https://hhzz317318-web.github.io/shadowrocket-enhanced/)

</details>

<details>
<summary><strong>已在使用旧版？查看兼容链接和迁移说明</strong></summary>

已使用 `cdn.conf` 或 `cdn-ad.conf` 无需重新导入。若旧的 GitHub Raw 地址超时，请保留原文件，使用上方二维码或链接重新添加配置。单独刷新规则集不会更改下载地址。

以下 jsDelivr 链接保留原文件名，仍可自动更新。

- [enhanced.conf · 基础版](https://cdn.jsdelivr.net/gh/hhzz317318-web/shadowrocket-enhanced@main/dist/enhanced.conf) 与上方基础版的规则相同。
- [enhanced-ad.conf · 内嵌广告表版](https://cdn.jsdelivr.net/gh/hhzz317318-web/shadowrocket-enhanced@main/dist/enhanced-ad.conf) 随主配置下载广告表，因此「规则集 URL」只列出 36 张分流表。

</details>

### 自动更新

仓库每天按北京时间 **05:00** 同步上游。手机按自己的后台刷新计划下载，已有订阅地址保持不变。

**查看版本** 在小火箭「配置」中点击当前文件，选择「编辑纯文本」。顶部五行显示版本名称、北京时间、上游提交号前 12 位、36 张分流表的规则总数和实际启用的广告拦截条数。基础版不启用广告拦截。

可用[最新发布清单](dist/manifest.json)核对同步时间 `synced_at` 和规则版本 `revision`。每次同步都会刷新时间，只有上游提交变化时规则版本才会改变。顶部信息对应主配置生成时的规则快照，「规则集 URL」显示的是下载进度。

在小火箭「设置 → 配置」中开启「自动后台更新」，间隔选 **1 天**。在 iOS「设置 → 通用 → 后台 App 刷新」中允许 Shadowrocket 刷新。实际执行时间由 iOS 决定。

手动刷新规则表可用「编译配置」。选择「更新配置」会替换整份文件，请先备份手机上的自定义修改。[更新说明](https://github.com/LOWERTOP/Shadowrocket/wiki#自动更新)

## 分流策略

### 固定 ChatGPT、Claude、Gemini 的出口

在首页下拉进入代理分组，在 **AI固定** 里选定一个节点，再把 **AI服务** 切到 **AI固定**。有多个美国节点时也可用 **美国手选**。默认的 **PROXY** 跟随首页，切换首页节点会改变这类服务的出口。固定选择不会保证节点供应商提供静态 IP。

| 分组或服务 | 默认行为 |
| --- | --- |
| 通用代理、Telegram | 各自默认选用 `PROXY`，跟随首页节点。可分别切换到自选故障转移、故障转移、自动优选或地区组 |
| 谷歌服务、YouTube、开发平台、海外影音、游戏平台 | 默认跟随通用代理 |
| AI服务、Netflix、TikTok | 各自独立，初始跟随首页 |
| 微软服务、OneDrive | 微软默认用通用代理，个人云盘指定域名默认直连，可单独切换 |
| 微信、哔哩哔哩、Apple、国内下载节点、汇丰和 PayMe 专用域名 | 直连 |
| 通义千问、DeepSeek、豆包、cn.bing.com、bing.com.cn、ip.cn | 直连，ip.cn 显示的通常是本地出口 |

自动组使用现有节点，每 600 秒按需测试一次，超时 5 秒，延迟优选的切换公差为 80 毫秒。它会经候选节点请求 Google 的 204 测试地址，消耗少量流量。可用性依赖最近一轮测试，无法保证即时切换。地区组按节点备注匹配。

### 自选故障转移

基础版和去广告版均可使用。原有的「故障转移」面向全部符合条件的节点。**「自选故障转移」只匹配备注以 `SRFB-` 开头的节点**，不额外加入首页节点、直连或其他分组。

1. 在手机上给要加入的节点备注加上 `SRFB-`，例如 `SRFB-01`、`SRFB-02`、`SRFB-03`。短横线后直接接名称。移除前缀即可退出。所有带此前缀的节点共用一个组，前缀不区分大小写。若订阅更新会重置备注，可使用保留自定义备注的本地节点。
2. 首页下拉进入「代理分组」，查看「自选故障转移」，确认只列出了预期节点。需要故障切换时至少准备两个可用节点。成员为空或不符时先不要启用。
3. 在「通用代理」或需要的服务中选择「自选故障转移」。Telegram、AI服务、Netflix、TikTok 默认各自跟随首页，需单独选择。更新主配置或节点订阅后，复查成员和服务选择。

**也可在手机上手选成员。** 在「配置 → ⓘ → 代理分组」中编辑「自选故障转移」，去掉正则筛选后，用「策略」旁的「•••」只加入具体节点，核对列表再保存。不要加入整个订阅或其他分组。更新远程配置可能覆盖这类本地编辑，长期使用建议采用备注前缀。[代理分组操作说明](https://github.com/LOWERTOP/Shadowrocket/wiki#代理分组)

**需要固定出口时**，先逐个确认节点实际使用同一公网出口。分组按备注筛选，无法验证出口 IP 或阻止服务商更换出口。本配置将 `ip.cn` 设为直连，不能用它核对代理出口。请关闭「首页 → 全局路由 → 启用回退」，避免其他走 `PROXY` 的连接自动切到组外节点。分组为空或全部失效时，无法保证客户端一定断网。[全局回退说明](https://github.com/LOWERTOP/Shadowrocket/wiki#启用回退)

## DNS 和隐私边界

- 已知直连域名和节点服务器域名使用阿里、腾讯加密 DNS。Apple 和 iCloud 跟随直连策略，取消原配置中这两个域名的系统 DNS 特例。
- 未命中的域名先经默认节点向 Cloudflare 和 Google 查询，再按 GEOIP 判断。中国 IP 直连，其余使用通用代理并强制远端解析。备用 DNS 改用经代理的 [Quad9 无过滤服务](https://docs.quad9.net/services/)。关闭普通系统 DNS 回退和直连域名解析失败后自动改走代理的选项。
- 默认节点失效时，即使其他策略组仍有可用节点，预解析和备用解析也可能一起失败。这时先检查首页节点。配置不能控制所有 App 内建的 DNS、系统旁路或上游节点行为。
- 保留局域网旁路，默认关闭 IPv6，限制非 A/AAAA 查询，仅阻断代理连接的 QUIC。节点不支持 UDP 时拒绝对应流量。部分局域网、IPv6 或音视频应用可能需要单独调整。
- 不含代理服务器、脚本、HTTPS 解密、证书或 URL 重写。去广告版将账户登录、验证及 r.openai.com 等例外放在拦截规则前。遇到功能异常，可切回基础版对照，查看连接记录中的 REJECT。

## 同步和维护

[GitHub Actions](../../actions/workflows/update.yml) 每天按北京时间 05:00 同步，周日 21:41 额外检查线上文件。实际调度可能延迟。默认分支上的配置源或构建代码变化会触发更新，也可以在 Actions 手动运行。公开仓库长期无活动时应留意 GitHub 的定时任务停用提示。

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
