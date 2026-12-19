# 前端排版令牌与收敛工具

本文记录简籍前端的字号/字重/行高/字距规则、两个配套脚本的用法，以及改动时必须遵守的护栏。目标是让全站排版落在少量整数档上，避免"每个页面一套字号"。

## 1. 令牌体系（`frontend/src/styles/base.css`）

| 令牌 | 值 | 用途 |
| --- | --- | --- |
| `--font-size-xs` | 12px | 下限：徽标、次要说明、表格辅助列 |
| `--font-size-sm` | 13px | 表格正文、筛选条、次级正文 |
| `--font-size-base` / `--font-size-md` | 14px | 正文默认 |
| `--font-size-lg` | 16px | 卡片标题、表单标签 |
| `--font-size-xl` | 21px | 页面小标题 |
| `--font-weight-regular` / `medium` / `bold` | 400 / 500 / 700 | 中文只有 Regular/Bold 两个字面，500/600 在 Windows 上多落到 Bold 或 Regular，因此只保留三档 |
| `--line-height-tight` / `snug` / `normal` | 1.25 / 1.4 / 1.6 | 标题 / 表格 / 正文 |
| `--letter-spacing-normal` / `wide` / `wider` | 0 / 0.04em / 0.08em | 中文标题禁止负字距（会粘连） |

衬线栈在 `SimSun` 前插入 `STZhongsong`，避免 Windows 上大标题落到宋体。

## 2. 规则

1. **12px 是下限**，整数档优先；半像素（11.5/12.5/13.5…）一律消除。
2. **字重只允许 400/500/700**，650/550 之类一律改令牌。
3. **负字距只允许出现在纯数字/金额**的大号文字上（`.stat-value`、`.is-money`）。
4. 打印样式可以用 `pt`/`mm` 物理单位，不受 12px 下限约束。

## 3. 工具

两个脚本都在 `frontend/scripts/`，用 Node 直接跑，不需要额外依赖（复用项目已有的 postcss）。

### 检查器

```bash
node scripts/check-typography.mjs            # 报告模式，exit 0
node scripts/check-typography.mjs --list     # 输出全部明细
node scripts/check-typography.mjs --strict   # 有 BLOCK 时非零退出，可用于 CI
```

扫描 `src/styles/*.css` 与 `src/**/*.vue`，分 BLOCK / WARN 两级：

- BLOCK：半像素字号、低于 12px、非法字重、非法负字距。
- WARN：过渡字重 600、复合/相对字号（`clamp/calc/vw/vh/rem/em`）、不在目标档位的整数档。

### 扫写工具

```bash
node scripts/typography-sweep.mjs src/styles/admin.css                          # 预览
node scripts/typography-sweep.mjs src/styles/admin.css --apply                  # 写入
node scripts/typography-sweep.mjs src/styles/admin.css --apply --bump-sub12     # 同时抬升 <12px
node scripts/typography-sweep.mjs src/admin/views/Labels.vue --apply --bump-sub12
node scripts/typography-sweep.mjs <files...> --exclude='\.recp-' --all          # 排除选择器 / 看全部
```

实现上用 postcss **只读解析**定位声明，再按偏移量做字符串替换，不经过序列化，因此不会重排格式或改动行尾。`.vue` 只处理 `<style>` 块。

## 4. 护栏（改动前必读）

1. **装饰性白名单不动**（检查器与扫写工具共用）：
   `.brand-en`、`.amb-en`、`.book-mini`、`.cover-text`、`.avatar-sm`、`.chart-axis`、`.kbd`。
2. **固定高度徽标**：同一规则里有 `height/min-height ≤ 22px` 的元素，扫写工具会跳过（抬字号会溢出）。这类元素需要人工处理：抬到 12px 的同时把尺寸放大 1–2px。已处理 11 处（导航徽标、步骤序号、队列徽标、缺口序号、热门序号、用户页签计数等）。
3. **独立打印文档不能用 `var()`**：`win.document.write` 写出的打印页（逾期催还单、财产登记清册、书标）没有 app 的自定义属性，`font-size: var(--font-size-xs)` 会失效并回退到继承字号（body 会变成 16px）。这些模板里必须写**字面 px**。扫写工具会自动跳过位于 JS 模板字符串内的 `<style>`。
4. **pt/mm 物理单位**只出现在打印排版里，检查器按 WARN 报告，不判 BLOCK。

## 5. 验证方式

改动排版后不要只看 `git diff`，要实际渲染核对：

1. `npm run dev` 起前端，用内置浏览器把视口调到桌面尺寸（CDP `Emulation.setDeviceMetricsOverride`，1440×900）。
2. 逐页截图 + 跑一遍 DOM 审计：统计 `getComputedStyle(el).fontSize < 12` 的元素，以及 `scrollWidth > clientWidth + 2` 的叶子文本节点（文本被裁切/挤压）。
3. 审计结果里出现 `.sr-only`（读屏专用）与带 tooltip 的省略号单元格属于预期。

## 6. 当前状态（2026-12-20）

检查器结果：**BLOCK 7 / WARN 275**（字重、字距 BLOCK 均为 0）。

剩余 7 处 BLOCK 全部位于另一条工作线的文件，本轮未改动：

| 文件 | 处数 | 内容 |
| --- | --- | --- |
| `src/admin/views/ClassLoans.vue` | 4 | 11.5px / 12.5px / 11px ×2 |
| `src/reader/SelfService.vue` | 2 | 11.5px ×2 |
| `src/reader/Account.vue` | 1 | 11px |

## 7. 待办与风险

- **打印未验证**：打印区字号已按 12px 下限抬升（逾期催还单、财产登记清册、凭证打印），但没有打印条件，实际分页与列宽需在有打印机时复核。
- **legacy 页面**：`legacy-new.css` 已一并收敛，但 legacy 页仍基于 Element Plus，长期应按 `element-plus-migration-assessment.md` 迁移，迁移后本文件的令牌可直接沿用。
- **行尾**：仓库 `.gitattributes` 要求 `eol=lf`；`app.css` / `reader.css` / `legacy-new.css` 的历史索引 blob 是 CRLF，提交时会被规范化成 LF，diff 会显示为整文件变更——用 `git diff --ignore-cr-at-eol` 看真实改动。
- **接入 CI**：检查器已支持 `--strict`，但仓库目前没有前端 CI，接入前不要把它当作门禁。
