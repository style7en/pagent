# AGENTS.md — 给改动本仓库的 Agent 的说明书

## 1. 项目是什么

**pagent**：单个 Python 文件实现的零依赖命令行编程 Agent，只对接 OpenAI 兼容的
`POST {BASE_URL}/chat/completions`。能力：`shell` / `search` / `read_file` /
`edit_file` / `write_file` / `list_dir` 六个工具，流式或非流式输出，终端里把
markdown 表格渲染成框线表。

- 版本源：`pagent.py` 里的 `VERSION`（改动行为时同步 bump）
- 仓库有效文件：`pagent.py`（全部实现）、`README.md`（唯一的设计文档 + 用户文档）、
  `pagent.local.py.example`（本地配置模板）、`LICENSE`（MIT），以及 `tests/` 下的
  标准库 `unittest` 测试
- 没有第三方依赖、没有构建步骤、没有包管理清单（无 `requirements.txt`、
  `pyproject.toml`），不要自作主张引入

## 2. 常用命令

```bash
python pagent.py --version          # 冒烟：能跑起来
python -m py_compile pagent.py       # 语法检查（唯一可靠的静态校验）
python -m unittest discover -s tests -v   # 本地单元 + 伪服务端到端测试
python pagent.py                     # 交互模式（需要 pagent.local.py 或 PAGENT_* 环境变量）
echo "这个项目是做什么的？" | python pagent.py   # 单次执行，非交互
```

运行前配置：在同目录建 `pagent.local.py`（已 gitignore）写
`BASE_URL` / `API_KEY` / `MODEL`。没有 Key 时程序会 `_die()` 并打印四种配置方式。

`python -m py_compile` 只校验语法，不校验行为。改动涉及 `trim()`、`_risk()`、
表格渲染这类纯函数逻辑时，用一次性脚本直接 import 它们喂假数据验证，比跑真实模型便宜：

```bash
python -c "import pagent; print(pagent._risk('rm -rf /tmp/x'))"   # -> '高危命令 rm'
```

## 3. 文件结构地图（按 `pagent.py` 内的分节顺序）

| 区段 | 关键符号 | 作用 |
|---|---|---|
| 默认配置 | `DEFAULT_*`、`VERSION`、`MAX_ROUNDS`、`CHUNK`、`RETRY_*` | 所有可调常量的单一来源，每个都注明对应环境变量 |
| 配置读取 | `_env()`、`_local_cfg()`、`load_config()` | 四层优先级合并成 `cfg` 字典 |
| token 与上下文 | `_chars()`、`_fixed_chars()`、`_budget()`、`_tok()`、`_status_line()` | 按字符估算 token；`_budget()` 是裁剪阈值，`trim()` 与 `/status` 共用同一个算法；`_status_line()` 报已用/有效预算/百分比 |
| 沙箱 | `_ROOT`（`path`/`jail`/`extra`）、`_inside()`、`_resolve(path, write=False)` | 五个文件工具的路径围栏；`extra` 是只读例外目录（`~/.agents/skills`、剪贴板目录），写入仍受限 |
| 高危命令识别 | `SYSTEM_CMDS`、`DELETE_CMDS`、`READ_ONLY`、`STDIN_EXECUTORS`、`STDIN_READ_FLAGS`、`_git()`、`_repo_root()`、`_recoverable()`、`_dirty()`、`_risk_delete()`、`_risk_move()`、`_risk_git()`、`_outside_quotes()`、`_risk_redirect()`、`_tokens()`、`_cmd_word()`、`_risk_seg()`、`_risk2()`、`_risk()`、`_shift_base()`、`_confirm()`、`_GRANTS` | `_risk2()` 返回 `(原因, 命令词)`；命令词是授权键，必须是**真正触发拦截的那一段**；删除类靠 `git ls-files`/`git status --ignored` 判可撤回性，通配符先展开；重定向用 `_outside_quotes()` 屏蔽引号内的 `>`，fd 前缀（`2>`）也认，只判写越界；`mv` 同时检查源与目标 |
| 工具实现 | `tool_shell/search/read/write/edit/list` + `_run_tool()` | 全部返回字符串；错误也是字符串，不抛异常 |
| 工具 schema | `_fn()`、`TOOLS` | 发给服务端的 function schema，`/tools` 和用量统计都读它 |
| HTTP | `ApiError`、`HINTS`、`_friendly()`、`_retry_after()`、`_backoff()`、`_open_url()`、`_sleep()`、`_close_resp()`、`_resp_scope()`、`_post()`、`_payload()`、`chat()` | 唯一出口是 `_post()`，重试策略都在这里；`_open_url()` 在后台线程等响应，建连/等首包时也能被 Ctrl+C 打断；`_resp_scope()`/`_close_resp()` 吞掉中断后关闭响应的二次异常 |
| 表格渲染 | `_cw/_w/_is_row/_cells/_pad/_wrap/_fit/_table_block/_render_tables`、`class _Out` | 全角宽度计算、按终端宽度折行、SSE 逐行攒块 |
| 模板标记清洗 | `_IM_MARK`、`_MARK_HEADS`、`_hold_partial()`、`_strip_im()` | 按已知白名单去掉 ChatML 控制标记与 `</think>`（保留正文里的其他 `<\|…\|>` 占位符）；`_hold_partial` 处理被分片切开的半个标记 |
| 流式 | `chat_stream()` | 解析 SSE delta，攒 `tool_calls` 分片，思考段暗色打印；Ctrl+C 时由 `_abort_resp()` 关闭底层 socket 立即抛 `KeyboardInterrupt` |
| 上下文与轮次 | `trim()`、`run_turn()`、`_sig()`、`_norm_calls()`、`_calls_valid()`、`_rollback()`、`_INBOX`、`_drain_pending()`、`_drain_injected()`、`_wait_inbox()`、`_CTRL_REQ`、`_CTRL_LOCK`、`_ACTIVE`、`_take_interrupt()`、`_request_interrupt()`、`_abort_resp()` | 主循环；`trim()` 三级压缩策略；工具调用参数必须是合法 JSON 对象，损坏响应不入历史，`_rollback()` 清理历史里的非法 tool_calls；任务执行期间输入在下一轮模型请求前插入为 `user` 消息（保持 assistant/tool 配对）；输入线程把 Ctrl+C 记为 `_CTRL_REQ` 并打断 `_ACTIVE` 中的响应/子进程，主线程在阻塞点消费，任务被中断时先回滚再收编待插入消息 |
| 交互终端 | `_Terminal`、`_TermStream`、`_enable_vt()`、`_win_keys()`、`_posix_keys()`、`_start_stdin_reader()` | 底部输入提示行（`[执行中] >`）与 ANSI 清行重绘；未换行输出暂存，原始按键读入并支持编辑/历史；`feed("<interrupt>")` 不持终端锁，直接调用 `_request_interrupt()`；非 TTY 回退行读取 |
| 长期记忆与技能 | `MAX_MEMORY_CHARS`、`_read_text()`、`_memory_files()`、`_skill_meta()`、`_skills()`、`build_system()` | 启动时拼进 system 消息：长期记忆只读用户级 `~/.agents/AGENTS.md`，项目说明不走这里（由 `_context_block()` 按 `--project-instructions` 授权加载）；skills 只进 `~/.agents/skills/*/SKILL.md` 的 name/description 索引 |
| 入口 | `status()`、`main()` | argparse、REPL、slash 命令、单次 stdin 模式 |

