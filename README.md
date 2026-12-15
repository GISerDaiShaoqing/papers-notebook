# 论文阅读笔记

| 项目 | 信息 |
|:--|:--|
| 作者 | 戴劭勍（Shaoqing Dai） |
| 主页 | <https://gisersqdai.top/mycv/> |
| GitHub | [@GISerDaiShaoqing](https://github.com/GISerDaiShaoqing) |
| 邮箱 | <dsq1993qingge@163.com> |
| ORCID | [0000-0003-0858-4728](https://orcid.org/0000-0003-0858-4728) |
| 在线笔记 | [Dai_PNS · Paper Note Studio](https://giserdaishaoqing.github.io/papers-notebook/) |
| License | MIT |

这里是 Dai_PNS 论文笔记仓库的入口。笔记正文以独立 Markdown 文件保存，桌面端用于编辑和精读，静态网站用于分类浏览与分享。

[打开在线笔记网站](https://giserdaishaoqing.github.io/papers-notebook/) · [查看分类与笔记索引](notes/INDEX.md)

## 完整笔记范例

下面五篇作为后续精读与写作的范例。图片资源保存在 `Picture/`。

- [R Package gdistance: Distances and Routes on Geographical Grids](notes/gis-remote-sensing-and-spatial-methods/r-package-gdistance-distances-and-routes-on-geographical-grids.md)
- [Characterizing mixed-use buildings based on multi-source big data](notes/urban-analytics-mobility-and-land-use/characterizing-mixed-use-buildings-based-on-multi-source-big-data.md)
- [China’s CO2 emissions estimated from the bottom up: Recent trends, spatial distributions, and quantification of uncertainties](notes/carbon-emissions-and-urban-development/chinas-co2-emissions-estimated-from-the-bottom-up-recent-trends-spatial-b078b474.md)
- [A simplified data assimilation method for reconstructing time-series MODIS NDVI data](notes/remote-sensing-data-assimilation/a-simplified-data-assimilation-method-for-reconstructing-time-series-mo-2377ffec.md)
- [Global patterns of tropical forest fragmentation](notes/forest-landscape-and-ecosystem-services/global-patterns-of-tropical-forest-fragmentation.md)

分类清单单独保存在 [notes/categories.json](notes/categories.json)，即使暂时没有笔记也会保留。维护和阅读标准见 [AGENTS.md](AGENTS.md)。

## Dai_PNS · Paper Note Studio

[下载桌面版](https://github.com/GISerDaiShaoqing/papers-notebook/releases/latest) · [开发和打包说明](app/README.md)

**v0.3.0 精读流程**

1. 在「添加论文」中输入 DOI、选择 PDF 或手动填写标题与分类。识别到 DOI 时，导入器会用 DOI 查询 Crossref。核对匹配结果后创建笔记。
2. 点击「PDF 精读」，左侧查找、选文、摘录或截取图表，右侧切换笔记、预览与 AI 助手。「返回编辑」恢复 Markdown 和预览双栏。PDF 关联和页码保存在本机，高亮另存为副本。
3. 点击「全文精读」或「补全笔记」后，在「审核精读草稿」中按页核对、修改、勾选空白栏目。采纳后可撤销，按保存才会写入笔记。图表解读需要支持图片输入的模型。
4. 确认完成后在编辑栏选择「已完成」并保存。程序会更新公开索引，手动提交并推送后，网站自动生成分类和文章导航。

处理过程中，点击 AI 助手底部的「停止生成」或按 `Esc`，即可断开当前请求并取消后续精读步骤。停止对话后，问题会回到输入框，方便修改后重新发送。

**使用 [Magpie 本机网关](https://github.com/yetone/magpie/blob/main/docs/integrating.md)**

先启动 Magpie 并在其中启用模型。在 Dai_PNS 的「AI 助手 → 设置」选择「Magpie（本机网关）」，从读取到的模型列表中选择一个并保存。默认地址为 `http://127.0.0.1:3425/v1`，可按实际端口修改。供应商密钥由 Magpie 管理。模型调用会由它转发到你选定的服务，只有主动使用 AI 功能时才会发送相应内容。

笔记网站仅收录 `status: reviewed` 的笔记及其引用的本地图片。若希望暂缓展示某篇已完成笔记，在文件头添加 `publish: false`。此规则针对网站，推送到公开 Git 仓库的文件仍然公开。PowerShell 可运行 `scripts/serve_site.ps1` 预览。

## 论文精读 Skill

仓库内提供 Codex Skill：`$paper-reading`。它会参考上面的五篇范例，帮助起草或补充论文笔记。
