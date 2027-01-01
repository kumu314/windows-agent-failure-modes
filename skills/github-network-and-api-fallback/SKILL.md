---
name: github-network-and-api-fallback
description: Windows 上 GitHub 网络链路的分层排障与 REST API 兜底。git 连不上但浏览器能用、push 非 0 却一个字不输出、gh 报 graphql EOF、凭证 401、"我推了你怎么看不到"、命令行长度爆掉、空仓库推不动之前读。触发词：502 CONNECT、schannel、Connection was reset、exit 128、proxy、代理、postBuffer、Out of memory、gh EOF、401、403、409、422、Contents API、base64、推不上去、连不上 github。
agent_created: true
---

# GitHub 网络分层排障 + API 兜底

一句话原则：**"连不上 GitHub"不是一个故障，是四类故障**——代理配置、TLS 栈、写通道、凭证。每一类有不同判据，混在一起重试就是烧轮次。

## 1. 命令行 git 不读 Windows 系统代理

- **现象**：浏览器能开 github.com，`gh` 能调 API，只有 `git push/fetch` 报 `Failed to connect to github.com port 443` / `CONNECT tunnel failed, response 502` / `schannel: server closed abruptly`。
- **根因**：WinHTTP/WinINet 的系统代理设置不影响 git；git 只认自己的 `http.proxy` 和 `HTTPS_PROXY` 环境变量，而后者在 Schannel 下**有时根本不生效**。
- **对策**：先查真实端口（很多人默认用代理软件的常见默认端口（下称 <代理端口>），实际常不是），再一次性内联传入：
  ```powershell
  Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings" |
    Select-Object ProxyEnable, ProxyServer
  ```
  ```bash
  git -c http.proxy=http://127.0.0.1:<端口> push -u origin main
  ```
  端口猜错的表现为 `Could not connect to server`——那说明该端口上没程序监听，别硬试；用 `Get-NetTCPConnection -LocalPort <端口> -State Listen` 确认代理核心真的在跑（只有 helper 进程在 = 没在跑）。
  确实无代理时多为间歇性 reset，有界重试（≤5 次、每次间隔几秒）常能过。
- **判定 / 红线**：**不要为了省事写 `git config --global http.proxy`**。全局一旦设了，代理软件没开的每一次 git 操作都会去连那个死端口并超时，比直连失败更难排查（且这条配置在别人的机器上会跟着仓库走）。恢复办法只有 `--global --unset`，但那是改用户配置，属于应当避免的动作。
- **复测确认（2026-09-18）**：`Get-ItemProperty` 实测 `ProxyEnable=1`、`ProxyServer` 指向本机回环端口；同时四个常被猜的默认端口的 `Get-NetTCPConnection -State Listen` 计数**全为 0**——"默认端口猜错"当场实证：真端口只从注册表读，别猜（具体端口号按红线不入库）。系统代理开着的同时，`curl -s https://api.github.com/user` 仍直连拿到 401（见 §5），即命令行工具确实不读系统代理。
- **验证于**：Windows 11 家庭中文版 10.0.26200 · Git Bash 5.2.37 · PowerShell 5.1 · curl 8.18.0(Schannel) · 2026-09-18

## 2. 分层测，不要整体测：TCP 通 ≠ TLS 通 ≠ 写通道通

- **现象**（一手实测）：`github.com:443` 的 **TCP 握手 0.45 秒就通**，但任何 HTTPS 请求挂到超时（`curl` 返回 `http=000`、exit 28），`git push` exit 128；同一时刻 `api.github.com` 和 `codeload.github.com` **完全正常**，`gh api` 甚至能建成仓库。
- **根因**：TCP、TLS、写通道是不同层、不同主机——`github.com` 的 TLS 可被中断而 `api.github.com`/`codeload.github.com` 正常，`gh api` 通也不代表 push 通，单层读数推不出整条链路。
- **误判代价**：看到"gh 能用"就断定"网络没问题、是 push 的命令写错了"，或者看到"端口能连"就去查防火墙——两边都错。
- **对策**：按层分开测，每层单独出结论：
  ```bash
  # L1 TCP
  python -c "import socket;s=socket.create_connection(('github.com',443),timeout=8);print('tcp ok');s.close()"
  # L2 TLS+HTTP，逐主机
  for h in github.com api.github.com codeload.github.com; do
    printf '%s ' "$h"; curl -s -m 12 -o /dev/null -w '%{http_code}\n' "https://$h"; done
  ```
  `L1 通 + L2 挂` = 该主机的 TLS 被中断，换代理或换协议通道，**别再改 git 参数**。`L2 通但 push 挂` = 问题在写通道，见 §5。
