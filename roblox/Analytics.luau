--!strict
--[[
	Sends your players' progress to the Discord analytics bot.

	A ModuleScript for ServerScriptService. Require it from one server script, call Analytics.start once, then
	Analytics.step(player, "R1") each time a player reaches a step. AnalyticsSetup.server.luau shows how.

	Events wait in a queue and go out together every 60 seconds. When the bot can't be reached they stay in the queue
	and are sent later, so your game never waits for the bot.
]]

local HttpService = game:GetService("HttpService")
local Players = game:GetService("Players")
local RunService = game:GetService("RunService")

local SEND_EVERY = 60 -- seconds
local BATCH = 200 -- events in one request
local MAX_QUEUE = 5000 -- the oldest events are dropped past this, if the bot stays down
local AFK_AFTER = 120 -- seconds without Analytics.active before a player counts as AFK
local STUDIO_URL = "http://127.0.0.1:8080/events" -- the bot on your own computer

export type JoinInfo = {
	new: boolean?, -- true when this is a brand-new save
	playSeconds: number?, -- total play time in the save, before this session
	firstSeen: number?, -- when they first played (os.time)
	steps: { [string]: { number } }?, -- steps reached before the bot existed: id -> { os.time, play seconds }
	robuxSpent: number?,
	staff: boolean?, -- true for your own team: the reports leave them out
}

export type LeaveInfo = {
	money: number?, -- what they have...
	nextCost: number?, -- ...and what the next step costs
	blockers: { string }?, -- ids from BLOCKERS in game.py
	checkpoint: string?, -- where exactly they are, e.g. "Tutorial: open the shop"
	robuxSpent: number?,
}

export type Config = {
	url: string, -- https://bot.yourdomain.com/events
	secretName: string?, -- the secret that holds GAME_KEY ("AnalyticsKey" by default)
	getJoinInfo: ((Player) -> JoinInfo)?,
	getLeaveInfo: ((Player) -> LeaveInfo)?,
}

type Session = {
	id: string,
	started: number?, -- os.clock when they could start playing, nil while the game loads for them
	playedBefore: number,
	staff: boolean?,
	lastActive: number?, -- os.clock, nil until Analytics.active is called
	active: number,
	afk: number,
}

local Analytics = {}

local config: Config? = nil
local key: any = nil
local queue: { any } = {}
local sending = false
local sessions: { [Player]: Session } = {}

local function push(event: any)
	if #queue >= MAX_QUEUE then
		table.remove(queue, 1)
	end
	table.insert(queue, event)
end

local function sessionSeconds(session: Session): number
	return if session.started then math.floor(os.clock() - session.started) else 0
end

local function add(player: Player, session: Session, event: any)
	event.userId = player.UserId
	event.time = os.time()
	event.session = session.id
	event.playSeconds = session.playedBefore + sessionSeconds(session)
	event.staff = session.staff
	push(event)
end

