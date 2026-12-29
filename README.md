# pagent

一个零依赖的命令行编程 Agent，只依赖 Python 标准库。
对接任意 OpenAI 兼容的 `/chat/completions` 接口，能读写文件、搜索代码、执行命令。

```
> 帮我把 utils.py 里的重复函数合并一下
→ search {"pattern": "^def _parse", "glob": "*.py"}
  utils.py:12: def _parse_a(x):
  utils.py:31: def _parse_b(x):
→ read_file {"path": "utils.py", "start_line": 12, "end_line": 45}
→ edit_file {"path": "utils.py", "old_string": "def _parse_b(x):", "new_string": "def _parse(x):"}
...
改完了：合并了 3 个重复的 _parse 函数，删掉了 42 行冗余代码。
```

## 要求

- Python 3.6+（无第三方依赖）。只用标准库，且避开了 3.7 才有的
  `capture_output`、`str.isascii`、`sys.stdout.reconfigure`
- 一个 OpenAI 兼容的接口地址和 API Key

## 快速开始

```bash
# 1. 配置：复制仓库里的模板为 pagent.local.py 再改（已在 .gitignore 中，密钥不会进仓库）
cp pagent.local.py.example pagent.local.py
# 模板内容（Windows 下用 Copy-Item pagent.local.py.example pagent.local.py）：
# BASE_URL = "https://api.openai.com/v1"
# API_KEY = "sk-xxxx"
# MODEL = "gpt-4o-mini"

# 2. 交互模式
python pagent.py

# 3. 单次执行
echo "这个项目是做什么的？" | python pagent.py
```

配置优先级：**命令行参数 > 环境变量 `PAGENT_*` > `pagent.local.py` > 代码内 `DEFAULT_*`**。

### ⚠️ 不要把密钥写进 pagent.py

`pagent.py` 顶部的 `DEFAULT_API_KEY` / `DEFAULT_MODEL` / `DEFAULT_BASE_URL` 在仓库里
**必须保持空串**。一旦填了真实密钥并提交，就会随公开仓库泄漏出去（删掉文件也没用，
密钥仍留在 git 历史里）。

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PAGENT_API_KEY` | 空 | 接口密钥 |
| `PAGENT_MODEL` | 空 | 模型名 |
| `PAGENT_BASE_URL` | 空 | 接口地址，如 `https://api.openai.com/v1` |
| `PAGENT_WORKDIR` | 当前目录 | 工作目录（文件工具的沙箱根） |
| `PAGENT_ALLOW_OUTSIDE` | 关 | 设为 `1` 放开工作目录限制 |
| `PAGENT_PROJECT_INSTRUCTIONS` | 关 | 设为 `1` 加载可信项目的 `AGENTS.md` / `CLAUDE.md` |
| `PAGENT_OUTPUT_DIR` | `~/.pagent/outputs` | 超长工具输出的完整日志目录 |
| `PAGENT_CONTEXT_TOKENS` | `262144`（256K） | 上下文预算 |
| `PAGENT_MAX_OUTPUT_TOKENS` | `32768`（32K） | 单次最大输出 |
| `PAGENT_TIMEOUT` | `300` | 单次请求超时（秒） |
| `PAGENT_RETRIES` | `3` | 失败重试上限 |
| `PAGENT_RETRIES_429` | `8` | 429 限流单独的重试上限 |
| `PAGENT_READ_CHUNK` | `32768` | `read_file` 单次读取的字节上限 |
| `PAGENT_MAX_IMAGE_BYTES` | `4194304`（4MB） | 单张图片的字节上限，超限只提示不自动缩放 |
| `PAGENT_MAX_ROUNDS` | `256` | 单轮工具往返上限 |
| `PAGENT_REPEAT_LIMIT` | `3` | 同一工具调用连续重复几次提醒模型检查（最小 2） |

## 命令行参数