- **附带结论**：**`gh api` 通不代表 push 通**——它们走的是不同主机、不同协议路径。老规矩：先分层测量，再下诊断。
- **判定**：L1 TCP 通 + 某主机 L2 `curl` 给 `http=000`/超时 = 该主机 TLS 层断，换代理或协议通道；L2 逐主机都有 HTTP 码而 push 挂 = 写通道问题（转 §5）。判定只认逐层读数，不认"gh 能用/端口能连"的整体印象。
- **复测确认（2026-09-18）**：L1 实测 `github.com:443` TCP 握手 1.35 秒通；同一轮 L2 逐主机实测 **github.com=200 / api.github.com=200 / codeload.github.com=301，而 `raw.githubusercontent.com=000`（curl exit 28 超时）**——同一分钟四个主机三种结果，"L1 通 + 单主机 L2 挂"再次成立，且挂的是 §3 会提到的那台静态主机。
- **验证于**：Windows 11 家庭中文版 10.0.26200 · Git Bash 5.2.37 · python 3.12.10 · curl 8.18.0(Schannel) · 2026-09-18

## 3. 同一个 URL 在不同 TLS 栈下结论相反

- **现象**：PowerShell `Invoke-WebRequest` / `Invoke-RestMethod` 连 GitHub 或 npm 报"基础连接已经关闭"，而同一台机器上 `node -e "fetch(...)"` 一次成功；反过来 git(Schannel) 挂、curl(OpenSSL) 通的组合也真实存在。
- **根因**：Windows 上四套客户端各用各的 TLS 栈（Schannel / libcurl+OpenSSL / Node / .NET Http），受系统代理、证书库、TLS 版本策略的影响各不相同。
- **对策**：宣布"这个地址不可达"之前，**至少换一个栈验证**：
  ```bash
  node -e "fetch('https://raw.githubusercontent.com/<owner>/<repo>/main/README.md').then(r=>r.text()).then(t=>console.log(t.slice(0,200))).catch(e=>console.log('ERR:',e.message))"
  ```
  读仓库文件优先 `raw.githubusercontent.com`（纯静态，绕开 API 限流）；整包下载用 `https://codeload.github.com/<owner>/<repo>/zip/refs/heads/<branch>`（tag 换成 `refs/tags/<tag>`），比 `git clone` 更少受 git 通道问题牵连。
- **判定**：两个栈结果不一致时，**结论是"这个客户端不可达"，不是"网络不可达"**，直接换客户端而不是换网络。
- **复测确认（2026-09-18）**：同一 URL（`raw.githubusercontent.com/<owner>/<repo>/main/README.md`）同分钟三栈实测——**curl 8.18.0(Schannel) 超时（`http=000` / exit 28）、Node v24 `fetch` 成功（3653 字节）、PowerShell `Invoke-WebRequest` 成功（200 / 3653 字节）**。三栈两通一挂，"结论是'这个客户端不可达'"原样成立。注意本机 curl 也是 Schannel 后端、却与 git 的 Schannel 表现不同——栈按实测行为分，不按后端名字猜。
- **验证于**：Windows 11 家庭中文版 10.0.26200 · Git Bash 5.2.37 · curl 8.18.0(Schannel) · Node v24.18.0 · PowerShell 5.1 · 2026-09-18

## 4. `Out of memory, malloc failed (tried to allocate 524288000 bytes)`

- **现象**：小仓库 push 也 OOM，重试多少次都一样。
- **根因**：**全局 `http.postBuffer` 被设成 500MB**，git 试图一次性缓冲整个请求。调 `pack.windowMemory` / `pack.packSizeLimit` 完全无效——白耗好几轮。
- **对策**：判定 + 一次性覆盖，不改全局：
  ```bash
  git config --list --show-origin | grep -i postbuffer
  git -c http.proxy=http://127.0.0.1:<端口> -c http.postBuffer=1048576 push -u origin main
  ```
  **`gh` 会间接调用本地 git，同样中招**（`gh pr merge --delete-branch` 会触发本地 fetch/prune 而 OOM）。gh 没有 `-c`，用 git 的环境变量注入通道，内层 git 读得到：
  ```bash
  export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.postBuffer GIT_CONFIG_VALUE_0=1048576
  ```
- **判定**：报错里的字节数就是元凶——`524288000 ≈ 500MB`，和配置值对得上即确认。
- **复测确认（2026-09-18）**：`git config --list --show-origin | grep -i postbuffer` 在本机**直接命中全局 `.gitconfig` 的 `http.postbuffer=524288000`**——500MB 配置实锤在机，佐证"小仓库也 OOM"的机制；修复路径仍是 `-c http.postBuffer=1048576` 一次性覆盖，不动全局。
- **验证于**：Windows 11 家庭中文版 10.0.26200 · Git Bash 5.2.37 · git 2.53.0.windows.2 · 2026-09-18

