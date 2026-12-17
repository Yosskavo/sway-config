if not vim.g.neovide then
  return
end

vim.o.guifont = "MartianMono Nerd Font Mono:h12"
vim.g.neovide_padding_top = 8
vim.g.neovide_padding_bottom = 8
vim.g.neovide_padding_left = 12
vim.g.neovide_padding_right = 12
vim.g.neovide_normal_opacity = 0.95
vim.g.neovide_cursor_animation_length = 0.10
vim.g.neovide_scroll_animation_length = 0.16

vim.api.nvim_create_autocmd("VimEnter", {
  once = true,
  callback = function()
    if vim.g.inverted_safe_mode ~= 1 and #vim.api.nvim_get_runtime_file("colors/tokyonight-night.lua", false) > 0 then
      vim.cmd.colorscheme("tokyonight-night")
    end
  end,
})
