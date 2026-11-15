# nvim 搜索体验优化（Telescope + grug-far）

- 日期：2026-11-15
- 范围：`nvim/` dotfiles
- 状态：已实现，本地 headless 验证通过
- 目标：解决四个问题
  1. 搜索 UI 显示在屏幕上方，视觉不理想；
  2. 选中搜索结果后，跳转到的 buffer/window 不固定；
  3. Telescope search mode（Default/Project/All）不持久化，且默认值是 Project，每次重启都要重新选择；
  4. grug-far 的搜索/替换参数不持久化，重启后要重新填写。

## 1. 根因

### 1.1 搜索 UI 显示在上方

Telescope 侧有两层原因：

1. 全局配置显式写成了顶部布局：
   - `nvim/lua/plugins/plugins.lua`（修改前 265-271 行）
     ```lua
     sorting_strategy = "ascending", -- display results top->bottom
     layout_config = {
       horizontal = { prompt_position = "top" },
       vertical = { prompt_position = "top" },
     }
     ```
2. 各搜索入口又单独传了 `sorting_strategy = "ascending"`，覆盖全局配置：
   - `nvim/lua/features/search/toggle.lua`（修改前 169、191、213、229 行）
   - 对应入口：`find_files`、`grep_current_word`、`grep_visual_selection`、`live_grep`

因此即使只改全局配置，`<leader>ff`、`<leader>fw`、`<leader>fg` 等主要入口仍然会是“顶部 prompt + 结果向下排”。

另外：

- `<leader>fb` 使用 `theme=ivy`（修改前 `nvim/lua/config/keymaps.lua:82`）。ivy 主题默认 `sorting_strategy = "ascending"`、`prompt_position = "top"`（`telescope.nvim/lua/telescope/themes.lua:104-123`、`config.lua:99-103`），需要在调用时覆盖。
- grug-far 面板固定 `topleft split`（修改前 `nvim/lua/features/search/toggle.lua:287`），并把它撑到屏幕高度的 2/3，长期占据顶部。

### 1.2 跳转到的 buffer/window 不固定

#### Telescope

Telescope 的默认打开逻辑是：

- `nvim/lua/plugins/plugins.lua` 配置的 `get_selection_window` 未设置时，默认返回 `0`（`telescope.nvim/lua/telescope/config.lua:841-844`）。
- `action_set.edit` 先执行：
  ```lua
  pcall(api.nvim_set_current_win, picker.original_win_id)
  local win_id = picker.get_selection_window(picker, entry)
  ```
  （`telescope.nvim/lua/telescope/actions/set.lua:167-170`）

`picker.original_win_id` 是打开 picker 时当前聚焦的窗口。实际使用中它可能是：

- NvimTree 侧栏；
- toggleterm 浮窗；
- grug-far 面板；
- `Telescope resume` 恢复出来的、已经失效的旧窗口。

于是同一个搜索结果，可能落进侧栏、浮窗，或者落进“当前碰巧聚焦”的窗口。这就是“跳转到的 buffer 不固定”的主要来源。

#### grug-far

grug-far 原来的配置是：

- `nvim/lua/plugins/plugins.lua`（修改前 431 行）
  ```lua
  openTargetWindow = {
    preferredLocation = "below",
  }
  ```

`below` 分支要求候选窗口和 grug-far 窗口的左上角列号 `col` 完全相同：

- `grug-far.nvim/lua/grug-far/utils.lua:529-543`

有 NvimTree 左侧栏时，下方代码窗口的 `col` 会被右移，匹配失败，然后 grug-far 走“新建窗口”分支：

- `grug-far.nvim/lua/grug-far/utils.lua:556-568`

结果是：每跳一次就可能新建一个 split，位置和 buffer 都不稳定。

另外两个因素：

- `useScratchBuffer` 默认 `true`。每次预览结果都会创建 `nofile` scratch buffer，离开时 wipe；同一文件再次跳转又是新的 scratch buffer，看起来“buffer 一直在变”（`grug-far.nvim/lua/grug-far/actions/openLocation.lua`）。
- `preferredLocation = "prev"` 虽然能回到打开 grug-far 前的窗口，但 `getOpenTargetWin` 的 `prev` 分支直接返回 `context.prevWin`，不检查它是否仍是可编辑窗口（`grug-far.nvim/lua/grug-far/utils.lua:449-455`）。如果从 NvimTree 打开，`prevWin` 就是 NvimTree，跳转会把树窗口替换掉。