## 5. push 彻底静默：exit 128，stdout/stderr 全空

- **现象**：`git push origin main`、`git push -u origin <b>`、带 `-c http.proxy` 的写法**全部** exit 128 且一个字都不输出，`Start-Process` 重定向捕获也是空；**而 fetch 仍然正常**。即"只读链路通、写链路死"。
- **根因**：原文未定位到 push 通道静默的单一机制，只实测到 fetch 正常、push exit 128 全空这一分界；所以不修 git 参数，先定链路再降级。
- **误判**：因为没报错，看起来像"没执行"，于是无限重试、改 remote、rebase——全都没用，而且越动越危险。
- **对策**：先 30 秒定链路，再降级，且**降级后就固定在 API 通道**：
  ```bash
  curl -s -m 12 -o /dev/null -w '%{http_code}\n' https://api.github.com/user   # 401/403/200 都算通
  ```
  有 HTTP 码 = 网络与凭证都没问题，是 git 的 push 通道坏了 → 直接走 §6 的 Contents API。
- **判定**：`curl https://api.github.com/user` 有 HTTP 码（401/403/200 都算通）而 push 仍 exit 128 无输出 = git 的 push 通道坏、网络与凭证没问题，走 §6 的 Contents API。
- **止损线**：静默失败**重试超过 2 次就停**；不要 reset / rebase / 换 remote / `--force` 来"治好 push"——工作树没问题，动得越多风险越大。
- **复测确认（2026-09-18）**：`curl -s -m 12 -o /dev/null -w '%{http_code}' https://api.github.com/user` 实测返回 **401**（未带 token 的预期码）——"401/403/200 都算通"的 30 秒定链路判定可用；本机静默 push 失败场景本轮未重演（链路正常），止损线规则照旧。
- **验证于**：Windows 11 家庭中文版 10.0.26200 · Git Bash 5.2.37 · curl 8.18.0(Schannel) · 2026-09-18

## 6. Contents API 写文件：六个已知边界

- **现象**：push 通道坏了改走 Contents API 写文件时，漏 sha、base64 带换行、命令行过长、空仓库、一次多文件都会让写入失败或本地与远端分叉。
- **根因**：Contents API 的约束与 git push 不同：已存在文件要带 sha 定位版本、content 要无换行 base64、空仓库没有可挂的初始 commit、一次 PUT 只造一个 commit。
- **对策**：按下面六个边界写——先取 sha、无换行 base64、大 body 用 `--input`、空仓库先 PUT 一个 README、接受 N 个文件 N 个 commit 并在事后重新 clone 对齐。
- **判定**：远端 HEAD 等于 PUT 返回的 `commit.sha`，且远端 content 解码后的 sha256 与本地文件相同，两条都过才算推成功（命令见下「验证」段）。

```bash
gh api repos/<owner>/<repo>/contents/<path> --jq .sha          # ① 已存在的文件必须带 sha，否则 422
B64=$(base64 -w0 <本地文件>)                                    # ② 必须无换行；含 \n 判为非法 base64（macOS 用 | tr -d '\n'）
gh api --method PUT repos/<owner>/<repo>/contents/<path> \
  -f message="chore: update <path>" -f content="$B64" -f sha="<①>"   # ③ 返回体含新 commit.sha = 新分支 HEAD
```

- **④ 命令行长度**：base64 塞命令行，几十 KB 还行，上百 KB 就爆 → 先把 body 写成 JSON 文件再用 `--input body.json`。
- **⑤ 空仓库首推报 409** `Git Repository is empty`：blob→tree→commit→ref 的四步式在空仓库上必失败，**先 PUT 一个 `contents/README.md` 造出初始 commit** 再走其余步骤。
- **⑥ 一次 PUT 只能一个文件**：N 个文件 = N 个 commit，且本地 HEAD 立刻落后远端 → 走 API 之后本地与远端**必然分叉**；后续要正常协作就重新 clone（别指望 `reset --mixed origin/main` 在这种环境下落盘）。
- **验证（缺一不可，别只看"200"）**：
  ```bash
  gh api repos/<owner>/<repo>/branches/main --jq .commit.sha          # a) 远端 HEAD == 返回的 commit.sha
  gh api repos/<owner>/<repo>/contents/<path> --jq .content | tr -d '\n' | base64 -d | sha256sum
  sha256sum <本地文件>                                                # b) 两个 sha256 相同才算推成功
  ```
  比"文件大小/行数"会漏掉内容被截断；字节级哈希是唯一硬证据。
