-- Stable target-window selection for search pickers.
--
-- Why this module exists
-- ----------------------
-- Telescope and grug-far both have "open the selected result" actions, but the
-- window they choose depends on plugin internals:
--
--   * Telescope opens the result in `picker.original_win_id`, i.e. whatever
--     window was focused when the picker started. If that was NvimTree, a
--     terminal float, the grug-far panel, or a stale resumed picker, the file
--     lands in a different window every time.
--   * grug-far's `openTargetWindow.preferredLocation = "below"` only reuses a
--     window whose top-left column matches the grug-far window. With a left
--     sidebar (NvimTree), the code window below is shifted to the right, so the
--     lookup misses and grug-far creates a brand-new split on every jump.
--
-- This module keeps a single "last real editor window" and exposes helpers for
-- both plugins, so search results always land in the same predictable place.
local M = {}

local last_editor_win = nil

-- Filetypes that live in normal (non-floating) windows but are not code
-- windows. `buftype` filtering already covers most of them; the filetype list
-- is a second line of defence for plugins that use `buftype = ""`.
local excluded_filetypes = {
  Avante = true,
  CodeCompanion = true,
  NvimTree = true,
  Outline = true,
  TelescopePreview = true,
  TelescopePrompt = true,
  TelescopeResults = true,
  Trouble = true,
  ["dap-repl"] = true,
  ["codecompanion"] = true,
  ["grug-far"] = true,
  ["lazy"] = true,
  ["mason"] = true,
  ["neo-tree"] = true,
  ["toggleterm"] = true,
}

local function is_float(win)
  return vim.api.nvim_win_get_config(win).relative ~= ""
end

---Return true when `win` is a regular, editable code window.
---@param win integer?
---@return boolean
function M.is_editor_win(win)
  if not win or win == 0 or not vim.api.nvim_win_is_valid(win) then
    return false
  end

  if is_float(win) then
    return false
  end

  local buf = vim.api.nvim_win_get_buf(win)
  local bo = vim.bo[buf]

  if bo.buftype ~= "" then
    return false
  end

  if excluded_filetypes[bo.filetype] then
    return false
  end

  -- Plugin buffers such as `codecompanion://...` and `avante://...` are not
  -- real files even when they use an empty buftype.
  local name = vim.api.nvim_buf_get_name(buf)
  if name:match("^%a[%w+.-]*://") then
    return false
  end

  return true
end

---Remember `win` if it is a regular editor window.
---@param win integer?
function M.remember(win)
  if M.is_editor_win(win) then
    last_editor_win = win
  end
end

---Return the last regular editor window in the current tab.
---
---Preference order:
---  1. the window remembered by the WinEnter/BufEnter tracker;
---  2. the largest editable window in the current tab (handles session restore
---     and the case where the tracker has not seen an editor yet).
---@return integer?
function M.get_editor_win()
  local current_tab = vim.api.nvim_get_current_tabpage()

  if
    last_editor_win
    and vim.api.nvim_win_is_valid(last_editor_win)
    and vim.api.nvim_win_get_tabpage(last_editor_win) == current_tab
    and M.is_editor_win(last_editor_win)
  then
    return last_editor_win
  end

  local best_win, best_area = nil, -1
  for _, win in ipairs(vim.api.nvim_tabpage_list_wins(current_tab)) do
    if M.is_editor_win(win) then
      local area = vim.api.nvim_win_get_width(win) * vim.api.nvim_win_get_height(win)
      if area > best_area then
        best_win, best_area = win, area
      end
    end
  end

  last_editor_win = best_win
  return best_win
end

---Return an editor window, creating one if the tab has none.
---@return integer?
function M.ensure_editor_win()
  local win = M.get_editor_win()
  if win then
    return win
  end

  -- A floating window cannot be split directly. Move to a normal window first
  -- when possible; otherwise fall back to a fresh tab.
  if is_float(vim.api.nvim_get_current_win()) then
    for _, candidate in ipairs(vim.api.nvim_tabpage_list_wins(0)) do
      if not is_float(candidate) then
        vim.api.nvim_set_current_win(candidate)
        break
      end
    end
  end

  local ok = pcall(vim.cmd, "botright split")
  if not ok then
    ok = pcall(vim.cmd, "tabnew")
  end
  if ok then
    pcall(vim.cmd, "enew")
  end

  win = vim.api.nvim_get_current_win()
  if M.is_editor_win(win) then
    last_editor_win = win
    return win
  end

  return nil