### 1.3 Search mode 不持久化

- `nvim/lua/features/search/toggle.lua`（修改前第 3 行）直接写死：
  ```lua
  M.current_search_mode = "Project"
  ```
- `M.set_search_mode()` 只修改内存中的变量，没有写盘；Neovim 重启后又回到 `Project`。
- 默认值也是 `Project`，而用户希望默认使用 `Default`。

### 1.4 grug-far 参数不持久化

- `nvim/lua/features/search/toggle.lua` 使用一个名为 `persistent` 的 grug-far 实例，但它只在**当前 Neovim 进程**内复用：
  - 隐藏面板时用 `hide` 保留 buffer 和输入；
  - 进程退出后 buffer 消失，下次启动重新创建，所有输入清空。
- grug-far 自带的 history 只记录“已经完成的搜索”，不会恢复当前面板里的 replacement / Files Filter / flags / paths。
- 新实例创建时只使用调用方传入的 `prefills`，没有从磁盘加载上一次的输入。

## 2. 方案

### 2.1 新增稳定目标窗口模块

新增 `nvim/lua/features/search/target.lua`，提供：

- `M.is_editor_win(win)`
  - 排除浮窗（`nvim_win_get_config().relative ~= ""`）；
  - 排除 `buftype ~= ""` 的 buffer；
  - 排除 NvimTree、Telescope、grug-far、Outline、toggleterm、CodeCompanion、Avante 等特殊 filetype；
  - 排除 `codecompanion://`、`avante://` 这类 URI buffer。
- `M.remember(win)` / `M.get_editor_win()`
  - 通过 `WinEnter`、`BufEnter` 跟踪最后一个真实编辑窗口；
  - 如果记录失效，则回退到当前 tab 面积最大的可编辑窗口。
- `M.ensure_editor_win()`
  - 当前 tab 没有可编辑窗口时，新建 `botright split` + `enew`，保证搜索跳转永远有落点。
- `M.get_selection_window(picker, entry)`
  - 如果目标文件/ buffer 已经在某个编辑窗口可见，优先跳到那个窗口，避免同一文件开两份；
  - 否则使用 `picker.original_win_id`（仅当它是真实编辑窗口）；
  - 否则使用 `M.get_editor_win()` / `M.ensure_editor_win()`。
- `M.install_grug_far_override()`
  - 包装 `grug-far.utils.getOpenTargetWin`；
  - 优先返回 `context.prevWin`（仅当它是可编辑窗口）；
  - 否则返回最后一个真实编辑窗口；
  - 最后才回退到 grug-far 原始逻辑。
- `M.setup()`
  - 注册窗口跟踪 autocmd，在 `init.lua` 启动阶段调用一次。

### 2.2 Telescope 调整

`nvim/lua/plugins/plugins.lua` 当前配置（266-281 行）：

```lua
sorting_strategy = "descending", -- 最佳匹配靠近底部 prompt
layout_config = {
  horizontal = { prompt_position = "bottom" },
  vertical = { prompt_position = "bottom" },
},
get_selection_window = function(picker, entry)
  return require("features.search.target").get_selection_window(picker, entry)
end,
```

同时：

- 删除 `nvim/lua/features/search/toggle.lua` 中 4 处显式 `sorting_strategy = "ascending"`；
- `<leader>fb` 的 ivy 主题改为 `sorting_strategy = "descending"` + `prompt_position = "bottom"`（`nvim/lua/config/keymaps.lua:82-87`）；
- `nvim/lua/config/options.lua:113` 增加：
  ```lua
  switchbuf = "useopen,uselast",
  ```
  让 quickfix/LSP 等跳转优先复用已经打开该文件的窗口。

### 2.3 grug-far 调整

`nvim/lua/features/search/toggle.lua` 当前配置（330-334 行）：