- **收尾**：立刻把真实远端 SHA 记进项目记录，否则下一轮会误判"推没推上去"。
- **复测确认（2026-09-18 · 只读）**：`gh api repos/<owner>/<repo>/branches/main --jq .commit.sha` 一次取值成功（并用作 §8 对账基准）；PUT 写入路径本轮未重演（写目标仓库属对外动作，由仓库维护者执行，agent 不动），边界 ①②③⑤⑥ 维持原文。
- **验证于**：Windows 11 家庭中文版 10.0.26200 · Git Bash 5.2.37 · gh 2.97.0 · 2026-09-18

## 7. 凭证侧的三个静默坑

- **现象**：凭证侧静默失败——token 带 `\r\n` 时每请求 401、`gh` 登录态丢了但 GCM 凭据还在、403/422 只看状态码看不出下一步、私有仓交付链接对外 404。
- **根因**：token 取出时带行尾、`gh` 与 GCM 是两套登录态、错误答案写在响应体不在状态码、仓库可见性决定对外可访问性，四者都不会在成功信号里自报。
- **对策**：token 先 `tr -d '\r\n'`；`gh` 登录态丢时切 curl + token 或 `export GH_TOKEN` 复用 GCM；403/422 先读响应体、SHA 动态取；交付链接先确认仓库可见性。下面逐条展开。
- **判定**：去掉 `\r\n` 后同一请求不再 401 = 行尾问题；`git credential fill` 仍取得到凭据而 `gh auth status` 说未登录 = 只丢了 gh 那套；响应体 `message` 写明原因就按它办；私有仓鉴权 contents 可读、未鉴权访问 404 = 可见性问题。

- **从 `git credential fill` 取出的 token 带 `\r\n`** → 每个 `Authorization: token <...>` 请求 **401**。必须 `| tr -d '\r\n'`。取 token：
  ```bash
  export GH_TOKEN=$(printf "protocol=https\nhost=github.com\n\n" | git credential fill | grep '^password=' | cut -d= -f2 | tr -d '\r\n')
  ```
- **`gh` 突然要求 `gh auth login`、`gh auth status` 说没有登录任何 host、`~/.config/gh/` 不存在** = gh 的登录态丢了，**但 GCM 里的凭据通常还在**（`git credential fill` 仍能拿到）。此时别去跑交互式的 `gh auth login`（自动化环境里跑不完），直接切 curl + token，或 `export GH_TOKEN=...` 让 gh 复用。
- **403 的响应体里通常写着答案**（例：`Upgrade to GitHub Pro or make this repository public to enable this feature.` = 该功能私有库不开放）。只看状态码就重试，等于把一句话能定位的问题重跑十遍。同理，`422` 十有八九是 **SHA 少写/多写一位**——SHA 永远动态取（`git rev-parse HEAD` 或上一步 API 返回值），禁止手敲短 SHA 拼长。
- **"推成功 ≠ 可访问"**：交付物的在线链接在仓库仍是 private 时对外是 404。要么改可见性（这是对外的动作，先取得同意），要么别声称链接可用。
- **复测环境差异（2026-09-18）**：本机 `gh auth status` 完好（keyring 存储、token 含 `repo` scope），"登录态丢失、`~/.config/gh/` 不存在"的场景**未复现**——本轮无 401 循环现场，`tr -d '\r\n'` 路径也无需触发；原结论保留，遇到真实 401 时按本节排查。
- **验证于**：Windows 11 家庭中文版 10.0.26200 · Git Bash 5.2.37 · gh 2.97.0 · 2026-09-18

## 8. 逐对象核对"远端 == 本地"：三处会自己造出假警报的地方

