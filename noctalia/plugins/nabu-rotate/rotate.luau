-- 控制中心磁贴：自动旋转开关
-- 开＝跟随加速度计（rotate.service 运行）；关＝锁定当前方向（停服务）

local SCRIPT = "~/.local/share/niri-tablet/scripts/rotate.sh"

local function apply(state)
  local on = tostring(state or ""):match("on") ~= nil
  shortcut.setLabel(on and "自动旋转" or "已锁定")
  shortcut.setIcon("rotate")
  shortcut.setActive(on)
end

local function readStatus()
  noctalia.runAsync("sh " .. SCRIPT .. " status", function(result)
    local state = tostring(result.stdout or ""):gsub("%s+$", "")
    noctalia.log("rotate: status -> " .. state .. " (exit " .. tostring(result.exitCode) .. ")")
    apply(state)
  end)
end

readStatus()

function onClick()
  noctalia.runAsync("sh " .. SCRIPT .. " toggle", function(result)
    if result.exitCode ~= 0 then
      noctalia.log("rotate: toggle failed: " .. tostring(result.stderr))
    end
    readStatus()
  end)
end

function onRightClick()
  readStatus()
end