```lua
local GRUG_FAR_WINDOW_COMMAND = "botright split"
local GRUG_FAR_HEIGHT_RATIO = 0.45
```

`nvim/lua/plugins/plugins.lua` 当前配置（447-448 行）：

```lua
openTargetWindow = {
  preferredLocation = "prev",
  useScratchBuffer = false,
},
```

并在首次创建 grug-far 实例前调用 `target.ensure_editor_focus()`（`toggle.lua:366`），保证 `context.prevWin` 是真实编辑器，而不是 NvimTree 或浮窗。

### 2.4 Search mode 持久化

`nvim/lua/features/search/toggle.lua` 当前实现（3-41 行）：

```lua
local DEFAULT_SEARCH_MODE = "Default"
local valid_search_modes = { Default = true, Project = true, All = true }

local function search_mode_state_path()
  local ok, state_dir = pcall(vim.fn.stdpath, "state")
  if not ok or state_dir == "" then
    state_dir = vim.fn.stdpath("data")
  end
  return state_dir .. "/telescope_search_mode"
end

M.current_search_mode = read_persisted_search_mode() or DEFAULT_SEARCH_MODE
```

行为：

- 启动时从 `stdpath("state")/telescope_search_mode` 读取模式；
- 文件不存在、读取失败或内容非法时回退到 `Default`；
- `M.set_search_mode(mode)` 校验 `Default`/`Project`/`All`，写盘并更新内存；
- `<leader>fm` 菜单在当前模式后追加 `[current]`，方便确认；
- 读写失败不会影响当前会话，只是不持久化。

### 2.5 grug-far 参数持久化

新增 `nvim/lua/features/search/grug_far_persist.lua`：

- 状态文件：`stdpath("state")/grug_far_inputs.json`
- 持久化字段：`search`、`replacement`、`filesFilter`、`flags`、`paths`、`rules`
- 首次创建持久实例时，先读取状态文件并合并进 `prefills`：
  - 调用方显式传入的 `prefills` 优先，例如 `<leader>fw` 的当前词、visual selection 的文本；
  - 其他字段（replacement / Files Filter / flags / paths）从上次会话恢复。
- 保存时机：
  - `BufLeave` / `BufHidden`：正常离开或隐藏面板时保存；
  - 全局 `BufUnload`：在 grug-far 自己的 buffer-local cleanup 之前执行，保证 `:qa!` 时仍能读到输入 extmark；
  - `VimLeavePre`：兜底保存。
- 输入 extmark 尚未渲染时跳过写盘，避免“刚打开 grug-far 就退出”把已有状态覆盖成全空。
- 读写失败、JSON 损坏、字段类型不对时静默回退到空状态，不影响搜索。

`nvim/lua/features/search/toggle.lua` 的接入点：

- `GRUG_FAR_INSTANCE` 改为复用 `grug_far_persist.instance_name`，避免实例名重复维护；
- 新实例创建前调用 `prefills = persist.merge_prefills(prefills)`；
- `open_grug_far` 中调用 `persist.setup()`，保证直接使用模块时也有保存钩子。

`nvim/init.lua` 在 `lazy.setup` 之前调用 `grug_far_persist.setup()`，这样全局 `BufUnload` 钩子会先于 grug-far 的 buffer-local cleanup 注册。

## 3. 改动文件

| 文件 | 改动 |
| --- | --- |
| `nvim/lua/features/search/target.lua` | 新增稳定目标窗口模块 |
| `nvim/lua/features/search/grug_far_persist.lua` | 新增 grug-far 输入持久化模块 |
| `nvim/init.lua` | 启动时调用 `features.search.target.setup()` 和 `features.search.grug_far_persist.setup()` |
| `nvim/lua/plugins/plugins.lua` | Telescope 改为底部 prompt/descending；注册 `get_selection_window`；grug-far 改为 `prev` + 关闭 scratch buffer；安装 grug-far target override 和输入持久化钩子 |
| `nvim/lua/features/search/toggle.lua` | 删除 4 处显式 ascending；grug-far 面板改为底部 45% 高度；创建实例前聚焦真实编辑器；search mode 持久化并默认 `Default`；首次创建 grug-far 时合并持久化参数 |
| `nvim/lua/config/keymaps.lua` | `<leader>fb` 的 ivy 主题改为底部 prompt/descending |
| `nvim/lua/config/options.lua` | 增加 `switchbuf = "useopen,uselast"` |
| `nvim/lua/config/autocmds.lua` | 更新 grug-far `<localleader>Q` 注释，说明持久化状态需清理 `grug_far_inputs.json` 才会完全重置 |