- **现象**（本机实测，同一分钟内连犯两次）：推完之后做对象级核对，`git rev-parse HEAD^{tree}` 得 `4eb2a99…`，`gh api repos/<owner>/<repo>/git/trees/HEAD --jq .sha` 得 `6038fd2…` → 判"远端树和本地不一样"，准备重推。第二次改用 `git ls-tree -r` 与 API 的 `.tree[]` 逐行比，又报满屏差异。两次都是**假警报**，而且都长得像"发现了真问题"。
- **根因 / 对策**：三个互相独立的坑叠在一起：
  1. **`/git/trees/{ref}` 的 `.sha` 回显的是你传入的 ref 所解析到的对象，不是它返回的那棵树的 SHA。** 传 `HEAD`（或 commit SHA）→ `.sha` 就是 **commit SHA**；要 tree SHA 必须传 `HEAD^{tree}`（URL 里写成 `HEAD%5E%7Btree%7D`），或者改读 `commits/{ref}` 的 `.commit.tree.sha`。
  2. **条目数天生不等**：`git ls-tree -r` 只列 blob，API `?recursive=1` 把**目录级的 tree 条目**也列出来。13 个文件 + 11 个目录条目 = API 给 24 行，于是"远端比本地多 11 条"纯属口径差。对齐方式二选一：`git ls-tree -r -t` ↔ `.tree[]` 全量；`git ls-tree -r` ↔ `.tree[] | select(.type=="blob")`。
  3. **分隔符不同**：`git ls-tree` 的行格式是 `mode SP type SP sha TAB path`——SHA 与路径之间是 **TAB**，而 `--jq` 拼出来的是空格 → 原始 `diff` 永远不等。比对前先 `tr '\t' ' '`。
- **对策（一条命令同时取两侧，让 diff 自己说话）**：
  ```bash
  R=<owner>/<repo>
  gh api "repos/$R/git/trees/HEAD%5E%7Btree%7D?recursive=1" \
    --jq '.tree[] | "\(.mode) \(.type) \(.sha) \(.path)"' > D:/<tmp>/api.txt
  git ls-tree -r -t HEAD | tr '\t' ' ' > D:/<tmp>/git.txt
  diff D:/<tmp>/git.txt D:/<tmp>/api.txt && echo IDENTICAL
  ```
  两侧都取 **full SHA**，别拿 7 位短 SHA 参与比对。
- **判定**：① 上面 `diff` 为空且本地 `git cat-file -t <远端返回的 commit.sha>` 不报错 = 真一致；② 报"少文件"之前先读返回体的 **`.truncated`**——大仓库的 `recursive=1` 会截断，`truncated: true` 时"远端少了几条"是**接口没返回**，不是仓库真缺；③ 只有当换掉 `tr '\t' ' '` 之后 diff 才变红，才说明确实是内容差异而不是分隔符。
- **附带一条同族**：这台机器的 Git Bash 里**没有外部 `jq`**。把取值写成 `echo ".sha : $(curl -s … | jq -r .sha)"` 时，输出是**空串**而 `$?` 是 **0**（实测：改成 `v=$(jq …)` 的赋值形式才露出 `127`），于是 5 个字段全空，看起来完全像"API 没返回这些字段"。改用 `gh api --jq`（自带表达式引擎、不依赖外部 `jq`）后一次就取到了值。泛化规则见 `silent-failure-triage §2`。
- **复测确认（2026-09-18）**：三个坑全部当场复现——① `gh api repos/<owner>/<repo>/git/trees/HEAD --jq .sha` 回显的是 **commit SHA**、传 `HEAD^{tree}` 才得 tree SHA，两者实测不同值；② 口径差实测 **16（blob-only）vs 28（含目录条目）**、返回体 `.truncated=false`；③ 未做 `tr '\t' ' '` 时原始 `diff` 报 **28 行全红**，同一基准加上 `tr` 后 `diff` 为 **IDENTICAL**。外部 `jq` 缺失同样复现（`which jq` 无输出）。
- **复测的元教训（2026-09-18）**：第一次对账拿**本地 HEAD（领先远端 2 个未推提交）**去比**远端 HEAD**，得到 28 行"差异"——方向对、基准错，那是**真实分歧**不是格式坑。**对账第一步是把两侧钉到同一个 commit**：先 `gh api .../branches/main --jq .commit.sha` 取远端基准、确认本地 `git cat-file -t <sha>` 存在再开比；分叉状态下任何"不一致"结论都无效。
- **验证于**：Windows 11 家庭中文版 10.0.26200 · Git Bash 5.2.37 · git 2.53.0.windows.2 · gh 2.97.0 · 2026-09-18

## 9. 远端状态读数要能自证：徽章的 `?sha=` 是装饰参数，API 会在你脚下换脸

- **现象**（同一小时内三个读数全不可信）：核验"这次推上去的提交 CI 过没过"，最容易拿到的三个数各有自己的假法：
  ① 状态徽章加 `?sha=` **不参与筛选**——对同一 workflow 分别喂真提交号、全 0、全 f、乱串，四次返回的 SVG **字节完全一致**（1282 字节 / md5 前 8 位同为 `abc15660`），于是那枚"绿"完全可能属于另一条提交；
  ② `api.github.com` **同一 URL 秒级内从 200 变 403**：第一次取到 `total_count` 与 `head_sha`，紧接着第二次就是 `403 rate limit exceeded`、`X-RateLimit-Limit: 60`、`Remaining: 0`，响应体里写的是**共享出口 IP**——脚本把 403 读成"没有这个 run"，结论就整个反了；
  ③ 不加代理时 `origin/main` 只是本地跟踪引用，`git log origin/main` 看着是最新的，而它已经几十次抓取都没碰过网络。
