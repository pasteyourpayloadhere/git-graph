local M = {}

M.config = {
  script_path = vim.fn.expand("~/.config/nvim/lua/plugins/git-graph.nvim/lua/git-graph.py"),
  keybind = "<C-g>",
  output_filename = ".git-graph.svg",
  max_commits = 50,
  format = "svg",
}

function M.setup(opts)
  M.config = vim.tbl_deep_extend("force", M.config, opts or {})

  vim.keymap.set("n", M.config.keybind, M.generate, {
    desc = "Generate git graph image",
    silent = true,
  })
end

function M.get_git_root()
  local result = vim.fn.systemlist("git -C " .. vim.fn.shellescape(vim.fn.expand("%:p:h")) .. " rev-parse --show-toplevel")
  if vim.v.shell_error ~= 0 or #result == 0 then
    return nil
  end
  return result[1]
end

function M.generate()
  local git_root = M.get_git_root()
  if not git_root then
    vim.notify("git-graph: not inside a git repository", vim.log.levels.WARN)
    return
  end

  local script = M.config.script_path
  if vim.fn.filereadable(script) == 0 then
    vim.notify("git-graph: script not found at " .. script, vim.log.levels.ERROR)
    return
  end

  local output_base = git_root .. "/" .. vim.fn.fnamemodify(M.config.output_filename, ":r")
  local output_file = output_base .. "." .. M.config.format

  local cmd = string.format(
    "python3 %s %s -o %s -f %s -n %d --dark",
    vim.fn.shellescape(script),
    vim.fn.shellescape(git_root),
    vim.fn.shellescape(output_base),
    M.config.format,
    M.config.max_commits
  )

  vim.notify("git-graph: generating…", vim.log.levels.INFO)

  vim.fn.jobstart(cmd, {
    on_exit = function(_, code)
      if code ~= 0 then
        vim.notify("git-graph: generation failed (exit " .. code .. ")", vim.log.levels.ERROR)
        return
      end

      vim.notify("git-graph: saved to " .. output_file, vim.log.levels.INFO)

      vim.fn.jobstart({ "xdg-open", output_file }, {
        detach = true,
      })
    end,
  })
end

return M