## 4. 验证

### 4.1 配置加载

```bash
cd /data00/home/zhangxingrui/.config/dotfiles/nvim
nvim --headless -u init.lua "+lua print('CONFIG_OK')" +qa
```

结果：`CONFIG_OK`。输出中的 `Parser dir ... should be read/write` 是当前沙箱只读文件系统导致的既有告警，与本次改动无关。

### 4.2 Telescope 布局与跳转

用 headless 模拟“NvimTree 侧栏聚焦时打开 Telescope，选中 `b.txt`”：

- prompt 行号 18，results 行号 3，`prompt_below = true`；
- `sorting_strategy = descending`；
- `picker.original_win_id = 1001`（NvimTree 窗口），编辑窗口 `1000`；
- 选中 `b.txt` 后：
  - 当前窗口 `1000`（编辑窗口，不是 NvimTree）；
  - 当前 buffer 名 `/tmp/telescope_test/b.txt`；
  - `buftype = ""`。

说明结果不再落进侧栏。

### 4.3 grug-far 面板与重复跳转

在 24 行高的 headless 环境中：

- grug-far 窗口位置 `12,0`，高度 `10`，即底部约 45%；
- 搜索结果正常出现；
- 第一次 `goto_location`：目标窗口 = 编辑窗口 `1000`，buffer `bar.txt`，`buftype = ""`；
- 第二次 `goto_location`：目标窗口仍是 `1000`，buffer 变为 `foo.txt`，`buftype = ""`。

说明目标窗口固定，且不再使用 scratch buffer。

### 4.4 从 NvimTree 打开 grug-far

模拟 NvimTree 聚焦时首次打开 grug-far：

- `context.prevWin = 1000`（真实编辑窗口），不是 NvimTree 窗口 `1001`；
- `goto_location` 后当前窗口为 `1000`，buffer 为真实文件。

### 4.5 ivy buffers picker

- prompt 行号 20，results 行号 2，`prompt_below = true`；
- `sorting_strategy = descending`；
- `layout_strategy = bottom_pane`。

### 4.6 target 模块单元验证

- `original_win_id = NvimTree` → 返回编辑窗口；
- `original_win_id = 浮窗` → 返回编辑窗口；
- 目标文件已在另一个编辑窗口打开 → 返回那个窗口；
- 当前 tab 只有 NvimTree + 浮窗 → 自动创建新的编辑窗口；
- grug-far `prevWin = NvimTree` → 回退到最后一个编辑窗口；
- grug-far `prevWin = 编辑窗口` → 保持该窗口。

### 4.7 Search mode 持久化

使用独立的 `XDG_STATE_HOME=/tmp/nvim-search-state-test` 验证：

- 首次启动：`initial mode: Default`；
- `set_search_mode("Project")` 后：状态文件内容为 `{ "Project" }`；
- 第二次启动：`loaded mode: Project`；
- 传入非法模式：模式保持不变；
- 菜单输出：
  ```text
  Default(使用全局+Git的忽略规则)  [current]
  Project(项目目录下的ripignore)
  All(不忽略)
  Set Search Root
  Edit .ripignore
  ```

同时验证三种模式生成的 ripgrep 命令：

```text
Default: rg --files --hidden --glob !**/.git/**
Project: rg --files --hidden --no-ignore --no-config --ignore-file=.../.ripignore --glob !**/.git/**
All:     rg --files --hidden --no-ignore --no-config --glob !**/.git/**
```

### 4.8 grug-far 参数持久化

使用独立的 `XDG_STATE_HOME=/tmp/nvim-grug-persist` 验证：

