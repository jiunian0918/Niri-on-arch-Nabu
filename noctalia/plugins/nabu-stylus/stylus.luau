-- 控制中心磁贴：手写笔桥接开关
-- 开＝stylus.service 运行（修正笔坐标旋转 + 掌托抑制）；关＝原始笔设备直连合成器

local SCRIPT = "~/.local/share/niri-tablet/scripts/stylus.sh"

local function apply(state)
  local on = tostring(state or ""):match("active") ~= nil
  shortcut.setLabel(on and "手写笔" or "笔已关")
  shortcut.setIcon("pen")
  shortcut.setActive(on)
end

local function readStatus()
  noctalia.runAsync("sh " .. SCRIPT .. " status", function(result)
    local state = tostring(result.stdout or ""):gsub("%s+$", "")
    noctalia.log("stylus: status -> " .. state)
    apply(state)
  end)
end

readStatus()

function onClick()
  noctalia.runAsync("sh " .. SCRIPT .. " toggle", function(result)
    if result.exitCode ~= 0 then
      noctalia.log("stylus: toggle failed: " .. tostring(result.stderr))
    end
    readStatus()
  end)
end

function onRightClick()
  readStatus()
end