- **根因**：三者都是**读数所在层与结论不在同一层**。徽章是面向"分支整体状态"的展示端点，`?sha=` 只是装饰参数，服务端根本不按它筛；REST 端点在限流时返回的是**配额/传输层错误**，语义上与"资源不存在"毫无关系；本地远端引用只在真发生过网络交互时才更新。
- **对策（按可信度取最底层那条，并要求它自带与被核验提交绑定的字段）**：
  ① 网络层真相：`git -c http.proxy=http://127.0.0.1:<端口> ls-remote origin refs/heads/main`——输出那枚 40 位 sha 就是网络事实，别读本地跟踪引用；
  ② 内容层：`raw.githubusercontent.com/<owner>/<repo>/main/<path>` 或 `codeload.github.com/…/tar.gz/refs/heads/main` 取字节，与本地 blob **比哈希不比长度**；
  ③ CI 层：配额还在时用 REST（`…/actions/workflows/<file>/runs`，`head_sha` + `status` + `conclusion` + `event` 直接把绑定给你），**一旦 403 就退到 HTML**——抓 `…/actions/workflows/<file>.html`，按 `/actions/runs/<id>` 切段，在**同一段内**取 40 位 sha 与 `completed successfully`，再打开 run 详情页核对它的标题就是 `<提交标题> · <repo>@<短 sha>`；
  ④ `403` 与 `404` 分开处理：读响应体 `message` 和 `X-RateLimit-Remaining`，别用状态码猜资源存不存在。
- **附带一条口径（决定"CI 绿"能证明什么）**：**一次 push 只产生一个 run，且绑在 tip 上**。本次连推 3 个提交，workflow 页里中间两个提交各出现 **0 次**、只有 tip 有 run ⇒ "CI 过了"**不等于**"这批提交每个都被单独验过"，中间提交只能靠推送前逐棵树扫描兜底（见 §8 的逐对象核对）。
- **判定**：任何"远端已经是新的 / CI 已经过了"的结论，必须能指出**一条与被核验提交绑定的读数字段**——`ls-remote` 的 sha、raw 响应的哈希、run 页或 REST 里的 `head_sha`，三者全无 = 只是断言。两条反向自检**都要做**：把提交号换成一个瞎写的值再取一次徽章，**返回没变就说明这条证据本来就不成立**；把同一 API URL 连打两次，第二次 403 就说明这条通路不可依赖，改走 ②③。
- **验证于**：Windows 11 家庭中文版 10.0.26200.9457（zh-CN）· git 2.53.0.windows.2 · Git Bash 5.2.37(1)-release(x86_64-pc-msys) · 本机 `<端口>` 出口代理（curl 与 git 共用）· 2026-09-21
  （实测：徽章四次喂值 1282 字节、md5 前 8 位全等；REST 首打 200，取到 `head_sha=9e77fb3eaa…`、`status=completed`、`conclusion=success`、`event=push`、`total_count=8`，同一分钟再打即 `403 rate limit exceeded`、`Remaining: 0`（未认证限额 60，出口 IP 与他人共享）；HTML 兜底通路取到 run `35562276962` 同段内完整 40 位 sha + `completed successfully`，run 页标题含提交标题与 `@9e77fb3`；`ls-remote` 回 `9e77fb3eaa…`；公网 raw 逐文件 md5 与 HEAD blob 6/6 相同。**未测到的部分**：配额 reset 只读过一次响应头，没做长轮询确认恢复时长；"中间提交无 run"是在一次 3 提交的 push 上观察的，n=1。）
- **复测出入（2026-09-21 · 同机同代理，改的是上面 ③ 的退路顺序）**：`③` 那句"一旦 403 就退到 HTML"**当天就失灵了**——`…/actions/workflows/<file>.html` 匿名 `curl` 回 **200 / 248 695 字节**，但整页 `/actions/runs/` 出现 **0 处**、`"head_sha"`/`"conclusion"`/`"run_number"` 这些键也全 0（run 列表改由前端再取一次）。⇒ 照旧写法会把"切不到 run"读成"没有 run"，而且 `commit/<sha>` 页同样是客户端渲染（574 332 字节里 `lint` 出现 0 次），所以这不是"最近没跑 CI"，是**匿名 HTML 这条路已经不给数据**。
  当天真正可用的退路是**带凭据的同一个 REST**：`HTTPS_PROXY=http://127.0.0.1:<端口> gh api "repos/<owner>/<repo>/actions/runs?per_page=3"`，一次就回 `9 e3b30dd9 lint completed/success`——token 走另一档配额，不吃匿名那 60/h。**新顺序**：① 未认证 REST → ② 403 就换已认证 CLI 打**同一个 REST**（别换端点、别换参数） → ③ HTML 页只当"站点活着"的旁证；真要拿它做判据，先在同一页面上喂一个**已知存在的串**自证抓取面有内容，否则它的 0 命中不算读数。