调用链：`main()` → `submit()` → `run_turn()` →（`chat` 或 `chat_stream`）→
`_run_tool()` → 追加 `tool` 消息 → 循环，直到没有 `tool_calls` / 撞上
`max_rounds` / 撞上重复检测。

## 4. 硬性约束（改代码前先读这一节）

1. **零第三方依赖**，只用标准库。语法/API 必须兼容 **Python 3.6**——
   不要用 `subprocess.run(capture_output=)`、`str.isascii()`、`sys.stdout.reconfigure()`
   等 3.7+ 才有的写法（`main()` 里的 `s.reconfigure` 外面套了 `suppress`，是故意的）。
2. **`DEFAULT_BASE_URL` / `DEFAULT_API_KEY` / `DEFAULT_MODEL` 在仓库里必须保持空串。**
   真实密钥写 `pagent.local.py`（已 gitignore）。填进源码并提交会永久泄漏到 git 历史。
   `.git/hooks` 不随仓库分发，所以这条只能靠自觉 + 提交前 `git diff` 自查。
3. **`assistant.tool_calls` 与 `tool` 消息必须成对存在。** 任何裁剪、回滚、提前
   退出都要补齐或整块删除，悬空的 `tool_calls` 会让下一次请求 400。
   `trim()`（阶段 3）、`_rollback()`、重复检测分支都遵守这条；任务被 Ctrl+C
   中断时先 `_rollback()` 再收编 `_INBOX` 待插入输入，避免把 `user` 插到悬空
   `tool_calls` 后面。
4. **代理项必须清洗。** 服务端把 emoji 写成 `\ud83d\ude00` 时 JSON 解出两个孤立代理项，
   回传会抛 `UnicodeEncodeError`。收口在 `_clean()` / `_clean_obj()`，新代码收到模型
   文本时要过它们。
5. **所有工具函数返回字符串，不抛异常。** 报错也用中文字符串返回（`错误：…`），
   让模型自己纠正。
6. **用户可见文本一律中文**；token 数字显示按 **1K = 1024**（`_tok()`），
   262144 必须显示为 `256k`。
7. **每次改动同步 README.md。** README 里环境变量表、命令行参数表、交互命令表、
   工具表都是行为契约；新增 `PAGENT_*`、新 CLI flag、新工具而没改 README 算未完成。
8. **系统提示词只写影响决策的行为约束**（当前约 620 字）。工具「是什么」写在
   `TOOLS` 的 `description` 里，提示词里不重复。历史上的教训见 README「表格怎么输出」：
   能用代码算准的事（列宽、全角宽度、对齐）不要写进提示词。