```
--base-url URL      覆盖接口地址
--model NAME        覆盖模型名
--context N         上下文 token 预算
--max-output N      单次最大输出 token
--max-rounds N      单轮工具往返上限（默认 256）
--system TEXT       自定义系统提示词
--workdir DIR       工作目录（沙箱根）
--allow-outside     放开工作目录限制
--project-instructions   加载可信项目的 AGENTS.md / CLAUDE.md
-y, --yes           全部自动批准（跳过所有确认，危险）
--no-tools          禁用工具调用，纯聊天
--stream / --no-stream   强制开/关流式输出
--version           版本号
```

## 交互命令

| 命令 | 作用 |
|---|---|
| `/status` | 查看工作目录、接口与模型、工具开关、上下文占用百分比 |
| `/img <路径> [问题]` | 附上图片再提交；路径写错或越出工作目录当场报错，不会静默少附图 |
| `/clip [问题]` | 取剪贴板里的图片（仅 Windows）落盘后附上再提交 |
| `/reset` | 清空对话历史（同时收回会话内的同类授权） |
| `/tools` | 列出可用工具 |
| `/exit` | 退出（`/quit`、`/q` 同义） |
| `Ctrl+C` ×3 | 连按三次退出；只按一次是取消当前任务 |

任务执行期间也能继续输入：终端底部始终保留输入提示行（执行中显示 `[执行中] >`），
模型输出和工具结果写在上方，不会和输入混在一起。空闲时按回车后输入行会留在滚动历史里；
任务执行中按回车则把输入收起为待插入消息，提示行计数显示 `[执行中·待插入1] > `，
在当前工具调用或回答结束后、下一次模型请求前作为新的 `user` 消息插入会话并打印
`[已插入消息]`，不会把提示行夹在流式输出中间。输入支持退格、方向键移动光标、上下键翻
历史记录、`Ctrl+U` 清空当前行。`Ctrl+C` 会立刻中止当前任务：流式读取、等待响应头、
重试退避和命令执行中都不用等当前步骤结束；中止前已排队但尚未插入的输入会并入历史，
不会在回到提示符后变成新请求、打乱退出计数。斜杠命令请在任务结束后输入。

## 工具

| 工具 | 说明 |
|---|---|
| `shell` | 执行 shell 命令，返回 stdout/stderr/退出码；超时会杀掉整个进程树 |
| `search` | 按正则搜文件内容，返回 `文件:行号: 内容`；定位代码用它，不必整文件读 |
| `read_file` | 读文件：按行号 `start_line`/`end_line` 精读，或按字节 `offset` 分片续读；输出带行号 |
| `edit_file` | 精确替换：`old_string` → `new_string`，要求原文唯一，否则报错不写盘；自动适配 CRLF/LF 行尾 |
| `write_file` | 写文件，支持覆盖/追加，父目录自动创建 |
| `list_dir` | 列目录，目录在前 |

单条工具结果超过 60000 字符时保留头尾、省略中间，避免丢掉末尾的测试失败或异常堆栈；
完整输出会保存到 `~/.pagent/outputs`（可用 `PAGENT_OUTPUT_DIR` 修改），返回结果中给出日志路径。
上下文压缩也复用同一套头尾裁剪，并尽量保留完整日志路径。

### 大文件怎么读

单次读取上限默认 32KB（`PAGENT_READ_CHUNK` 可调）。但真正的成本不是字节数，而是**每次工具调用
都要把完整历史重发一遍**，所以省调用的正确姿势是「先定位，再精读」：

```
→ search   {"pattern": "def handle_request", "glob": "*.py"}
  server.py:128: def handle_request(req):
→ read_file {"path": "server.py", "start_line": 120, "end_line": 160}
```

`search` 一次就能定位，`read_file` 只读那 40 行，两次调用搞定；换成从头分片翻，40KB 文件要 5 次。

确实需要通读整个文件时，按返回的 `offset` 续读即可，尾部提示会说明「还有多少没读」。

