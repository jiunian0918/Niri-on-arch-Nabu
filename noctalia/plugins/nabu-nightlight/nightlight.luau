-- 控制中心磁贴：护眼模式（防蓝光）开关
-- 真正的开关交给 ~/.local/share/niri-tablet/scripts/nightlight.sh：
-- 它用 gammastep + niri 的 wlr-gamma-control-v1 调色温，退出即复位。

local SCRIPT = "~/.local/share/niri-tablet/scripts/nightlight.sh"

local function apply(state)
  local on = tostring(state or ""):match("on") ~= nil
  shortcut.setLabel(on and "护眼" or "标准")
  shortcut.setIcon("eye")
  shortcut.setActive(on)
end

local function readStatus()
  noctalia.runAsync("sh " .. SCRIPT .. " status", function(result)
    local state = tostring(result.stdout or ""):gsub("%s+$", "")
    noctalia.log("nightlight: status -> " .. state .. " (exit " .. tostring(result.exitCode) .. ")")
    apply(state)
  end)
end

readStatus()

function onClick()
  noctalia.runAsync("sh " .. SCRIPT .. " toggle", function(result)
    if result.exitCode ~= 0 then
      noctalia.log("nightlight: toggle failed: " .. tostring(result.stderr))
    end
    readStatus()
  end)
end

function onRightClick()
  readStatus()
end
