-- Persist the current grug-far search parameters across Neovim restarts.
--
-- grug-far's built-in history only stores completed searches, and its
-- "persistent" instance only keeps inputs in memory for the current session.
-- This module writes the live input values (search / replacement / Files
-- Filter / flags / paths) to a JSON file under stdpath("state") and feeds them
-- back as `prefills` when the persistent instance is created next time.
--
-- Explicit prefills passed by the caller (for example `<leader>fw` with the
-- current word) still win over the persisted values.
local M = {}

-- Keep in sync with the instance name used by features/search/toggle.lua.
M.instance_name = "persistent"

-- grug-far engines use different input names (ripgrep uses `search`,
-- astgrep-rules uses `rules`), so accept the union here and let grug-far pick
-- the fields that apply to the active engine.
local persisted_inputs = {
  filesFilter = true,
  flags = true,
  paths = true,
  replacement = true,
  rules = true,
  search = true,
}

function M.state_path()
  local ok, state_dir = pcall(vim.fn.stdpath, "state")
  if not ok or state_dir == "" then
    state_dir = vim.fn.stdpath("data")
  end
  return state_dir .. "/grug_far_inputs.json"
end

local function state_path()
  return M.state_path()
end

---@return table<string, string>
function M.get_prefills()
  local path = state_path()
  local ok, lines = pcall(vim.fn.readfile, path)
  if not ok or type(lines) ~= "table" or #lines == 0 then
    return {}
  end

  local decoded_ok, decoded = pcall(vim.json.decode, table.concat(lines, "\n"))
  if not decoded_ok or type(decoded) ~= "table" then
    return {}
  end

  local values = {}
  for name in pairs(persisted_inputs) do
    local value = decoded[name]
    if type(value) == "string" then
      values[name] = value
    end
  end

  return values
end

---Merge persisted values with caller-provided prefills.
---Caller values win, so `<leader>fw` (current word) and visual-selection
---searches do not get overridden by stale persisted text.
---@param prefills table<string, string>?
---@return table<string, string>
function M.merge_prefills(prefills)
  local merged = vim.deepcopy(M.get_prefills())
  for name, value in pairs(prefills or {}) do
    merged[name] = value
  end
  return merged
end

---Read the live input values from a grug-far buffer and persist them.
---@param context table grug.far Context
---@param buf integer
---@return boolean
function M.save(context, buf)
  if not context or not context.engine or not context.engine.inputs then
    return false
  end
  if not buf or not vim.api.nvim_buf_is_valid(buf) then
    return false
  end

  -- Input extmarks are created during the first render. Without them,
  -- getValues() returns empty strings and would overwrite a good state file
  -- with blanks (for example when quitting immediately after opening).
  local rendered = false
  for _, input in ipairs(context.engine.inputs or {}) do
    if context.extmarkIds and context.extmarkIds[input.name] then
      rendered = true
      break
    end
  end
  if not rendered then
    return false
  end

  local ok, values = pcall(function()
    return require("grug-far.inputs").getValues(context, buf)
  end)
  if not ok or type(values) ~= "table" then
    return false
  end

  -- Start from the existing state so fields belonging to another grug-far
  -- engine (for example astgrep `rules`) are not dropped when swapping engines.
  local data = M.get_prefills()
  for _, input in ipairs(context.engine.inputs or {}) do
    local name = input.name
    if persisted_inputs[name] then
      local value = values[name]
      data[name] = type(value) == "string" and value or ""
    end
  end

  -- Do not overwrite a good state file with an empty table when the engine
  -- inputs are not available yet (for example during early shutdown).
  if next(data) == nil then
    return false
  end

  local encoded_ok, encoded = pcall(vim.json.encode, data)
  if not encoded_ok then
    return false
  end

  local path = state_path()
  pcall(vim.fn.mkdir, vim.fn.fnamemodify(path, ":h"), "p")
  pcall(vim.fn.writefile, { encoded }, path)
  return true
end

---Persist the named instance, if it exists.
---@param instance_name string?
---@return boolean
function M.save_instance(instance_name)
  local ok, instances = pcall(require, "grug-far.instances")
  if not ok then
    return false
  end

  local inst = instances.get_instance(instance_name or M.instance_name)
  if not inst or not inst._buf or not inst._context then
    return false
  end

  return M.save(inst._context, inst._buf)
end

---Install save hooks. Call once from the grug-far plugin config.
---@param opts table|nil { instance_name = string }
function M.setup(opts)
  opts = opts or {}
  M.instance_name = opts.instance_name or M.instance_name

  if M._setup_done then
    return
  end
  M._setup_done = true

  local group = vim.api.nvim_create_augroup("GrugFarInputPersist", { clear = true })

  vim.api.nvim_create_autocmd("FileType", {
    group = group,
    pattern = "grug-far",
    callback = function(args)
      local buf = args.buf

      local function attach()
        if not vim.api.nvim_buf_is_valid(buf) then
          return false
        end

        local ok, instances = pcall(require, "grug-far.instances")
        if not ok then
          return false
        end

        local inst, instance_name = instances.get_instance_by_buf(buf)
        if not inst or instance_name ~= M.instance_name then
          return false
        end

        local function save()
          M.save(inst._context, buf)
        end

        vim.api.nvim_create_autocmd({ "BufLeave", "BufHidden" }, {
          group = group,
          buffer = buf,
          callback = save,
        })
        return true
      end

      -- The instance is normally registered before FileType fires. If a
      -- grug-far version registers it later, retry once on the next tick.
      if not attach() then
        vim.schedule(attach)
      end
    end,
  })

  -- BufUnload fires while the buffer text (and grug-far's input extmarks) are
  -- still available. A *global* BufUnload autocmd runs before grug-far's
  -- buffer-local cleanup, which removes the instance and clears its extmarks.
  -- This is what makes `:qa!` while the panel is focused persist correctly.
  vim.api.nvim_create_autocmd("BufUnload", {
    group = group,
    callback = function(args)
      local ok, instances = pcall(require, "grug-far.instances")
      if not ok then
        return
      end

      local inst, instance_name = instances.get_instance_by_buf(args.buf)
      if inst and instance_name == M.instance_name then
        M.save(inst._context, args.buf)
      end
    end,
  })

  -- Fallback for shutdown paths that unload buffers before this event.
  vim.api.nvim_create_autocmd("VimLeavePre", {
    group = group,
    callback = function()
      M.save_instance(M.instance_name)
    end,
  })
end

return M
