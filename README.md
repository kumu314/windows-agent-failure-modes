# Windows Agent Failure Modes

**在 Windows 上跑 AI coding agent 反复踩到的失效模式，以及踩完之后定下的判据。**

18 个 Agent Skill（约定格式：每个目录一份 `SKILL.md`，frontmatter 的 `description` 决定 agent 何时加载它）。
内容只有一类东西：**命令返回成功了，但事情没成**。不是"最佳实践"清单，而是
"这一天白干了，因为 X" 之后写下来的现象 / 根因 / 对策 / 判定。中文为主，命令示例面向 Windows + Git Bash / PowerShell。

## 装机

把 `skills/` 下你想用的目录整个复制进你 agent 的技能目录即可（各家客户端的技能目录形态不同，
常见写法是 `~/.<客户端名>/skills`，也有统一读 `~/.agents/skills` 的）：

```bash
# 从仓库根目录运行；仅适用于读取此目录的客户端。已有的同名技能不覆盖。
dest="$HOME/.agents/skills"
mkdir -p "$dest" || exit 1
for skill in skills/*; do
  name=${skill##*/}
  if [ -e "$dest/$name" ] || [ -L "$dest/$name" ]; then
    printf '保留已安装的 %s\n' "$name"
  else
    cp -R "$skill" "$dest/$name" || exit 1
  fi
done
```

安装后可先看目标目录中的 `SKILL.md`。客户端是否即时发现、是否在一条具体请求中触发，应在所用客户端单独确认；必要时新开会话。不想用 agent 的话，当普通故障排查手册读也行——
多数节末尾有一行独立的**判定**（可以直接贴进终端的命令），少数节把命令写在代码块或内联反引号里。
确切数字别信某一句话：`python scripts/check.py check` 会把缺判定行、缺环境戳的节逐个列出来，`stats` 给总数。

## 清单