## 10. Node 连"代理环境变量"都不读：本机代理只在 WinINET 层时，要显式点亮 `NODE_USE_ENV_PROXY`

- **现象**：浏览器能开 github.com，`curl` 直连也能通，唯独 Node 脚本报 `ECONNREFUSED 127.0.0.1:<端口>`（像是被代理拖累），或反过来"代理软件开着、Node 却连不上某个只走代理才通的地址"。同一份 env，curl 与 Node 结论相反。
- **根因（三层，别再混）**：本机代理只配在 **WinINET 层**（注册表 `ProxyEnable=1`、`ProxyServer=127.0.0.1:<端口>`）。这一层**没有一个命令行为自己读**：git 不读（§1）、curl/Schannel 不读，**Node 也不读——而且 Node 连 `HTTPS_PROXY` 这类环境变量都不读**，除非显式设 `NODE_USE_ENV_PROXY=1`。所以"代理软件在跑"对 Node 进程而言是无关事实。
- **对策**：需要走代理的 Node 脚本（含桥里探活某个本地服务的 `fetch`）在 spawn env 里加 `NODE_USE_ENV_PROXY=1`，并同时给 `HTTPS_PROXY`；不需要代理的**不要设**，否则会莫名其妙去连那个回环端口。注意 `NODE_USE_ENV_PROXY` 只管 Node 本体，子进程（git/curl）各走各的规则。
- **判定（一次实验出两条读数，别靠猜）**：把 `HTTPS_PROXY` 指到一个**确定没人监听**的死端口（如 `127.0.0.1:1`），对同一 URL 各跑一次：

  | 通路 | 不带 flag | 带 `NODE_USE_ENV_PROXY=1` |
  |---|---|---|
  | Node `global fetch` | **HTTP 200 / +8235ms**（env 被无视，走直连） | **ECONNREFUSED / +18ms**（真去连了那个死代理） |
  | Node `node:https.request` | HTTP 403（直连被限流，仍是"通了"） | ECONNREFUSED |
  | 子进程 `curl` | exit 7 | exit 7（curl 无 flag 也读 `HTTPS_PROXY`） |

  ⇒ **耗时就是一等读数**：秒级 = 这条通路没读 env；十几毫秒的 ECONNREFUSED = 读了 env。三行同时说明：**flag 对 fetch 和 core `https` 都生效**（不是只管 undici），而 **curl 与 Node 默认行为相反**——用"curl 能通"推断"Node 也能通"必然翻车。
- **验证于**：Windows 11 家庭中文版 10.0.26200 · node v24.18.0 · curl 8.18.0(Schannel) · 死代理端口 `127.0.0.1:1` 做反证 · 2026-09-28（探针 `<工作区根>/temp/proxy-node-probe.mjs`、`proxy-surface-probe.mjs`）
  **未测到的部分**：没验 WinINET 代理开着时 Node 是否曾间接受益（本实验只证明"env 不被读"这一层）；未测 `NO_PROXY` 的例外语义。

## 11. ★ 代理通、curl 通，唯独 git 的 CONNECT 被 502 —— 用 SSH over 443 绕过

- **现象**：一个「能用」的本地代理，`curl -x http://127.0.0.1:<端口> https://github.com` 回 **200**，同一分钟 `git ls-remote/fetch/push` 全部报
  `fatal: unable to access 'https://github.com/...': CONNECT tunnel failed, response 502`。
- **根因（`GIT_CURL_VERBOSE=1` 一眼看出）**：git 发的 CONNECT 请求与 curl 不同——
  ```
  > CONNECT github.com:443 HTTP/1.1
  > Proxy-Connection: Keep-Alive          ← git 独有
  （curl 会先发：> Host: github.com:443  ← git 不发）
  < HTTP/1.1 502 Bad Gateway              ← 且精确等 10 秒才回（代理侧超时）
  ```
  该代理要求 CONNECT 带 `Host:` 头、不接受只带 `Proxy-Connection` 的写法 → 每个 git 请求被拒。**不是网络坏、不是代理坏、是 git 2.55 的 CONNECT 头构成与该代理不兼容。**
