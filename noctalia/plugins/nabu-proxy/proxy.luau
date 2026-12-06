-- 控制中心磁贴：代理开关
-- 开＝mihomo.service 运行（TUN 全局代理）；关＝停服务，系统直连

local SCRIPT = "~/.local/share/niri-tablet/scripts/proxy.sh"

local function apply(state)
  local on = tostring(state or ""):match("^on") ~= nil
  shortcut.setLabel(on and "代理已开" or "代理已关")
  shortcut.setIcon("network-vpn")
  shortcut.setActive(on)
end

local function readStatus()
  noctalia.runAsync("sh " .. SCRIPT .. " status", function(result)
    local state = tostring(result.stdout or ""):gsub("%s+$", "")
    noctalia.log("proxy: status -> " .. state .. " (exit " .. tostring(result.exitCode) .. ")")
    apply(state)
  end)
end

readStatus()

function onClick()
  noctalia.runAsync("sh " .. SCRIPT .. " toggle", function(result)
    if result.exitCode ~= 0 then
      noctalia.log("proxy: toggle failed: " .. tostring(result.stderr))
    end
    readStatus()
  end)
end

function onRightClick()
  readStatus()
end