9. **确认策略只认两条判据**：「影响越出工作目录 + 本任务」或「无法用 git / 重跑
   撤回」。**不要回到「按命令词黑名单一律拦」的老路**：`chmod`、`kill`、`taskkill`、
   `pip uninstall`、`git restore`（工作区干净时）属可逆动作，直接执行。批准的结论以
   命令名为键缓存在 `_GRANTS`（`always` = 会话内，`asked` = 本轮内），`/reset` 会清空；
   `write_file` 覆盖沙箱内文件不再申请，只打印变更摘要。

## 5. 代码风格约定

- 模块级私有函数用 `_` 前缀，无类层次设计（只有 `ApiError` 和两个 IO 辅助类）。
- 字符串格式化统一用 `%`，全文件不使用 f-string（3.6 能跑，但保持风格一致）。
- 每个可调常量后面用行内注释写明「默认值 / 对应环境变量」，新增常量沿用。
- 注释解释**为什么**而不是做什么（例：`# _clean_obj 清掉孤立代理项，errors="replace" 再兜一层`）。
- 中文注释、中文报错、中文 `print`，英文标识符。
- 静默失败一律走 `contextlib.suppress`，不要裸 `except: pass`。

## 6. 改动配方

**加一个工具**：写 `tool_xxx(a)`（返回字符串）→ 加进 `TOOL_IMPL` → 用 `_fn()`
构造 schema 追加到 `TOOLS` → description 里写清用途与「什么时候用它而不是别的工具」→
更新 README 的工具表与 `/status` 无关（`status()` 自动遍历 `TOOLS`）。
注意：TOOLS 的 description 与 README 工具表是同一行为契约的两面，改一处必须同步另一处。

**加一个可配置项**：顶部加 `DEFAULT_` 或字面量默认值 → 在 `load_config()` 里按
「CLI > `PAGENT_*` > local > 默认」的顺序取值塞进 `cfg` → README 补环境变量行。
（`/status` 有意只打印工作目录、接口、模型、工具开关和上下文占用；
超时的重试、轮数这类静态配置不在那里重复，不要为了加配置而撑大 `/status`。）

**改请求/重试行为**：只改 `_post()` 与 `_payload()`。注意 429 走 `cfg["retries_429"]`
的更高上限，`Retry-After` 采纳上限是 `RETRY_AFTER_MAX`。

**改裁剪策略**：改 `trim()`，预算来自 `_budget(cfg)`。改完必须自己验证：
超长历史下 `assistant`/`tool` 配对仍完整、`messages[0]` 永远是 system、至少保留最后一条
user 与最后一次工具往返。

## 7. 已知陷阱

- `_risk()` 是**静态**规则：`python -c "shutil.rmtree('.')"` 这种藏在解释器里的危险调用
  识别不出来，这是有意的能力边界（宁可漏判也不误判，误判会每次打断用户）。
- `shell` 工具**不受路径沙箱约束**，沙箱只管五个文件工具。
- 非交互 stdin 模式下 `_confirm()` 一律返回「拒绝」，高危命令会自动不执行——
  管道用法测试时不要指望它执行 `rm`。
- 删除类判定会真的调 `git`（`_git()`，8 秒超时）；没 git 或不在仓库时
  `_recoverable()` 返回 False，即删除一律申请。
- 新增高危判定时注意 `_risk2()` 的第二个返回值：**授权键取错段就是安全洞**
  （`cd x && rm y` 若记成 `cd`，用户授权一次 `cd` 就放行了所有 `cd` 开头的命令）。
- 要给某个目录开只读例外（技能、模板等），加到 `_ROOT["extra"]`，
  **不要** 顺手把 `_resolve()` 的 write 分支一起放开。
- 流式表格是**攒齐整块再打印**（`class _Out`），所以「正文逐字流、表格整块出现」是
  设计行为，不是 bug。
- 代码块（``` fenced）内的表格**故意不渲染**，原样输出。
- 模型的文本进出都要过 `_strip_im()`：新增任何「把模型输出直接打印或回传给服务端」
  的路径时别忘了；流式逐字打印还得走 `_Out.feed()`，它负责把被分片切开的标记攒完再判。
- `read_file` 的输出带 `  42→ ` 行号前缀，它不属于文件内容；`edit_file` 的
  `old_string` 必须逐字符一致且唯一，否则报错不写盘。
- 已知不支持：`/responses` 接口、`max_completion_tokens`（o1/gpt-5 系需自行改
  `_payload()`）、推理模型的 `reasoning_content` 不参与多轮回传。

## 8. 提交规范

Conventional Commits 前缀 + 中文描述，一个 commit 只做一件事（参考 `git log`）：
`feat:` / `fix:` / `refactor:` / `docs:` / `style:` / `chore:`。
行为变更的 commit 正文里写清「为什么这样设计」，README 里对应的机制说明同步更新。