-- Sends everything in the queue, one batch at a time. Stops at the first failure and keeps the rest for later.
local function send()
	local current = config
	if sending or not current or not key then
		return
	end
	sending = true
	while #queue > 0 do
		local batch = table.move(queue, 1, math.min(BATCH, #queue), 1, {})
		local ok, result = pcall(function()
			return HttpService:RequestAsync({
				Url = if RunService:IsStudio() then STUDIO_URL else current.url,
				Method = "POST",
				Headers = { ["Content-Type"] = "application/json", ["X-Game-Key"] = key },
				Body = HttpService:JSONEncode({
					server = if RunService:IsStudio() then "studio" else game.JobId,
					events = batch,
				}),
			})
		end)
		if not ok or not result.Success then
			warn("[Analytics] not sent, trying again later:", if ok then `HTTP {result.StatusCode}` else result)
			break
		end
		-- Events may have been added (and the oldest dropped) while this was sending, so remove exactly the sent ones
		local sent = {}
		for _, event in batch do
			sent[event] = true
		end
		local left = {}
		for _, event in queue do
			if not sent[event] then
				table.insert(left, event)
			end
		end
		queue = left
	end
	sending = false
end

local function join(player: Player)
	if sessions[player] then
		return
	end
	local session: Session = {
		id = HttpService:GenerateGUID(false),
		playedBefore = 0,
		active = 0,
		afk = 0,
	}
	sessions[player] = session

	-- Play time starts once the game has loaded for them (on phones an ad can play first)
	local function presenceChanged()
		if player.Presence == Enum.PlayerPresence.Connected and not session.started then
			session.started = os.clock()
		end
	end
	player:GetPropertyChangedSignal("Presence"):Connect(presenceChanged)
	presenceChanged()

	local info: JoinInfo = {}
	if config and config.getJoinInfo then
		local ok, result = pcall(config.getJoinInfo, player) -- may wait for the player's save
		if ok and result then
			info = result
		elseif not ok then
			warn("[Analytics] getJoinInfo failed:", result)
		end
	end
	if sessions[player] ~= session then
		return -- they left while their save was loading
	end
	session.playedBefore = info.playSeconds or 0
	session.staff = info.staff
	add(player, session, {
		type = "join",
		name = player.Name,
		new = info.new,
		firstSeen = info.firstSeen,
		steps = info.steps,
		robuxSpent = info.robuxSpent,
	})
end

local function leave(player: Player)
	local session = sessions[player]
	if not session then
		return
	end
	sessions[player] = nil
	local info: LeaveInfo = {}
	if config and config.getLeaveInfo then
		local ok, result = pcall(config.getLeaveInfo, player)
		if ok and result then
			info = result
		elseif not ok then
			warn("[Analytics] getLeaveInfo failed:", result)
		end
	end
	local tracked = session.lastActive ~= nil
	add(player, session, {
		type = "leave",
		sessionSeconds = sessionSeconds(session),
		activeSeconds = if tracked then math.floor(session.active) else nil,
		afkSeconds = if tracked then math.floor(session.afk) else nil,
		money = info.money,
		nextCost = info.nextCost,
		blockers = info.blockers,
		checkpoint = info.checkpoint or if session.started then nil else "Loading the game",
		robuxSpent = info.robuxSpent,
	})
end

-- The player reached a step. The id must be in STEPS in game.py.
function Analytics.step(player: Player, step: string)
	local session = sessions[player]
	if session then
		add(player, session, { type = "step", step = step })
	end
end

-- Optional: call it when the player does something (clicks, buys, fights...) to know how much of their time is AFK.
function Analytics.active(player: Player)
	local session = sessions[player]
	if session then
		session.lastActive = os.clock()
	end
end

-- Sends a test event now. The bot writes it in its log.
function Analytics.test()
	push({ type = "test", time = os.time(), message = "Hello from Roblox" })
	send()
end

-- Call it once, from a server script.
function Analytics.start(newConfig: Config)
	assert(not config, "Analytics.start was called twice")
	config = newConfig
	local secretName = newConfig.secretName or "AnalyticsKey"
	local ok, result = pcall(function()
		return HttpService:GetSecret(secretName)
	end)
	if not ok then
		warn(`[Analytics] off: there's no secret named "{secretName}" (see SETUP.md). {result}`)
		return
	end
	key = result

	Players.PlayerAdded:Connect(join)
	Players.PlayerRemoving:Connect(leave)
	for _, player in Players:GetPlayers() do
		task.spawn(join, player)
	end

	task.spawn(function() -- active and AFK time
		local last = os.clock()
		while true do
			task.wait(5)
			local now = os.clock()
			for _, session in sessions do
				if not session.started then
					continue
				elseif session.lastActive and now - session.lastActive < AFK_AFTER then
					session.active += now - last
				else
					session.afk += now - last
				end
			end
			last = now
		end
	end)

	task.spawn(function()
		while true do
			task.wait(SEND_EVERY)
			send()
		end
	end)

	game:BindToClose(function() -- the server is closing: send the last events
		for player in table.clone(sessions) do
			leave(player)
		end
		local deadline = os.clock() + 20
		while sending and os.clock() < deadline do
			task.wait(0.1)
		end
		send()
	end)
end

return Analytics