**读多少看需求，不是看文件大小**：局部问题读局部就够了，不必为了「读完」而读完；
唯一的硬约束是**不许臆测没读到的内容**——要概括整体、要整篇重写、或问题涉及全文时，
才必须逐段读全。

`read_file` 的输出形如：

```
   44→ CHUNK = 32768            # read_file 单次最多读多少字节
   45→ QUIT_AT = 3              # 连按几次 Ctrl+C 才退出
```

行号只为定位，**不属于文件内容**，喂给 `edit_file` 的 `old_string` 不要带行号。
改已有文件优先用 `edit_file`，只替换需要改的那一小段，比整文件重写省几十倍 token，
也不会误伤文件其它部分。新建文件或整篇重写才用 `write_file`。

## 图片输入

截图丢进剪贴板、或者把图片路径写在问题前面，就能直接问图里是什么。**附件完全由
「这条消息文本里出现的图片路径」决定**，没有额外的状态要维护：

```
C:\Users\zhangjia\AppData\Local\Temp\pagent-clip\clip-9f2c1a7d.png,这是什么图
/img ~/Pictures/截图 1.png 这张图里的报错是什么意思
/clip 这张截图里哪一步错了
```

- **自动识别**：输入行里出现图片路径就把它作为图片附上。路径必须真实存在、且文件头
  魔数确实是图片（不看扩展名），所以正文里顺带提到 `xxx.png`、或贴了个
  `https://…/a.png` 的链接都不会误伤；支持 Windows 反斜杠、盘符、`~`、`./`、
  绝对路径，路径里可以有空格和中文。
- **`/img <路径> [问题]`**：同上，但会先确认文件在不在、在不在工作目录里，
  路径写错或越界当场报错，而不是静默少附图、让模型答非所问。
- **`/clip [问题]`**：把剪贴板里的图片存成 `<临时目录>/pagent-clip/clip-xxxx.png`
  再附上；在资源管理器里「复制」的图片文件也认（复制一份到同一目录）。
- **格式与上限**：PNG / JPEG / GIF / WebP / BMP，单张默认 4MB（`PAGENT_MAX_IMAGE_BYTES`），
  单条消息最多 4 张、图片总量默认 8MB（固定值，不可配）。超限**不自动缩放**，
  只打一行提示，请压缩后重试；服务端回 413（请求体过大）时，提示也会指向「减少张数或压缩图片」。
- **附图回执**：附图时终端先打一行浅色的「已附 N 张图」；模型要是说没收到图，
  先对照这一行，再怀疑服务端。
- **只发一次**：图片只在当轮携带，回答结束后（报错或中断也算）历史里的图会合并成
  一句占位文本，base64 不跟着后续请求重发；上下文占用按每张固定 1600 token 折算，
  不会因为一张图把整个历史裁光。
- **沙箱**：剪贴板目录在工作目录之外，按**只读例外**放行（写入仍然被拦），
  且只开这一个子目录；启动时会清掉该目录里 7 天前的图片（截图常含敏感内容）。
  越出工作目录的其它图片路径会被忽略并提示。
- **非视觉模型**：服务端因为图片报错时（中英文报错都认），友好提示里会说明
  「当前模型可能不支持图片输入」。

## 表格怎么输出

模型直接写 markdown 管道表格就行，**pagent 在打印时会把它渲染成终端里对齐的框线表**。
列宽由代码按显示宽度算（中文、emoji 算 2 列），不是让模型手数——让模型自己画 ASCII 表
迟早会崩：它算不准全角宽度，行一多还会漏掉左右边框，6 行挤成一行。

模型写：

```
| 工具 | 用途 |
|---|---|
| shell | 执行命令 |
| read_file | 按行号读文件片段 |
```

终端显示：

```
┌───────────┬──────────────────┐
│ 工具      │ 用途             │
├───────────┼──────────────────┤
│ shell     │ 执行命令         │
│ read_file │ 按行号读文件片段 │
└───────────┴──────────────────┘
```

细节：

