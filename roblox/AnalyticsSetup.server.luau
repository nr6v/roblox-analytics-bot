--[[
	Connects Analytics to your game. A Script for ServerScriptService, next to the Analytics ModuleScript.

	This example uses leaderstats, so it runs in an empty place. Replace those parts with your own save system.
]]

local Players = game:GetService("Players")
local ServerScriptService = game:GetService("ServerScriptService")

local Analytics = require(ServerScriptService.Analytics)

-- User ids the reports should leave out: you and your team, e.g. [123456] = true
local TEAM = {}

-- Example leaderstats: if your game has its own, keep only the Analytics.step part
local function addLeaderstats(player: Player)
	local stats = Instance.new("Folder")
	stats.Name = "leaderstats"
	for _, name in { "Cash", "Rebirths" } do
		local value = Instance.new("IntValue")
		value.Name = name
		value.Parent = stats
	end
	stats.Parent = player

	-- A step: the ids are the ones in STEPS in game.py. Call this wherever a player reaches a step in your game.
	stats.Rebirths.Changed:Connect(function(rebirths)
		Analytics.step(player, `R{rebirths}`)
	end)
end
Players.PlayerAdded:Connect(addLeaderstats)
for _, player in Players:GetPlayers() do
	addLeaderstats(player)
end

Analytics.start({
	url = "https://bot.yourdomain.com/events", -- your bot's address (in Studio it's always your own computer)

	-- When a player joins. It may wait for their save to load. Everything in it is optional.
	getJoinInfo = function(player)
		return {
			new = true, -- true only when the save is brand new
			playSeconds = 0, -- total play time in the save, before this session
			staff = TEAM[player.UserId],
		}
	end,

	-- When a player leaves: what they still needed. Everything in it is optional.
	getLeaveInfo = function(player)
		local stats = player:FindFirstChild("leaderstats")
		if not stats then
			return {}
		end
		local blockers = {}
		-- if not hasBeatenBoss(player) then table.insert(blockers, "boss") end
		return {
			money = stats.Cash.Value,
			nextCost = 1000 * 4 ^ stats.Rebirths.Value,
			blockers = blockers,
		}
	end,
})

-- If you want to know how much of their time is AFK, call this whenever they do something:
--   Analytics.active(player)