| Skill | 一句话 |
|---|---|
| [shell-quoting-and-path-forms](skills/shell-quoting-and-path-forms/SKILL.md) | Git Bash/MSYS 的引号与路径形态：命令替换吃掉反引号、heredoc 吞反斜杠、`/d/` 与 `/tmp` 原生程序不认、`//F` 被重写后静默失败、含空格路径被拆成多参数、`$(…)` 剥掉尾换行造成哈希假不等、过 260 字符后半数工具连"文件存在"都看不见、junction 各家答案不同、`[ -L ]` 取决于有没有尾斜杠，而吃掉目标内容的是路径尾反斜杠和 `del /f /s /q`；另有 PowerShell 5.1 没有 `if` 表达式（报错却指向 `if`，像整条命令坏了）、长正文别当参数传（`git commit -F 文件`） |
| [silent-failure-triage](skills/silent-failure-triage/SKILL.md) | "退出码 0 但没做成"的总账：管道让 `$?` 说谎（bash 与 cmd，PowerShell 不受影响）、空输出的四种成因（含下游工具没装时字段变空串而退出码仍是 0、`--jq` 的字段名凭记忆写时同样空串且退码 0）、假同步与假陈旧、计划任务注册了却永不运行、解释器"存在"是 0 字节壳、校验脚本自己会失效（对照样本没进扫描面所以对照不响；缺失文件的哈希是空串，被读成"内容不同"而全量报错；写成多行的检查链里某步静默失败而总结论照样打印）、"命中 N 处"没有分母就不是证据（19 与 77 可以同时都对，两套口径报出同一个数则是去重静默失效，"N 条 PASS"按子串数与按行首判定行数不等且差量还会在两代之间变）、守卫本身从没生效过（netstat 列序理解反了⇒条件恒假；`catch` 返回同形哨兵⇒条件恒真）、200 与"端口没监听"可以同时都是假的、识别类工具返回成功而内容是编的、渲染层静默失效五支（样式覆盖内联属性 / 主题变量反解 / 布局差一列 / 渲染入口报错塌成空白面板 / 派生数量对不上） |
| [windows-text-encoding](skills/windows-text-encoding/SKILL.md) | 编码、BOM 与行尾：`.ps1` 要 BOM 而 `.bat` 不能要（但 BOM 只修读入方向，写出仍归控制台代码页）、`Get-Content` 默认 ANSI 读回即永久损坏、控制台代码页 vs 文件真字节、兜底代码被自己的 `except: pass` 吃掉、`core.autocrlf` 静默改字节让哈希校验说谎、"默认编码"是每个客户端各自的默认值而退出码全是 0（读数还会被宿主注入的 `PYTHONUTF8`/`PYTHONIOENCODING` 整体改写） |
| [git-ref-plumbing-on-windows](skills/git-ref-plumbing-on-windows/SKILL.md) | 绕开正常 checkout 之后要还的债：带斜杠 ref 的旧"被吞"结论已三次未复现（判据保留）、`commit-tree` 索引残留、worktree 满屏 `D` 要分索引动没动两态、对象库损坏的旧判据本身是假阴性、`filter-branch -d` 是它自己要 `rm -rf` 的临时目录（配 `-f` 时你的输入脚本没了，而退出码是 0） |
| [github-network-and-api-fallback](skills/github-network-and-api-fallback/SKILL.md) | GitHub 网络分层排障 + REST 兜底：git 不读系统代理、TCP 通而 TLS 挂、Schannel 与 OpenSSL 结论相反、`postBuffer` 500MB OOM、push 静默失败改走 Contents API、逐对象核对远端时的三处假警报 |
| [python-silent-data-errors](skills/python-silent-data-errors/SKILL.md) | Python 读写数据的不报错错误：`open()` 默认编码不是 UTF-8、`csv.writer` 少 `newline=''` 每行夹空行、pandas 3.x 起 `dtype == object` 恒假、`to_datetime` 静默吞值 |
| [runtime-resolution-and-abi](skills/runtime-resolution-and-abi/SKILL.md) | 到底哪个解释器在跑：App Execution Alias 存根（同一个壳的退出码还随"谁在读"变，49 / 9009 两个数都是真的）、`py -0p` 列出不存在的路径、原生模块 ABI 不匹配、PATH 顺序随 shell 变、venv 没激活而 pip 装到全局、PowerShell 执行策略让脚本根本没跑起来（生效档取决于宿主怎么启动，不是机器属性） |
| [agent-runtime-boundaries](skills/agent-runtime-boundaries/SKILL.md) | Agent 自己的环境边界：调用结束回收全部子进程、独立回环与 overlay 临时盘、本地操作报外联错、单命令超时、长任务断点续传、越界写入是等待授权不是失败、共享库的写通道报内部错时先读链尾再重试、派活回显成功而聚合视图仍显示 `(unclaimed)`、共享工作树里未提交的半改让同事的门槛偶发失败 |
| [chromium-cdp-on-windows](skills/chromium-cdp-on-windows/SKILL.md) | CDP 操控真实 Chrome：默认 profile 禁调试端口、Chrome 不继承环境代理、⛔关掉最后一个 page 会让浏览器整体退出、target 堆积致握手挂起、Cookie 继承的前置顺序、要人参与的流程不能由 agent 起进程 |
| [stale-output-layers](skills/stale-output-layers/SKILL.md) | "改了没生效"的分层定位：源码 / 构建 / 服务 / 渲染 / 部署五层缓存，再加一层数据快照（只拷主库文件会静默读到旧事务），每层一条独立判据；Service Worker 清理的两个顺序约束、备份放项目内会弄坏构建、收尾要一次真实渲染证据 |
| [mcp-stdio-argument-contract](skills/mcp-stdio-argument-contract/SKILL.md) | MCP stdio 参数契约：手写 JSON-RPC 时参数字段写成 `args` 而非 `arguments`，服务端静默收空参、返回成功却落 `undefined` 空壳；登记后必须回读内容校验，不能只看返回的 seq/id |
| [agent-exec-discipline](skills/agent-exec-discipline/SKILL.md) | 元规则：根因三分法、开工五问、验证优先于断言、简化优先于手工构造、重复错误止损 |
| [sandbox-git-gh-pitfalls](skills/sandbox-git-gh-pitfalls/SKILL.md) | 沙箱里 git/gh 的坑：unborn 分支与 ref 消失、GCM 取 token、push OOM 与 postBuffer、`gh pr merge` 静默失败、push exit 128 无输出时改走 Contents API |
| [edit-script-pitfalls](skills/edit-script-pitfalls/SKILL.md) | 编辑精确性：heredoc/`python -c` 吃反斜杠与反引号、并行 Edit 静默丢改动、日志追加变覆盖、PowerShell BOM 乱码、Git Bash 盘符路径 |
| [file-parse-tooling-pitfalls](skills/file-parse-tooling-pitfalls/SKILL.md) | 解析与工具：docx 公式在 `<m:t>` 不在 `<w:t>`、PDF 别手解、别假设工具存在、Glob 空结果复核、无外网时不要重试 |
| [numeric-solver-discipline](skills/numeric-solver-discipline/SKILL.md) | 数值求解：自适应步进点不能当约束检查点、扫参找最优的上下限纪律、"可复现"该怎么证明 |
| [docx-final-surgery](skills/docx-final-surgery/SKILL.md) | 对已定稿 Word 做定点手术：OMML 公式批量编号、多子图图题清理、身份信息残留清除、逐字节回读 + 真渲染验证 |
| [docx-mathtype-extract](skills/docx-mathtype-extract/SKILL.md) | MathType/OLE 公式取数：docx 文本层 → WMF 字节扫描 → `document.xml` 交叉校验的三级回退，附可运行脚本 |