- **先排除的三个无效方向（都试过、都无效，别重复烧轮次）**：
  | 尝试 | 结果 |
  |---|---|
  | `git -c http.proxyKeepAlive=false` | 无效（该开关不控制这个头） |
  | `git -c http.proxyAuthMethod=basic` | 无效（不是认证问题） |
  | `git -c "http.extraHeader=Host: github.com:443"` | 无效（`extraHeader` **不作用于 CONNECT 阶段**，只管隧道建立后的请求） |
  | 直连（`env -u HTTPS_PROXY ...`） | 无效（本机直连 GitHub 不通） |
- **对策（★ 可行解）：SSH over 443**（GitHub 官方支持，走 `ssh.github.com:443`，与走 HTTPS 的代理策略常常不同）：
  ```bash
  # 1) 先判活（本机已有 ~/.ssh/id_ed25519 且 GitHub 侧已授权时，会回 "Hi <user>! You've successfully authenticated"）
  ssh -o StrictHostKeyChecking=no -o ConnectTimeout=15 -T -p 443 git@ssh.github.com

  # 2) 沙箱里 ~/.ssh/known_hosts 常写不进去 → known_hosts 指到工作区外的可写位置
  mkdir -p <可写目录>/ssh
  cp ~/.ssh/known_hosts <可写目录>/ssh/known_hosts 2>/dev/null

  # 3) 用 SSH URL 推送（注意：清掉代理 env，SSH 不走 HTTP 代理）
  cd <repo>
  env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy \
    GIT_SSH_COMMAND="ssh -o UserKnownHostsFile=<可写目录>/ssh/known_hosts -o StrictHostKeyChecking=accept-new -p 443" \
    git push ssh://git@ssh.github.com:443/<owner>/<repo>.git HEAD:main
  ```
  成功输出长得和普通 push 一样：`<旧 sha7>..<新 sha7>  HEAD -> main`。
- **三个沙箱细节**：
  1. `Failed to add the host to the list of known hosts (~/.ssh/known_hosts，打印的是本机主目录下的那个路径)` —— **不是失败**，只是写不进 known_hosts；用 `-o UserKnownHostsFile=<可写目录>/ssh/known_hosts` 解决。
  2. 不设 `GIT_SSH_COMMAND` 时直接报 `Host key verification failed` —— 因为 known_hosts 写不进去，每次都是"未知主机"。
  3. **推送后必须用同一条 SSH 通道 fetch 回来核对**，否则 `origin/main` 仍是旧值：
     ```bash
     ... git fetch ssh://git@ssh.github.com:443/<owner>/<repo>.git main:refs/remotes/origin/main
     git rev-list --left-right --count origin/main...HEAD   # 期望 "0  0"
     git ls-remote ... main                                  # 力证：远端 sha == 本地 HEAD
     ```
- **判定**：`curl 200 + git 502` 的组合出现时，**不要再调 git 参数**，直接判为该代理与 git 的 CONNECT 不兼容 → 走 SSH over 443。若 SSH 也不通，再退 §6 Contents API。
- **验证于**：Windows 11 家庭中文版 10.0.26200 · git 2.55.0.windows.3 · Git Bash 5.2.37 · curl 8.21.0(Schannel) · 2026-10-02
  （实测：`curl -x http://127.0.0.1:<端口> https://github.com` = 200；`GIT_CURL_VERBOSE=1 git ls-remote` 抓到 CONNECT 请求头差异 + `17:27:24.888 → 17:27:34.890` 整 10 秒超时；`ssh -T -p 443 git@ssh.github.com` 回 `Hi <user>!`；SSH 推 4 个 commit 成功、`rev-list --left-right --count` = `0 0`。**未测到的部分**：没验证该代理是否对所有 git 版本都拒 `Proxy-Connection`（只在 2.55 上复现）；没测 SSH 22 端口是否也通。）

## 复用信号

- "浏览器/gh 能用只有 git 不行" → §1；"端口能连但请求挂" → §2；"这个客户端说不通行另一个说不通" → §3；"OOM 的字节数像配置的默认值" → §4；"push 不报错也不成功" → §5 → §6；"每次都是 401/422" → §7；"核对时两个 SHA 对不上 / 条数差一截" → §8；"CI 绿但说不出跑在哪条提交 / 徽章和 API 读数打架" → §9；"curl 能通但 Node 报 ECONNREFUSED 127.0.0.1:<端口> / 代理软件开着 Node 却当它不存在" → §10；**"curl 拿 200 但 git 报 CONNECT tunnel failed, response 502"** → §11（SSH over 443）。
