-- Ashref OS: programs that may play sound but not record. They reach the sound server through the door "ashref-play" of
-- pipewire-pulse (ashref.core.guard). A Flatpak application keeps the usual door, because the sound server knows its name for
-- certain; the names are in the state file "ashref-play-only". A microphone is neither shown to them nor ever connected to what they record.
lutils = require ("linking-utils")
log = Log.open_topic ("s-ashref")

clients = ObjectManager { Interest { type = "client" } }
sources = ObjectManager { Interest { type = "node", Constraint { "media.class", "matches", "Audio/Source*" } } }

function limited (client)
  local p = client ["properties"]
  if p ["pipewire.client.access"] == "ashref-play" or p ["access"] == "ashref-play" then return true end
  local app = p ["pipewire.access.portal.app_id"]
  return app ~= nil and State ("ashref-play-only"):load () [app] ~= nil
end

function hide (client, node)
  client:update_permissions { [node ["bound-id"]] = "-" }
end

clients:connect ("object-added", function (_, client)
  if limited (client) then
    for node in sources:iterate () do hide (client, node) end
  end
end)
sources:connect ("object-added", function (_, node)
  for client in clients:iterate () do
    if limited (client) then hide (client, node) end
  end
end)
clients:activate ()
sources:activate ()

SimpleEventHook {
  name = "linking/ashref-play-only",
  after = { "linking/find-defined-target", "linking/find-default-target", "linking/find-best-target", "linking/get-filter-from-target" },
  before = "linking/prepare-link",
  interests = { EventInterest { Constraint { "event.type", "=", "select-target" } } },
  execute = function (event)
    local _, _, si, si_props, _, target = lutils:unwrap_select_target_event (event)
    if not target or si_props ["item.node.direction"] ~= "input" then return end
    local node = si:get_associated_proxy ("node")
    local id = node and node.properties ["client.id"]
    local client = id and clients:lookup { Constraint { "bound-id", "=", tonumber (id), type = "gobject" } }
    if client and limited (client) then
      local class = target.properties ["media.class"] or ""
      if class:find ("Audio/Source", 1, true) or class:find ("Audio/Duplex", 1, true) then
        log:info (si, "a program that may only play sound asked for a microphone")
        event:set_data ("target", nil)
      end
    end
  end
}:register ()
