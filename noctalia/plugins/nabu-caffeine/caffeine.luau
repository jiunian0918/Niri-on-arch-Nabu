-- 控制中心磁贴：常亮（暂停空闲链）
-- 开＝停 swayidle.service（不再自动关屏/锁屏/挂起），关＝恢复。

local SCRIPT = "~/.local/share/niri-tablet/scripts/caffeine.sh"

local function apply(state)
  local on = tostring(state or ""):match("on") ~= nil
  shortcut.setLabel(on and "常亮中" or "常亮")
  shortcut.setIcon("caffeine")
  shortcut.setActive(on)
end

local function readStatus()
  noctalia.runAsync("sh " .. SCRIPT .. " status", function(result)
    local state = tostring(result.stdout or ""):gsub("%s+$", "")
    noctalia.log("caffeine: status -> " .. state)
    apply(state)
  end)
end

readStatus()

function onClick()
  noctalia.runAsync("sh " .. SCRIPT .. " toggle", function(result)
    if result.exitCode ~= 0 then
      noctalia.log("caffeine: toggle failed: " .. tostring(result.stderr))
    end
    readStatus()
  end)
end

function onRightClick()
  readStatus()
end
