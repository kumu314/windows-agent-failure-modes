---
name: mcp-stdio-argument-contract
description: 'MCP stdio 客户端参数契约手册。手写 JSON-RPC 调 MCP 服务器、工具调用"成功"但落库是 undefined 空壳、note/任务字段变 "undefined" 字面串、NaN 触发 NOT NULL 约束错、登记只看返回 seq 不回读之前读。触发词：arguments、args、tools/call、params、stdio、JSON-RPC、空壳、summary undefined、静默空参、字段名、假成功。'
agent_created: true
---

# MCP stdio 参数字段契约

一句话原则：**IPC 字段名错不报错——服务端按"收到空参"处理，返回照样成功，垃圾落在下游数据里**。这类错的指纹是内容层的 `undefined` 字面串，不是任何报错。

## 1. 参数字段写成 `args`：服务端静默收空参，"成功"落空壳

- **现象**：手写 stdio 客户端调 `tools/call`，返回完全正常（事件 seq、任务号都在），但落库内容全空。实测三种指纹：①note 的 `summary` 是字面串 `"undefined"`；②任务 `key="undefined"`（`String(undefined)`）；③`Number(undefined)=NaN` 走 UPDATE 时 NaN 绑定为 NULL，报 `NOT NULL constraint failed`——同一个根因在三个表里长三个样。触发语境：Node v26 手写 JSON-RPC over stdio，对端是官方 SDK 服务器；客户端 `params` 里写了 `args:{...}`。
- **根因**：MCP 规范里 `tools/call` 的参数字段名是 **`arguments`**。SDK 对未知字段静默忽略，handler 收到 `undefined`；schema 的 `required` 校验形同虚设——它校验"arguments 本体"，字段名错时整个 arguments 缺失，部分实现不拦。`String(undefined)` 落库即字面 `"undefined"`。**返回"成功"是因为操作确实执行了，只是执行的是空参语义。**
- **对策**：客户端固定 `params:{name, arguments:{...}}`；任何"登记成功"必须**回读校验内容非空壳**（回读 summary/key 非字面 undefined），不能只看返回的 seq/id；对端落库前有 `String()` 兜底的，空参会变成合法字符串，更要靠回读。
- **判定**：
  ```bash
  # SQLite 库：字面 undefined 指纹计数，>0 即确诊曾经发错字段名
  node -e "const{DatabaseSync}=require('node:sqlite');const db=new DatabaseSync('BOARD.db',{readOnly:true});console.log(db.prepare(\"select count(*) c from timeline where summary='undefined'\").get())"
  # 客户端侧自查：grep 你的发送代码，params 里必须是 arguments
  grep -n '"args"' client.mjs   # 命中即错
  ```
- **验证于**：Windows 11 家庭中文版 10.0.26200 · Git Bash 5.2.37 + Node v26.12.1 手写客户端 · octopus-blackboard 0.2.4（官方 SDK 服务器）· 2026-10-29（实测 7 条 note 空壳后修复并回读确认）