2027-01-01 合并说明：上表后 7 个技能（agent-exec-discipline、sandbox-git-gh-pitfalls、edit-script-pitfalls、file-parse-tooling-pitfalls、numeric-solver-discipline、docx-final-surgery、docx-mathtype-extract）合并自 agent-pitfalls-windows，该仓已归档；合并时只做了结构适配（节号、判定行、frontmatter），实质内容未改写，原条目未记录验证环境的节以复盘声明标注。

## 结构约定

- 每条固定四段：**现象 → 根因 → 对策 → 判定**。判定是可执行命令，不是形容词。
- `description` 有两条硬约束——客户端只把它的前一段喂给模型（本机实测约 276 字符），而它的 YAML 标量写法一错就让整颗技能**静默不加载**（不报错、CI 也不响）。判据与正确写法见 `CONTRIBUTING.md`「`description` 的两条硬约束」；三种坏形状现在由 lint 按 error 拦。
- 新增节末尾带一行环境戳：`- **验证于**：<OS 版本> · <shell 与版本> · <相关工具版本> · <日期>`——
  这些结论全部环境相关，没戳就不知道适用范围。**存量条目不批量补戳**（补=造数据），只在新写或改动时加。
- 跨文件引用只写**技能名 + 节号**（如 `silent-failure-triage §10`），不写路径，避免目录移动后引用悬空。
- 例子中的账号、端口、目录一律是占位符（`<owner>/<repo>`、`<端口>`、`<项目>`）。
- 自查：`python scripts/check.py selftest`（先证明过滤器会响），再 `python scripts/check.py check`
  （结构 / 引用 / 行尾 / 出站红线）。它自带正负对照，所以那个 `0 error` 才是结论而不是沉默。
  这两条在每个 PR 与 `main` 推送上由 CI 复跑一遍，但 CI 拿不到 gitignored 的个人清单，
  **远端绿灯不能替代你本地那一遍**（见 `CONTRIBUTING.md`）。

## 这些结论从哪来，边界在哪

诚实版说明：

- 标注 **本机实测** 的条目是在一台 Windows 11 + Git Bash + 中文（GBK/cp936）环境里跑出来的，退出码、字节、文件属性都取到过；
  其余来自长期项目复盘，属"重复撞到过的现象"，不是受控实验。
- **环境相关，不是普适定律**：盘符、默认代码页、代理软件、Chrome 版本策略、pandas 版本行为都会变。所以每条都配了判定动作——
  先跑判定，再决定要不要照抄对策。
- 面向的场景是"agent 在 Windows 上执行命令"，因此很多条目本质是**验证纪律**（别信退出码、别信 `Successfully edited`、
  别信子代理的自述、别把 0 命中当结论）。这类内容在 macOS/Linux 上同样成立，只是触发的具体报错不同。

## 许可与贡献

MIT。署名见 [LICENSE](LICENSE)。
发现自己这边有不同结论的（版本、地区、代理软件都会造成差异），开 issue 或 PR：请带上**你实测到的退出码/输出**，
只写"这样不对"没法并进来。