- 写入：
  ```text
  search=alpha
  replacement=ALPHA
  filesFilter=!**/build/**
  flags=--fixed-strings
  paths=/tmp/grug_test
  ```
  状态文件内容：
  ```json
  {"replacement":"ALPHA","paths":"/tmp/grug_test","search":"alpha","filesFilter":"!**/build/**","flags":"--fixed-strings"}
  ```
- 第二次启动：`get_prefills()` 返回上述 5 个字段；打开 grug-far 后输入框恢复为这些值。
- 显式覆盖：`open_grug_far({ prefills = { search = "beta" } })` 后，`search=beta`，其余 4 个字段仍从持久化状态恢复。
- 保存时机：
  - `inst:hide()` 后状态文件存在且内容正确；
  - 切换到其他窗口后状态文件存在且内容正确；
  - 在 grug-far 面板中直接 `:qa!`，全局 `BufUnload` 钩子写入状态文件；
  - 打开 grug-far 后立刻 `:qa!`（输入 extmark 尚未渲染）不会覆盖已有状态文件。
- 容错：损坏 JSON、JSON 数组、非字符串字段都回退为空状态，不报错。

## 5. 回滚

按文件回滚即可：

```bash
cd /data00/home/zhangxingrui/.config/dotfiles
git checkout -- nvim/init.lua nvim/lua/config/keymaps.lua nvim/lua/config/options.lua \
  nvim/lua/plugins/plugins.lua nvim/lua/features/search/toggle.lua
rm nvim/lua/features/search/target.lua nvim/lua/features/search/grug_far_persist.lua
```

如果只想回滚某个行为：

- Telescope 回到顶部布局：把 `sorting_strategy` 改回 `"ascending"`，`prompt_position` 改回 `"top"`；
- grug-far 回到顶部面板：把 `GRUG_FAR_WINDOW_COMMAND` 改回 `"topleft split"`；
- grug-far 回到 scratch buffer：把 `useScratchBuffer` 改回 `true`；
- 清除持久化的 search mode：
  ```bash
  rm -f "$(nvim --headless '+lua io.write(vim.fn.stdpath("state"))' +qa 2>/dev/null)/telescope_search_mode"
  ```
  或在 `<leader>fm` 菜单里重新选择 `Default`。
- 清除持久化的 grug-far 参数：
  ```bash
  rm -f "$(nvim --headless '+lua io.write(vim.fn.stdpath("state"))' +qa 2>/dev/null)/grug_far_inputs.json"
  ```
  清空后下一次创建 grug-far 会重新使用默认 Files Filter。

## 6. 可选调整

- **grug-far 放右侧**：把 `GRUG_FAR_WINDOW_COMMAND` 改成 `"botright vsplit"`，并把 `resize_grug_far_window` 改成设置宽度。
- **grug-far 保留 scratch buffer**：如果更在意避免 LSP 频繁启动，可把 `useScratchBuffer` 改回 `true`；但建议同时把 `<CR>` 的行为改成 `goto_location`（聚焦并转换成真实 buffer），否则仍会看到 scratch buffer 变化。
- **Telescope 尺寸**：当前使用默认 `width = 0.8`、`height = 0.9`；如需更宽，可在 `layout_config.horizontal/vertical` 中增加 `width`/`height`。
- **统一搜索栈**：如果后续想进一步统一 Telescope/grug-far 的行为，可以考虑迁移到 fzf-lua 或 snacks.picker，但这属于插件替换，不在本次修复范围内。
- **按项目记忆 search mode**：当前状态文件是全局的。如果希望每个项目目录使用不同模式，可以把 `telescope_search_mode` 换成以 `vim.fn.getcwd()` 哈希为 key 的 JSON 文件；本次先保持全局，避免状态文件复杂化。
- **grug-far 的 `paths` 是否持久化**：当前会持久化。如果经常用 visual selection 生成临时的 `paths` 范围，且不希望下次启动继续限制在旧范围，可以把 `grug_far_persist.lua` 的 `persisted_inputs` 里的 `paths` 去掉。
- **默认 Files Filter 变更**：`filesFilter` 也会持久化。如果修改了 `toggle.lua` 里的 `default_grug_far_files_filter`，已有用户需要清一次 `grug_far_inputs.json` 才会使用新默认值。
