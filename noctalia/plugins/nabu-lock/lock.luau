-- 控制中心磁贴：立刻锁屏
-- 走我们自己的锁层（lock.sh show），不用 ext-session-lock，锁屏时虚拟键盘还能打字。

local SCRIPT = "~/.local/share/niri-tablet/scripts/lock.sh"

shortcut.setLabel("锁屏")
shortcut.setIcon("lock")
shortcut.setActive(false)

function onClick()
  noctalia.runAsync("sh " .. SCRIPT .. " show", function(result)
    noctalia.log("lock: show exit=" .. tostring(result.exitCode))
  end)
end
