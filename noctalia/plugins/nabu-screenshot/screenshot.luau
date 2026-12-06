-- 控制中心磁贴：截屏（左键整屏，右键框选）
-- 实际动作交给 ~/.local/share/niri-tablet/scripts/screenshot.sh，
-- 落盘路径由 niri 的 screenshot-path 决定（~/Pictures/Screenshots/…）。

local SCRIPT = "~/.local/share/niri-tablet/scripts/screenshot.sh"

shortcut.setLabel("截屏")
shortcut.setIcon("screenshot")
shortcut.setActive(false)

local function shoot(mode, label)
  noctalia.runAsync("sh " .. SCRIPT .. " " .. mode, function(result)
    noctalia.log("screenshot: " .. mode .. " exit=" .. tostring(result.exitCode)
      .. " " .. tostring(result.stderr or ""))
  end)
  _ = label
end

function onClick()
  shoot("full")
end

function onRightClick()
  shoot("region")
end