- 对齐标记 `:---` / `:---:` / `---:` 会识别成左 / 中 / 右对齐，数字列用 `---:` 右对齐最好看
- 列数不齐的行自动补空或截断，不会把整张表画崩
- 单元格里的 `\|` 还原成竖线，不会把一行切成多格
- **按终端宽度自动折行**：表格总宽超过终端就从最宽的列开始压，格子里的内容在格内换行
  （全角字符不切开、标点不落行首、尽量在空格处断），边框不会被撑破；有折行时数据行之间会加分隔线。
  宽度取 `shutil.get_terminal_size()`，读不到就按 80 列，也可以用 `COLUMNS=100` 环境变量指定
- **代码块里的表格不渲染**，原样保留——那是内容，不是展示
- 流式输出时表格会先攒齐再一次性打印，所以它「整块出现」，正文其余部分照常逐字流

**提示词里不需要专门交代这件事**：模型默认就写 markdown 表格，实测把相关指令全删掉后
（三组对照 × 三个问题）输出行为不变，反而是之前那条「自己画框线表」的指令把它带歪了。
这类「需要精确计算」的活儿交给代码，别写进提示词。

## 安全策略

**默认全部直接执行，只有真正会丢东西的命令才请求确认。** 判定只看两条：

```
需要确认 = 影响越出「工作目录 + 本任务」  或  结果无法用 git / 重跑撤回
```

### 需要确认的五类

| 类别 | 触发条件 |
|---|---|
| 越出沙箱的写 | `>` / `>>` 写到工作目录外；`mv` 源或目标越界、或目标已存在会被覆盖；删除工作目录之外的路径 |
| 不可逆的删 | 删除**未被 git 跟踪**（含被 `.gitignore` 忽略的）或有未提交改动的文件（`rm`、`Remove-Item`、`find -delete`）；`git clean -f`、`git reset --hard` |
| 改写共享历史 | `git push --force` / `--mirror` / `--delete`、`git filter-branch` / `filter-repo`、`git rebase -i` |
| 执行不可信代码 | 管道把内容喂给裸解释器：`curl ... \| sh`、`curl ... \| python -`、`wget ... \| bash -s` |
| 改动整台机器 | `shutdown`/`reboot`、`dd`/`mkfs`/`format`/`diskpart`、`sudo`/`runas`、`systemctl`/`service`/`sc`/`reg`/`netsh`/`bcdedit` 的**写**操作 |

判定细则：

- **删除看 git**：目标被跟踪且工作区干净 → 能 `git restore` 撤回，不问；
  未被跟踪、或有未提交改动 → 会真丢东西，问。带通配符的目标（`rm -rf *`）先展开再逐个判，
  否则 `*` 本身不是现存文件，会被当成无风险。
- **`cd` 之后的路径按新目录算**：`cd src && rm x.py` 判的是 `src/x.py`，不是 cwd 下的 `x.py`。
- **重定向只判越界**：`>` / `>>`（含 `2>`、`1>>` 等 fd 前缀）写到工作目录外才问；
  引号内的 `>`（如 `git log -S "a > b"`）不算重定向，沙箱内覆盖已有文件也不问。
- **只读子命令放行**：`sc query`、`systemctl status`、`reg query` 这类不改状态，直接跑。
- **git 丢弃类看工作区**：`git restore` / `checkout` / `switch` 只在工作区真有未提交
  改动时才问（`git diff` 为空就直接执行）；`git checkout -b` 不丢东西，不问。

### 不再打断你的事

以前见命令词就拦，现在这些直接执行（只在终端里打印结果供复核）：

| 放行 | 理由 |
|---|---|
| `chmod` `chown` `icacls` `takeown` | 沙箱内改权限，不影响数据 |
| `kill` `taskkill` `Stop-Process` | 关进程不毁数据，杀掉自己起的 dev server 是正常操作 |
| `pip uninstall`、`npm i -g` | 重装即可撤回 |
| `crontab`、`iex` | 单独出现没有破坏性 |
| `write_file` 覆盖沙箱内文件 | 这本来就是任务要干的事；逐次弹框只会让人闭眼按 y |