end

---Focus the last editor window when the current window is a sidebar/float.
---Used before grug-far creates its panel so `context.prevWin` is a real editor.
---@return integer?
function M.ensure_editor_focus()
  local win = M.get_editor_win()
  if win and vim.api.nvim_get_current_win() ~= win then
    vim.api.nvim_set_current_win(win)
  end
  return win
end

---Telescope `get_selection_window` implementation.
---
---If the selected file/buffer is already visible in an editor window, jump to
---that window instead of duplicating it in the picker's original window.
---Otherwise fall back to the original window (when it is a real editor) or the
---last remembered editor window.
---@param picker table?
---@param entry table?
---@return integer
function M.get_selection_window(picker, entry)
  local bufnr = entry and entry.bufnr
  if not bufnr and entry then
    local filename = entry.path or entry.filename
    if type(filename) == "string" and filename ~= "" then
      local ok, found = pcall(vim.fn.bufnr, filename)
      if ok then
        bufnr = found
      end
    end
  end

  if bufnr and bufnr ~= -1 then
    local current_tab = vim.api.nvim_get_current_tabpage()
    local wins = vim.fn.win_findbuf(bufnr)

    -- Prefer the picker's original window when it already shows the target;
    -- otherwise the file could jump to another split that happens to contain it.
    if
      picker
      and vim.tbl_contains(wins, picker.original_win_id)
      and M.is_editor_win(picker.original_win_id)
      and vim.api.nvim_win_get_tabpage(picker.original_win_id) == current_tab
    then
      return picker.original_win_id
    end

    for _, win in ipairs(wins) do
      if
        vim.api.nvim_win_is_valid(win)
        and vim.api.nvim_win_get_tabpage(win) == current_tab
        and M.is_editor_win(win)
      then
        return win
      end
    end
  end

  if picker and M.is_editor_win(picker.original_win_id) then
    return picker.original_win_id
  end

  return M.ensure_editor_win() or 0
end

---Make grug-far resolve every result jump through this module.
---
---grug-far calls `require("grug-far.utils").getOpenTargetWin(context, buf)`.
---Its built-in `"prev"` strategy returns `context.prevWin` without checking
---whether that window is still a real editor; with `"below"` it fails to match
---code windows that are shifted by a left sidebar. The wrapper below keeps the
---original `prevWin` when it is editable and otherwise falls back to the last
---remembered editor window.
---@return boolean
function M.install_grug_far_override()
  local ok, utils = pcall(require, "grug-far.utils")
  if not ok or type(utils.getOpenTargetWin) ~= "function" then
    return false
  end

  if utils.__search_target_override then
    return true
  end

  local original = utils.getOpenTargetWin
  utils.getOpenTargetWin = function(context, buf)
    local current_tab = vim.api.nvim_get_current_tabpage()
    local prev = context and context.prevWin
    if prev and M.is_editor_win(prev) and vim.api.nvim_win_get_tabpage(prev) == current_tab then
      return prev, false
    end

    local win = M.get_editor_win()
    if win then
      return win, false
    end

    return original(context, buf)
  end
  utils.__search_target_override = true

  return true
end

---Install window tracking. Call once during startup.
function M.setup()
  local group = vim.api.nvim_create_augroup("SearchTargetWindow", { clear = true })

  vim.api.nvim_create_autocmd({ "WinEnter", "BufEnter" }, {
    group = group,
    callback = function()
      M.remember(vim.api.nvim_get_current_win())
    end,
  })

  vim.api.nvim_create_autocmd("WinClosed", {
    group = group,
    callback = function(args)
      local win = tonumber(args.match)
      if win and win == last_editor_win then
        last_editor_win = nil
      end
    end,
  })

  M.remember(vim.api.nvim_get_current_win())
end

return M
