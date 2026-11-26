-- 控制中心磁贴：切换 60Hz / 120Hz
-- 真正的切换交给 ~/.local/share/niri-tablet/scripts/refresh.sh（它负责
-- niri msg output 切模式 + 记住状态给开机用）。

local SCRIPT = "~/.local/share/niri-tablet/scripts/refresh.sh"

local function apply(hz)
  if hz == nil or hz == "" then
    return
  end
  shortcut.setLabel(hz .. " Hz")
  shortcut.setIcon("gauge")
  shortcut.setActive(hz == "120")
end

local function readStatus()
  noctalia.runAsync("sh " .. SCRIPT .. " status", function(result)
    local hz = tostring(result.stdout or ""):match("(%d+)")
    noctalia.log("refresh: status -> " .. tostring(hz) .. " (exit " .. tostring(result.exitCode) .. ") " .. tostring(result.stderr))
    apply(hz)
  end)
end

readStatus()

function onClick()
  noctalia.runAsync("sh " .. SCRIPT .. " toggle", function(result)
    if result.exitCode ~= 0 then
      noctalia.log("refresh: toggle failed: " .. tostring(result.stderr))
    end
    readStatus()
  end)
end

function onRightClick()
  readStatus()
end