确认时可选：`y` 允许一次 / `N` 拒绝 / **`a` 本会话内同类命令（按命令名）全部允许**。
同类授权只在当次会话内有效，`/reset` 会一并收回。授权键是**真正触发拦截的那一段命令**
（`cd src && systemctl restart nginx` 记的是 `systemctl`，不是 `cd`），
因此授权一次 `cd` 不会连带放行后面拼的命令。

文件工具的路径被限制在工作目录内（`--allow-outside` 可放开）。
唯一例外是**只读**：`~/.agents/skills` 在用户目录下，不在工作目录里，
所以它被单独列为可读目录（否则系统提示词里告诉模型的技能路径根本读不了）；
往那里**写**仍会被拒。

> 注意：`shell` 本身不受路径沙箱约束，沙箱只管五个文件工具。高危识别是静态规则，
> `python -c "import shutil; shutil.rmtree('.')"` 这类藏在解释器里的调用判断不出来。
> 需要强隔离请用容器或降权运行。
>
> 删除类判定会调 `git`（`ls-files` / `status`）；没装 git 或不在仓库里时，删除一律
> 当作不可撤回处理（宁多问一句）。非交互（管道）模式下高危命令自动**拒绝**，需要
> 自动批准用 `-y`。

## 其它机制

- **系统提示词保持极简**：参考 [FreeHand](https://gitee.com/jizbin_admin/FreeHand) 的运行时描述，
  只说明 Agent 循环、可用工具、安全边界、自动上下文裁剪与结束条件；具体工具用法由 schema 描述，
  任务策略和执行步骤由模型自主决定。`--system` 可整体替换。
- **上下文裁剪**：超出预算时按「整轮丢弃 → 压缩工具结果 → 丢弃最旧工具往返块」三级处理，
  始终保证 `assistant/tool` 消息配对完整。
- **首轮环境上下文**：首次任务自动携带当前目录、操作系统、shell、日期和 Git 根目录。
  项目说明默认不加载；指定 `--project-instructions` 或设置 `PAGENT_PROJECT_INSTRUCTIONS=1` 后，
  才按 Git 根目录到当前目录的顺序读取可信的 `AGENTS.md`（没有时回退到 `CLAUDE.md`，单文件最多 40000 字符）。
- **轮次、重复与异常响应**：单轮最多 256 次工具往返（`--max-rounds` / `PAGENT_MAX_ROUNDS` 可调），达到上限才强制停止。
  连续出现同一调用指纹 3 次时仍执行工具，随后提醒模型判断是正常轮询还是无效重复（`PAGENT_REPEAT_LIMIT` 可调）。
  空响应和 `finish_reason=length` 的截断响应最多额外重试 2 次；被截断的工具调用不会执行。
  非交互模式正常完成返回 `0`，轮数耗尽或异常响应返回 `1`，取消返回 `130`。
- **重试**：指数退避 + ±40% 随机抖动（1、2、4、8、16、32、60 秒封顶），
  优先采纳服务端返回的 `Retry-After`。429 默认给到 8 次机会。
- **编码**：子进程输出按 utf-8 → 系统编码 → gbk 依次尝试解码，中文 Windows 不乱码。
- **上下文占用**：`/status` 的「状态」行显示已用 token / 有效预算与百分比，分母与
  `trim()` 用的 `_budget()` 一致（从上下文扣掉最大输出预留和 tools schema，且有最小预算保护），
  计算时把每次请求固定携带的 tools schema 也算进去，数字和真实裁剪阈值对得上。
  token 数按 **1K=1024** 显示。
  接近上限时 `/status` 里的百分比会上涨，需要重新开始就 `/reset`。
- **每轮状态**：每次回答结束后，用浅色再打一行「上下文 已用 / 预算（百分比）」，
  跟回答内容在颜色上区分开；输出被管道接走时不会插入颜色码。
- **emoji / 代理项**：服务端把 emoji 写成 `\ud83d\ude00` 这种转义时，JSON 解析出来是
  **两个孤立代理项**而不是一个字符，直接回传会抛
  `UnicodeEncodeError: surrogates not allowed`。收发两侧都会合并代理对、丢弃孤立项，
  请求体编码再加一层 `errors="replace"` 兜底，这条路不会再崩。
- **模板标记清洗**：服务端有时把 ChatML 控制串（`<|im_start|>` 这类）或模型自己吐的
  `</think>` 当成正文一部分流过来，终端不是模板渲染器，原样打印等于把输出搞坏了。
  所有接模型的文本（流式逐字、非流式正文、回传给服务端的 assistant 内容）都过一遍
  清洗，标记被分片切开时也不漏；位于开头的标记连它后面补的空行一起吃掉，
  普通 HTML（`<div>`）和 `a < b` 这类比较不会误删；只清已知控制标记白名单，
  正文里讲模板用的 `<|place_holder|>` 这类占位符会原样保留。

## 长期记忆与技能

启动时自动把下面两类东西拼进系统提示词，不需要命令行参数：

**长期记忆**：只读 `~/.agents/AGENTS.md`（用户自己放在用户目录、跨项目共享，可信）。
单个文件超过 16000 字符截断；读不到或不是 UTF-8 的静默跳过。

**项目目录里的 `AGENTS.md` 不算长期记忆**，默认不加载：它由 `--project-instructions`
单独授权后按 Git 根目录到当前目录的顺序读取（见「其它机制」）。否则就会出现
「未加载」提示和实际把项目说明拼进 system 的自相矛盾。

**技能（skills）**：扫 `~/.agents/skills/*/SKILL.md`，只把 frontmatter 里的
`name` / `description` 和文件路径写成一份索引（几行），**正文不预加**——
真用到时由模型自己 `read_file` 读全文。一个 skills 目录动辄几万行，
全量预加会直接把上下文吃掉。

启动横幅里会用浅色打印加载结果，没读到东西就整行不出现：

```
已加载：技能 1 个（来自用户目录 .agents/skills）；记忆 C:\Users\...\.agents\AGENTS.md
```

`--system` 只替换基础提示词，记忆与技能索引仍会追加。想临时不读，
把对应文件或目录改名即可。

## 已知限制

- 只支持 `/chat/completions`，不兼容 `/responses` 接口
- 使用 `max_tokens` 字段，o1 / gpt-5 系等要求 `max_completion_tokens` 的模型需要自行调整
- 推理模型的 `reasoning_content` 不参与多轮回传
- 剪贴板取图（`/clip`）只支持 Windows，其它系统请用 `/img <路径>`

## 测试

测试只用标准库 `unittest`，不引入第三方依赖：

```bash
python -m unittest discover -s tests -v
```

- `tests/test_pagent.py`：纯函数、安全判定、工具、上下文裁剪与 HTTP 重试的单元测试。
- `tests/test_e2e.py`：启动本地伪 OpenAI 服务，用子进程跑完整 CLI（非流式/流式、
  工具调用、高危命令拒绝、重试与错误码、空输入退出码）。
- 真实接口冒烟测试默认跳过；配好环境变量后运行：

```bash
PAGENT_E2E_LIVE=1 \
PAGENT_E2E_BASE_URL=http://127.0.0.1:8000/v1 \
PAGENT_E2E_API_KEY=sk-xxxx \
PAGENT_E2E_MODEL=your-model \
python -m unittest tests.test_e2e.LiveApiTest -v
```

（PowerShell 下用 `$env:PAGENT_E2E_LIVE="1"` 等逐项设置；不要把真实密钥写进测试文件。）

## License

[MIT](LICENSE) © 2026 style7en

可自由使用、修改、分发、商用，保留版权声明即可。完整条款见 [LICENSE](LICENSE)。
